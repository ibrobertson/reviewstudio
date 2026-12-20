"""'Since your last visit' catch-up strip for a game (roadmap item 34).

Each signed-in person has one row per game in project_visits:
  seen_at  the last time they had the game open (refreshed on every call)
  since    where the current visit's catch-up starts

A call more than VISIT_GAP after seen_at starts a new visit: since moves up to the
old seen_at, so the strip shows what happened while they were away. Calls within a
visit keep the same since, so the strip stays put while they click around.
Dismissing the strip moves since to now.
"""
from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from auth import (
    accessible_project_slugs,
    can_decide,
    has_project_team_access,
    owns_project,
    permission_for_project,
    permission_for_review,
    require_authenticated,
    resolve_actor,
)
from db import get_conn, parse_utc, utc_now

router = APIRouter()

VISIT_GAP = timedelta(minutes=30)
LIST_LIMIT = 5


def _gap_passed(seen_at: str, now: datetime) -> bool:
    seen = parse_utc(seen_at)
    return seen is None or now - seen > VISIT_GAP


def _epoch(ts: str) -> int:
    dt = parse_utc(ts)
    return int(dt.timestamp()) if dt else int(time.time())


def _check_access(actor: Any, conn: Any, slug: str) -> None:
    if not conn.execute("SELECT 1 FROM projects WHERE slug = ?", (slug,)).fetchone():
        raise HTTPException(404, f"Project '{slug}' not found")
    if slug not in accessible_project_slugs(actor, conn):
        raise HTTPException(403, "You do not have access to this project")


def build_catchup(conn: Any, actor: Any, slug: str, since: str) -> dict[str, Any]:
    """What changed on this game after `since`, limited to what this person may see."""
    uid = actor.user_id
    is_owner = owns_project(actor, slug)
    is_team = has_project_team_access(actor, slug, "contributor")
    is_lead = is_owner or can_decide(permission_for_project(actor, slug))

    def visible(rows: list[Any]) -> list[Any]:
        return rows if is_owner else [r for r in rows if permission_for_review(actor, r) is not None]

    # New reviews still waiting for a reply
    review_rows = visible(conn.execute(
        """SELECT * FROM reviews WHERE project_slug = ? AND created_at > ?
           AND status IN ('needs_review', 'changes_requested') ORDER BY created_at DESC""",
        (slug, since),
    ).fetchall())
    new_reviews = [{"id": r["id"], "title": r["title"], "dept": r["dept"]} for r in review_rows]

    # Feedback, answers and redlines from other people on reviews this person can see
    fb_rows = visible(conn.execute(
        """SELECT r.*, f.author_name AS fb_author FROM feedback_entries f JOIN reviews r ON r.id = f.review_id
           WHERE r.project_slug = ? AND f.created_at > ?
           AND f.author_key_id IS NULL AND COALESCE(f.author_user_id, -1) != ?""",
        (slug, since, uid or -1),
    ).fetchall())
    feedback_authors = sorted({(r["fb_author"] or "").split(" (@")[0] for r in fb_rows} - {""})

    out: dict[str, Any] = {
        "new_reviews": {"count": len(new_reviews), "items": new_reviews[:LIST_LIMIT]},
        "feedback": {"count": len(fb_rows), "authors": feedback_authors[:LIST_LIMIT],
                     "review_id": fb_rows[0]["id"] if len(fb_rows) == 1 else ""},
        "finished": {"count": 0, "items": []},
        "handed_to_you": {"count": 0, "items": []},
        "failed_runs": {"count": 0},
        "new_tickets": {"count": 0},
    }
    if not is_team:
        return out

    # Agent work finished (checkouts completed, which includes merged work)
    done = conn.execute(
        """SELECT work_order, target_type, target_id, claimed_by_name, agent_name FROM claims
           WHERE project_slug = ? AND state = 'completed' AND closed_at > ? ORDER BY closed_at DESC""",
        (slug, since),
    ).fetchall()
    out["finished"] = {
        "count": len(done),
        "items": [{"label": d["work_order"] or d["target_id"], "by": d["agent_name"] or d["claimed_by_name"]}
                  for d in done[:LIST_LIMIT]],
    }

    # Checkouts someone handed to this person, still open
    handed = conn.execute(
        """SELECT id, work_order, target_type, target_id FROM claims
           WHERE project_slug = ? AND claimed_by_user_id = ? AND assigned_at > ?
           AND state IN ('active', 'in_review') ORDER BY assigned_at DESC""",
        (slug, uid, since),
    ).fetchall()
    out["handed_to_you"] = {
        "count": len(handed),
        "items": [{"label": h["work_order"] or h["target_id"],
                   "review_id": h["target_id"] if h["target_type"] == "review" else ""}
                  for h in handed[:LIST_LIMIT]],
    }

    # Agent runs that failed: the lead sees every listener on the game, others only their own
    since_epoch = _epoch(since)
    if is_lead:
        failed = conn.execute(
            "SELECT COUNT(*) FROM deliveries WHERE game = ? AND state = 'failed' AND updated > ?",
            (slug, since_epoch),
        ).fetchone()[0]
    else:
        failed = conn.execute(
            """SELECT COUNT(*) FROM deliveries d JOIN api_keys k ON k.id = d.key_id
               WHERE d.game = ? AND d.state = 'failed' AND d.updated > ? AND k.created_by = ?""",
            (slug, since_epoch, uid),
        ).fetchone()[0]
    out["failed_runs"] = {"count": int(failed)}

    out["new_tickets"] = {"count": int(conn.execute(
        """SELECT COUNT(*) FROM tickets WHERE project_slug = ? AND created_at > ?
           AND COALESCE(author_user_id, -1) != ?""",
        (slug, since, uid or -1),
    ).fetchone()[0])}
    return out


