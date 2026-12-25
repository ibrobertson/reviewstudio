"""End-to-end checkout ownership with a scoped director session and two producers."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json

from fastapi.testclient import TestClient
from test_multi_creator import make_client
from test_team_collaboration import PW, login, mcp_call


def run():
    with TemporaryDirectory() as td:
        owner = make_client(Path(td))
        game = "stream"
        base = f"/api/projects/{game}/production"

        def post(browser, path, **args):
            response = browser.post(path, json=args)
            assert response.is_success, response.text
            return response.json()

        post(owner, "/api/auth/setup", username="studio", display_name="Studio", password=PW)
        post(owner, "/api/projects", slug=game, name="Stream")
        uid = post(owner, "/api/admin/users", username="robin", display_name="Robin", password=PW)["user"]["id"]
        post(owner, f"/api/admin/users/{uid}/grants", scope_type="project", scope_value=game,
             project_slug=game, permission="contributor")
        robin = login(owner.app, "robin")

        def key(browser, name):
            r = post(browser, "/api/admin/api-keys", name=name, project_slug=game)
            return r["api_key"]["id"], TestClient(owner.app, headers={"X-API-Key": r["key"]})

        _, lead = key(owner, "Producer A")
        bid, b = key(robin, "Producer B")
        cid, c = key(robin, "Producer C")

        def tool(agent, name, error=None, **args):
            result = mcp_call(agent, "tools/call", dict(name=name, arguments=dict(project=game, **args))).json()["result"]
            if error:
                assert result["isError"] and f"HTTP {error}" in result["content"][0]["text"], result
                return
            assert not result["isError"], result
            return result["structuredContent"]

        def order(wo):
            return next(o for o in tool(lead, "get_production_snapshot")["orders"] if o["wo"] == wo)

        def advance(agent, wo, stage, token, error=None, **args):
            return tool(agent, "advance_work_order", error, wo=wo, expected_version=order(wo)["version"],
                        to_stage=stage, next_actor="artist", next_step="Check the foam",
                        idempotency_key=token, **args)

        # The published board lags the authoritative stage in both directions.
        orders = [dict(id=f"WO-{n:03}", title=f"Pines {n}", status="ready", owner="artist", dept="art", file=f"orders/WO-{n:03}.md")
                  for n in range(1, 5)]
        post(owner, f"/api/projects/{game}/board", name="Stream", board=dict(depts=dict(art=dict(orders=orders))))
        post(lead, base+"/orders/import", format="reviewstudio.work-orders", version=1, idempotency_key="import-1000",
             source=dict(commit="1"*40, committed_at="2026-12-20T10:00:00Z"), orders=orders)
        post(owner, base+"/status-owner", status_owner="reviewstudio")
        def brief(agent, **kwargs):
            return tool(agent, "get_producer_brief", **kwargs)

        entry = dict(item_id="ART-001", dept="art", item_md="River bank", pillar="Nature", size="S",
                     depends="", milestone="M1", status="proposed", expected_revision=0, idempotency_key="backlog-1")
        tool(b, "save_backlog_item", 403, **entry)
        assert tool(lead, "save_backlog_item", **entry)["revision"] == 1
        assert tool(lead, "save_backlog_item", **entry)["replayed"]
        tool(lead, "save_backlog_item", 409, **dict(entry, idempotency_key="backlog-2"))
        tool(lead, "save_backlog_item", **dict(entry, expected_revision=1, idempotency_key="backlog-3", size="M"))
        assert tool(b, "list_backlog", search="bank")["items"][0]["size"] == "M"
        assert brief(b)["handoff"]["backlog_items"] == 1
        import db
        with db.get_conn() as conn:
            conn.execute("INSERT INTO studio_archive VALUES (?,?,?,NULL,?,?,?)",
                         (game, "docs/old.md", "inbox", "1"*40, "0"*64, "Old answers"))
        assert tool(b, "list_studio_history")["total"] == 0
        tool(b, "get_studio_history", 404, path="docs/old.md")
        assert tool(lead, "list_studio_history", search="answers")["total"] == 1
        assert tool(lead, "get_studio_history", path="docs/old.md", length=3)["next_offset"] == 3
        tool(robin, "get_producer_brief", 403)
        tool(b, "get_producer_brief", 409, expected_key_id=cid)
        assert brief(b, expected_key_id=bid)["agent"]["key_id"] == bid
        assert brief(b, limit=1, offset=1)["available"]["orders"][0]["wo"] == "WO-002"
        advance(lead, "WO-001", "blocked", "block-001")
        board = owner.get(f"/api/projects/{game}/board").json()["board"]["depts"]["art"]["orders"]
        assert board[0]["status"] == "blocked" and board[0]["checkout_blocked"]
        assert all(r["target_id"] != "WO-001" for r in tool(b, "list_available_work")["items"])
        assert b.post("/api/claims", json=dict(project_slug=game, target_type="wo", target_id="WO-001")).status_code == 409
        assert not tool(b, "claim_next_work", target_type="wo", wo="WO-001")["claim"]
        tool(b, "claim_next_work", 422, target_type="all", wo="WO-002")
        claim = tool(b, "claim_next_work", target_type="wo", wo="WO-002")["claim"]
        assert not tool(c, "claim_next_work", target_type="wo", wo="WO-002")["claim"]
        assert claim["target_id"] == "WO-002"
        assert b.post(f"/api/claims/{claim['id']}/complete").status_code == 409
        advance(lead, "WO-001", "ready", "unblock-001")
        assert tool(b, "list_available_work")["items"][0]["target_id"] == "WO-001"

        tool(lead, "get_game_setup")
        startup = brief(lead)["startup"]
        assert startup["checkouts"][0]["holder_key_id"] == bid and not startup["checkouts"][0]["mine"]
        inbox = tool(lead, "get_inbox", startup_revision=startup["revision"])
        request = tool(lead, "request_production_session", client="codex", scope=["WO-004"],
                       startup_token=inbox["startup_token"],
                       reason="Check an unrelated order", idempotency_key="request-lease")
        grant = post(owner, f"{base}/requests/{request['request_id']}/decide", approve=True)
        lease = tool(lead, "acquire_producer_session", grant_id=grant["grant_id"],
                     client="codex", idempotency_key="acquire-lease")
        tool(lead, "record_worker_progress", 403, wo="WO-003", lease_id=lease["lease_id"], fence=lease["fence"],
             next_step="Outside scope", idempotency_key="wrong-scope")
        own = brief(lead)
        assert own["session"]["state"] == "mine" and own["session"]["fence"] == lease["fence"]
        assert [o["wo"] for o in own["available"]["orders"]] == ["WO-004"]
        assert not tool(lead, "claim_next_work", target_type="wo", wo="WO-001")["claim"]
        assert [o["work_order"] for o in tool(lead, "list_available_work", target_type="wo")["items"]] == ["WO-004"]
        assert "WO-002" in brief(b)["handoff"]["summary"]
        assert brief(c)["handoff"]["summary"] == ""
        assert own["handoff"]["next_available"][0]["wo"] == "WO-004"
        assert brief(b)["session"] == {"state": "another_producer"}
        assert brief(b)["checkouts"][0]["role"] == "artist" and not brief(c)["checkouts"]
        query = dict(claim_id=claim["id"])
        tool(c, "get_assignment", 403, **query)
        tool(lead, "get_assignment", 403, **query)
        tool(b, "get_assignment", 409, expected_key_id=cid, **query)
        pack = tool(b, "get_assignment", expected_key_id=bid, **query)
        assert pack["format"] == "reviewstudio.assignment" and pack["version"] == 1
        assert pack["role"] == "artist" and pack["dept"] == "art" and "no_reserved_paths" in pack["edit_holds"]
        assert pack["checkout"]["claimed_by_key_id"] == bid and pack["order"]["wo"] == "WO-002"
        assert pack["brief"] == dict(source="git", file="orders/WO-002.md", commit="1"*40)
        assert pack["checks"] and "evidence" in pack["return_fields"]
        work = dict(wo="WO-002", next_step="Check foam", claim_id=claim["id"])
        run = tool(b, "record_worker_progress", **work, idempotency_key="worker-0001")
        tool(c, "record_worker_progress", 409, **work, idempotency_key="wrong-agent")
        tool(b, "record_worker_progress", 403, **{**work, "wo": "WO-003"}, idempotency_key="wrong-order")
        advance(b, "WO-002", "done", "no-finish", 403, evidence=["ok"], integration_commit="abcde")

        meta = dict(project_slug=game, project="Stream", dept="art", title="Water", work_order="WO-002")
        rid = owner.post("/api/reviews", data={"metadata": json.dumps(meta)}).json()["review"]["id"]

        # Even an old publisher assigning an explicit resolved ID cannot approve an unpinned text round.
        def outdated_publish():
            post(owner, f"/api/projects/{game}/board", name="Stream",
                 board=dict(depts=dict(art=dict(orders=orders)), resolved_reviews=[rid]))

        outdated_publish()
        assert owner.get(f"/api/reviews/{rid}").json()["review"]["status"] == "needs_review"

        def answer(words):
            return post(owner, f"/api/reviews/{rid}/feedback", decision="changes_requested",
                        general_comment=words)["feedback"]["id"]

        def inbox(agent):
            return [r["id"] for r in tool(agent, "get_inbox")["feedback"]]

        collected = answer("Bring the rocks forward")
        assert tool(b, "get_inbox")["feedback"][0]["requires_disposition"]
        post(b, "/api/inbox/ack", feedback_ids=[collected])
        assert not inbox(b)
        assert brief(b)["pending_feedback"][0]["feedback_id"] == collected
        assert tool(b, "get_assignment", **query)["pending_feedback"][0]["comment"] == "Bring the rocks forward"
        outdated_publish()
        assert owner.get(f"/api/reviews/{rid}").json()["review"]["status"] == "changes_requested"
        old = answer("Raise the rocks")
        latest = answer("Correction: lower the rocks")
        assert inbox(b) == [latest] and not inbox(c) and not inbox(lead)
        pending = order("WO-002")["pending_replies"]
        assert [(f["id"], f["assigned_key_id"]) for f in pending] == [(latest, bid)]
        assert pending[0]["assigned_agent"] == "Producer B"
        item, = brief(b)["pending_feedback"]
        assert (item["claim_id"], item["feedback_id"], item["review_id"]) == (claim["id"], latest, rid)
        assert item["round_live"] and item["worker_state"] == "live" and inbox(b) == [latest]
        assert not brief(c)["pending_feedback"] and not brief(lead)["pending_feedback"]
        pack = tool(b, "get_assignment", **query)
        assert [f["id"] for f in pack["pending_feedback"]] == [latest] and inbox(b) == [latest]
        assert "worker_run" not in pack["handoff"] and pack["reviews"][0]["id"] == rid
        args = dict(review_id=rid, claim_id=claim["id"], disposition="revise", feedback_ids=[latest])
        tool(b, "advance_work_order", 409, wo="WO-002", expected_version=pack["order"]["version"],
             next_step="Check the corrected direction", idempotency_key="stale-routing", **dict(args, feedback_ids=[old]))
        advance(b, "WO-002", "running", "old-collected", 409, **{**args, "feedback_ids": [collected]})
        advance(b, "WO-002", "running", "stale-answer", 409, **{**args, "feedback_ids": [latest, old]})
        assert inbox(b) == [latest]  # The mixed batch rolled back.
        advance(lead, "WO-002", "running", "wrong-holder", 409, **args)
        assert inbox(b) == [latest] and order("WO-002")["pending_replies"]
        result = advance(b, "WO-002", "running", "right-holder", **args)
        assert result["acked"] == [latest] and not inbox(b)
        assert not order("WO-002")["pending_replies"] and order("WO-002")["stage"] == "running"

        # Handing off moves both pending feedback and write authority.
        newest = answer("More foam")
        assert order("WO-002")["worker_state"] == "live"
        transfer = f"/api/claims/{claim['id']}/reassign"
        recipient = dict(user_id=uid, key_id=cid)
        assert robin.post(transfer, json=recipient).status_code == 409
        handoff = tool(b, "get_assignment", **query)["workflow"]["handoff"]
        assert handoff["state"] == "confirm_stopped"
        worker, = handoff["workers"]
        assert worker["id"] == run["worker_run_id"]
        assert robin.post(transfer, json=dict(recipient, stopped_workers={str(worker["id"]): 999})).status_code == 409
        assert inbox(b) == [newest]
        post(robin, transfer, **recipient, stopped_workers={str(worker["id"]): worker["version"]})
        tool(b, "get_assignment", 403, **query)
        pack = tool(c, "get_assignment", **query)
        assert [f["id"] for f in pack["pending_feedback"]] == [newest]
        assert pack["agent"]["key_id"] == cid and "latest_reply" not in pack["handoff"]
        assert inbox(c) == [newest] and not inbox(b)
        assert not brief(b)["pending_feedback"] and not brief(b)["checkouts"]
        assert brief(c)["pending_feedback"][0]["feedback_id"] == newest
        assert brief(c)["checkouts"][0]["worker_state"] == "unknown"
        assert order("WO-002")["worker_state"] == "unknown"
        assert [o["wo"] for o in brief(lead)["startup"]["interrupted"]] == ["WO-002"]
        tool(c, "record_worker_progress", 409, **work, worker_run_id=run["worker_run_id"],
             expected_version=1, idempotency_key="reuse-old-run")
        resumed = tool(c, "record_worker_progress", **work, idempotency_key="new-run-1")
        assert order("WO-002")["worker_state"] == "live"
        tool(b, "record_worker_progress", 409, **work, worker_run_id=run["worker_run_id"],
             expected_version=1, idempotency_key="late-progress")
        advance(b, "WO-002", "running", "late-write", 409, **{**args, "feedback_ids": [newest]})
        assert advance(c, "WO-002", "running", "new-owner", **{**args, "feedback_ids": [newest]})["acked"] == [newest]
        assert c.post(f"/api/claims/{claim['id']}/release").status_code == 409
        tool(c, "record_worker_progress", **work, worker_run_id=resumed["worker_run_id"], state="interrupted",
             expected_version=resumed["version"], idempotency_key="pause-for-release")
        post(c, f"/api/claims/{claim['id']}/release")
        tool(c, "get_assignment", 409, **query)
        tool(c, "record_worker_progress", 403, **work, idempotency_key="after-release")
        assert order("WO-002")["worker_state"] != "live"
        available = tool(c, "list_available_work")["items"]
        assert [r["target_id"] for r in available if r["work_order"] == "WO-002"] == ["WO-002"]
        tool(lead, "end_production_session", lease_id=lease["lease_id"], fence=lease["fence"],
             summary="Finished", idempotency_key="end-session")
        advance(lead, "WO-002", "running", "released-id", 409, claim_id=claim["id"])

        # A lead may coordinate an unclaimed order, but cannot consume another key's response.
        meta["work_order"] = "WO-003"
        rid = b.post("/api/reviews", data={"metadata": json.dumps(meta)}).json()["review"]["id"]
        final = answer("Change the flow")
        advance(lead, "WO-003", "running", "wrong-inbox", 403,
                review_id=rid, feedback_ids=[final], disposition="revise")
        assert inbox(b) == [final] and order("WO-003")["pending_replies"][0]["id"] == final
        assert brief(b)["pending_feedback"][0]["claim_id"] is None
        assert not brief(lead)["pending_feedback"] and not brief(c)["pending_feedback"]
        assert not tool(c, "claim_next_work", target_type="review")["claim"]
        assert tool(b, "list_available_work", target_type="review")["items"][0]["target_id"] == rid
        # Linked tickets and review searches follow the confirmed plan, not stale ticket fields.
        tool(lead, "update_roadmap", changes=[
            dict(kind="milestone", title="Playable", item_id="M7", expected_version=0, idempotency_key="create-m7",
                 state="confirmed", outcome_md="One route", criteria=["Play it"]),
            dict(kind="feature", title="Flow", item_id="F-009", milestone_id="M7", expected_version=0,
                 idempotency_key="create-flow", state="confirmed", outcome_md="Flows", criteria=["Check it"]),
            dict(feature_id="F-009", milestone_id="M7", wo="WO-003", state="confirmed",
                 expected_version=0, idempotency_key="flow-link")])
        ticket = post(owner, "/api/tickets", project_slug=game, title="Test banks", area="art", milestone="M1", review_id=rid)
        assert tool(b, "list_available_work", target_type="review", milestone="M7")["items"][0]["target_id"] == rid
        held = post(owner, f"/api/tickets/{ticket['ticket']['id']}/assign", user_id=uid, key_id=bid)["claim"]
        assert not tool(b, "list_tickets", milestone="M1")["tickets"]
        assert tool(b, "list_tickets", milestone="M7")["tickets"][0]["targets"][0]["feature_id"] == "F-009"
        assert tool(b, "list_reviews", milestone="M7")["reviews"][0]["id"] == rid
        assert not tool(b, "list_available_work", target_type="review", milestone="M7")["items"]
        pack = tool(b, "get_assignment", claim_id=held["id"])
        assert pack["ticket"]["review_id"] == rid and pack["reviews"][0]["id"] == rid
        assert pack["pending_feedback"][0]["id"] == final and pack["targets"][0]["milestone_id"] == "M7"
        post(b, f"/api/claims/{held['id']}/release")
        review = tool(b, "claim_next_work", target_type="review")["claim"]
        pack = tool(b, "get_assignment", claim_id=review["id"])
        assert pack["reviews"][0]["id"] == rid and pack["order"]["wo"] == "WO-003"
        import db
        with db.get_conn() as conn:
            conn.execute("UPDATE claims SET expires_at='2000-01-01T00:00:00Z' WHERE id=?", (review["id"],))
        tool(b, "get_assignment", 409, claim_id=review["id"])
        ended = tool(lead, "end_production_session", lease_id=lease["lease_id"], fence=lease["fence"],
                     idempotency_key="end-auto")
        assert ended["handoff"]["summary"]
        print("PASS producer ownership, corrections, live availability and handoffs")


if __name__ == "__main__":
    run()
