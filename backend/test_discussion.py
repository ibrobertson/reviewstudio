"""A human's Pow Wow takes precedence over any conflicting overall button."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient
from test_multi_creator import make_client
from test_team_collaboration import mcp_call, PW
from test_state_tracking import rejected


def run():
    with TemporaryDirectory() as td:
        owner = make_client(Path(td))
        import db
        setup = owner.post("/api/auth/setup", json=dict(username="studio", password=PW)).raise_for_status().json()
        agent = TestClient(owner.app, headers={"X-API-Key": setup["api_key"]})
        game, wo = "bend", "WO-001"
        owner.post("/api/projects", json=dict(slug=game, name="Bend")).raise_for_status()

        def call(name, **args):
            result = mcp_call(agent, "tools/call", dict(name=name, arguments=dict(project=game, **args))).json()["result"]
            assert not result["isError"], result
            return result["structuredContent"]

        call("get_game_setup")
        cid = agent.post("/api/claims", json=dict(project_slug=game, target_type="wo", target_id=wo,
                         dept="art", branch="study")).raise_for_status().json()["claim"]["id"]
        meta = dict(project_slug=game, title="Bend", work_order=wo, dept="art", branch="study",
                    commit_sha="1"*40, questions=[dict(q="Shape?", options=[]), dict(q="Color?", options=[])])
        rid = agent.post("/api/reviews", data={"metadata":json.dumps(meta)}).raise_for_status().json()["review"]["id"]
        url = f"/api/reviews/{rid}/feedback"
        answers = [dict(q_index=0, question="Shape?", answer="Round"),
                   dict(q_index=1, question="Color?", pow_wow=True, comment="Discuss the palette")]
        with db.get_conn() as conn:
            conn.execute("""INSERT INTO decisions(project_slug,item_key,kind,title,review_id,created_at,updated_at)
                            VALUES(?, 'board', 'review', 'Bend', ?, '', '')""", (game, rid))
            rejected(conn, """INSERT INTO feedback_entries(review_id,answers_json,decision,created_at)
                               VALUES(?,?,'approved','')""", "STATE_POW_WOW_REQUIRED", rid, json.dumps(answers))
        for decision in ("approved", "changes_requested", "answered", "pow_wow"):
            reply = owner.post(url, json=dict(decision=decision, answers=answers)).raise_for_status().json()
            assert reply["review_status"] == reply["feedback"]["decision"] == "pow_wow"
            fid = reply["feedback"]["id"]
            with db.get_conn() as conn:
                choice = conn.execute("SELECT submitted_decision FROM feedback_entries WHERE id=?", (fid,)).fetchone()
                assert choice[0] == (decision if decision != "pow_wow" else None)
            brief = call("get_producer_brief")
            startup = brief["startup"]
            assert startup["pow_wows"] == [rid] and not startup["merge_queue"]
            assert startup["checkouts"][0]["checkout_status"] == "pow_wow"
            assignment = call("get_assignment", claim_id=cid)
            assert "pow_wow" in assignment["edit_holds"]
            inbox = call("get_inbox", mine=True)["feedback"]
            for items in (startup["pending_feedback"], brief["pending_feedback"], assignment["pending_feedback"], inbox):
                item, = items
                assert (item["decision"], item["next_action"]) == ("pow_wow", "discuss")
            assert "decision: pow_wow" in inbox[0]["markdown"]
            saved = inbox[0]["answers"]
            assert saved[0]["answer"] == "Round" and saved[1]["comment"] == "Discuss the palette"

        # Simulate a pre-upgrade mixed answer. Repeated installs preserve the original
        # button and append only one correction to the journal.
        with db.get_conn() as conn:
            assert conn.execute("SELECT status FROM decisions WHERE review_id=?", (rid,)).fetchone()[0] == "pow_wow"
            rejected(conn, "UPDATE feedback_entries SET decision='approved' WHERE id=?", "STATE_POW_WOW_REQUIRED", fid)
            conn.execute("DROP TRIGGER state_pow_wow_update")
            conn.execute("UPDATE feedback_entries SET decision='changes_requested' WHERE id=?", (fid,))
        db.init_db()
        db.init_db()
        with db.get_conn() as conn:
            result = conn.execute("SELECT decision,submitted_decision FROM feedback_entries WHERE id=?", (fid,)).fetchone()
            assert tuple(result) == ("pow_wow", "changes_requested")
            assert conn.execute("""SELECT count(*) FROM state_history WHERE stream='feedback_entries' AND entity=?
                AND previous='changes_requested' AND value='pow_wow'""", (str(fid),)).fetchone()[0] == 1
            rejected(conn, "UPDATE feedback_entries SET decision='approved' WHERE id=?", "STATE_POW_WOW_REQUIRED", fid)

        # The next official response can request work or approve it once discussion ends.
        owner.post(url, json=dict(decision="changes_requested")).raise_for_status()
        with db.get_conn() as conn:
            assert conn.execute("SELECT status FROM decisions WHERE review_id=?", (rid,)).fetchone()[0] == "answered"
        brief = call("get_producer_brief")
        assert not brief["startup"]["pow_wows"] and brief["pending_feedback"][0]["next_action"] == "revise"
        assert "pow_wow" not in call("get_assignment", claim_id=cid)["edit_holds"]
        owner.post(url, json=dict(decision="approved")).raise_for_status()
        brief = call("get_producer_brief")
        assert brief["startup"]["merge_queue"][0]["claim_id"] == cid
        assert brief["pending_feedback"][0]["next_action"] == "merge_queue"
        print("PASS discussion precedence, consistent inbox, upgrade, edit holds and explicit resolution")


if __name__ == "__main__":
    run()