def _total(c: dict[str, Any]) -> int:
    return sum(int(v.get("count", 0)) for v in c.values() if isinstance(v, dict))


@router.get("/api/projects/{slug}/catchup")
def get_catchup(slug: str, request: Request) -> dict[str, Any]:
    with get_conn(immediate=True) as conn:
        actor = resolve_actor(request, conn)
        require_authenticated(actor)
        if actor.kind not in ("owner", "friend") or not actor.user_id or slug == "all":
            return {"enabled": False}
        _check_access(actor, conn, slug)
        now_s = utc_now()
        now = datetime.now(timezone.utc)
        row = conn.execute(
            "SELECT seen_at, since FROM project_visits WHERE user_id = ? AND project_slug = ?",
            (actor.user_id, slug),
        ).fetchone()
        if not row:
            # First visit: nothing to catch up on yet.
            conn.execute(
                "INSERT INTO project_visits (user_id, project_slug, seen_at, since) VALUES (?, ?, ?, ?)",
                (actor.user_id, slug, now_s, now_s),
            )
            return {"enabled": True, "since": now_s, "first_visit": True, "total": 0, "changes": {}}
        since = row["seen_at"] if _gap_passed(row["seen_at"], now) else row["since"]
        conn.execute(
            "UPDATE project_visits SET seen_at = ?, since = ? WHERE user_id = ? AND project_slug = ?",
            (now_s, since, actor.user_id, slug),
        )
        changes = build_catchup(conn, actor, slug, since)
        return {"enabled": True, "since": since, "first_visit": False, "total": _total(changes), "changes": changes}


@router.post("/api/projects/{slug}/catchup/dismiss")
def dismiss_catchup(slug: str, request: Request) -> dict[str, Any]:
    with get_conn(immediate=True) as conn:
        actor = resolve_actor(request, conn)
        require_authenticated(actor)
        if actor.kind not in ("owner", "friend") or not actor.user_id:
            raise HTTPException(403, "Only signed-in people have a catch-up strip")
        _check_access(actor, conn, slug)
        now_s = utc_now()
        conn.execute(
            """INSERT INTO project_visits (user_id, project_slug, seen_at, since) VALUES (?, ?, ?, ?)
               ON CONFLICT(user_id, project_slug) DO UPDATE SET seen_at = excluded.seen_at, since = excluded.since""",
            (actor.user_id, slug, now_s, now_s),
        )
        return {"ok": True, "since": now_s}
