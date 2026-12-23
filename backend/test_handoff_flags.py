"""The next producer receives open problems without inheriting the preceding producer's work."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient
from test_multi_creator import make_client
from test_team_collaboration import mcp_call, PW


def run():
    with TemporaryDirectory() as td:
        owner = make_client(Path(td))
        import db
        import producer_startup
        import producer_brief
        import production
        import state_tracking

        setup = owner.post("/api/auth/setup", json=dict(username="studio", password=PW)).raise_for_status().json()
        base, game, wo = "/api/projects/bend", "bend", "WO-001"
        owner.post("/api/projects", json=dict(slug=game, name="Bend")).raise_for_status()
        key = owner.post("/api/admin/api-keys", json=dict(name="Next", project_slug=game)).raise_for_status().json()
        a, b = [TestClient(owner.app, headers={"X-API-Key": k}) for k in (setup["api_key"], key["key"])]

        def call(client, name, **args):
            res = mcp_call(client, "tools/call", dict(name=name, arguments=dict(project=game, **args))).json()["result"]
            assert not res["isError"], res
            return res["structuredContent"]

        def flags(client):
            return call(client, "get_producer_brief", limit=1, offset=100)["startup"]["handoff_flags"]

        def card():
            return call(b, "get_production_snapshot")["orders"][0]["card"]

        def issues():
            return owner.get("/api/admin/logs", params=dict(project=game, source="order")).raise_for_status().json()["items"]

        owner.post(base+"/production/orders/import", json=dict(format="reviewstudio.work-orders",
            version=1, idempotency_key="import-wo", orders=[dict(id=wo, title="Bank", dept="art", status="ready")]
            )).raise_for_status()
        assert not call(b, "get_game_setup")["handoff_flags"]
        claim = dict(project_slug=game, target_type="wo", target_id=wo, dept="art", branch="bank")
        cid = a.post("/api/claims", json=claim).raise_for_status().json()["claim"]["id"]
        with db.get_conn() as conn:
            run = conn.execute("""INSERT INTO production_worker_runs(project_slug,wo,role,claim_id,state,interruption,
                last_progress_at,created_at,updated_at) VALUES(?,?, 'artist',?,'interrupted','PRIVATE_HANDOFF','','','')""",
                (game, wo, cid)).lastrowid
        flag, = call(b, "get_game_setup")["handoff_flags"]
        assert flag["code"] == "WORKER_INTERRUPTED" and not flag["mine"] and flag["worker_run_id"] == run
        assert flags(b) == [flag] and flags(a)[0]["mine"]
        assert "PRIVATE_HANDOFF" not in json.dumps(flag)
        with db.get_conn() as conn:
            conn.execute("""UPDATE production_worker_runs SET state='running',last_progress_at='2020-01-01T00:00:00Z',
                version=version+1 WHERE id=?""", (run,))
        assert flags(b)[0]["code"] == "WORKER_UNCONFIRMED"
        with db.get_conn() as conn:
            conn.execute("UPDATE production_worker_runs SET last_progress_at=?,version=version+1 WHERE id=?", (db.utc_now(),run))
        assert flags(b) == []
        with db.get_conn() as conn:
            conn.execute("UPDATE production_worker_runs SET state='done',version=version+1 WHERE id=?", (run,))
        meta = dict(project_slug=game, title="Bank", dept="art", work_order=wo, branch="bank", commit_sha="1"*40)
        rid = a.post("/api/reviews", data={"metadata":json.dumps(meta)}).raise_for_status().json()["review"]["id"]
        a.post(f"/api/claims/{cid}/release").raise_for_status()
        owner.post(base+"/production/status-owner", json={"status_owner":"reviewstudio"}).raise_for_status()
        assert not flags(b)
        owner.post(f"/api/reviews/{rid}/feedback", json=dict(decision="approved",
                   general_comment="PRIVATE_RESPONSE")).raise_for_status()
        code = "STATE_APPROVED_CHECKOUT_CLOSED"
        alert, = call(b, "get_game_setup")["handoff_flags"]
        assert alert["kind"] == "stuck" and alert["wo"] == wo and alert["code"] == code
        assert not alert["claim_id"] and alert["feedback_ids"] and "PRIVATE" not in json.dumps(alert)
        assert flags(a) == flags(b) == [alert]
        current = card()
        assert current["status"] == "stuck" and current["error_code"] == code
        assert owner.get(f"/api/reviews/{rid}").json()["review"]["card"] == current
        assert not call(b, "list_merge_queue")["queue"]
        db.init_db()
        assert flags(b) == [alert] and len(issues()) == 1 and issues()[0]["code"] == code
        with db.get_conn() as conn:
            assert state_tracking.audit(conn, game)[0]["code"] == code
            order = production.order_states(conn, game)[wo]
            plan = producer_brief.DispatchPlan(conn, game)
            plan.waits_for[wo].append("WO-002")
            order.update(stage="blocked", display_status="blocked", card=dict(error_code=None))
            orders = {wo:order, "WO-002":dict(stage="done")}
            dep, = producer_startup.handoff_flags(conn, game, orders, [], [], plan, 0)
            assert dep["code"] == "DEPENDENCY_RECHECK" and dep["prerequisites"] == ["WO-002"]
            assert not producer_startup.handoff_flags(conn, game, {wo:order}, [], [], plan, 0)
            order.update(stage="awaiting_check", worker_state="none", reviewer="")
            order["handoff"] = dict(worker_run=None, interruption="")
            check, = producer_startup.handoff_flags(conn, game, {wo:order}, [], [], plan, 0)
            assert check["code"] == "CHECK_UNASSIGNED"
            order["handoff"]["interruption"] = "PRIVATE_HANDOFF"
            interrupted, = producer_startup.handoff_flags(conn, game, {wo:order}, [], [], plan, 0)
            assert interrupted["code"] == "ORDER_INTERRUPTED" and "PRIVATE" not in json.dumps(interrupted)
        # A new checkout restores a path to resubmission. It cannot inherit approval for integration.
        b.post("/api/claims", json=claim).raise_for_status()
        assert not flags(b) and card()["status"] == "checked_out" and issues()[0]["resolved_at"]
        assert owner.get(f"/api/reviews/{rid}").json()["review"]["status"] == "approved"
        assert not call(b, "list_merge_queue")["queue"]
        print("PASS cross-key startup flags, interrupted worker, recovery, isolation and approval preservation")


if __name__ == "__main__":
    run()
