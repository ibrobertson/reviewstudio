"""Department grants must cover the full checkout, including linked work and transfers."""
import json
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient
from test_multi_creator import make_client
from test_team_collaboration import PW, login, mcp_call


def run():
    with tempfile.TemporaryDirectory() as td:
        owner = make_client(Path(td))
        game = "river"

        def post(path, **body):
            return owner.post(path, json=body).raise_for_status().json()

        setup = post("/api/auth/setup", username="studio", password=PW)
        owner_id = setup["actor"]["user"]["id"]
        owner_agent = TestClient(owner.app, headers={"X-API-Key": setup["api_key"]})
        post("/api/projects", slug=game, name="River")
        uid = post("/api/admin/users", username="artist", password=PW)["user"]["id"]

        def grant(dept):
            return post(f"/api/admin/users/{uid}/grants", scope_type="dept", project_slug=game,
                        scope_value=dept, permission="contributor")["grant"]["id"]

        grant("art")
        artist = login(owner.app, "artist")
        key = artist.post("/api/admin/api-keys", json={"name": "Producer", "project_slug": game}).json()
        producer = TestClient(owner.app, headers={"X-API-Key": key["key"]})

        def tool(name, denied=False, **args):
            result = mcp_call(producer, "tools/call", dict(name=name, arguments=args)).json()["result"]
            assert result["isError"] == denied, result
            if denied:
                message = result["content"][0]["text"]
                assert "HTTP 403" in message and "Engineering" in message and "Art" in message, message
                assert "We're not allowed to" in message, message
            else:
                return result["structuredContent"]

        def review(dept, wo):
            meta = dict(project_slug=game, title="River detail", dept=dept, work_order=wo)
            return owner.post("/api/reviews", data={"metadata": json.dumps(meta)}).raise_for_status().json()["review"]["id"]

        def ticket(area, rid=""):
            return post("/api/tickets", project_slug=game, title="River ticket", area=area, review_id=rid)["ticket"]["id"]

        def target(kind, tid):
            return dict(project_slug=game, target_type=kind, target_id=tid, dept="art")

        # A published WO can have historical rounds from other departments.
        post(f"/api/projects/{game}/board", name="River", board={"depts": {
            "engineering": {"orders": [{"id": "WO-402", "title": "Current", "status": "ready"}]},
            "art": {"orders": [{"id": "WO-403", "title": "Water", "status": "ready"}]},
        }})
        # A producer cannot change the department on a submission or relabel a review.
        payload = dict(project_slug=game, title="Misrouted", work_order="WO-402", dept="art")
        denied = producer.post("/api/reviews", data={"metadata": json.dumps(payload)})
        assert denied.status_code == 403 and "Engineering" in denied.text, denied.text
        assert owner_agent.post("/api/reviews", data={"metadata": json.dumps(payload)}).status_code == 409
        old = review("engineering", "WO-404")
        assert owner_agent.patch(f"/api/reviews/{old}", json={"dept": "art"}).status_code == 403
        legacy = {**payload, "work_order": "wo_404", "supersede_previous": True}
        assert producer.post("/api/reviews", data={"metadata": json.dumps(legacy)}).status_code == 403
        inherited = {**legacy, "work_order": "", "thread_key": "WO-404"}
        assert producer.post("/api/reviews", data={"metadata": json.dumps(inherited)}).status_code == 403
        assert owner.get("/api/reviews/"+old).json()["review"]["status"] == "needs_review"
        initial = {**payload, "work_order": "", "thread_key": "old-river", "dept": "engineering"}
        owner.post("/api/reviews", data={"metadata": json.dumps(initial)}).raise_for_status()
        retry = {**initial, "dept": "art", "supersede_previous": True}
        assert producer.post("/api/reviews", data={"metadata": json.dumps(retry)}).status_code == 403
        cross = review("art", "WO-402")
        eng = review("engineering", "")
        post(f"/api/reviews/{cross}/feedback", decision="changes_requested", general_comment="Revise")
        for data in (target("wo", "WO-402"), target("review", cross), target("review", eng)):
            response = artist.post("/api/claims", json=data)
            assert response.status_code == 403 and "Engineering" in response.text and "game owner" in response.text
            tool("claim_work", denied=True, **data)
        tool("claim_next_work", denied=True, project=game, target_type="wo", wo="WO-402")
        assert not owner.get("/api/tickets").json()["tickets"]
        assert producer.post("/api/claims", json=target("wo", "WO-999")).status_code == 403

        issue = dict(project_slug=game, title="Reset stalls", details="Input freezes after reset.", area="engineering")
        for area, status in [("art", 403), ("unsure", 422), ("missing", 422)]:
            assert producer.post("/api/tickets", json={**issue, "area": area}).status_code == status
        assert owner_agent.post("/api/tickets", json=issue).status_code == 403
        assert producer.post("/api/tickets", json={**issue, "details": " "}).status_code == 422
        assert producer.post("/api/tickets", json={**issue, "area": " Art "}).status_code == 403
        report = tool("file_ticket", **issue)["ticket"]
        assert report["advisory"] and not report["forwarded_at"] and "Please review" in report["details"]
        assert tool("file_ticket", **issue)["ticket"]["id"] == report["id"]
        assert len(owner.get("/api/tickets").json()["tickets"]) == 1
        linked = ticket("art", cross)
        hidden = ticket("art", eng)
        unassigned = ticket("unsure")
        allowed = ticket("art")
        assign = dict(user_id=uid, key_id=key["api_key"]["id"])
        for tid in (linked, hidden, unassigned, report["id"]):
            assert owner.post(f"/api/tickets/{tid}/assign", json=assign).status_code == 403
        route = f"/api/tickets/{allowed}/assign"
        for client in (artist, producer, owner_agent):
            assert client.post(route, json=assign).status_code == 403
        for client in (owner, artist, producer, owner_agent):
            assert client.post("/api/claims", json=target("ticket", allowed)).status_code == 403
        assert not tool("list_tickets", project=game)["tickets"]
        board_route = f"/api/projects/{game}/board"
        assert not producer.get(board_route).json()["tickets"]
        assert any(t["can_assign"] for t in owner.get(board_route).json()["tickets"])
        available = tool("list_available_work", project=game)["items"]
        assert {item["target_id"] for item in available} == {"WO-403"}, available
        assert tool("claim_work", **target("wo", "WO-403"))["claim"]["dept"] == "art"
        assert not tool("claim_next_work", project=game)["claim"]
        post(route, **assign)
        assert owner.post(route, json=assign).status_code == 409
        assert [t["id"] for t in producer.get(board_route).json()["tickets"]] == [allowed]
        assert [item["id"] for item in tool("get_inbox", project=game)["tickets"]] == [allowed]
        assert not owner_agent.get("/api/inbox?project=river").json()["tickets"]
        checkout = post(f"/api/tickets/{linked}/assign", user_id=owner_id)["claim"]
        cid = checkout["id"]
        route = f"/api/claims/{cid}/reassign"

        def card():
            rows = owner.get(f"/api/projects/{game}/team").raise_for_status().json()["claims"]
            return next(row for row in rows if row["id"] == cid)

        assert uid not in card()["transfer_user_ids"]
        for key_id in (None, key["api_key"]["id"]):
            assert owner.post(route, json=dict(user_id=uid, key_id=key_id)).status_code == 403
        assert card()["claimed_by_user_id"] == checkout["claimed_by_user_id"]
        engineering = grant("engineering")
        assert producer.post("/api/tickets", json=issue).status_code == 403
        assert uid in card()["transfer_user_ids"]
        assert post(route, user_id=uid, key_id=key["api_key"]["id"])["claim"]["claimed_by_user_id"] == uid
        owner.delete(f"/api/admin/grants/{engineering}").raise_for_status()
        tool("get_assignment", denied=True, project=game, claim_id=cid)
        submission = dict(project=game, title="Current", note="Fix the reset.", dept="art")
        tool("submit_for_review", denied=True, claim_id=cid, **submission)
        producer.post("/api/inbox/ack", json={"ticket_ids": [linked]}).raise_for_status()
        retained = next(t for t in owner.get("/api/tickets").json()["tickets"] if t["id"] == linked)
        assert not retained["collected_at"]
        assert producer.post(f"/api/claims/{cid}/heartbeat", json={}).status_code == 403
        assert producer.post(f"/api/claims/{cid}/release").is_success
        grant("engineering")
        reassigned = post(f"/api/tickets/{linked}/assign", **assign)["claim"]
        submitted = tool("submit_for_review", claim_id=reassigned["id"], **submission)
        assert submitted["review"]["dept"] == "engineering"
        print("PASS department checks for human and producer checkouts, linked work, queue and transfers")


if __name__ == "__main__":
    run()
