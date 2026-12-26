"""Exercise producer notifications and the shared pool with temporary SQLite and Git fixtures."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient
from test_multi_creator import make_client
from test_team_collaboration import PW, mcp_call


def run():
    with TemporaryDirectory() as td:
        owner = make_client(Path(td))
        import db
        game = "bend"
        base = "/api/projects/" + game
        owner.post("/api/auth/setup", json=dict(username="studio", password=PW)).raise_for_status()
        owner.post("/api/projects", json=dict(slug=game, name="Bend")).raise_for_status()
        orders = [dict(id=f"WO-00{i}", dept="art", title=f"Shape {i}", status="ready") for i in range(1, 7)]
        owner.post(base + "/production/orders/import", json=dict(format="reviewstudio.work-orders",
                   version=1, idempotency_key="test-import", orders=orders)).raise_for_status()

        def client(name):
            result = owner.post("/api/admin/api-keys", json=dict(name=name, project_slug=game)).raise_for_status().json()
            return TestClient(owner.app, headers={"X-API-Key": result["key"]}), result["api_key"]["id"]

        a, kid = client("Codex")
        b, other = client("Other")

        def call(who, name, error=None, **kwargs):
            reply = mcp_call(who, "tools/call", dict(name=name, arguments=dict(project=game, **kwargs))).json()["result"]
            if error:
                assert reply["isError"] and error in reply["content"][0]["text"], reply
                return
            assert not reply["isError"], reply
            return reply["structuredContent"]
        import producer_pool
        import time
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kit/tools"))
        import team_git

        def claim(agent, number, **fields):
            return agent.post("/api/claims", json=dict(project_slug=game, target_type="wo",
                              target_id=f"WO-00{number}", **fields)).raise_for_status().json()["claim"]

        policy = base + "/production/idle-pool"
        assert a.put(policy, json={"enabled": True}).status_code == 403
        normal = claim(a, 1, paths=["one"], branch="one")
        assert not normal["pool_managed"]
        call(a, "record_worker_progress", wo="WO-001", client="codex", claim_id=normal["id"],
             next_step="Check", idempotency_key="started-01")
        with db.get_conn(immediate=True) as c:
            c.execute("UPDATE claims SET expires_at=? WHERE id=?", (db.utc_offset(minutes=-1),normal["id"]))
        assert not call(b, "claim_next_work", target_type="wo", wo="WO-001", paths=["one"], branch="one")["claim"]
        assert b.post("/api/claims", json=dict(project_slug=game, target_type="wo", target_id="WO-001")).status_code == 409
        print("PASS ordinary expiry preserves a running writer")
        owner.put(policy, json={"enabled": True}).raise_for_status()
        def pool():
            return owner.get(base + "/production").raise_for_status().json()["idle_pool"]["items"]

        reservation = claim(a, 2, paths=["unused"], branch="unused")
        call(a, "release_claim", "pause_worktree", claim_id=reservation["id"])
        call(a, "release_claim", claim_id=reservation["id"], unstarted=True)
        first = claim(a, 2, note="Preparing")
        assert first["pool_managed"]
        with db.get_conn(immediate=True) as c:
            c.execute("UPDATE claims SET heartbeat_at=? WHERE id=?", (db.utc_offset(minutes=-16),first["id"]))
        assert pool()[0]["state"] == "warning"
        with db.get_conn(immediate=True) as c:
            c.execute("UPDATE claims SET heartbeat_at=? WHERE id=?", (db.utc_offset(minutes=-31),first["id"]))
        assert a.post(f"/api/claims/{first['id']}/heartbeat",json={}).status_code == 409
        producer_pool.sweep_all()
        producer_pool.sweep_all()
        assert not pool()
        assert claim(b, 2)["id"] != first["id"]
        print("PASS director opt-in, warning, delayed renewal rejected, single return and pickup")

        c3 = claim(a, 3, paths=["fish.gd"], branch="test-fish")
        run = call(a, "record_worker_progress", wo="WO-003", client="codex", claim_id=c3["id"],
                   next_step="Check geometry", revision="a"*40, idempotency_key="started-03")
        with db.get_conn(immediate=True) as c:
            c.execute("UPDATE claims SET heartbeat_at=?, expires_at=? WHERE id=?",
                      (db.utc_offset(hours=-26),db.utc_offset(hours=-1), c3["id"]))
            c.execute("UPDATE production_worker_runs SET version=version+1,last_progress_at=? WHERE id=?",
                      (db.utc_offset(hours=-26),run["worker_run_id"]))
        producer_pool.sweep_all()
        assert a.post(f"/api/claims/{c3['id']}/heartbeat",json={}).status_code == 409
        call(a, "release_claim", "pause_worktree", claim_id=c3["id"], unstarted=True)
        assert pool()[0]["state"] == "held" and pool()[0]["revision"] == "a"*40
        assert b.post("/api/claims",json=dict(project_slug=game,target_type="wo",target_id="WO-003")).status_code == 409
        print("PASS live or silent worker protected beyond legacy expiry")

        brief = call(a, "get_producer_brief")
        args = dict(expected_key_id=kid, after=brief["wake_revision"])
        call(b, "wait_for_producer_change", "key changed", **args)
        assert not call(a, "wait_for_producer_change", timeout_seconds=0, **args)["changed"]
        meta = dict(project_slug=game,work_order="WO-004",dept="art",title="Shape 4")
        rid = a.post("/api/reviews",data=dict(metadata=json.dumps(meta))).raise_for_status().json()["review"]["id"]
        args["after"] = call(a, "get_producer_brief")["wake_revision"]
        with ThreadPoolExecutor(1) as executor:
            f = executor.submit(call,a,"wait_for_producer_change",timeout_seconds=4,**args)
            time.sleep(.25)
            owner.post(f"/api/reviews/{rid}/feedback",json=dict(decision="changes_requested",
                       general_comment="secret answer")).raise_for_status()
            signal = f.result(timeout=6)
            assert signal["changed"] and set(signal)=={"changed","wake_revision"}
        assert signal == call(a, "wait_for_producer_change", timeout_seconds=0, **args)
        print("PASS MCP wait, project revision, response without feedback text, missed event replay")

        def cli(agent):
            return lambda name, **kwargs: call(agent, name, **{k:v for k,v in kwargs.items() if k != "project"})
        git = team_git.git
        root = Path(td)/"repo"
        root.mkdir()
        git(root,"init","-b","main")
        git(root,"config","user.email","test@example.org")
        git(root,"config","user.name","fixture")
        git(root,"commit","--allow-empty","-m","base")
        remote = Path(td)/"origin.git"
        git(root,"init","--bare",str(remote))
        git(root,"remote","add","origin",str(remote))
        git(root,"push","origin","main")
        # Past decisions are history, even when the next checkout has a worktree.
        previous = dict(meta, work_order="WO-005", title="Shape 5")
        old = a.post("/api/reviews", data=dict(metadata=json.dumps(previous))).json()["review"]["id"]
        owner.post(f"/api/reviews/{old}/feedback", json=dict(decision="approved")).raise_for_status()
        feedback = next(x for x in call(a,"get_producer_brief")["pending_feedback"] if x["review_id"] == old)
        call(a, "advance_work_order", wo="WO-005", expected_version=feedback["version"], review_id=old,
             feedback_ids=[feedback["feedback_id"]], disposition="noted", next_step="Use the cue", idempotency_key="route-five")
        c5 = claim(a,5,paths=["edit.txt"])
        cid = c5["id"]
        info = team_git.prepare(cli(a),root,game,cid,remote="origin")
        wt = Path(info["worktree"])
        (wt/"edit.txt").write_text("draft")
        assert not team_git.pause_worktree(cli(a),root,game,cid,"origin")["returned"]
        git(wt,"add","edit.txt")
        git(wt,"commit","-m","saved")
        assert not team_git.pause_worktree(cli(a),root,game,cid,"origin")["returned"]
        git(wt,"push","origin","HEAD")
        assert team_git.pause_worktree(cli(a),root,game,cid,"origin")["returned"]
        back = next(i for i in pool() if i["wo"]=="WO-005")
        assert back["worktree"]==str(wt) and back["verified_revision"]==git(wt,"rev-parse","HEAD")
        items = call(b, "get_producer_brief")["needs"]
        assert any(r["kind"]=="restore" and r["wo"]=="WO-005" and r["revision"]==back["verified_revision"]
                   for r in items), items
        pickup = claim(b,5)
        assert pickup["paths"] == ["edit.txt"] and pickup["branch"] == info["branch"]
        assert a.post(f"/api/claims/{cid}/heartbeat",json={}).status_code == 409
        call(b, "record_worker_progress", "Restore", wo="WO-005", claim_id=pickup["id"],
             next_step="Confirm", idempotency_key="too-soon")
        alternate = Path(td)/"second"
        git(root,"clone","-b","main",str(remote),str(alternate))
        saved = next(i for i in pool() if i["wo"]=="WO-005")
        assert saved["alert"] == "Restore required" and saved["worktree"] == str(wt)
        wrong = Path(td)/"different.git"
        git(root,"clone","--bare",str(remote),str(wrong))
        git(alternate,"remote","add","different",str(wrong))
        git(wrong,"update-ref","refs/heads/"+info["branch"],git(root,"rev-parse","main"))
        try:
            team_git.prepare(cli(b),alternate,game,pickup["id"],remote="different")
        except ValueError as exc:
            assert "Remote revision changed" in str(exc)
        else:
            raise AssertionError("Wrong remote revision was accepted")
        print("PASS mismatched remote rejected before restoration")
        resumed = team_git.prepare(cli(b),alternate,game,pickup["id"],remote="origin")
        assert (Path(resumed["worktree"])/"edit.txt").read_text()=="draft"
        assert team_git.pause_worktree(cli(b),alternate,game,pickup["id"],"origin")["returned"]
        from producer_session import Supervisor
        journal = Path(td)/"journal"
        journal.mkdir()
        plan = dict(project=game, backlog=dict(repo=str(alternate), base="refs/heads/main", remote="origin"))
        runner = Supervisor(plan,journal,dict(key_id=other, computer="fixture",url="http://fixture"),start=True)
        runner.call = cli(b)
        restore = next(i for i in call(b, "get_producer_brief")["needs"] if i["kind"]=="restore")
        import os
        from unittest.mock import patch
        git(alternate,"remote","add","studio-recovery",str(remote))
        with patch.dict(os.environ, REVIEW_STUDIO_RECOVERY_REMOTE="studio-recovery"):
            runner.restore(restore)
        assert runner.orders["WO-005"]["remote"] == "studio-recovery"
        pickup = next(i for i in call(b,"get_my_work")["claims"] if i["work_order"]=="WO-005")
        assert runner.paths["WO-005"] == Path(resumed["worktree"]) and not pickup.get("restore_revision")
        print("PASS supervisor acquired exact returned branch and validated saved worktree")
        call(b,"record_worker_progress",wo="WO-005",claim_id=pickup["id"],
             next_step="Confirm",idempotency_key="verified")
        with db.get_conn(immediate=True) as c:
            c.execute("INSERT INTO listeners(game,key_id,quota_until) VALUES (?,?,?)",
                      (game,other,int(time.time())+3600))
        paused = next(i for i in pool() if i["wo"]=="WO-005")
        assert paused["alert"]=="Compute paused" and paused["state"]=="held"
        assert paused["worktree"] == resumed["worktree"] and paused["verified_revision"] == back["revision"]
        print("PASS compute limit shows the new checkout location immediately")
        import producer_watch
        call(a, "get_game_setup")
        start = call(a, "get_producer_brief")["startup"]
        token = call(a, "get_inbox", mine=True, startup_revision=start["revision"])["startup_token"]
        request = call(a, "request_production_session", client="codex", scope=["WO-006"],
                       startup_token=token, max_workers=1, idempotency_key="pool-request")
        grant = owner.post(base + f"/production/requests/{request['request_id']}/decide",
                           json=dict(approve=True, max_workers=1)).raise_for_status().json()
        lease = call(a, "acquire_producer_session", client="codex", grant_id=grant["grant_id"],
                     idempotency_key="pool-acquire")
        notices = []
        producer_watch.watch(cli(a), lambda data: notices.append(data["session"]["state"]), once=True)
        assert notices == ["mine"]
        ref = dict(lease_id=lease["lease_id"], fence=lease["fence"])
        standby = dict(**ref, standby_client="Codex")
        pulse = call(a, "heartbeat_producer_session", **standby)
        assert pulse["standby_renewed"] and pulse["expires_at"] == lease["expires_at"]
        call(a, "heartbeat_producer_session", "Standby", standby_client="Claude", **ref)
        assert call(a, "heartbeat_producer_session", **{**standby, "fence": -1})["cancel"]
        with db.get_conn(immediate=True) as c:
            c.execute("INSERT INTO listeners(game,key_id,quota_until) VALUES (?,?,?)",
                      (game, kid, int(time.time())+3600))
        assert call(a, "get_producer_brief")["session"]["compute_paused"]
        call(a, "heartbeat_producer_session", "Standby", **standby)
        assert call(a,"heartbeat_producer_session",paused_standby=True,**standby)["standby_renewed"]
        with db.get_conn(immediate=True) as c:
            c.execute("UPDATE listeners SET quota_until=0 WHERE key_id=?", (kid,))
        c6 = claim(a,6,branch="session-test",paths=["safe.gd"])
        assert not call(a, "heartbeat_producer_session", **standby)["standby_renewed"]
        with db.get_conn(immediate=True) as c:
            c.execute("UPDATE production_leases SET heartbeat_at=? WHERE id=?",
                      (db.utc_offset(minutes=-3),lease["lease_id"]))
        call(a, "heartbeat_producer_session", "Standby", **standby)
        print("PASS standby requires idle, fresh, available and matching authorization")
        held = next(i for i in pool() if i["wo"]=="WO-006")
        assert held["alert"]=="Producer disconnected" and held["state"]=="held"
        assert a.post(f"/api/claims/{c6['id']}/heartbeat",json={}).status_code == 409
        print("PASS paired session signal and early disconnect protection")
        print("PASS dirty and unpushed holds, verified stop, fresh checkout and restore in a second clone")


if __name__ == "__main__":
    run()
