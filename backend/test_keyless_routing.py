"""Answers on a review posted without an agent key stay with the poster until uniquely assigned."""
import json
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient
from test_multi_creator import make_client
from test_team_collaboration import PW


def run():
    with tempfile.TemporaryDirectory() as td:
        owner = make_client(Path(td) / "data")
        owner.post("/api/auth/setup", json=dict(username="river", display_name="River", password=PW))
        assert owner.post("/api/projects", json=dict(slug="lake", name="Lake")).status_code == 200

        def key(name):
            r = owner.post("/api/admin/api-keys", json=dict(name=name, project_slug="lake")).json()
            return r["api_key"]["id"], TestClient(owner.app, headers={"X-API-Key": r["key"]})

        a, first = key("First")
        b, second = key("Second")

        def review(poster, title):
            meta = dict(project="Lake", project_slug="lake", dept="art", title=title)
            rid = poster.post("/api/reviews", data=dict(metadata=json.dumps(meta))).json()["review"]["id"]
            assert owner.post(f"/api/reviews/{rid}/feedback", json=dict(
                decision="answered", general_comment="Looks good")).status_code == 200
            return rid

        def inbox(agent):
            return {f["review_id"] for f in agent.get("/api/inbox?project=lake").json()["feedback"]}

        keyless = review(owner, "Posted from the browser")
        by_first = review(first, "Posted by the first agent")
        # No default agent: human-only until the poster assigns an agent.
        assert inbox(first) == {by_first}
        assert not inbox(second)
        assert keyless in inbox(owner)

        def route():
            snapshot = owner.get("/api/projects/lake/production").json()
            assert not snapshot["unlinked_pending_replies"]
            pending = [f for order in snapshot["orders"] for f in order["pending_replies"]]
            return next(f["assigned_key_id"] for f in pending if f["review_id"] == keyless)

        assert route() is None
        # A default agent takes the keyless review alone.
        assert owner.put("/api/projects/lake/default-agent", json=dict(key_id=b)).status_code == 200
        assert inbox(first) == {by_first}
        assert inbox(second) == {keyless} and route() == b
        fb = second.get("/api/inbox?project=lake").json()["feedback"][0]["id"]
        assert first.post("/api/inbox/ack", json=dict(feedback_ids=[fb])).status_code == 200
        assert inbox(second) == {keyless}  # the non-default key can't mark it picked up
        assert second.post("/api/inbox/ack", json=dict(feedback_ids=[fb])).status_code == 200
        assert inbox(second) == set()
        # A checkout held without a key still keeps the review out of every agent's inbox.
        assert owner.put("/api/projects/lake/default-agent", json=dict(key_id=None)).status_code == 200
        held = review(owner, "Checked out in the browser")
        assert owner.post("/api/claims", json=dict(project_slug="lake", target_type="review", target_id=held,
                                                   assign_key_id=None)).status_code == 200
        assert held not in inbox(first) | inbox(second)
        print("keyless routing: ok")


if __name__ == "__main__":
    run()
