"""Shared discussions cannot transfer review decisions, responsibility or eligibility between WOs."""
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

        import db
        import review_flow
        import workflow

        def submit(wo, agent=b, thread="shared", supersede=True, commit=""):
            meta = dict(project="Stream", project_slug=game, dept="art", title="Water study",
                        work_order=wo, thread_key=thread, supersede_previous=supersede,
                        branch="wo-water" if commit else "", commit_sha=commit)
            response = agent.post("/api/reviews", data=dict(metadata=json.dumps(meta)))
            assert response.is_success, response.text
            return response.json()["review"]["id"]

        def decide(rid, decision="approved"):
            post(owner, f"/api/reviews/{rid}/feedback", decision=decision, general_comment="Review notes")

        def brief(agent=b):
            return {f["review_id"]: f for f in tool(agent, "get_producer_brief")["pending_feedback"]}

        def snapshot():
            return tool(lead, "get_production_snapshot", include_done=True)

        def current():
            return {r["review_id"] for r in snapshot()["director_queue"]}

        # Two WOs, and an unnumbered discussion in the same thread.
        a = submit("WO-396", commit="a"*40)
        other = submit("WO-356", c)
        # Model an older independent round that already shares this discussion.
        unnumbered = submit("", thread="independent")
        owner.patch("/api/reviews/" + unnumbered, json=dict(thread_key="shared")).raise_for_status()
        assert current() == {a, other, unnumbered}
        decide(a)
        decide(other, "changes_requested")
        nxt = submit("WO-398")
        assert current() == {unnumbered, nxt}
        assert other in {r["target_id"] for r in tool(c, "list_available_work", target_type="review")["items"]}
        assert other not in brief() and a not in brief(c)
        assert brief(c)[other]["next_action"] == "checkout_revision"
        assert brief()[a]["next_action"] == "reconcile" and brief()[a]["routing"] == "poster"
        inbox = next(f for f in tool(b, "get_inbox")["feedback"] if f["review_id"] == a)
        summary = owner.get(f"/api/projects/{game}/roadmap/summary").json()
        view = next(f for f in summary["feedback"] if f["review_id"] == a)
        prod = next(o for o in snapshot()["orders"] if o["wo"] == "WO-396")
        for field in ("round_live", "routing", "next_action", "next_step"):
            assert brief()[a][field] == inbox[field] == view[field] == prod["pending_replies"][0][field]
        assert prod["next_step"] == view["next_step"]
        assert not tool(lead, "list_merge_queue")["queue"]
        # Cross-order replacements require an explicit decision by the browser owner.
        url = f"/api/projects/{game}/production/reviews/{a}/replacement"
        link = dict(target_id=nxt)
        assert robin.put(url, json=link).status_code == 403
        assert lead.put(url, json=link).status_code == 403
        assert owner.put(url, json=dict(target_id=unnumbered)).status_code == 409
        assert nxt in owner.get(f"/api/reviews/{a}").json()["replacement"]["choices"]
        assert owner.put(url, json=link).is_success
        assert not brief()[a]["round_live"] and brief()[a]["next_action"] == "check_replacement"
        startup = tool(b, "get_producer_brief")["startup"]
        assert not any(f["review_id"] == a for f in startup["pending_feedback"])
        assert any(f["review_id"] == a and f["reason"] == "earlier_round"
                   for f in startup["feedback_history"])
        assert any(f["review_id"] == other for f in startup["pending_feedback"])
        assert nxt in current()
        readback = mcp_call(b, "tools/call", dict(name="get_review",
                             arguments=dict(review_id=a))).json()["result"]["structuredContent"]
        assert readback["replacement"]["target"] == nxt and not readback["can_manage_replacements"]
        assert not readback["round_live"] and readback["current_round_id"] is None
        assert owner.get(f"/api/reviews/{a}").json()["review"]["status"] == "approved"
        assert owner.delete(f"/api/reviews/{nxt}").status_code == 409
        assert owner.put(url, json=dict(target_id=other, remove=True)).status_code == 409
        assert owner.put(url, json=dict(link, remove=True)).is_success
        assert brief()[a]["round_live"]
        second = submit("WO-396", thread="another-discussion")
        assert owner.put(url, json=dict(target_id=second)).status_code == 409
        assert brief()[a]["round_live"]
        third = submit("WO-396")
        assert not brief()[a]["round_live"] and brief()[a]["next_action"] == "check_history"
        assert current() == {unnumbered, second, third, nxt}
        newer = submit("WO-396")
        assert current() == {unnumbered, second, newer, nxt}
        final = submit("WO-356", c)
        assert owner.get(f"/api/reviews/{a}").json()["current_round_id"] == newer
        assert owner.get(f"/api/reviews/{second}").json()["current_round_id"] == second
        # Access to one historical round must not reveal the newer review.
        viewer = post(owner, "/api/admin/users", username="reader", password=PW)["user"]["id"]
        post(owner, f"/api/admin/users/{viewer}/grants", scope_type="review", scope_value=a,
             project_slug=game, permission="viewer")
        limited = login(owner.app, "reader").get(f"/api/reviews/{a}").json()
        assert not limited["round_live"] and limited["current_round_id"] is None
        assert brief(c)[other]["next_action"] == "check_history"
        assert current() == {unnumbered, second, newer, nxt, final}
        with db.get_conn() as conn:
            conn.execute("UPDATE reviews SET created_at='2026-01-01' WHERE project_slug=?", (game,))
            heads = review_flow.current_rounds(conn, game)
            assert heads[a] == heads[third] == newer and heads[second] == second
            assert heads[other] == final and heads[nxt] == nxt
            conn.execute("UPDATE reviews SET status='superseded' WHERE id=?", (unnumbered,))
            assert review_flow.current_rounds(conn, game)[unnumbered] is None
        # The library and detail timeline use the same tie-breaker as current_rounds.
        library = owner.get(f"/api/reviews?project={game}").json()["reviews"]
        assert [r["id"] for r in library if r["work_order"] == "WO-396"] == [newer, third, second, a]
        assert unnumbered not in current()

        # The submitted commit retains its position across a different WO's new round.
        initial = submit("WO-500", thread="queue")
        claim = post(b, "/api/claims", project_slug=game, target_type="review", target_id=initial,
                     branch="wo-water")["claim"]
        submitted = submit("WO-500", thread="queue", commit="b"*40)
        decide(submitted)
        unrelated = submit("WO-501", c, thread="queue")
        assert owner.put(f"{base}/reviews/{submitted}/replacement", json=dict(target_id=unrelated)).status_code == 409
        assert [r["review_id"] for r in tool(lead, "list_merge_queue")["queue"]] == [submitted]
        assert brief()[submitted]["next_action"] == "merge_queue"
        package = tool(b, "get_assignment", claim_id=claim["id"])
        assert package["pending_feedback"][0]["next_action"] == "merge_queue"
        # Snapshot reads do not advance an approval, edit history or claim anything.
        assert tool(lead, "get_production_snapshot")["project"] == game
        with db.get_conn() as conn:
            # Simulate an imported later round, without moving the reservation.
            conn.execute("UPDATE reviews SET work_order='WO-500' WHERE work_order='WO-501'")
            assert not workflow.queue(conn, game)
            assert "A newer review round exists." in workflow.integration_checks(conn, game)[claim["id"]]["reasons"]
        with db.get_conn() as conn:
            conn.execute("UPDATE users SET active=0 WHERE id=?", (uid,))
        lost = next(o for o in snapshot()["orders"] if o["wo"] == "WO-500")
        assert all(f["next_action"] == "assign" and not f["assigned_key_id"] for f in lost["pending_replies"])
        print("PASS independent round currency, supersession, feedback guidance and merge checks")


if __name__ == "__main__":
    run()
