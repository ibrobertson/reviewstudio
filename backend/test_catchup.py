"""Tests for the 'Since your last visit' strip (/api/projects/{slug}/catchup, roadmap item 34)."""
from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path

from fastapi.testclient import TestClient

from test_community import png_bytes
from test_multi_creator import make_client

PW = "amber-otter-lantern-42"
SLUG = "mend-river"


def login(app, username: str) -> TestClient:
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"username": username, "password": PW})
    assert r.status_code == 200, r.text
    return c


def upload(agent: TestClient, title: str) -> str:
    r = agent.post(
        "/api/reviews",
        data={"metadata": json.dumps({"project": "Mend River", "project_slug": SLUG, "title": title})},
        files=[("files", ("shot.png", png_bytes((80, 45)), "image/png"))],
    )
    assert r.status_code == 200, r.text
    return r.json()["review"]["id"]


def age_visits(db, hours: float = 2) -> None:
    """Pretend everyone last had the game open `hours` ago, and older items happened before that."""
    with db.get_conn() as conn:
        rows = conn.execute("SELECT user_id, seen_at FROM project_visits").fetchall()
        for r in rows:
            old = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - hours * 3600))
            conn.execute("UPDATE project_visits SET seen_at = ?, since = ? WHERE user_id = ?", (old, old, r["user_id"]))


def catchup(client: TestClient) -> dict:
    r = client.get(f"/api/projects/{SLUG}/catchup")
    assert r.status_code == 200, r.text
    return r.json()


def run_all_tests() -> None:
    with tempfile.TemporaryDirectory() as td:
        alice = make_client(Path(td))
        app = sys.modules["app"].app
        db = sys.modules["db"]

        r = alice.post("/api/auth/setup", json={"username": "alice", "password": PW})
        assert r.status_code == 200, r.text
        agent = TestClient(app, headers={"X-API-Key": r.json()["api_key"]})
        first_review = upload(agent, "Bank R1")
        with db.get_conn() as conn:  # uploaded well before anyone's first visit
            conn.execute("UPDATE reviews SET created_at = '2026-01-01T00:00:00Z' WHERE id = ?", (first_review,))

        ids = {}
        for name in ("bob", "dave"):
            r = alice.post("/api/admin/users", json={"username": name, "password": PW})
            assert r.status_code == 200, r.text
            ids[name] = r.json()["user"]["id"] if "user" in r.json() else r.json()["id"]
        r = alice.post(
            f"/api/admin/users/{ids['bob']}/grants",
            json={"scope_type": "project", "project_slug": SLUG, "scope_value": SLUG, "permission": "commenter"},
        )
        assert r.status_code == 200, r.text
        bob, dave = login(app, "bob"), login(app, "dave")

        # Agents, share links and people without access get nothing.
        assert agent.get(f"/api/projects/{SLUG}/catchup").json() == {"enabled": False}
        assert dave.get(f"/api/projects/{SLUG}/catchup").status_code == 403
        assert alice.get("/api/projects/no-such-game/catchup").status_code == 404

        # First visit: nothing to catch up on.
        c = catchup(alice)
        assert c["enabled"] and c["first_visit"] and c["total"] == 0, c
        assert catchup(bob)["first_visit"]

        # Time passes; while they're away the agent uploads, Bob comments, a run fails.
        age_visits(db)
        second_review = upload(agent, "Bank R2")
        answered = upload(agent, "Bank R3")
        r = alice.post(
            f"/api/reviews/{answered}/feedback",
            json={"decision": "changes_requested", "general_comment": "Lower it"},
        )
        assert r.status_code == 200, r.text
        r = bob.post(f"/api/reviews/{first_review}/feedback", json={"general_comment": "Bank lip too high"})
        assert r.status_code == 200, r.text
        with db.get_conn() as conn:
            key_id = conn.execute("SELECT id FROM api_keys LIMIT 1").fetchone()["id"]
            conn.execute("INSERT INTO listeners (game, key_id) VALUES (?, ?)", (SLUG, key_id))
            conn.execute(
                "INSERT INTO deliveries (game, key_id, state, updated) VALUES (?, ?, 'failed', ?)",
                (SLUG, key_id, int(time.time())),
            )

        c = catchup(alice)
        assert not c["first_visit"], c
        ch = c["changes"]
        assert ch["new_reviews"]["count"] == 1 and ch["new_reviews"]["items"][0]["id"] == second_review, ch
        assert ch["feedback"]["count"] == 1 and ch["feedback"]["authors"] == ["bob"], ch
        assert ch["feedback"]["review_id"] == first_review, ch
        assert ch["failed_runs"]["count"] == 1, ch
        assert c["total"] == 3, c

        # Moving around within the same visit keeps the same strip.
        again = catchup(alice)
        assert again["since"] == c["since"] and again["total"] == 3, again

        # Bob sees the unanswered review and Alice's feedback on the other round.
        # His own comment and the team's agent runs stay out of his catch-up.
        cb = catchup(bob)["changes"]
        assert cb["new_reviews"]["count"] == 1 and cb["new_reviews"]["items"][0]["id"] == second_review, cb
        assert cb["feedback"] == {"count": 1, "authors": ["alice"], "review_id": answered}, cb
        assert cb["failed_runs"]["count"] == 0 and cb["finished"]["count"] == 0, cb

        # Dismissing clears it, and it stays clear for the rest of the visit.
        r = alice.post(f"/api/projects/{SLUG}/catchup/dismiss")
        assert r.status_code == 200, r.text
        assert catchup(alice)["total"] == 0
        assert dave.post(f"/api/projects/{SLUG}/catchup/dismiss").status_code == 403

        # A completed checkout and a handoff show on the next visit.
        age_visits(db)
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        with db.get_conn() as conn:
            conn.execute(
                """INSERT INTO claims (project_slug, target_type, target_id, work_order, claimed_by_user_id,
                   claimed_by_name, agent_name, state, claimed_at, heartbeat_at, expires_at, closed_at)
                   VALUES (?, 'work_order', 'WO-7', 'WO-7', 1, 'alice', 'artist', 'completed', ?, ?, ?, ?)""",
                (SLUG, now, now, now, now),
            )
            conn.execute(
                """INSERT INTO claims (project_slug, target_type, target_id, work_order, claimed_by_user_id,
                   claimed_by_name, state, claimed_at, heartbeat_at, expires_at, assigned_at)
                   VALUES (?, 'review', ?, 'WO-8', 1, 'alice', 'active', ?, ?, ?, ?)""",
                (SLUG, second_review, now, now, "2999-01-01T00:00:00Z", now),
            )
        ch = catchup(alice)["changes"]
        assert ch["finished"]["count"] == 1 and ch["finished"]["items"][0] == {"label": "WO-7", "by": "artist"}, ch
        assert ch["handed_to_you"]["count"] == 1, ch
        assert ch["handed_to_you"]["items"][0] == {"label": "WO-8", "review_id": second_review}, ch

    print("test_catchup: all passed")


if __name__ == "__main__":
    run_all_tests()
