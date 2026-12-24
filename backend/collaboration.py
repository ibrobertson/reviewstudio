"""Feedback discussions, review requests, and opt-in voting on game ideas."""
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

import activity_log
import auth
import db
import events
import notifications
import replies
from review_activity import Reaction, person, review_access

router = APIRouter()


def _counts(conn, kind, ids, uid):
    table = "feedback_reactions" if kind == "feedback" else "reply_reactions"
    out = {}
    for batch in db.in_chunks(ids):
        marks = ",".join("?" for _ in batch)
        for r in conn.execute(f"""SELECT item_id, emoji, count(*) AS total, max(user_id=?) AS mine
                FROM {table} WHERE item_id IN ({marks}) GROUP BY item_id,emoji ORDER BY min(rowid)""",
                              (uid, *batch)):
            out.setdefault(r["item_id"], []).append(dict(emoji=r["emoji"], count=r["total"], mine=bool(r["mine"])))
    return out


def annotate_discussion(conn, actor, feedback, *groups):
    """Batch-load reactions only for items already visible in the response."""
    if actor.kind not in ("owner", "friend"):
        return
    items = [reply for group in groups for thread in group.values() for reply in thread]
    for kind, entries in (("feedback", feedback), ("reply", items)):
        counts = _counts(conn, kind, [e["id"] for e in entries], actor.user_id)
        for entry in entries:
            entry["reactions"] = counts.get(entry["id"], [])


@router.put("/api/discussion/{kind}/{item_id}/reaction")
def react(kind: Literal["feedback", "reply"], item_id: int, body: Reaction, request: Request):
    with db.get_conn(immediate=True) as conn:
        actor = person(conn, request)
        if kind == "reply":
            row = conn.execute("SELECT target_type,target_id FROM replies WHERE id=?", (item_id,)).fetchone()
            if not row:
                raise HTTPException(404, "Reply not found")
            target = replies._load_target(conn, row["target_type"], row["target_id"])
            table = "reply_reactions"
        else:
            target = replies._load_target(conn, "feedback", str(item_id))
            table = "feedback_reactions"
        if not replies.can_read(actor, target, conn):
            raise HTTPException(404, "Discussion not found")
        if not replies.can_write(actor, target, conn):
            raise HTTPException(403, "Comment access is required to react.")
        if body.emoji is None:
            conn.execute(f"DELETE FROM {table} WHERE item_id=? AND user_id=?", (item_id, actor.user_id))
        else:
            conn.execute(f"""INSERT INTO {table}(item_id,user_id,emoji) VALUES (?,?,?)
                             ON CONFLICT(item_id,user_id) DO UPDATE SET emoji=excluded.emoji""",
                         (item_id, actor.user_id, body.emoji))
        return {"reactions": _counts(conn, kind, [item_id], actor.user_id).get(item_id, [])}


def _eligible(conn, user, review):
    return user and user["active"] and auth.can_comment(auth.permission_for_review(
        auth.build_user_actor(conn, user), review))


def remove_ineligible_requests(conn, uid, project):
    """A revoked request must not reappear when access is restored later."""
    user = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    rows = conn.execute("""SELECT r.* FROM reviews r JOIN review_requests rr ON r.id=rr.review_id
                           WHERE rr.user_id=? AND r.project_slug=?""", (uid, project)).fetchall()
    for review in rows:
        if not _eligible(conn, user, review):
            conn.execute("DELETE FROM review_requests WHERE review_id=?", (review["id"],))


def requested_reviewers(conn, actor, reviews):
    if actor.kind not in ("owner", "friend"):
        return {}
    by_id = {row["id"]: row for row in reviews}
    result = {}
    for batch in db.in_chunks(by_id):
        marks = ",".join("?" for _ in batch)
        for user in conn.execute(f"""SELECT rr.review_id, u.* FROM review_requests rr JOIN users u ON u.id=rr.user_id
                                     WHERE rr.review_id IN ({marks}) AND u.active""", batch):
            if _eligible(conn, user, by_id[user["review_id"]]):
                result[user["review_id"]] = user["username"]
    return result


def _request_info(conn, actor, review, perm):
    current = requested_reviewers(conn, actor, [review]).get(review["id"])
    candidates = None
    if auth.can_decide(perm):
        candidates = []
        for uid in auth.review_audience_user_ids(conn, review):
            user = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
            if _eligible(conn, user, review):
                candidates.append(dict(id=uid, username=user["username"], display_name=user["display_name"]))
        candidates.sort(key=lambda u: u["username"].casefold())
    return {"waiting_on": current, "candidates": candidates}


