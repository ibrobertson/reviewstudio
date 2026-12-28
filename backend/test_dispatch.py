"""Exercise dispatch over HTTP and MCP with a local stdin agent and disposable Git game."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import uvicorn
from fastapi.testclient import TestClient
from test_multi_creator import make_client
from test_team_collaboration import PW

tools = Path(__file__).resolve().parents[1] / "kit/tools"
sys.path.insert(0, str(tools))
import team_git as git


def run():
    with tempfile.TemporaryDirectory() as td, socket.socket() as sock:
        owner = make_client(Path(td)/"data")
        owner.post("/api/auth/setup", json=dict(username="studio", display_name="Studio", password=PW))
        assert owner.post("/api/projects", json=dict(slug="river", name="River")).status_code == 200
        def key(name):
            return owner.post("/api/admin/api-keys", json=dict(name=name, project_slug="river")).json()
        a, b = key("Worker"), key("Other")
        kid = a["api_key"]["id"]
        agent, other = (TestClient(owner.app, headers={"X-API-Key": k["key"]}) for k in (a,b))
        route = f"/api/projects/river/dispatch/{kid}"
        def setting(action):
            r = owner.put(route, json=dict(action=action))
            assert r.status_code == 200, r.text
            return r.json()
        payload = dict(client="custom", key_id=kid)
        def poll():
            return agent.post(route+"/poll", json=payload).json()["job"]
        def finish(job, state):
            return agent.post(route+f"/receipt/{job['id']}", json=dict(state=state, token=job["token"]))
        assert agent.put(route, json=dict(action="automatic")).status_code == 403
        assert other.post(route+"/poll", json=payload).status_code == 403
        assert setting("test")["mode"] == "manual"
        test = poll()
        assert not test["execute"] and finish(test, "working").status_code == 409
        assert finish(test, "notified").status_code == 200
        assert owner.get(route).json()["online"]
        meta = dict(project="River", project_slug="river", dept="art", title="Tree", note="Add a tree")
        rid = owner.post("/api/reviews", data=dict(metadata=json.dumps(meta))).json()["review"]["id"]
        claim = owner.post("/api/claims", json=dict(project_slug="river", target_type="review", target_id=rid,
                            assign_key_id=kid, paths=["tree.txt"])).json()["claim"]
        assert not poll()
        setting("notify")
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda _:poll(), range(2)))
        assert results.count(None) == 1
        job = next(j for j in results if j)
        assert not job["execute"]
        import db
        with db.get_conn() as conn:
            conn.execute("UPDATE deliveries SET updated=0 WHERE id=?", (job["id"],))
        retry = poll()
        assert retry["token"] != job["token"] and finish(job,"notified").status_code == 409
        assert agent.post(route+f"/receipt/{retry['id']}", json=dict(
            state="notified", token=retry["token"], channel="log")).status_code == 200
        seen = next(d for d in owner.get(route).json()["deliveries"] if d["id"] == retry["id"])
        assert seen["state"] == "notified" and "No desktop notification" in seen["error_summary"]
        assert not poll()
        setting("automatic")
        assert owner.put(route, json=dict(action="retry", delivery_id=job["id"])).status_code == 200
        repo = Path(td)/"river"
        repo.mkdir()
        git.git(repo,"init","-b","main")
        git.git(repo,"config","user.email","studio@example.invalid")
        git.git(repo,"config","user.name","Studio")
        git.git(repo,"commit","--allow-empty","-m","Initial")
        script = Path(td)/"worker.py"
        script.write_text("""import sys, os
text = sys.stdin.read()
assert 'REVIEW_STUDIO_API_KEY' not in os.environ and 'REVIEW_HUB_API_KEY' not in os.environ
assert 'Add a tree' in text or 'More leaves' in text
with open('tree.txt','a') as f:
    f.write('leaf\\n')
