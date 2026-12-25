"""Recover a pre-pool checkout with the original pairing, then pick it up elsewhere."""
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient
from test_multi_creator import make_client
from test_team_collaboration import PW, mcp_call


def run():
    with TemporaryDirectory() as td:
        owner = make_client(Path(td))
        import db
        import work_queue
        game = "glen"
        base = "/api/projects/" + game
        owner.post("/api/auth/setup", json=dict(username="studio", password=PW)).raise_for_status()
        owner.post("/api/projects", json=dict(slug=game, name="Glen")).raise_for_status()
        wo = "WO-405"
        owner.post(base + "/production/orders/import", json=dict(format="reviewstudio.work-orders", version=1,
                   idempotency_key="test-import", orders=[dict(id=wo, dept="art", title="Study", status="ready")])).raise_for_status()

        def pairing(harness):
            info = dict(harness=harness, computer="Studio")
            ticket = owner.post(base+"/game-setup/pairings", json=info).raise_for_status().json()["token"]
            data = owner.post(base+"/game-setup/pairings/redeem", json=dict(**info, token=ticket)).raise_for_status().json()
            return TestClient(owner.app, headers={"X-API-Key": data["key"]})

        def call(who, name, reject=False, **fields):
            reply = mcp_call(who, "tools/call", dict(name=name, arguments=dict(project=game, **fields))).json()["result"]
            assert bool(reply.get("isError")) == reject, reply.get("content", [{}])[0].get("text","")[:260]
            return None if reject else reply["structuredContent"]

        a, b = pairing("Agy"), pairing("Codex")
        branch = "wo-405"
        claim = call(a, "claim_next_work", target_type="wo", wo=wo, branch=branch, paths=["art/tree.png"])["claim"]
        assert not claim["pool_managed"]
        cid = claim["id"]
        run = call(a,"record_worker_progress",wo=wo,claim_id=cid,client="agy",branch=branch,
                   next_step="Check render", incomplete_checks=["Verify shape"], idempotency_key="start-study")
        args = dict(claim_id=cid,assignment_version=0,machine="studio",worktree="/study",branch=branch,revision="a"*40,
                    dirty=False,remote_verified=True,stopped=True,recover_run_id=run["worker_run_id"],recover_version=1)
        def recover(who, **change):
            call(who, "record_checkout_location", reject=True, **{**args,**change})
        recover(a)
        owner.put(base+"/production/idle-pool",json=dict(enabled=True)).raise_for_status()
        recover(a)
        call(a,"report_compute_pause",client="agy",reset_at=int(time.time())+3600)
        recover(b)
        for change in [dict(dirty=True),dict(remote_verified=False),dict(stopped=False),dict(machine="other"),
                       dict(recover_version=2),dict(assignment_version=1),dict(branch="wrong")]:
            recover(a,**change)
        # A revision mismatch after recording the interruption must roll back the checkpoint too.
        from unittest.mock import patch
        import production
        original=production.progress
        def changed(conn, actor, checkpoint):
            result=original(conn,actor,checkpoint)
            conn.execute("UPDATE production_worker_runs SET revision=? WHERE id=?",("b"*40,args["recover_run_id"]))
            return result
        with patch("production.progress",side_effect=changed):
            recover(a)
        with db.get_conn() as dbh:
            assert tuple(dbh.execute("SELECT state,version FROM production_worker_runs WHERE id=?",
                                     (args["recover_run_id"],)).fetchone()) == ("running",1)
            assert not dbh.execute("SELECT pool_managed FROM claims WHERE id=?",(cid,)).fetchone()[0]
        assert call(a,"record_checkout_location",**args)["returned"]
        assert call(a,"record_checkout_location",**args)["returned"]
        brief=call(b,"get_producer_brief")
        saved,=[n for n in brief["needs"] if n["wo"]==wo]
        assert saved["kind"]=="restore" and saved["revision"]==args["revision"]
        flags=brief["startup"]["handoff_flags"]
        assert any(f["code"]=="WORKER_INTERRUPTED" and f["worker_claim_id"]==cid for f in flags)
        for extra in [dict(wo=wo,kind="handoff",code="WORKER_INTERRUPTED",worker_claim_id=cid+1),
                      dict(wo=wo,kind="check",code="WORKER_UNCONFIRMED")]:
            assert not work_queue.producer_needs(dict(handoff_flags=flags+[extra]),[],[],[saved],None,False,[],brief["idle_pool"])
        new=call(b,"claim_next_work",target_type="wo",wo=wo,branch=branch)["claim"]
        assert new["paths"]==claim["paths"] and new["id"]!=cid
        assert call(b,"get_my_work")["claims"][0]["restore_revision"]==args["revision"]
        print("PASS paused pre-pool recovery, rollback, retained safety flags, verified pickup and original paths")


if __name__ == "__main__":
    run()