@router.get("/api/reviews/{review_id}/reviewer")
def reviewer(review_id: str, request: Request, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    with db.get_conn() as conn:
        return _request_info(conn, *review_access(conn, request, review_id))


class Reviewer(BaseModel):
    user_id: int | None = Field(gt=0)


@router.put("/api/reviews/{review_id}/reviewer")
def assign_reviewer(review_id: str, body: Reviewer, request: Request):
    with db.get_conn(immediate=True) as conn:
        actor, review, perm = review_access(conn, request, review_id)
        if not auth.can_decide(perm):
            raise HTTPException(403, "Only a lead or owner can request a reviewer.")
        info = _request_info(conn, actor, review, perm)
        selected = next((u for u in info["candidates"] if u["id"] == body.user_id), None)
        if body.user_id and not selected:
            raise HTTPException(422, "Choose someone with comment access to this review.")
        previous = conn.execute("SELECT user_id FROM review_requests WHERE review_id=?", (review_id,)).fetchone()
        if (previous[0] if previous else None) == body.user_id:
            return info
        project = review["project_slug"]
        conn.execute("DELETE FROM review_requests WHERE review_id=?", (review_id,))
        notified = set()
        if selected:
            conn.execute("INSERT INTO review_requests(review_id,user_id,requested_by,requested_at) VALUES (?,?,?,?)",
                         (review_id, body.user_id, actor.user_id, db.utc_now()))
            notified = notifications.notify(
                conn, [body.user_id], "review_request", title=f"Review requested by @{actor.username}",
                body=notifications.preview(review["title"]), actor_user_id=actor.user_id,
                actor_name=actor.display_name, project_slug=project, review_id=review_id,
                target_type="review", target_id=review_id)
        info["waiting_on"] = selected["username"] if selected else None
        action = "Requested review from @" + selected["username"] if selected else "Cleared review request"
        activity_log.record(conn, actor, project, "reviews", action, review_id)
    notifications.push(notified)
    events.broadcast_event("review_request_changed", {"project_slug": project})
    return info


# Ordinary tickets retain their existing ACL. A publication exposes only a frozen
# title and vote totals to signed-in people with game-wide comment access.
def _ideas(conn, actor, project="", ticket_id=""):
    clauses, params = ["t.type='idea'"], [actor.user_id]
    if project and project != "all":
        clauses.append("t.project_slug=?")
        params.append(project)
    if ticket_id:
        clauses.append("t.id=?")
        params.append(ticket_id)
    rows = conn.execute("""SELECT t.id,t.project_slug,t.title,t.area,t.author_user_id,t.author_role,t.created_at,
            p.title AS shared_title, (SELECT count(*) FROM idea_votes v WHERE v.ticket_id=t.id) AS votes,
            EXISTS(SELECT 1 FROM idea_votes v WHERE v.ticket_id=t.id AND v.user_id=?) AS mine
            FROM tickets t LEFT JOIN idea_publications p ON p.ticket_id=t.id WHERE """ +
            " AND ".join(clauses) + " ORDER BY t.created_at DESC,t.rowid DESC", params)
    for row in rows:
        slug = row["project_slug"]
        game = auth.can_comment(auth.permission_for_project(actor, slug))
        shared = row["shared_title"] is not None
        author = row["author_user_id"] == actor.user_id and row["author_role"] != "agent"
        team = auth.can_contribute(auth.permission_for_dept(actor, slug, row["area"]))
        authored = author and auth.can_comment(auth.permission_for_dept(actor, slug, row["area"]))
        if not ((game and shared) or authored or team):
            continue
        yield dict(id=row["id"], project=slug, title=row["shared_title"] if shared else row["title"],
                   votes=row["votes"], mine=bool(row["mine"]), shared=shared,
                   can_publish=bool(author and game), can_withdraw=bool(author or auth.owns_project(actor, slug)))


@router.get("/api/ideas")
def ideas(request: Request, response: Response, project: str = "all"):
    response.headers["Cache-Control"] = "private, no-store"
    with db.get_conn() as conn:
        actor = person(conn, request)
        return {"ideas": list(_ideas(conn, actor, project))}


class Vote(BaseModel):
    voted: bool


@router.put("/api/ideas/{ticket_id}/vote")
def vote(ticket_id: str, body: Vote, request: Request):
    with db.get_conn(immediate=True) as conn:
        actor = person(conn, request)
        if not next(_ideas(conn, actor, ticket_id=ticket_id), None):
            raise HTTPException(404, "Idea not found")
        if body.voted:
            conn.execute("INSERT OR IGNORE INTO idea_votes(ticket_id,user_id) VALUES (?,?)", (ticket_id,actor.user_id))
        else:
            conn.execute("DELETE FROM idea_votes WHERE ticket_id=? AND user_id=?", (ticket_id,actor.user_id))
        return next(_ideas(conn, actor, ticket_id=ticket_id))


class Publication(BaseModel):
    shared: bool
    title: str = ""


@router.put("/api/ideas/{ticket_id}/publication")
def publish(ticket_id: str, body: Publication, request: Request):
    with db.get_conn(immediate=True) as conn:
        actor = person(conn, request)
        item = next(_ideas(conn, actor, ticket_id=ticket_id), None)
        if not item:
            raise HTTPException(404, "Idea not found")
        if not (item["can_publish"] if body.shared else item["can_withdraw"]):
            raise HTTPException(403, "You cannot change sharing for this idea.")
        if body.shared != item["shared"]:
            if body.shared:
                if body.title != item["title"]:
                    raise HTTPException(409, "The title changed. Refresh before sharing it.")
                conn.execute("INSERT INTO idea_publications(ticket_id,title,created_at) VALUES (?,?,?)",
                             (ticket_id, item["title"], db.utc_now()))
            else:
                conn.execute("DELETE FROM idea_publications WHERE ticket_id=?", (ticket_id,))
            activity_log.record(conn, actor, item["project"], "sharing",
                                "Shared idea for voting" if body.shared else "Withdrew idea", ticket_id)
        return next(_ideas(conn, actor, ticket_id=ticket_id))
