"""Real processes and MCP, scripted Codex turns. No production services or API credits."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

import httpx
from test_multi_machine import server, TOOLS, git, init_clone
from test_team_collaboration import PW


def worker():
    if "app-server" in sys.argv:
        marker = Path.home()/"reset"
        for line in sys.stdin:
            msg = json.loads(line)
            if msg.get("id") == 1:
                print(json.dumps(dict(id=1, result={})), flush=True)
            elif msg.get("id") == 2:
                assert msg["method"] == "account/rateLimits/read"
                reset = int(marker.read_text()) if marker.exists() else 0
                allowed = time.time() >= reset
                print(json.dumps(dict(id=2, result=dict(ordinaryUsageAllowed=allowed, rateLimits=dict(
                    primary=dict(usedPercent=0 if allowed else 100, resetsAt=reset))))), flush=True)
        return
    import producer_connection
    from reviewstudio_mcp import _post_remote_mcp
    p = producer_connection.profile("bend", "Codex")
    def call(name, **kw):
        result = _post_remote_mcp(p["url"], p["key"], "tools/call",
                                  dict(name=name, arguments=dict(project="bend", **kw)))["result"]
        assert not result["isError"], result["content"][0]["text"]
        print(f"mcp: reviewstudio/{name} (completed)")
        return result["structuredContent"]

    data = json.loads(sys.stdin.read().splitlines()[-1])
    out = Path(sys.argv[sys.argv.index("-o")+1])
    root = Path.home()
    if "wo" not in data:
        call("get_game_setup", expected_key_id=p["key_id"])
        brief = call("get_producer_brief", expected_key_id=p["key_id"])
        call("get_inbox", mine=True, startup_revision=brief["startup"]["revision"])
        out.write_text("PREFLIGHT_PASS")
        return
    assert os.environ["REVIEW_STUDIO_SESSION"] == f"{data['lease_id']}:{data['fence']}"
    wo = data["wo"]
    with (root/"turns").open("a") as f:
        print(wo, data["feedback_ids"], file=f)
    if (root/"backlog").exists():
        assert Path.cwd().name.endswith(wo.lower())
        assert wo in data["assignment"] or data["feedback_only"]
        if (root/"quota").exists() and not (root/"reset").exists():
            call("claim_next_work", target_type="wo", wo=wo, paths=[wo+".py"], branch=Path.cwd().name)
            git.git(Path.cwd(), "push", "origin", "HEAD")
            (root/"reset").write_text(str(int(time.time())+6))
            sys.exit(1)
        if not (root/"held").exists() and not (root/"quota").exists():
            (root/"held").write_text(wo)
            if (root/"dirty").exists():
                call("claim_next_work", target_type="wo", wo=wo, paths=[wo+".py"], branch=Path.cwd().name)
                Path(wo+".py").write_text("# Preserved probe")
                if (root/"timeout").exists():
                    (root/"hung-pid").write_text(str(os.getpid()))
                    time.sleep(90)
                    raise AssertionError("Supervisor did not terminate the timed-out process")
            out.write_text("PILOT_HOLD")
            return
        replies = data["feedback_ids"]
        if replies:
            cid = int((root/"cid").read_text())
        else:
            result = call("claim_next_work", target_type="wo", wo=wo, paths=[wo+".py"], branch=Path.cwd().name)
            cid = result["claim"]["id"]
        turn = wo + str(replies)
        saved = call("record_worker_progress", wo=wo, client="codex", claim_id=cid,
                     next_step="Observe", idempotency_key="start-"+turn)
        call("record_worker_progress", wo=wo, client="codex", claim_id=cid, state="done",
             expected_version=1, worker_run_id=saved["worker_run_id"], next_step="Review",
             idempotency_key="return-"+turn)
        if (root/"flow").exists() and wo != "WO-444":
            (root/"cid").write_text(str(cid))
            call("submit_for_review", claim_id=cid, title="Check the study", note="Compare the two approaches",
                 round_label="Updated" if replies else "Initial")
            if replies:
                call("ack_inbox", feedback_ids=replies)
        out.write_text("TURN_COMPLETE")
        return
    if not (root/"failed").exists():
        (root/"failed").touch()
        print("MCP tool call cancelled: interactive approval is unavailable in exec mode")
        out.write_text("PILOT_HOLD")
        return  # #8, no checkout or worker ever started
    if wo == "WO-376":
        cid = call("claim_work", project_slug="bend", target_type="wo", target_id=wo, paths=["valley.py"])["claim"]["id"]
        saved = call("record_worker_progress", wo=wo, client="codex", claim_id=cid,
                     next_step="Recheck crossing", idempotency_key="check-start")
        call("record_worker_progress", wo=wo, client="codex", claim_id=cid, state="interrupted",
             expected_version=1, worker_run_id=saved["worker_run_id"], next_step="Retain failed suite",
             interruption="Crossing still fails", idempotency_key="check-return")
    else:
        if data["feedback_ids"]:
            cid = int((root/"cid").read_text())
        else:
            cid = call("claim_work", project_slug="bend", target_type="wo", target_id=wo, paths=["insects.py"])["claim"]["id"]
            (root/"cid").write_text(str(cid))
        saved = call("record_worker_progress", wo=wo, client="codex", claim_id=cid, next_step="Compare",
                     idempotency_key="compare-start-"+str(data["feedback_ids"]))
        call("record_worker_progress", wo=wo, client="codex", claim_id=cid, expected_version=1,
             worker_run_id=saved["worker_run_id"], state="done", next_step="Review",
             idempotency_key="compare-finish-"+str(data["feedback_ids"]))
        result = call("submit_for_review", claim_id=cid, title="Insects", note="Compare positions",
                      round_label="Updated" if data["feedback_ids"] else "Initial")
        if data["feedback_ids"]:
            call("ack_inbox", feedback_ids=data["feedback_ids"])
        (root/"latest").write_text(result["review"]["id"])
    out.write_text("TURN_COMPLETE")


def run(root, owner, address, backlog=False):
    owner.post("/api/auth/setup", json=dict(username="studio", password=PW)).raise_for_status()
    owner.post("/api/projects", json=dict(slug="bend", name="Bend")).raise_for_status()
    base = "/api/projects/bend"
    production = base+"/production"
    orders = [dict(id="WO-401", title="Insects", dept="engineering", status="ready", file="insects.md"),
              dict(id="WO-376", title="Valley", dept="engineering", status="ready", file="valley.md")]
    owner.post(production+"/orders/import", json=dict(format="reviewstudio.work-orders", version=1,
               idempotency_key="replay-08", orders=orders)).raise_for_status()
    host = socket.gethostname().lower()
    token = owner.post(base+"/game-setup/pairings", json=dict(harness="Codex", computer=host)).raise_for_status().json()["token"]
    env = dict(HOME=str(root), PATH=str(root)+":"+os.environ["PATH"], PYTHONPATH=str(TOOLS)+":"+str(Path(__file__).resolve().parent), PYTHONDONTWRITEBYTECODE="1")
    subprocess.run([sys.executable, str(TOOLS/"producer_connection.py"), "--", address, "bend", "Codex", host, token],
                   env=env, check=True)
    profile = json.loads((root/f".config/reviewstudio/producers/bend.{host}.Codex.json").read_text())
    kid = profile["key_id"]
    plan = dict(project="bend", key_id=kid, minutes=90, reason="Request 8 rehearsal", orders={})
    bare = root/"origin.git"
    git.git(root, "init", "--bare", "-b", "main", str(bare))
    repo = init_clone(bare, root/"game", "Test")
    git.git(repo, "commit", "--allow-empty", "-m", "base")
    if backlog:
        (root/"backlog").touch()
        plan["backlog"] = dict(repo=str(repo), base="HEAD", remote="")
        if "--timeout" in sys.argv:
            (root/"timeout").touch()
        if "--flow" in sys.argv or "--timeout" in sys.argv:
            (root/"flow").touch()
        if "--dirty" in sys.argv or (root/"flow").exists():
            (root/"dirty").touch()
            owner.put(base+"/production/idle-pool", json={"enabled":True}).raise_for_status()
        if "--quota" in sys.argv:
            owner.put(base+"/production/idle-pool", json={"enabled":True}).raise_for_status()
            (root/"quota").touch()
            git.git(repo, "push", "origin", "main")
            plan["backlog"].update(base="main", remote="origin")
    for order in ([] if backlog else orders):
        wo = order["id"]
        git.git(repo, "worktree", "add", "-b", wo.lower(), str(root/wo))
        plan["orders"][wo] = dict(worktree=str(root/wo), task=order["title"])
    (root/"plan.json").write_text(json.dumps(plan))
    (root/"codex").write_text(f"#!{sys.executable}\nimport runpy\nrunpy.run_path({__file__!r}, run_name='fake_codex')\n")
    (root/"codex").chmod(0o700)
    # Crash the supervisor after Studio saved a review, before it handles the local return.
    (root/"crash.py").write_text("""import os, producer_session as s