""")
        sock.bind(("127.0.0.1",0))
        server = uvicorn.Server(uvicorn.Config(owner.app,log_level="error",lifespan="off"))
        thread = threading.Thread(target=server.run,kwargs=dict(sockets=[sock]),daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(.02)
            env = dict(os.environ, HOME=td, USERPROFILE=td, REVIEW_STUDIO_URL="http://127.0.0.1:"+str(sock.getsockname()[1]), REVIEW_STUDIO_API_KEY=a["key"])
            # Use an isolated CLI double. Never call a signed-in agent in the regression suite.
            fake = Path(td)/"agy"
            fake.write_text("#!"+sys.executable+"\n"+"""import json, os, sys
assert "REVIEW_STUDIO_API_KEY" not in os.environ and "REVIEW_HUB_API_KEY" not in os.environ
assert sys.argv[1:] == ["--mode","accept-edits","--disable-slash-commands",
                       "--input-format","stream-json","--output-format","stream-json","--print",""]
turn = json.loads(sys.stdin.read())
assert turn["event"] == "user" and turn["message"]["role"] == "user"
assert "More leaves" in turn["message"]["content"]
with open("tree.txt","a") as f:
    f.write("leaf\\n")
""")
            fake.chmod(0o700)
            env["PATH"] = td + os.pathsep + env["PATH"]
            def tick(native=None):
                client = [native] if native else ["custom","--",sys.executable,str(script)]
                subprocess.run([sys.executable,str(tools/"review_listener.py"),"--project","river","--key-id",str(kid),
                                "--once","--repo",str(repo),"--client",*client],
                               env=env,check=True,timeout=30)
            tick()
            assert owner.get(route).json()["deliveries"][0]["state"] == "submitted"
            with db.get_conn() as conn:
                new = conn.execute("SELECT submitted_review FROM claims WHERE id=?", (claim["id"],)).fetchone()[0]
            assert new and new != rid and not poll()
            assert owner.post(f"/api/reviews/{new}/feedback",json=dict(decision="changes_requested",
                              general_comment="More leaves")).status_code == 200
            # The quota message can come from a different, interactive Agy process.
            log = Path(td)/".gemini/antigravity-cli/log/cli-test.log"
            log.parent.mkdir(parents=True)
            prefix = time.strftime("E%m%d %H:%M:%S") + ".123456 123 errorreport.go:271] transport error (ResourceExhausted, HTTP 429): "
            log.write_text(prefix + "Individual quota reached. Resets in 58h50m35s.\n")
            tick("agy")
            status = owner.get(route).json()
            assert status["mode"] == "automatic" and status["online"]
            assert status["deliveries"][0]["state"] == "queued"
            assert abs(status["quota_until"] - time.time() - 211835) < 15
            prod = owner.get("/api/projects/river/production").json()
            assert not prod["authorization"]["answer_runners"] and not prod["capacity"]["free"]
            assert prod["capacity"]["runners"][0]["quota_until"] == status["quota_until"]
            log.write_text(prefix + "Temporary throttling. Resets in 10s.\n")
            tick("agy")
            assert owner.get(route).json()["quota_until"] == status["quota_until"]
            with db.get_conn() as conn:
                conn.execute("UPDATE listeners SET quota_until=1 WHERE key_id=?", (kid,))
            tick("agy" if os.name == "posix" else None)
            assert not owner.get(route).json()["quota_until"]
            if os.name == "posix":
                assert owner.get(route).json()["client"] == "agy"
            assert not poll()
            assert (Path(td)/f"river-claim-{claim['id']}"/"tree.txt").read_text()=="leaf\nleaf\n"
            assert not (repo/"tree.txt").exists()
            with db.get_conn() as conn:
                latest = conn.execute("SELECT submitted_review FROM claims WHERE id=?", (claim["id"],)).fetchone()[0]
            assert owner.post(f"/api/reviews/{latest}/feedback",json=dict(decision="changes_requested",
                              general_comment="Third pass")).status_code == 200
            if os.name == "posix":
                # A Claude SDK rejection leaves a pristine checkout queued with a fresh token on retry.
                claude = Path(td)/"claude"
                claude.write_text("#!" + sys.executable + "\n" + """import sys,time,json
