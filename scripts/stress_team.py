"""Disposable multi-developer acceptance test. --real starts billable local clients."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time

import httpx

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "kit/tools"
sys.path.insert(0, str(TOOLS))
import team_git as git

GAME = 'grove'
FILES = ['movement.json', 'scenery.json', 'inventory.json']
FIELDS = ['walk_speed', 'pine_count', 'slots']
CLIENTS = ['codex', 'claude', 'agy']


def parallel(f, n=3):
    with ThreadPoolExecutor(n) as pool:
        return list(pool.map(f, range(n)))


@contextmanager
def server(folder, port):
    env = {k:v for k,v in os.environ.items() if not k.startswith('REVIEW_HUB_')}
    env['REVIEW_HUB_DATA'] = str(folder/'data')
    p = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'app:app', '--host','127.0.0.1',
                          '--port',str(port),'--log-level','error'], cwd=ROOT/'backend', env=env)
    try:
        with httpx.Client(trust_env=False) as client:
            for _ in range(150):
                assert p.poll() is None
                try:
                    if client.get(f'http://127.0.0.1:{port}/api/health').is_success:
                        break
                except httpx.TransportError:
                    pass
                time.sleep(.05)
            else:
                raise TimeoutError('Local studio failed to start')
        yield
    finally:
        p.terminate()
        p.wait(timeout=15)


def run(folder, real, races):
    repo = folder/'game'
    repo.mkdir()
    def g(*args):
        return git.git(repo, *args)
    g('init','-b','main')
    g('config','user.name','ReviewStudio Test')
    g('config','user.email','test@example.invalid')
    for path, field in zip(FILES,FIELDS):
        (repo/path).write_text(json.dumps({field:1})+'\n')
    (repo/'game.py').write_text('import json\nfrom pathlib import Path\n'
        'print(json.dumps({k:v for p in Path(".").glob("*.json") for k,v in json.loads(p.read_text()).items()}))\n')
    g('add','.')
    g('commit','-m','Disposable grove game')
    with socket.socket() as s:
        s.bind(('127.0.0.1',0))
        port = s.getsockname()[1]
    url = f'http://127.0.0.1:{port}'
    def client(key=None):
        return httpx.Client(base_url=url, headers={'X-API-Key':key} if key else {},
                            timeout=20, trust_env=False)
    owner = client()
    def post(c, path, **kw):
        r = c.post('/api/'+path, json=kw)
        assert r.is_success, (path, r.status_code, r.text[:160])
        return r.json()
    def review(name, note='Test'):
        metadata = dict(project='Grove', project_slug=GAME, dept='art', title=name, note=note)
        return owner.post('/api/reviews',data=dict(metadata=json.dumps(metadata))).raise_for_status().json()['review']['id']
    def tool(c, name, **args):
        msg = c.post('/mcp',json=dict(jsonrpc='2.0',id=1,method='tools/call',
                       params=dict(name=name,arguments=args))).raise_for_status().json()
        assert not msg['result']['isError'], msg['result']['content'][0]['text'][:120]
        return msg['result']['structuredContent']
    users, keys, agents, ids, uids, routes = [], [], [], [], [], []
    def claim(i, target, path):
        return users[i].post('/api/claims',json=dict(project_slug=GAME,target_type='review',
                              target_id=target,paths=[path]))
    def setting(i, action):
        return users[i].put(routes[i],json=dict(action=action)).raise_for_status().json()
    def poll(i):
        return agents[i].post(routes[i]+'/poll',json=dict(client='custom',key_id=ids[i])).raise_for_status().json()['job']
    def receipt(i, job, state):
        return agents[i].post(routes[i]+'/receipt/'+str(job['id']),json=dict(token=job['token'],state=state))
    def status(i):
        return users[i].get(routes[i]).raise_for_status().json()['deliveries']
    with server(folder,port):
        pw = secrets.token_urlsafe(24)
        producer = client(post(owner,'auth/setup',username='producer',display_name='Producer',password=pw)['api_key'])
        post(owner,'projects',slug=GAME,name='Grove')
        for name in ('alex','sam','jordan'):
            uid = post(owner,'admin/users',username=name,display_name=name.title(),password=pw)['user']['id']
            post(owner,f'admin/users/{uid}/grants',scope_type='project',scope_value=GAME,
                 project_slug=GAME,permission='contributor')
            c = client()
            post(c,'auth/login',username=name,password=pw)
            data = post(c,'admin/api-keys',name=name,project_slug=GAME)
            kid = data['api_key']['id']
            c.put('/api/projects/grove/default-agent',json=dict(key_id=kid)).raise_for_status()
            users.append(c)
            uids.append(uid)
            keys.append(data['key'])
            ids.append(kid)
            agents.append(client(keys[-1]))
            routes.append(f'/api/projects/grove/dispatch/{kid}')
        targets = [review('Race '+str(i)) for i in range(3)]
        for n in range(races):
            same = n % 2 == 0
            results = parallel(lambda i: claim(i, targets[0 if same else i],
                       FILES[i] if same else ('assets' if i == 0 else 'assets/common.png')))
            assert sorted(r.status_code for r in results)==[200,409,409], [r.status_code for r in results]
            i = next(i for i,r in enumerate(results) if r.is_success)
            row = results[i].json()['claim']
            assert row['claimed_by_key_id']==ids[i]
            post(users[i],f"claims/{row['id']}/release")
        print(f'PASS {races} races, {3*races} concurrent attempts, {2*races} blocked',flush=True)
        for i in range(3):
            setting(i,'automatic')
        if not real:
            cid = claim(0,targets[0],'a').raise_for_status().json()['claim']['id']
            jobs = [j for j in parallel(lambda _:poll(0),12) if j]
            assert len(jobs)==1 and jobs[0]['claim_id']==cid
            job = jobs[0]
            receipt(0,job,'working').raise_for_status()
            post(owner,f'claims/{cid}/reassign',user_id=uids[1],key_id=ids[1])
            assert receipt(0,job,'working').status_code==409
            assert not poll(0) and not poll(1)
            receipt(0,job,'failed').raise_for_status()
            job = poll(1)
            assert job['claim_id']==cid
            receipt(1,job,'working').raise_for_status()
            post(owner,f'reviews/{targets[0]}/feedback',decision='changes_requested',general_comment='New instruction')
            assert receipt(1,job,'working').status_code==409
            receipt(1,job,'failed').raise_for_status()
            newer = poll(1)
            assert newer['feedback_id'] and newer['id']!=job['id']
            post(owner,f'claims/{cid}/release')
            print('PASS exclusive pickup, handoff fencing and changed feedback',flush=True)
        if not real:
            # Reassign while the first process is still running in the checkout.
            def launch(i, code):
                return subprocess.Popen([sys.executable,str(TOOLS/'review_listener.py'),'--once',
                    '--project',GAME,'--key-id',str(ids[i]),'--repo',str(repo),'--client','custom',
                    '--',sys.executable,'-c',code],cwd=folder,
                    env=dict(os.environ,REVIEW_HUB_URL=url,REVIEW_HUB_API_KEY=keys[i]),
                    stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            cid = claim(0,targets[0],'handoff.txt').raise_for_status().json()['claim']['id']
            marker = folder/'running'
            proc = launch(0,f"import time,pathlib; pathlib.Path({str(marker)!r}).touch(); time.sleep(60)")
            try:
                for _ in range(100):
                    if marker.exists() or proc.poll() is not None:
                        break
                    time.sleep(.05)
                assert marker.exists()
                post(owner,f'claims/{cid}/reassign',user_id=uids[1],key_id=ids[1])
                assert not poll(1), 'Previous worker still running when replacement received the same worktree'
                assert proc.wait(timeout=35)==1
                assert poll(1)['claim_id']==cid
                post(owner,f'claims/{cid}/release')
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait(timeout=10)
            print('PASS active handoff waits for worker termination',flush=True)
            cid = claim(0,targets[1],'partial.txt').raise_for_status().json()['claim']['id']
            proc = launch(0,"import os,pathlib; pathlib.Path('partial.txt').write_text('draft'); os._exit(12)")
            assert proc.wait(timeout=10)==1
            work = folder/f'game-claim-{cid}'
            assert (work/'partial.txt').read_text()=='draft'
            assert status(0)[0]['state']=='failed' and not poll(0)
            assert not (repo/'partial.txt').exists()
            post(owner,f'claims/{cid}/release')
            print('PASS crashed worker retained edits and did not resubmit',flush=True)
        claims = []
        for i in range(3):
            note = f'Edit only {FILES[i]}. Set its single integer field {FIELDS[i]} to {i+4}. Keep valid JSON. No other files. No shell commands needed.'
            rid = review('Grove '+FIELDS[i],note)
            row = claim(i,rid,FILES[i]).raise_for_status().json()['claim']
            claims.append(row['id'])
            assert status(i)[0]['claim_id']==row['id']
        before = [status(i) for i in range(3)]
        if not real:
            # Drop the whole HTTP service while an additional worker edits a file.
            offline = claim(0,targets[2],'network.txt').raise_for_status().json()['claim']['id']
            # The pending movement delivery must stay queued until after the restart.
            # Use a separate agent key for this fault so it cannot claim that work.
            extra = post(users[0],'admin/api-keys',name='offline',project_slug=GAME)
            ids.append(extra['api_key']['id'])
            keys.append(extra['key'])
            users.append(users[0])
            agents.append(client(extra['key']))
            routes.append(f'/api/projects/grove/dispatch/{ids[-1]}')
            post(owner,f'claims/{offline}/reassign',user_id=uids[0],key_id=ids[-1])
            setting(3,'automatic')
            worker_proc = launch(3,"import pathlib,time; pathlib.Path('network.txt').write_text('offline'); time.sleep(45)")
            draft = folder/f'game-claim-{offline}'/'network.txt'
            for _ in range(100):
                if draft.exists():
                    break
                time.sleep(.05)
            assert draft.exists()
    if not real:
        try:
            assert worker_proc.wait(timeout=15)==1
            assert draft.read_text()=='offline' and not (repo/'network.txt').exists()
        finally:
            if worker_proc.poll() is None:
                worker_proc.terminate()
                worker_proc.wait(timeout=10)
    with server(folder,port):
        if not real:
            assert not poll(3)
            post(owner,f'claims/{offline}/release')
            print('PASS service outage stopped worker and preserved draft without duplicate pickup',flush=True)
        assert before==[status(i) for i in range(3)]
        for i in range(3):
            assert [r['id'] for r in tool(agents[i],'get_my_work',project=GAME)['claims']]==[claims[i]]
        print('PASS restart with persistent deliveries and isolated MCP queues',flush=True)
        worker = folder/'simulate.py'
        worker.write_text("""import json,sys,time