original = s.Supervisor.reconcile
def crash(self):
    if self.state.get('failure') in ('complete', 'hold'):
        os._exit(44)
    original(self)
s.Supervisor.reconcile = crash
s.main()
""")
    args = [str(root/"plan.json"), str(root/"state")]

    def wait(test, timeout=35):
        until = time.monotonic()+timeout
        while time.monotonic() < until:
            snap = owner.get(production).raise_for_status().json()
            if test(snap):
                return snap
            if proc.poll() is not None:
                break
            time.sleep(.2)
        for path in sorted((root/"state").glob("*.log")):
            print(path.name, path.read_text()[-700:])
        raise AssertionError((proc.poll(),snap["authorization"]))

    program = TOOLS/"producer_session.py" if backlog and "--dirty" not in sys.argv else root/"crash.py"
    if (root/"timeout").exists():
        # Shorten only the disposable runner's turn clock, never its approval.
        program = root/"short_turn.py"
        program.write_text("""import producer_session as s
s.TURN_TIMEOUT_SECONDS = 5
try:
    s.main()
except s.Hold as exc:
    print("Stopped", exc)
    raise SystemExit(78)
""")
    proc = subprocess.Popen([sys.executable,str(program),*args,"--start"], env=env)
    try:
        auth = wait(lambda s: s["authorization"]["pending_requests"])["authorization"]
        assert len(auth["pending_requests"]) == 1
        rid = auth["pending_requests"][0]["id"]
        approval = owner.post(production+f"/requests/{rid}/decide",
                              json=dict(approve=True, max_workers=1)).raise_for_status().json()
        if backlog:
            def state():
                return json.loads((root/"state/session.json").read_text())
            if (root/"quota").exists():
                s = wait(lambda s: any(i["state"]=="returned" for i in s["idle_pool"]["items"]))
                first = s["authorization"]["session"]
                returned = next(i for i in s["idle_pool"]["items"] if i["state"]=="returned")
                assert returned["verified_revision"] == git.git(repo, "rev-parse","HEAD")
                assert len((root/"turns").read_text().splitlines()) == 1
                assert first["recovery"]["locations"][returned["wo"]]["worktree"] == returned["worktree"]
                s = wait(lambda s: len(state()["done"])==2, 50)
                assert s["authorization"]["session"]["id"] == first["id"]
                assert not s["authorization"]["pending_requests"]
                assert len((root/"turns").read_text().splitlines()) == 2
                print("PASS confirmed block, verified return, reset, independent work and same grant")
                owner.post(production+f"/grants/{approval['grant_id']}/revoke").raise_for_status()
                assert proc.wait(timeout=28) != 0
                return
            if (root/"timeout").exists():
                running = wait(lambda s: (root/"hung-pid").exists())["authorization"]["session"]
                assert running["id"] == state()["lease"]["lease_id"]
            if "--dirty" in sys.argv:
                # Simulate upgrading a stopped supervisor with a dirty turn in its journal.
                assert proc.wait(timeout=30) == 44
                old = state()["lease"]
                assert state()["failure"] == "hold"
                proc = subprocess.Popen([sys.executable, str(TOOLS/"producer_session.py"), *args], env=env)
            def resting(s):
                lease = s["authorization"]["session"]
                return lease and lease["recovery"]["phase"] == "blocked"
            s = wait(lambda s: resting(s) and len(state()["done"])==1, 45)
            first = s["authorization"]["session"]
            assert first["scope"] == [] and len(state()["held"]) == 1
            assert len((root/"turns").read_text().splitlines()) == 2
            if (root/"dirty").exists():
                wo = (root/"held").read_text()
                local = first["recovery"]["locations"][wo]
                assert local["dirty"] and (Path(local["worktree"])/(wo+".py")).read_text() == "# Preserved probe"
                if "--dirty" in sys.argv:
                    assert first["id"] == old["lease_id"] and first["fence"] == old["fence"] + 1
                    assert first["expires_at"] == old["expires_at"] and not s["authorization"]["pending_requests"]
                assert wo in state()["isolated"] and wo not in state()["done"]
                assert next(o for o in s["orders"] if o["wo"] == wo)["claims"][0]["state"] == "active"
                assert state()["isolated"][wo]["observed"]["local"] == local
                if (root/"timeout").exists():
                    assert state()["isolated"][wo]["failure"] == "timeout"
                    assert "timed out" in state()["hold_notes"][wo]
                    assert all(first[k] == running[k] for k in ("id", "grant_id", "fence", "expires_at"))
                    assert first["grant_id"] == approval["grant_id"]
                    try:
                        os.killpg(int((root/"hung-pid").read_text()), 0)
                    except ProcessLookupError:
                        pass
                    else:
                        raise AssertionError("Timed-out group is still alive")
                    print("PASS hard timeout terminated the group and preserved the first checkout")
                print("PASS stopped dirty turn isolated, local probe and checkout preserved on original grant")
            if (root/"flow").exists():
                reviewed, = state()["done"]
                initial = first["recovery"]["publications"][reviewed]
                owner.post(f"/api/reviews/{initial}/feedback", json=dict(decision="changes_requested",
                           general_comment="Move up")).raise_for_status()
                s = wait(lambda snap: resting(snap) and bool(state()["seen"]))
                assert len(state()["seen"]) == 1
                assert next(o for o in s["orders"] if o["wo"] == reviewed)["review"]["rounds"] == 2
                assert s["authorization"]["session"]["recovery"]["publications"][reviewed] != initial
            time.sleep(2)
            started = time.monotonic()
            orders.append(dict(id="WO-444", title="New route", dept="engineering", status="ready", file="route.md"))
            owner.post(production+"/orders/import", json=dict(format="reviewstudio.work-orders", version=1,
                       idempotency_key="add-while-idle", orders=orders)).raise_for_status()
            s = wait(lambda s: resting(s) and "WO-444" in state()["done"])
            elapsed = time.monotonic()-started
            turns = (root/"turns").read_text().splitlines()
            if (root/"flow").exists():
                assert turns == [wo+" []", reviewed+" []", reviewed+" "+str(state()["seen"]), "WO-444 []"]
                assert (Path(local["worktree"])/(wo+".py")).read_text() == "# Preserved probe"
                current = s["authorization"]["session"]
                assert current["grant_id"] == approval["grant_id"]
                assert current["fence"] == first["fence"] and current["expires_at"] == first["expires_at"]
                print("PASS one session, dirty hold, first review, feedback, one revision and fresh work")
            else:
                assert len(turns) == 3
            assert s["authorization"]["session"]["id"] == first["id"] and not s["authorization"]["pending_requests"]
            assert len({v["worktree"] for v in state()["added"].values()}) == 3
            print(f"PASS backlog skipped hold, filled next slot, woke for newly ready WO-444 and finished in {elapsed:.1f}s")
            owner.post(production+f"/grants/{approval['grant_id']}/revoke").raise_for_status()
            assert proc.wait(timeout=28) == 78
            assert (root/"turns").read_text().splitlines() == turns
            return
        s = wait(lambda s: (s["authorization"]["session"] or {}).get("recovery",{}).get("retry_at"))
        first = s["authorization"]["session"]
        assert len(list((root/"state").glob("run-*.log"))) == 4
        assert first["recovery"]["attempt"] == 1 and first["recovery"]["retry_at"]
        print("PASS failed launch, automatic retry, one owner approval", flush=True)
        assert proc.wait(timeout=30) == 44
        first_review = (root/"latest").read_text()
        proc = subprocess.Popen([sys.executable,str(TOOLS/"producer_session.py"),*args], env=env)
        def returned(s):
            r = (s["authorization"]["session"] or {}).get("recovery",{})
            return r.get("phase") == "waiting" and "WO-376" in r.get("last_result","")
        s = wait(returned)
        second = s["authorization"]["session"]
        assert first["id"] == second["id"] and second["fence"] == first["fence"]+1
        assert second["expires_at"] == first["expires_at"] and not s["authorization"]["pending_requests"]
        assert (root/"turns").read_text().splitlines() == ["WO-401 []","WO-401 []","WO-376 []"]
        print("PASS supervisor exit after publication, no duplicate and second order checked", flush=True)
        owner.post(f"/api/reviews/{first_review}/feedback", json=dict(decision="changes_requested",
                   general_comment="Move up")).raise_for_status()
        s = wait(lambda s: (s["authorization"]["session"] or {}).get("recovery",{}).get("publications",{}).get(
            "WO-401",first_review) != first_review and s["authorization"]["session"]["recovery"]["phase"]=="waiting")
        assert next(o for o in s["orders"] if o["wo"]=="WO-401")["review"]["rounds"] == 2
        assert len((root/"turns").read_text().splitlines()) == 4
        owner.post(production+f"/grants/{approval['grant_id']}/revoke").raise_for_status()
        assert proc.wait(timeout=28) != 0
        print("PASS feedback woke one revision. Director Stop prevented any further launch")
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=15)


if __name__ == "fake_codex":
    worker()
elif __name__ == "__main__":
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port = sock.getsockname()[1]
    address = f"http://127.0.0.1:{port}"
    with TemporaryDirectory() as td, server(Path(td), port), httpx.Client(base_url=address, trust_env=False) as owner:
        run(Path(td),owner,address,backlog=bool({"--backlog", "--quota", "--dirty", "--flow", "--timeout"} & set(sys.argv)))
