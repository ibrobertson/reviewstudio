"""Personal activity and optional review engagement for signed-in people."""
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

import auth
import community
import db
import replies

router = APIRouter()


def person(conn, request):
    actor = auth.resolve_actor(request, conn)
    auth.require_authenticated(actor)
    if actor.kind not in ("owner", "friend") or not actor.user_id:
        raise HTTPException(403, "Sign in with a personal account.")
    return actor


def review_access(conn, request, review_id):
    actor = person(conn, request)
    row = conn.execute("SELECT * FROM reviews WHERE id=?", (review_id,)).fetchone()
    perm = auth.permission_for_review(actor, row) if row else None
    if not perm:
        raise HTTPException(404, "Review not found")
    return actor, row, perm


def reactions(conn, review_id, uid):
    return [dict(emoji=r[0], count=r[1], mine=bool(r[2])) for r in conn.execute(
        """SELECT emoji, count(*), max(user_id=?) FROM review_reactions
           WHERE review_id=? GROUP BY emoji ORDER BY min(rowid)""", (uid, review_id))]


@router.post("/api/reviews/{review_id}/opened")
def opened(review_id: str, request: Request):
    # An explicit visible review open, never a GET, prefetch or agent read.
    with db.get_conn(immediate=True) as conn:
        actor, review, perm = review_access(conn, request, review_id)
        uid = actor.user_id
        owner = auth.project_owner_id(conn, review["project_slug"])
        seen = None
        if owner == uid:
            audience = auth.review_audience_user_ids(conn, review)
            rows = conn.execute(
                """SELECT u.id, u.display_name, u.username, v.first_seen FROM review_views v
                   JOIN users u ON u.id=v.user_id WHERE v.review_id=? AND u.active AND u.show_review_views
                   ORDER BY v.first_seen, u.id""", (review_id,))
            seen = [dict(display_name=r["display_name"], username=r["username"], first_seen=r["first_seen"])
                    for r in rows if r["id"] != owner and r["id"] in audience]
        elif owner is not None:
            conn.execute("""INSERT OR IGNORE INTO review_views(review_id,user_id,first_seen)
                            SELECT ?,id,? FROM users WHERE id=? AND show_review_views""",
                         (review_id, db.utc_now(), uid))
        return {"seen_by": seen, "can_react": auth.can_comment(perm),
                "reactions": reactions(conn, review_id, uid)}


class Reaction(BaseModel):
    emoji: community.ReactionEmoji | None


@router.put("/api/reviews/{review_id}/reaction")
def react(review_id: str, body: Reaction, request: Request):
    with db.get_conn(immediate=True) as conn:
        actor, _, perm = review_access(conn, request, review_id)
        if not auth.can_comment(perm):
            raise HTTPException(403, "Comment access is required to react.")
        if body.emoji is None:
            conn.execute("DELETE FROM review_reactions WHERE review_id=? AND user_id=?", (review_id, actor.user_id))
        else:
            conn.execute("""INSERT INTO review_reactions(review_id,user_id,emoji) VALUES (?,?,?)
                            ON CONFLICT(review_id,user_id) DO UPDATE SET emoji=excluded.emoji""",
                         (review_id, actor.user_id, body.emoji))
        return {"reactions": reactions(conn, review_id, actor.user_id)}


# Only the signed-in person's contributions. Recheck the current parent and grants
# below, including replies to deleted or formerly accessible items.
_ACTIVITY = """
SELECT 'feedback' AS kind, rowid AS seq, created_at, 'feedback' AS target, cast(id AS TEXT) AS item,
       '' AS title, substr(coalesce(nullif(general_comment,''),decision),1,300) AS excerpt
FROM feedback_entries WHERE author_user_id=:uid AND author_key_id IS NULL AND author_role!='agent'
UNION ALL
SELECT 'redline', rowid, created_at, 'redline', cast(id AS TEXT), '',
       substr(coalesce(nullif(overall_comment,''),media_filename),1,300)
FROM redlines WHERE author_user_id=:uid AND author_role!='agent'
UNION ALL
SELECT 'ticket', rowid, created_at, 'ticket', id, '', substr(details,1,300)
FROM tickets WHERE author_user_id=:uid AND author_key_id IS NULL AND author_role!='agent'
UNION ALL
SELECT 'reply', rowid, created_at, target_type, target_id, '', substr(body,1,300)
FROM replies WHERE author_user_id=:uid AND author_role!='agent'
UNION ALL
SELECT 'post', rowid, created_at, 'hub', id, title, substr(body,1,300)
FROM community_posts WHERE author_user_id=:uid AND via_agent=''
UNION ALL
SELECT 'comment', c.id, c.created_at, 'hub', p.id, p.title, substr(c.body,1,300)
FROM community_comments c JOIN community_posts p ON p.id=c.post_id WHERE c.author_user_id=:uid
"""


@router.get("/api/me/activity")
def my_activity(request: Request, response: Response, before: str = "",
                kind: Literal["", "feedback", "redline", "ticket", "reply", "post", "comment"] = ""):
    response.headers["Cache-Control"] = "private, no-store"
    with db.get_conn() as conn:
        actor = person(conn, request)
        community.require_member(actor)
        args = {"uid": actor.user_id, "kind": kind}
        sql = f"SELECT * FROM ({_ACTIVITY}) WHERE (:kind='' OR kind=:kind)"
        if before:
            parts = before.split("|")
            if len(parts) != 3 or len(before) > 80 or not parts[2].isdecimal() or len(parts[2]) > 18:
                raise HTTPException(400, "Invalid activity cursor")
            args.update(stamp=parts[0], category=parts[1], seq=int(parts[2]))
            sql += " AND (created_at,kind,seq)<(:stamp,:category,:seq)"
        rows = conn.execute(sql + " ORDER BY created_at DESC,kind DESC,seq DESC", args)
        items, cursor = [], ""
        for row in rows:
            target, item = row["target"], row["item"]
            entry = dict(kind=row["kind"], created_at=row["created_at"], excerpt=row["excerpt"])
            if target == "hub":
                entry.update(post_id=item, title=row["title"])
                if row["kind"] == "comment":
                    entry["comment_id"] = row["seq"]
            else:
                try:
                    parent = replies._load_target(conn, target, item)
                except HTTPException as exc:
                    if exc.status_code == 404:
                        continue
                    raise
                if not replies.can_read(actor, parent, conn):
                    continue
                entry.update(project=parent["project_slug"], title=parent["title"])
                if target == "ticket":
                    entry["ticket_id"] = item
                else:
                    entry["review_id"] = parent["review_id"]
                    if target == "feedback":
                        entry["feedback_id"] = item
            if len(items) == 30:
                return {"items": items, "next": cursor}
            items.append(entry)
            cursor = f"{row['created_at']}|{row['kind']}|{row['seq']}"
        return {"items": items, "next": ""}