assert sys.argv[-3:] == ["--output-format","stream-json","--verbose"]
assert "Third pass" in sys.stdin.read()
print(json.dumps(dict(type="rate_limit_event",rate_limit_info=dict(status="rejected",resetsAt=int(time.time())+90))))
sys.exit(1)
""")
                claude.chmod(0o700)
                tick("claude")
                paused = owner.get(route).json()
                assert paused["client"] == "claude" and paused["quota_until"] > time.time()
                assert paused["deliveries"][0]["state"]=="queued"
                tick("claude")
                assert owner.get(route).json()["deliveries"][0]["attempts"]==paused["deliveries"][0]["attempts"]
                with db.get_conn() as conn:
                    conn.execute("UPDATE listeners SET quota_until=1 WHERE key_id=?", (kid,))
                print("PASS Claude rejection, queued receipt and automatic availability after reset")
                opencode = Path(td)/"opencode"
                opencode.write_text("#!" + sys.executable + "\n" + """import os, sys
assert sys.argv[1:] == ["run", "--standalone", "--archived"]
assert 'REVIEW_STUDIO_API_KEY' not in os.environ
assert "Third pass" in sys.stdin.read()
with open("tree.txt", "a") as f:
    f.write("third leaf\\n")
""")
                opencode.chmod(0o700)
                tick("opencode")
                assert owner.get(route).json()["client"] == "opencode"
                assert (Path(td)/f"river-claim-{claim['id']}"/"tree.txt").read_text().endswith("third leaf\n")
                with db.get_conn() as conn:
                    latest = conn.execute("SELECT submitted_review FROM claims WHERE id=?", (claim["id"],)).fetchone()[0]
                owner.post(f"/api/reviews/{latest}/feedback", json=dict(decision="changes_requested",
                           general_comment="Check recovery")).raise_for_status()
            current = poll()
            assert finish(current, "working").status_code == 200
            with db.get_conn() as conn:
                conn.execute("UPDATE deliveries SET updated=0 WHERE id=?", (current["id"],))
            assert not poll()
            assert owner.get(route).json()["deliveries"][0]["state"] == "failed"
            assert finish(current, "working").status_code == 409
            assert owner.put(route, json=dict(action="retry", delivery_id=current["id"])).status_code == 200
            current = poll()
            assert finish(current, "working").status_code == 200
            setting("manual")
            late = agent.post("/api/reviews", data=dict(metadata=json.dumps(meta)),
                              headers={"X-ReviewStudio-Delivery": current["token"]})
            assert late.status_code == 409 and "delivery changed" in late.text
            assert finish(current, "working").status_code == 409
            assert not poll()
            # If the old machine goes offline during a handoff, a timeout alone
            # cannot establish that it stopped editing. Only an explicit retry can.
            setting("automatic")
            assert owner.put(route, json=dict(action="retry", delivery_id=current["id"])).is_success
            current = poll()
            assert finish(current, "working").is_success
            next_id = b["api_key"]["id"]
            target = f"/api/projects/river/dispatch/{next_id}"
            assert owner.put(target, json=dict(action="automatic")).is_success
            assert owner.post(f"/api/claims/{claim['id']}/reassign", json=dict(
                user_id=claim["claimed_by_user_id"], key_id=next_id)).is_success

            def next_poll():
                return other.post(target+"/poll", json=dict(client="custom", key_id=next_id)).json()["job"]

            assert not next_poll()
            with db.get_conn() as conn:
                conn.execute("UPDATE deliveries SET updated=0 WHERE id=?", (current["id"],))
            assert not next_poll()
            paused = owner.get(target).json()["deliveries"][0]
            assert paused["state"] == "failed" and paused["attempts"] == 0
            assert finish(current, "working").status_code == 409
            assert owner.put(target, json=dict(action="retry", delivery_id=paused["id"])).is_success
            assert next_poll()["claim_id"] == claim["id"]
        finally:
            server.should_exit = True
            thread.join(5)


if __name__ == "__main__":
    run()