from pathlib import Path
prompt = sys.stdin.read()
p = Path(sys.argv[1])
time.sleep(.35)
p.write_text(json.dumps({sys.argv[2]:int(sys.argv[3])})+'\\n')
""")
        def tick(i, revision=False):
            env = dict(os.environ, REVIEW_HUB_URL=url,REVIEW_HUB_API_KEY=keys[i])
            cli = CLIENTS[i] if real else 'sim'
            args = [sys.executable,str(TOOLS/'review_listener.py'),'--once','--project',GAME,
                    '--repo',str(repo),'--key-id',str(ids[i]),'--client',cli if cli in ('codex','claude') else 'custom']
            if cli=='sim':
                args += ['--',sys.executable,str(worker),FILES[i],FIELDS[i],str(i+4+revision)]
            elif cli=='agy':
                # This CLI needs an explicit prompt argument. Only synthetic fixture data is passed here.
                args += ['--',sys.executable,'-c',
                         "import os,sys; os.execlp('agy','agy','--mode','accept-edits',"
                         "'--disable-slash-commands','--print-timeout','120s','--print',sys.stdin.read())"]
            start = time.monotonic()
            p = subprocess.run(args, env=env,cwd=folder,capture_output=True,text=True,timeout=240)
            stop = time.monotonic()
            ok = not p.returncode and status(i)[0]['state']=='submitted'
            print(cli,i,'submitted' if ok else 'failed',round(stop-start,2),'s',flush=True)
            if not ok:
                for line in (p.stdout+'\n'+p.stderr).splitlines():
                    if any(w in line.lower() for w in ('error','failed','denied','limit','invalid','permission','login','timeout','usage','authenticat','read-only')):
                        print(cli,line.replace(keys[i],'[redacted]')[:160],flush=True)
            return start,stop,ok
        times = parallel(tick)
        assert max(t[0] for t in times)<min(t[1] for t in times)
        assert all(t[2] for t in times), 'One or more workers failed'
        def submitted(i):
            rows = owner.get('/api/projects/grove/team').raise_for_status().json()['claims']
            return next(r['review_id'] for r in rows if r['id']==claims[i])
        def verify(i, revision=0):
            path = folder/f'game-claim-{claims[i]}'
            assert json.loads((path/FILES[i]).read_text())=={FIELDS[i]:4+i+revision}
            assert git.git(path,'diff','--name-only','main...HEAD')==FILES[i]
            assert json.loads((repo/FILES[i]).read_text())=={FIELDS[i]:1}
        for i in range(3):
            verify(i)
        print('PASS overlapping workers, three isolated commits and review submissions',flush=True)
        for i in range(3):
            post(owner,f'reviews/{submitted(i)}/feedback',decision='changes_requested',general_comment=f'Edit only {FILES[i]}. Set {FIELDS[i]} to {5+i} and keep the JSON valid. No shell commands needed.')
        for i in range(3):
            inbox = tool(agents[i],'get_inbox',project=GAME)
            assert {j['review_id'] for j in inbox['feedback']}=={submitted(i)}
        revisions = parallel(lambda i:tick(i,True))
        assert all(t[2] for t in revisions)
        assert max(t[0] for t in revisions)<min(t[1] for t in revisions)
        for i in range(3):
            verify(i,1)
        print('PASS revisions returned to same three worktrees',flush=True)
        def call(name, **args):
            return tool(producer,name,**args)
        for i in range(3):
            post(owner,f'reviews/{submitted(i)}/feedback',decision='approved')
        assert len(call('list_merge_queue',project=GAME)['queue'])==3
        if not real:
            (repo/FILES[0]).write_text('{"walk_speed":100}\n')
            g('commit','-am','Competing integration')
            try:
                git.merge_next(call,repo,GAME)
            except RuntimeError:
                assert not g('status','--porcelain')
                assert len(call('list_merge_queue',project=GAME)['queue'])==3
            else:
                raise AssertionError('Expected conflict')
            g('revert','--no-edit','HEAD')
            print('PASS merge conflict left main clean and queue unlocked',flush=True)
        for _ in range(3):
            assert git.merge_next(call,repo,GAME)['merged']
        assert not git.merge_next(call,repo,GAME)['merged']
        result = json.loads(subprocess.check_output([sys.executable,'game.py'],cwd=repo))
        assert result=={f:i+5 for i,f in enumerate(FIELDS)}
        print('PASS three approved merges, game state',result,flush=True)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--real',action='store_true')
    parser.add_argument('--races',type=int,default=100)
    opts = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='studio-test-') as td:
        run(Path(td),opts.real,opts.races)
