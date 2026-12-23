"""End-to-end coordination using a disposable SQLite store and local Git game."""
from pathlib import Path
import test_github_fixture as github
from tempfile import TemporaryDirectory
import sys
import json
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient
from test_multi_creator import make_client
from test_team_collaboration import mcp_call, PW

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kit/tools"))
import team_git as git


def run():
    with TemporaryDirectory() as td:
        root = Path(td) / "game"
        root.mkdir()
        owner = make_client(Path(td) / "data")
        setup = owner.post("/api/auth/setup", json=dict(username="river", display_name="River", password=PW)).json()
        project = "rapids"
        assert owner.post("/api/projects", json=dict(slug=project, name="Rapids")).status_code == 200
        key_info = owner.post("/api/admin/api-keys", json={"name": "Second", "project_slug": project}).json()
        key = key_info["key"]
        first, second = [TestClient(owner.app, headers={"X-API-Key": k}) for k in (setup["api_key"], key)]
        db = sys.modules["db"]

        def tools(client):
            def call(name, **args):
                msg = mcp_call(client, "tools/call", {"name":name, "arguments":args}).json()
                assert "result" in msg and not msg["result"]["isError"], msg
                return msg["result"]["structuredContent"]
            return call
        call, other = tools(first), tools(second)

        def claim(agent, n):
            return agent("claim_work", project_slug=project, target_type="wo", target_id=f"WO-{n}",
                         paths=[f"assets/{n}"], dept="art")["claim"]["id"]

        def dashboard():
            r = owner.get(f"/api/projects/{project}/team")
            assert r.status_code == 200, r.text
            return r.json()

        def summary():
            response = owner.get(f"/api/projects/{project}/roadmap/summary")
            response.raise_for_status()
            return response.json()

        def card_for(cid):
            return next(c for c in dashboard()["claims"] if c["id"] == cid)

        ticket = owner.post("/api/tickets", json=dict(project_slug=project, area="art", title="Add a birch",
                                                        author_name="Wrong author")).json()["ticket"]
        assert "Wrong author" not in ticket["author_name"]
        assert not call("list_tickets", project=project)["tickets"]
        assert not dashboard()["available"]
        tc = owner.post(f"/api/tickets/{ticket['id']}/assign", json={
            "user_id": ticket["author_user_id"], "key_id": setup["api_key_meta"]["id"]}).raise_for_status().json()["claim"]
        assert first.get("/api/inbox?project=rapids").json()["tickets"][0]["author_name"] == ticket["author_name"]
        assert owner.post(f"/api/claims/{tc['id']}/reassign", json={
            "user_id": ticket["author_user_id"], "key_id": key_info["api_key"]["id"]}).status_code == 200
        assert second.get("/api/inbox?project=rapids").json()["tickets"][0]["author_name"] == ticket["author_name"]

        assert second.post(f"/api/claims/{tc['id']}/complete").status_code == 200
        assert card_for(tc["id"])["checkout_status"] is None

        git.git(root, "init", "-b", "main")
        git.git(root, "config", "user.name", "Studio Test")
        git.git(root, "config", "user.email", "studio@example.invalid")
        git.git(root, "commit", "--allow-empty", "-m", "root")
        github.transport(td, root / ".git")
        github.connect(owner, project)
        one, two = claim(call, 1), claim(other, 2)
        assert card_for(one)["checkout_status"] == "checked_out"
        paths = []
        for agent, cid in ((call, one), (other, two)):
            info = git.prepare(agent, root, project, cid)
            assert git.prepare(agent, root, project, cid) == info
            paths.append(Path(info["worktree"]))
        assert len({root, *paths}) == 3
        assert second.post(f"/api/claims/{two}/heartbeat", json={"branch": f"studio/claim-{one}"}).status_code == 409
        work = paths[0]
        (work / "assets").mkdir()
        (work / "assets/1").write_text("art")
        assert not (paths[1] / "assets/1").exists()
        git.git(work, "add", "assets/1")
        git.git(work, "commit", "-m", "Add art")
        first_round = git.submit(call, work, project, one, "Birch", "Check the crown shape.",
                                 round_label="Round 1")["review"]
        first_id = first_round["id"]
        assert owner.post(f"/api/reviews/{first_id}/feedback", json={"decision":"changes_requested"}).status_code == 200
        assert card_for(one)["checkout_status"] == "changes_requested"
        (work / "assets/1").write_text("wider crown")
        git.git(work, "commit", "-am", "Widen the crown")
        submitted = git.submit(call, work, project, one, "Birch", "Widened the crown. Check the silhouette.",
                               round_label="Round 2 · Side view")
        rid = submitted["review"]["id"]
        assert not dashboard()["queue"]
        board = {"resolved_reviews": [rid], "depts": {"art": {"orders": [
            {"id": "WO-001", "title": "A birch beside the trail"}]}}}
        assert owner.post("/api/projects/rapids/board", json={"name":"Rapids", "board":board}).status_code == 200
        card = card_for(one)
        assert card["checkout_status"] == "awaiting_review"
        assert card["title"] == "A birch beside the trail" and card["display_dept"] == "art"
        assert card["round_label"] == "Round 2 · Side view" and card["review_id"] == rid
        assert card["review_status"] == "needs_review" and card["agent_key_name"]
        assert owner.get(f"/api/reviews/{rid}").json()["review"]["status"] == "needs_review"
        assert owner.post(f"/api/reviews/{rid}/feedback", json={"decision":"approved"}).status_code == 200
        detail = owner.get(f"/api/reviews/{rid}").json()
        original = owner.get(f"/api/reviews/{first_id}").json()["review"]
        revised = detail["review"]
        assert first_id != rid and original["title"] == revised["title"] == "Birch"
        assert original["work_order"] == revised["work_order"] == "WO-001"
        assert original["thread_key"] == revised["thread_key"]
        assert (original["round_label"], original["note"]) == ("Round 1", "Check the crown shape.")
        assert (revised["round_label"], revised["note"]) == ("Round 2 · Side view", "Widened the crown. Check the silhouette.")
        assert detail["review"]["answered_by_name"] == "River"
        assert detail["review"]["answered_by_user_id"] == ticket["author_user_id"]
        assert detail["feedback_history"][0]["author_name"] == "River"
        assert dashboard()["queue"][0]["commit_sha"] == git.git(work, "rev-parse", "HEAD")
        assert call("list_merge_queue", project=project)["queue"][0]["answered_by_name"] == "River"

        assert card_for(one)["checkout_status"] == "merge_queue" and card_for(one)["queue_position"] == 1

        home = summary()
        card = card_for(one)
        assert card["card"]["status"] == "merge_queue"
        assert home["queued"] == 1 and home["first"] == {"wo": "WO-001", "title": card["title"], "card": card["card"]}
        assert home["checkouts"] == sum(c["is_active"] for c in dashboard()["claims"])
        reply, = [f for f in home["feedback"] if f["review_id"] == rid]
        assert reply["round_label"] == card["round_label"] and reply["decision"] == "approved"
        assert reply["wo"] == "WO-001" and reply["title"] == card["title"] and not reply["collected"]

        def begin(client):
            return mcp_call(client, "tools/call", {"name":"begin_merge", "arguments":{"project":project}}).json()["result"]
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(begin, (first, second)))
        assert sum(not r["isError"] for r in results) == 1
        assert card_for(one)["checkout_status"] == "merge_queue"
        assert summary()["queued"] == 1
        assert owner.post(f"/api/claims/{one}/release").status_code == 409
        assert owner.post(f"/api/reviews/{rid}/feedback", json={"decision":"changes_requested"}).status_code == 409
        assert first.post(f"/api/projects/{project}/unlock/{one}").status_code == 403
        assert owner.post(f"/api/projects/{project}/unlock/{one}").status_code == 200
        assert card_for(one)["checkout_status"] == "merge_queue"
        assert git.merge_next(call, root, project)["merged"]
        merged = card_for(one)
        assert merged["checkout_status"] == "merged" and not merged["can_manage"]
        assert merged["merged_commit"] == revised["commit_sha"] and merged["queue_position"] is None
        after = summary()
        assert after["first"] is None and after["queued"] == 0
        assert after["checkouts"] == home["checkouts"] - 1
        assert (root / "assets/1").read_text() == "wider crown"
        assert not dashboard()["queue"] and not dashboard()["lock"]
        assert not git.merge_next(call, root, project)["merged"]

        # Changes outside the reservation cannot be submitted. A post-approval edit cannot be merged.
        work = paths[1]
        (work / "assets").mkdir()
        (work / "assets/2").write_text("tree")
        git.git(work, "add", "assets/2")
        git.git(work, "commit", "-m", "Second tree")
        rid2 = git.submit(other, work, project, two, "Another tree", "Check")["review"]["id"]
        owner.post(f"/api/reviews/{rid2}/feedback", json={"decision":"approved"})
        (work / "extra").write_text("other")
        git.git(work, "add", "extra")
        git.git(work, "commit", "-m", "Unreviewed change")
        for fn in (lambda: git.merge_next(call, root, project),
                   lambda: git.submit(other, work, project, two, "Extra", "Test")):
            try:
                fn()
            except ValueError as exc:
                assert "changed" in str(exc) or "Unreserved" in str(exc)
            else:
                raise AssertionError("Expected integration guard")
        assert not dashboard()["lock"] and not (root / "extra").exists()
        assert card_for(two)["checkout_status"] == "merge_queue" and not card_for(two)["merged_commit"]
        owner.post(f"/api/reviews/{rid2}/feedback", json={"decision":"changes_requested"})
        assert not dashboard()["queue"]
        with db.get_conn() as conn:
            conn.execute("UPDATE claims SET expires_at='2001-01-01' WHERE id=?", (two,))
            conn.execute("UPDATE reviews SET answered_at=NULL,answered_by_name='' WHERE id=?", (rid,))
            decision = conn.execute("""INSERT INTO decisions(project_slug,item_key,kind,title,created_at,updated_at)
                VALUES ('rapids','d1','review','Decision','2026','2026')""").lastrowid
        db.init_db()
        assert owner.get(f"/api/reviews/{rid}").json()["review"]["answered_by_name"] == "River"
        answered = owner.post(f"/api/decisions/{decision}/answer",json={"answer":"Yes"}).json()["decision"]
        assert answered["answered_by_name"] == "River" and answered["answered_by_user_id"] == ticket["author_user_id"]
        assert card_for(one)["checkout_status"] == "merged"
        # A human approval without a pinned commit is not a merge queue entry.
        three = claim(call, 3)
        text_review = call("submit_for_review", project=project, claim_id=three, title="Map",
                           note="Check the map labels.")["review"]["id"]
        assert owner.post(f"/api/reviews/{text_review}/feedback", json={"decision":"approved"}).status_code == 200
        assert card_for(three)["checkout_status"] == "approved" and not dashboard()["queue"]
        assert owner.post(f"/api/claims/{three}/release").status_code == 200
        assert card_for(three)["checkout_status"] is None
        recovered = owner.post(f"/api/claims/{two}/recover")
        assert recovered.status_code == 200, recovered.text
        assert recovered.json()["claim"]["paths"] == ["assets/2"]
        assert owner.post(f"/api/claims/{two}/recover").status_code == 409
    print("PASS team delivery")


if __name__ == "__main__":
    run()
