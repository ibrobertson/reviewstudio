"""A second producer must see the game, even with an empty personal inbox."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json

from fastapi.testclient import TestClient
from test_multi_creator import make_client
from test_team_collaboration import PW, mcp_call


def run():
    with TemporaryDirectory() as td:
        owner = make_client(Path(td))
        import db
        setup = owner.post("/api/auth/setup", json=dict(username="studio", password=PW)).json()
        game = "bend"
        owner.post("/api/projects", json=dict(slug=game, name="Bend")).raise_for_status()
        key = owner.post("/api/admin/api-keys", json=dict(name="Claude", project_slug=game)).json()
        a, b = [TestClient(owner.app, headers={"X-API-Key": k}) for k in (setup["api_key"], key["key"])]

        def call(agent, name, error=None, **args):
            result = mcp_call(agent, "tools/call", dict(name=name, arguments=dict(project=game, **args))).json()["result"]
            if error:
                assert result["isError"] and error in result["content"][0]["text"], result
                return
            assert not result["isError"], result
            return result["structuredContent"]

        def token(agent):
            startup = call(agent, "get_producer_brief")["startup"]
            return call(agent, "get_inbox", mine=True, startup_revision=startup["revision"])["startup_token"]

        def ask(agent, receipt, attempt, error=None, scope="WO-003"):
            return call(agent, "request_production_session", error, client="codex", scope=[scope],
                        startup_token=receipt, idempotency_key="attempt-"+attempt)

        assert call(a, "get_producer_brief")["startup"]["revision"] is None
        missing = dict(project=game, client="codex", idempotency_key="no-startup")
        assert a.post("/api/projects/bend/production/requests", json=missing).status_code == 409
        ask(a, "", "missing", "get_game_setup")
        call(a, "get_game_setup")
        call(b, "get_game_setup")
        original = token(a)
        ask(b, original, "wrong-key", "stale")
        ask(a, call(a, "get_producer_brief")["startup"]["revision"], "skip-inbox", "stale")
        call(a, "get_game_setup")
        ask(a, original, "old-setup", "stale")
        original = token(a)
        checkout = b.post("/api/claims", json=dict(project_slug=game, target_type="wo", target_id="WO-1",
                          dept="art", note="private note", branch="study")).raise_for_status().json()["claim"]
        ask(a, original, "stale-claim", "stale")
        ask(a, token(a), "overlap", "holds this work", "WO-1")
        meta = dict(project_slug=game, title="Fish", work_order="WO-001", dept="art", branch="study",
                    commit_sha="1"*40)
        rid = b.post("/api/reviews", data={"metadata": json.dumps(meta)}).raise_for_status().json()["review"]["id"]
        queue = call(a, "get_producer_brief")["startup"]
        assert queue["director_queue"][0]["review_id"] == rid and not queue["merge_queue"]
        old = token(a)
        owner.post(f"/api/reviews/{rid}/feedback", json=dict(decision="approved",
                   general_comment="private reply")).raise_for_status()
        ask(a, old, "new-approval", "stale")
        personal = call(a, "get_producer_brief", limit=1, offset=10)
        assert not personal["checkouts"] and not personal["pending_feedback"]
        startup = personal["startup"]
        assert "private" not in json.dumps(startup)
        assert not startup["director_queue"] and startup["pending_feedback"][0]["decision"] == "approved"
        assert startup["merge_queue"][0]["claim_id"] == checkout["id"]
        assert startup["next_action"] == "check_merge_queue"
        assert startup["checkouts"][0]["checkout_status"] == "merge_queue"
        assert call(b, "get_producer_brief")["startup"]["next_action"] == "route_feedback"
        with db.get_conn() as conn:
            assert not conn.execute("SELECT 1 FROM production_session_requests").fetchone()
        old = token(a)
        first = ask(a, old, "accepted")
        assert not first["authorized"] and ask(a, old, "accepted")["replayed"]
        assert call(b, "get_producer_brief")["startup"]["pending_requests"][0]["id"] == first["request_id"]
        ask(b, token(b), "duplicate", "already covers", "wo-3")
        ask(a, old, "new-request", "stale", "WO-004")
        with db.get_conn() as conn:
            assert conn.execute("SELECT count(*) FROM production_session_requests").fetchone()[0] == 1
        assert owner.get("/api/admin/logs", params={"q":"SESSION_OVERLAP"}).json()["items"]
        print("PASS mandatory setup, project reconciliation, inbox, stale/cross-key protection, overlap and replay")


if __name__ == "__main__":
    run()
