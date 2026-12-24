"""Exercise diagnostics on a disposable server without production data."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
import sqlite3

from fastapi.testclient import TestClient
from test_multi_creator import make_client
from test_team_collaboration import PW, login, mcp_call


def run():
    with TemporaryDirectory() as td:
        owner = make_client(Path(td))
        import db
        import diagnostics
        import mcp_http
        setup = owner.post("/api/auth/setup", json=dict(username="studio", password=PW)).json()
        agent = TestClient(owner.app, headers={"X-API-Key": setup["api_key"]})
        owner.post("/api/admin/users", json=dict(username="friend", password=PW)).raise_for_status()
        friend = login(owner.app, "friend")
        for game in ("river", "lake"):
            owner.post("/api/projects", json=dict(slug=game, name=game)).raise_for_status()
        url = "/api/admin/logs"

        def logs(**args):
            response = owner.get(url, params=args).raise_for_status()
            assert response.headers["cache-control"] == "no-store"
            return response.json()["items"]

        assert TestClient(owner.app).get(url).status_code == 401
        assert agent.get(url).status_code == friend.get(url).status_code == 403
        secret = "PRIVATE_CONTENT_7654321"

        @owner.app.get("/api/test/{param}")
        def broken(param: str):
            raise RuntimeError(secret)

        failure = owner.get("/api/test/" + secret, params={"secret": secret, "project": "river"})
        trace = failure.headers["x-request-id"]
        assert failure.status_code == 500 and trace == failure.json()["request_id"]
        event, = logs(q=trace, project="river")
        assert event["operation"] == "GET /api/test/{param}" and event["code"] == "SERVER_EXCEPTION"
        assert "RuntimeError" in event["location"] and "broken" in event["location"]
        assert not logs(q=trace, project="lake")
        assert not logs(q=secret)
        bad = mcp_call(agent, "tools/call", dict(name="get_producer_brief", arguments={
            "project": "river", "expected_key_id": 9876}))
        assert bad.status_code == 200 and bad.json()["result"]["isError"]
        assert bad.headers["x-request-id"] in bad.text
        event, = logs(q=bad.headers["x-request-id"])
        assert event["source"] == "mcp" and event["key_id"] == setup["api_key_meta"]["id"]
        assert event["project"] == "river" and event["code"] == "MCP_409"
        mcp_call(agent, "tools/call", dict(name=secret, arguments={"project": secret}))
        with patch.dict(mcp_http._handlers, {"get_inbox": lambda *_: broken(secret)}):
            crash = mcp_call(agent, "tools/call", dict(name="get_inbox", arguments={"project": "river"}))
        assert crash.json()["error"]["data"]["request_id"] == crash.headers["x-request-id"]
        assert logs(q=crash.headers["x-request-id"])[0]["level"] == "error"
        ui = dict(code="UI_RENDER", project="lake", error_type="TypeError", line=5, column=19)
        assert owner.post("/api/diagnostics/browser", json=dict(ui, message=secret)).status_code == 422
        report = owner.post("/api/diagnostics/browser", json=ui).raise_for_status()
        assert logs(source="browser", project="lake")[0]["trace_id"] == report.json()["request_id"]
        groups = "/api/admin/browser-issues"
        assert friend.get(groups).status_code == agent.get(groups).status_code == 403
        owner.post("/api/diagnostics/browser", json=ui).raise_for_status()
        group, = owner.get(groups).raise_for_status().json()["items"]
        assert group["pending"] == group["total"] == 2
        resolve = groups + f"/{group['id']}/resolve"
        assert friend.post(resolve).status_code == agent.post(resolve).status_code == 403
        owner.post("/api/diagnostics/browser", json=dict(ui, project="river")).raise_for_status()
        owner.post("/api/diagnostics/browser", json=ui).raise_for_status()
        assert owner.post(resolve).json()["resolved"] == 2
        assert owner.post(resolve).json()["resolved"] == 0
        group, = owner.get(groups, params={"project":"lake"}).json()["items"]
        assert group["total"] == 3 and group["pending"] == 1
        assert owner.post(groups + f"/{group['id']}/resolve").json()["resolved"] == 1
        assert owner.get(groups, params={"project":"lake"}).json()["items"][0]["pending"] == 0
        assert owner.get(groups, params={"project":"river"}).json()["items"][0]["pending"] == 1
        assert owner.post(groups + f"/{event['id']}/resolve").status_code == 404

        # Missing review, refresh, recovery and recurrence. Never infer a director queue entry.
        claim = agent.post("/api/claims", json=dict(project_slug="river", target_type="wo",
                           target_id="WO-1", dept="art", note=secret)).raise_for_status().json()["claim"]
        cid = claim["id"]
        def card():
            return owner.get("/api/projects/river/team").raise_for_status().json()["claims"][0]
        assert card()["checkout_status"] == "checked_out"
        for state in ("in_review", "active", "in_review"):
            with db.get_conn() as conn:
                # Simulate a pre-upgrade record only in this disposable fixture.
                if state == "in_review":
                    conn.execute("DROP TRIGGER state_claim_update")
                conn.execute("UPDATE claims SET state=? WHERE id=?", (state,cid))
                if state == "in_review":
                    import state_tracking
                    state_tracking.install(conn)
            if state == "in_review":
                assert card()["checkout_status"] == "stuck"
                assert card()["error_code"] == "CHECKOUT_NO_REVIEW"
            else:
                assert card()["checkout_status"] == "checked_out"
        entries = logs(source="checkout", project="river", q=f"#{cid}")
        assert len(entries) == 2 and entries[1]["resolved_at"] and not entries[0]["resolved_at"]
        assert entries[0]["wo"] == "WO-001" and not logs(source="checkout", project="lake")
        assert len(logs(q=entries[0]["trace_id"])) == 2
        assert not any(value in json.dumps(logs(limit=200)) for value in (secret, setup["api_key"], PW))

        with db.get_conn() as conn:
            conn.execute("""INSERT INTO production_orders(project_slug,wo,git_status,git_json,updated_at)
                VALUES('lake','WO-004','mystery','{"status":"mystery"}','')""")
        for _ in range(2):
            snap = owner.get("/api/projects/lake/roadmap?include_production=true").raise_for_status()
            invalid = snap.json()["production"]["orders"][0]["card"]
            assert invalid["status"] == "stuck" and invalid["error_code"] == "STATE_ORDER_UNKNOWN"
        issue, = logs(source="order", project="lake")
        assert issue["code"] == "STATE_ORDER_UNKNOWN" and issue["wo"] == "WO-004"
        assert not logs(source="order", project="river")
        with db.get_conn() as conn:
            conn.execute("""UPDATE production_orders SET git_status='ready',git_json='{"status":"ready"}'
                          WHERE project_slug='lake'""")
        owner.get("/api/projects/lake/roadmap").raise_for_status()
        assert logs(source="order", project="lake")[0]["resolved_at"]

        first, = logs(limit=1)
        assert logs(before=first["id"], limit=1)[0]["id"] < first["id"]
        with patch.object(diagnostics, "MAX_ROWS", 4):
            owner.get("/api/projects").raise_for_status()
            assert len(logs()) <= 4
        with patch.object(diagnostics, "connect", side_effect=sqlite3.OperationalError(secret)):
            assert owner.get("/api/projects").is_success
        print("PASS request tracing, MCP and UI errors, privacy, isolation, stuck recovery, retention and failure isolation")


if __name__ == "__main__":
    run()
