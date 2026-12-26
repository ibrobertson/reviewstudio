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
        owner.post("/api/auth/setup", json=dict(username="studio", password=PW)).raise_for_status()
        game = "bend"
        owner.post("/api/projects", json=dict(slug=game, name="Bend")).raise_for_status()
        key = owner.post("/api/admin/api-keys", json=dict(name="Claude", project_slug=game)).json()
        primary = owner.post("/api/admin/api-keys", json=dict(name="Codex", project_slug=game)).json()
        kid = primary["api_key"]["id"]
        owner.put(f"/api/projects/{game}/game-setup/producers/{kid}",
                  json=dict(harness="Codex", computer="Local")).raise_for_status()
        a, b = [TestClient(owner.app, headers={"X-API-Key": k}) for k in (primary["key"], key["key"])]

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
        assert token(a) == original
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

        def reserve(agent, wo):
            return agent.post("/api/claims", json=dict(project_slug=game, target_type="wo", target_id=wo,
                              dept="art", branch=wo.lower())).raise_for_status().json()["claim"]["id"]

        # B reserves the work during the owner's decision window. A refusal leaves the request pending.
        base = "/api/projects/bend/production/requests/"
        decide = base + str(first["request_id"]) + "/decide"
        cid = reserve(b, "WO-003")
        blocked = owner.post(decide, json=dict(approve=True))
        assert blocked.status_code == 409 and "WO-003" in blocked.text
        startup = call(a, "get_producer_brief")["startup"]
        assert not startup["grants"] and startup["pending_requests"][0]["id"] == first["request_id"]
        log = owner.get("/api/admin/logs", params={"q":blocked.headers["x-request-id"]}).json()["items"][0]
        assert log["code"] == "SESSION_RESERVED" and log["wo"] == "WO-003" and log["claim_id"] == cid
        # A director may explicitly select the actual holder.
        override = owner.post(decide, json=dict(approve=True, holder_key_id=key["api_key"]["id"]))
        override.raise_for_status()
        gid = override.json()["grant_id"]
        owner.post(f"/api/projects/bend/production/grants/{gid}/revoke").raise_for_status()

        # A human checkout has no agent key. The owner can still decline the pending request.
        human = ask(a, token(a), "human-reservation", scope="WO-006")
        reserve(owner, "WO-006")
        decide = base + str(human["request_id"]) + "/decide"
        assert owner.post(decide, json=dict(approve=True)).status_code == 409
        assert owner.post(decide, json=dict(approve=False)).json()["state"] == "declined"

        # A different conflict can appear after approval. A multi-order grant is all or nothing.
        another = call(a, "request_production_session", client="codex", scope=["WO-004", "wo-5"],
                       startup_token=token(a), idempotency_key="request-two-orders")
        decide = base + str(another["request_id"]) + "/decide"
        gid = owner.post(decide, json=dict(approve=True)).raise_for_status().json()["grant_id"]
        cid = reserve(b, "WO-005")
        acquire = dict(client="codex", grant_id=gid, idempotency_key="start-two-orders")
        call(a, "acquire_producer_session", "holds this work", **acquire)
        with db.get_conn() as conn:
            assert conn.execute("SELECT state FROM production_grants WHERE id=?", (gid,)).fetchone()[0] == "approved"
            assert not conn.execute("SELECT 1 FROM production_leases").fetchone()
            assert conn.execute("SELECT claimed_by_key_id FROM claims WHERE id=?", (cid,)).fetchone()[0] == key["api_key"]["id"]
        b.post(f"/api/claims/{cid}/release").raise_for_status()
        reserve(a, "WO-005")
        lease = call(a, "acquire_producer_session", **acquire)
        assert lease["scope"] == ["WO-004", "WO-005"] and lease["fence"] == 1
        assert call(a, "acquire_producer_session", **acquire)["replayed"]
        # A confirmed compute pause blocks assignments to A without consuming B's scope.
        import time
        call(a, "report_compute_pause", client="codex", reset_at=int(time.time())+900)
        assignment = dict(project_slug=game, target_type="wo", target_id="WO-004")
        assert a.post("/api/claims", json=assignment).status_code == 409
        assert owner.post("/api/claims", json=dict(assignment, assign_key_id=kid)).status_code == 409
        second = ask(b, token(b), "independent", scope="WO-007")
        grant = owner.post(base + str(second["request_id"]) + "/decide", json=dict(approve=True)).json()
        other = call(b, "acquire_producer_session", client="codex", grant_id=grant["grant_id"],
                     idempotency_key="start-independent")
        assert call(b, "get_producer_brief")["session"]["lease_id"] == other["lease_id"]
        assert call(a, "get_producer_brief")["session"]["compute_paused"]
        assert len(call(a, "get_producer_brief")["startup"]["active_sessions"]) == 2
        assert b.post("/api/claims", json=dict(project_slug=game, target_type="wo", target_id="WO-004")).status_code in (403, 409)
        reserve(b, "WO-007")
        owner.post(f"/api/projects/bend/production/grants/{gid}/revoke").raise_for_status()
        assert call(b, "get_producer_brief")["session"]["state"] == "mine"
        print("PASS disjoint scopes, independent compute and scoped stop")
        print("PASS mandatory setup, project reconciliation, inbox, stale/cross-key protection, overlap and replay")


if __name__ == "__main__":
    run()
