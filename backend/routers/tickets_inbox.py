"""Decisions, tickets CRUD & attachments, and agent inbox/ack routes."""
from __future__ import annotations

import activity_log
import collaboration

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

from auth import (
    Actor,
    build_user_actor,
    project_team_user_ids,
    accessible_project_slugs,
    can_comment,
    can_contribute,
    can_create_project,
    can_decide,
    has_project_team_access,
    max_project_role,
    owns_project,
    permission_for_dept,
    permission_for_project,
    permission_for_review,
    project_owner_id,
    require_authenticated,
    resolve_actor,
    team_project_slugs,
)
import claims
from auth import answer_author
import db
from db import ensure_project, get_conn, utc_now
from deps import check_project_slug_allowed, ticket_team_allowed
from events import broadcast_event
from media_utils import save_data_url_image
import notifications
import replies
from schemas import DecisionAnswerIn, InboxAckIn, TicketCreate, TicketUpdate
from security import safe_resolve_under
from serializers import (
    render_answers_markdown,
    render_ticket_markdown,
    render_video_comments_markdown,
    safe_filename,
    serialize_decision,
    serialize_feedback,
    serialize_redline,
    serialize_ticket,
    slugify,
)
from storage import FILE_SECURITY_HEADERS, check_data_url_quota, default_quota_for_actor

router = APIRouter()

@router.post("/api/decisions/{decision_id}/answer")
def answer_decision(decision_id: int, body: DecisionAnswerIn, request: Request) -> dict[str, Any]:
    with get_conn() as conn:
        actor = resolve_actor(request, conn)
        require_authenticated(actor)
        row = conn.execute("SELECT * FROM decisions WHERE id = ?", (decision_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Decision not found")
        allowed = owns_project(actor, row["project_slug"]) or can_decide(permission_for_project(actor, row["project_slug"]))
        if not allowed and row["review_id"]:
            rev = conn.execute("SELECT * FROM reviews WHERE id = ? AND project_slug = ?", (row["review_id"], row["project_slug"])).fetchone()
            allowed = bool(rev and can_decide(permission_for_review(actor, rev)))
        if not allowed:
            raise HTTPException(403, f"Project lead or owner permission required for '{row['project_slug']}'")
        now = utc_now()
        if body.resolve:
            new_status = "resolved"
            ans = body.answer or row["answer"] or "Resolved"
        elif body.pow_wow:
            new_status = "pow_wow"
            ans = "POW WOW"
        else:
            new_status = "answered"
            ans = body.answer.strip()
        conn.execute(
            """UPDATE decisions
               SET status = ?, answer = ?, comment = ?, collected_at = NULL, collected_by = '', updated_at = ?,
                   answered_by_name=?, answered_by_user_id=?, answered_by_key_id=?, answered_at=?
               WHERE id = ?""",
            (new_status, ans, body.comment.strip(), now, answer_author(actor), actor.user_id, actor.api_key_id, now, decision_id),
        )
        updated = conn.execute("SELECT * FROM decisions WHERE id = ?", (decision_id,)).fetchone()
        owner_uid = project_owner_id(conn, row["project_slug"])
    broadcast_event(
        "decision_answered",
        {"project_slug": row["project_slug"], "decision_id": decision_id},
        owner_user_id=owner_uid,
    )
    return {"decision": serialize_decision(updated)}



@router.get("/api/tickets")
def list_tickets(request: Request, project: str = Query("all"), status: str = Query("")) -> dict[str, Any]:
    with get_conn() as conn:
        actor = resolve_actor(request, conn)
        require_authenticated(actor)
        team_slugs = sorted(team_project_slugs(actor, "contributor")) if actor.kind != "setup_open" else [
            r["slug"] for r in conn.execute("SELECT slug FROM projects").fetchall()
        ]
        clauses: list[str] = []
        params: list[Any] = []
        accessible = accessible_project_slugs(actor, conn) if actor.kind != "setup_open" else None
        if project and project != "all":
            if has_project_team_access(actor, project, "contributor") or actor.kind == "setup_open":
                clauses.append("project_slug = ?")
                params.append(project)
            elif accessible is not None and project in accessible:
                if actor.user_id is None:
                    return {"tickets": []}
                clauses.append("project_slug = ? AND author_user_id = ?")
                params.extend([project, actor.user_id])
            else:
                raise HTTPException(403, "You do not have access to this project")
        else:
            acc_slugs = sorted(accessible) if accessible is not None else []
            if team_slugs and actor.user_id is not None and acc_slugs:
                ph = ",".join("?" for _ in team_slugs)
                aph = ",".join("?" for _ in acc_slugs)
                clauses.append(f"(project_slug IN ({ph}) OR (author_user_id = ? AND project_slug IN ({aph})))")
                params.extend(team_slugs)
                params.append(actor.user_id)
                params.extend(acc_slugs)
            elif team_slugs:
                ph = ",".join("?" for _ in team_slugs)
                clauses.append(f"project_slug IN ({ph})")
                params.extend(team_slugs)
            elif actor.user_id is not None and acc_slugs:
                aph = ",".join("?" for _ in acc_slugs)
                clauses.append(f"author_user_id = ? AND project_slug IN ({aph})")
                params.append(actor.user_id)
                params.extend(acc_slugs)
            else:
                return {"tickets": []}
        if status:
            clauses.append("status = ?")
            params.append(status)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = conn.execute(f"SELECT * FROM tickets {where} ORDER BY created_at DESC", params).fetchall()
        # Filter dept-scoped team members so they see their own dept/unsure tickets + own authored tickets
        if actor.kind != "setup_open":
            rows = [
                r for r in rows
                if ticket_team_allowed(actor, r["project_slug"], r["area"] or "", "contributor")
                or (actor.user_id is not None and dict(r).get("author_user_id") == actor.user_id and (accessible is None or r["project_slug"] in accessible))
            ]
        tk_replies = replies.replies_for(conn, "ticket", [r["id"] for r in rows])
        collaboration.annotate_discussion(conn, actor, [], tk_replies)
        out = []
        for r in rows:
            out.append({
                **serialize_ticket(r),
                **claims.ticket_assignment(conn, actor, r),
                "replies": tk_replies.get(str(r["id"]), []),
            })
        return {"tickets": out}


@router.post("/api/tickets")
def create_ticket(body: TicketCreate, request: Request) -> dict[str, Any]:
    slug = slugify(body.project_slug)
    request.state.game = slug
    check_project_slug_allowed(slug)
    now = utc_now()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    tid = f"T-{stamp}"
    att_path: Path | None = None
    with get_conn(immediate=True) as conn:
        actor = resolve_actor(request, conn)
        require_authenticated(actor)
        existing_proj = conn.execute("SELECT * FROM projects WHERE slug = ?", (slug,)).fetchone()
        if actor.kind == "agent" and (not existing_proj or not has_project_team_access(actor, slug, "contributor")):
            raise HTTPException(403, "Only producers on this game can report outside-department issues.")
        if not existing_proj:
            if not can_create_project(actor, slug):
                raise HTTPException(404, f"Project '{slug}' not found")
            existing_proj = ensure_project(
                conn,
                slug,
                owner_user_id=actor.user_id,
                storage_quota_mb=default_quota_for_actor(actor),
            )
        # Validate review_id belongs to this project if provided
        rev_for_ticket = None
        if body.review_id:
            rev_for_ticket = conn.execute(
                "SELECT * FROM reviews WHERE id = ? AND project_slug = ?",
                (body.review_id, slug),
            ).fetchone()
            if not rev_for_ticket:
                raise HTTPException(404, f"Review '{body.review_id}' not found in '{slug}'")
        # Determine permission: specific dept role (or project role for 'unsure'), else linked review
        area = (body.area or "").strip().lower()
        if area and area != "unsure":
            perm = permission_for_dept(actor, slug, area)
        else:
            perm = permission_for_project(actor, slug) or max_project_role(actor, slug)
        if perm is None and rev_for_ticket is not None:
            perm = permission_for_review(actor, rev_for_ticket)
        # Producers may report across departments without acquiring work or authoring rights.
        report = actor.kind == "agent"
        if not can_comment(perm) and not report:
            raise HTTPException(403, "Commenter or team permission required to submit ideas/tickets")
        if report and rev_for_ticket and not permission_for_review(actor, rev_for_ticket):
            raise HTTPException(403, "Only attach reviews you can access. Describe the issue in the ticket instead.")
        details = body.details.strip()
        if report:
            departments = json.loads(existing_proj["departments_json"] or "[]") or db.DEFAULT_DEPARTMENTS
            if area in ("", "unsure") or area not in {d["id"] for d in departments if isinstance(d, dict) and "id" in d}:
                raise HTTPException(422, "Choose the specific game department that needs to investigate.")
            if can_contribute(permission_for_dept(actor, slug, area)):
                raise HTTPException(403, "You can work in this department. Use the existing work order or "
                                    "the normal work order process instead of filing a ticket.")
            if not body.title.strip() or not details:
                raise HTTPException(422, "Describe the issue and its impact for the human reviewer.")
            details = ("I can’t do this work with my department access. Please review the issue and "
                       "assign it to someone with access.\n\n" + details)
            # BEGIN IMMEDIATE serializes retries, including simultaneous reports by the same producer.
            duplicate = conn.execute("""SELECT * FROM tickets WHERE project_slug=? AND author_key_id=?
                AND area=? AND title=? COLLATE NOCASE AND details=? AND review_id=? AND status!='filed'
                ORDER BY created_at DESC LIMIT 1""",
                (slug, actor.api_key_id, area, body.title.strip(), details, body.review_id)).fetchone()
            if duplicate:
                return {"ticket": serialize_ticket(duplicate), "replayed": True}
        is_advisory = report or not can_decide(perm)
        if actor.kind == "agent":
            author_name = f"{answer_author(actor)} · @{actor.username}"
            author_role = "agent"
        elif actor.user_id is not None:
            author_name = f"{actor.display_name} (@{actor.username})"
            author_role = "friend" if is_advisory else perm
        else:
            author_name = body.author_name.strip() or actor.share_label or "Guest"
            author_role = "guest"

        check_data_url_quota(conn, slug, body.attachment_data_url)

        k = 2
        while conn.execute("SELECT 1 FROM tickets WHERE id = ?", (tid,)).fetchone():
            tid = f"T-{stamp}-{k}"
            k += 1
        att_rel = ""
        try:
            if body.attachment_data_url:
                att_path = db.TICKETS_DIR / slug / f"{tid}.png"
                try:
                    save_data_url_image(body.attachment_data_url, att_path)
                except Exception as exc:
                    raise HTTPException(400, f"Invalid attachment image data: {exc}") from exc
                att_rel = str(att_path.relative_to(db.DATA_DIR))
            conn.execute(
                """INSERT INTO tickets
                   (id, project_slug, title, type, area, priority, milestone, details, review_id, media_filename, attachment_path,
                    status, author_name, author_user_id, author_key_id, author_role, advisory, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'inbox', ?, ?, ?, ?, ?, ?)""",
                (
                    tid,
                    slug,
                    body.title.strip(),
                    body.type,
                    area or "unsure",
                    body.priority,
                    body.milestone,
                    details,
                    body.review_id,
                    body.media_filename,
                    att_rel,
                    author_name,
                    actor.user_id,
                    actor.api_key_id,
                    author_role,
                    1 if is_advisory else 0,
                    now,
                ),
            )
        except Exception:
            if att_path is not None:
                att_path.unlink(missing_ok=True)
            raise
        row = conn.execute("SELECT * FROM tickets WHERE id = ?", (tid,)).fetchone()
        owner_uid = existing_proj["owner_user_id"]
        notified = (
            notifications.notify(
                conn,
                [owner_uid],
                "friend_activity",
                title=(f"Human review requested: {body.title.strip()}" if report else
                       f"{author_name} suggested an idea: “{body.title.strip()}”"),
                body=notifications.preview(details),
                actor_user_id=actor.user_id,
                actor_name=author_name,
                project_slug=slug,
                review_id=body.review_id,
                target_type="ticket",
                target_id=tid,
            )
            if is_advisory
            else set()
        )
    broadcast_event(
        "ticket_created",
        {"project_slug": slug, "ticket_id": tid, "advisory": is_advisory},
        owner_user_id=owner_uid,
    )
    notifications.push(notified)
    return {"ticket": serialize_ticket(row)}


class TicketAssignment(BaseModel):
    user_id: int
    key_id: int | None = None


def assignment_context(conn, ticket_id, request):
    actor = resolve_actor(request, conn)
    require_authenticated(actor)
    ticket = conn.execute("SELECT * FROM tickets WHERE id=?", (ticket_id,)).fetchone()
    if not ticket:
        raise HTTPException(404, "Ticket not found")
    project = ticket["project_slug"]
    if not claims.can_assign_ticket(actor, project, claims.checkout_departments(ticket["area"])):
        raise HTTPException(403, claims.TICKET_ASSIGNMENT_REQUIRED)
    if ticket["status"] == "filed" or claims.active_claim_for_ticket(conn, project, ticket_id):
        raise HTTPException(409, "Ticket is filed or already assigned. Refresh Tickets & Ideas.")
    scope = claims.claim_departments(conn, dict(project_slug=project, target_id=ticket_id, target_type="ticket",
                                               work_order="", submitted_review="", dept=ticket["area"]))
    if not claims.can_assign_ticket(actor, project, scope):
        raise HTTPException(403, "A lead for all linked departments or the game owner must assign this ticket.")
    return actor, ticket, scope


@router.get("/api/tickets/{ticket_id}/assignees")
def ticket_assignees(ticket_id: str, request: Request):
    with get_conn() as conn:
        _, ticket, scope = assignment_context(conn, ticket_id, request)
        project = ticket["project_slug"]
        people = []
        for uid in sorted(project_team_user_ids(conn, project, ticket["area"])):
            user = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
            if not claims.can_checkout(build_user_actor(conn, user), project, scope):
                continue
            name = user["display_name"] or user["username"]
            people.append(dict(user_id=uid, key_id=None, label=f"{name} · Human only"))
            for key in conn.execute("""SELECT id,name FROM api_keys WHERE created_by=? AND revoked=0
                    AND (COALESCE(project_slug,'')='' OR project_slug=?)
                    AND (COALESCE(expires_at,'')='' OR expires_at>?)""", (uid, project, utc_now())):
                people.append(dict(user_id=uid, key_id=key["id"], label=f"{name} · {key['name']} #{key['id']}"))
        return {"people": people}


@router.post("/api/tickets/{ticket_id}/assign")
def assign_ticket(ticket_id: str, body: TicketAssignment, request: Request):
    with get_conn(immediate=True) as conn:
        actor, ticket, scope = assignment_context(conn, ticket_id, request)
        project = ticket["project_slug"]
        user = conn.execute("SELECT * FROM users WHERE id=? AND active=1", (body.user_id,)).fetchone()
        if not user:
            raise HTTPException(404, "Choose an active team member.")
        recipient = build_user_actor(conn, user)
        claims.require_checkout_access(conn, recipient, project, scope, ticket_id, transfer=True)
        claim = claims.insert_claim(conn, recipient, claims.ClaimCreateIn(
            project_slug=project, target_type="ticket", target_id=ticket_id, assign_key_id=body.key_id,
            note=f"Assigned by {actor.display_name or actor.username}"), ticket_assigner=actor)
        now = utc_now()
        conn.execute("UPDATE claims SET assigned_at=? WHERE id=?", (now, claim["id"]))
        claim["assigned_at"] = now
        conn.execute("""UPDATE tickets SET forwarded_at=?, collected_at=NULL, collected_by='', status='inbox'
                        WHERE id=?""", (now, ticket_id))
        owner_uid = project_owner_id(conn, project)
        notified = notifications.notify(conn, [body.user_id], "reply", title=f"Ticket assigned: {ticket['title']}",
            body=notifications.preview(ticket["details"]), actor_user_id=actor.user_id, actor_name=actor.display_name,
            project_slug=project, target_type="ticket", target_id=ticket_id)
    claims.publish_claim(claim, owner_uid)
    notifications.push(notified)
    return {"claim": claim}


@router.get("/api/tickets/{ticket_id}/attachment")
def serve_ticket_attachment(ticket_id: str, request: Request) -> FileResponse:
    with get_conn() as conn:
        actor = resolve_actor(request, conn)
        require_authenticated(actor)
        row = conn.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
        d = dict(row) if row else {}
        if not row or not d.get("attachment_path"):
            raise HTTPException(404, "Ticket attachment not found")
        is_team = ticket_team_allowed(actor, row["project_slug"], row["area"] or "", "contributor")
        is_active_author = (
            actor.user_id is not None
            and d.get("author_user_id") == actor.user_id
            and row["project_slug"] in accessible_project_slugs(actor, conn)
        )
        if not (is_team or is_active_author):
            raise HTTPException(403, "Access denied")
        path = safe_resolve_under(db.DATA_DIR, d["attachment_path"])
        if not path or not path.is_file():
            raise HTTPException(404, "Ticket attachment file missing")
        return FileResponse(path, media_type="image/png", headers=FILE_SECURITY_HEADERS)


@router.patch("/api/tickets/{ticket_id}")
def update_ticket(ticket_id: str, body: TicketUpdate, request: Request) -> dict[str, Any]:
    with get_conn(immediate=True) as conn:
        actor = resolve_actor(request, conn)
        require_authenticated(actor)
        row = conn.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Ticket not found")
        if actor.kind == "agent":
            raise HTTPException(403, "Only a human can edit or route a ticket.")
        d_row = dict(row)
        is_proj_lead = ticket_team_allowed(actor, row["project_slug"], row["area"] or "", "lead")
        if not is_proj_lead:
            has_proj_access = row["project_slug"] in accessible_project_slugs(actor, conn)
            if (
                not has_proj_access
                or actor.user_id is None
                or d_row.get("author_user_id") != actor.user_id
                or not d_row.get("advisory")
                or d_row.get("forwarded_at")
                or d_row.get("collected_at")
            ):
                raise HTTPException(403, "You can only edit your own pending idea suggestions")
        updates = body.model_dump(exclude_none=True)
        if "area" in updates:
            if not is_proj_lead or not ticket_team_allowed(actor, row["project_slug"], updates["area"], "lead"):
                raise HTTPException(403, "Only a lead for both departments can move a ticket.")
            if claims.active_claim_for_ticket(conn, row["project_slug"], ticket_id):
                raise HTTPException(409, "Release the checkout before changing departments.")
        if not is_proj_lead:
            # Friends/contributors cannot change workflow status or filed_as
            updates.pop("status", None)
            updates.pop("filed_as", None)
        if updates:
            if any(k in updates and updates[k] != row[k] for k in ("type", "title")):
                removed = conn.execute("DELETE FROM idea_publications WHERE ticket_id=?", (ticket_id,))
                if removed.rowcount:
                    activity_log.record(conn, actor, row["project_slug"], "sharing", "Withdrew edited idea", ticket_id)
                conn.execute("DELETE FROM idea_votes WHERE ticket_id=?", (ticket_id,))
            cols = ", ".join(f"{k} = ?" for k in updates)
            conn.execute(f"UPDATE tickets SET {cols} WHERE id = ?", (*updates.values(), ticket_id))
        updated = conn.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
        res = serialize_ticket(updated)
        owner_uid = project_owner_id(conn, row["project_slug"])
    broadcast_event(
        "ticket_updated",
        {"project_slug": row["project_slug"], "ticket_id": ticket_id},
        owner_user_id=owner_uid,
    )
    return {"ticket": res}


@router.delete("/api/tickets/{ticket_id}")
def delete_ticket(ticket_id: str, request: Request) -> dict[str, Any]:
    att_to_unlink = ""
    with get_conn(immediate=True) as conn:
        actor = resolve_actor(request, conn)
        require_authenticated(actor)
        row = conn.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Ticket not found")
        if actor.kind == "agent":
            raise HTTPException(403, "Only a human can delete a ticket.")
        d = dict(row)
        if not ticket_team_allowed(actor, row["project_slug"], row["area"] or "", "lead"):
            has_proj_access = row["project_slug"] in accessible_project_slugs(actor, conn)
            if (
                not has_proj_access
                or actor.user_id is None
                or d.get("author_user_id") != actor.user_id
                or not d.get("advisory")
                or d.get("forwarded_at")
                or d.get("collected_at")
            ):
                raise HTTPException(403, "You can only delete your own pending idea suggestions")
        att_to_unlink = d.get("attachment_path") or ""
        if claims.active_claim_for_ticket(conn, row["project_slug"], ticket_id):
            raise HTTPException(409, "Release the checkout before deleting the ticket.")
        conn.execute("DELETE FROM replies WHERE target_type = 'ticket' AND target_id = ?", (ticket_id,))
        conn.execute("DELETE FROM tickets WHERE id = ?", (ticket_id,))
        owner_uid = project_owner_id(conn, row["project_slug"])
    if att_to_unlink:
        p = safe_resolve_under(db.DATA_DIR, att_to_unlink)
        if p:
            p.unlink(missing_ok=True)
    broadcast_event(
        "ticket_deleted",
        {"project_slug": row["project_slug"], "ticket_id": ticket_id},
        owner_user_id=owner_uid,
    )
    return {"deleted": ticket_id}


def _matches_actor_route(actor: Actor, routed_uid: int | None, routed_key_id: int | None) -> bool:
    if routed_uid != actor.user_id:
        return False
    if actor.kind == "agent":
        return routed_key_id is not None and routed_key_id == actor.api_key_id
    return True


def _matches_review_route(actor: Actor, conn: sqlite3.Connection, rev: sqlite3.Row) -> bool:
    return _matches_actor_route(actor, *claims.review_recipient(conn, rev))


def _matches_claim_route(conn, actor: Actor, claim_row: sqlite3.Row | None) -> bool:
    return claim_row is not None and claims.can_act_on_claim(conn, actor, claim_row)[0]


@router.get("/api/inbox")
def get_inbox(
    request: Request,
    project: str = Query("all"),
    include_collected: bool = Query(False),
    mine: bool = Query(False),
    startup_revision: str = "",
) -> dict[str, Any]:
    """Structured inbox for agents/producers: claim/author-aware when mine=1 or caller is a contributor."""
    with get_conn() as conn:
        actor = resolve_actor(request, conn)
        require_authenticated(actor)
        inbox = build_inbox(conn, actor, project, include_collected, mine)
        if startup_revision:
            import producer_startup
            if not mine or include_collected or project in ("", "all") or not actor.api_key_id:
                raise HTTPException(422, "Use the producer key and one game with mine=true and include_collected=false.")
            inbox["startup_token"] = producer_startup.inbox_token(conn, actor, project, startup_revision, inbox)
        return inbox


def build_inbox(conn, actor, project, include_collected, mine):
    if actor.kind == "share":
        raise HTTPException(403, "Share links cannot access agent inbox")
    if project and project != "all":
        if not has_project_team_access(actor, project, "contributor") and actor.kind != "setup_open":
            raise HTTPException(403, f"Contributor, lead, or owner permission required for '{project}'")
        target_slugs = [project]
    else:
        target_slugs = sorted(team_project_slugs(actor, "contributor")) if actor.kind != "setup_open" else [
            r["slug"] for r in conn.execute("SELECT slug FROM projects").fetchall()
        ]
    if not target_slugs:
        return {
            "project": project,
            "counts": {"feedback": 0, "redlines": 0, "decisions": 0, "tickets": 0, "unclaimed_tickets": 0, "replies": 0, "total": 0},
            "feedback": [],
            "redlines": [],
            "decisions": [],
            "tickets": [],
            "unclaimed_tickets": [],
            "replies": [],
        }
    ph = ",".join("?" for _ in target_slugs)

    def _should_filter_mine(proj_slug: str) -> bool:
        if mine or actor.kind == "agent":
            return True
        if actor.kind == "setup_open":
            return False
        return not (owns_project(actor, proj_slug) or can_decide(permission_for_project(actor, proj_slug)))

    col_clause = "" if include_collected else "AND f.collected_at IS NULL"
    fb_rows = conn.execute(
        f"""SELECT f.*, r.project_slug, r.title AS review_title, r.dept, r.work_order
            FROM feedback_entries f
            JOIN reviews r ON r.id = f.review_id
            WHERE r.project_slug IN ({ph})
              AND (COALESCE(f.advisory, 0) = 0 OR f.forwarded_at IS NOT NULL)
              {col_clause}
            ORDER BY f.created_at ASC""",
        target_slugs,
    ).fetchall()
    from production import FeedbackPlan, status_owner
    managed = {slug for slug in target_slugs if status_owner(conn, slug) == "reviewstudio"}
    plans = {}
    feedback_items = []
    for f in fb_rows:
        rev = conn.execute("SELECT * FROM reviews WHERE id = ?", (f["review_id"],)).fetchone()
        if not rev or not can_contribute(permission_for_review(actor, rev)):
            continue
        if _should_filter_mine(f["project_slug"]) and not _matches_review_route(actor, conn, rev):
            continue
        item = serialize_feedback(f)
        game = f["project_slug"]
        if game not in plans:
            plans[game] = FeedbackPlan(conn, game, utc_now())
        if conn.execute("""SELECT 1 FROM production_dispositions WHERE feedback_id=?
                UNION ALL SELECT 1 FROM feedback_entries WHERE review_id=? AND id>?
                AND advisory=0 AND ?=0 LIMIT 1""", (f["id"], rev["id"], f["id"], f["advisory"])).fetchone():
            item.update(next_action="history", next_step="Already handled or corrected. Keep for reference.")
        else:
            guidance = plans[game].describe(rev, f["decision"])
            item.update({k: guidance[k] for k in ("routing", "claim_id", "round_live", "next_action", "next_step")})
        item["project_slug"] = f["project_slug"]
        item["review_title"] = f["review_title"]
        item["dept"] = f["dept"]
        item["work_order"] = f["work_order"]
        # The file collector must leave WO answers for the producer's atomic disposition.
        wo = claims.normalize_wo(f["work_order"])
        item["requires_disposition"] = bool(wo and conn.execute("""SELECT 1 FROM production_orders p
            LEFT JOIN native_order_heads n USING(project_slug,wo)
            WHERE p.project_slug=? AND p.wo=? AND (? OR n.wo IS NOT NULL)""",
            (f["project_slug"], wo, f["project_slug"] in managed)).fetchone())
        item["markdown"] = render_answers_markdown(rev, f)
        item["suggested_filename"] = (
            f"answers_{f['review_id']}_friend_{f['id']}.md"
            if item["advisory"]
            else f"answers_{f['review_id']}.md"
        )
        feedback_items.append(item)

    rl_clause = "" if include_collected else "AND rl.collected_at IS NULL"
    rl_rows = conn.execute(
        f"""SELECT rl.*, r.project_slug, r.title AS review_title
            FROM redlines rl
            JOIN reviews r ON r.id = rl.review_id
            WHERE r.project_slug IN ({ph})
              AND (COALESCE(rl.advisory, 0) = 0 OR rl.forwarded_at IS NOT NULL)
              {rl_clause}
            ORDER BY rl.created_at ASC""",
        target_slugs,
    ).fetchall()
    redline_items = []
    for rl in rl_rows:
        rev = conn.execute("SELECT * FROM reviews WHERE id = ?", (rl["review_id"],)).fetchone()
        if not rev or not can_contribute(permission_for_review(actor, rev)):
            continue
        if _should_filter_mine(rl["project_slug"]) and not _matches_review_route(actor, conn, rev):
            continue
        item = serialize_redline(rl)
        item["project_slug"] = rl["project_slug"]
        item["review_title"] = rl["review_title"]
        stem = safe_filename(Path(rl["media_filename"] or "image").stem)
        if rl["kind"] in ("video_comments", "audio_comments"):
            item["markdown"] = render_video_comments_markdown(rl["review_id"], rl["media_filename"], rl)
            item["suggested_filename"] = f"redline_{rl['review_id']}__{stem}.md"
        else:
            suffix = f"_t{int(rl['timestamp_sec'])}s" if rl["timestamp_sec"] is not None else ""
            item["suggested_filename"] = f"redline_{rl['review_id']}__{stem}{suffix}_r{rl['id']}.png"
        redline_items.append(item)

    dec_clause = "" if include_collected else "AND collected_at IS NULL"
    dec_rows = conn.execute(
        f"""SELECT * FROM decisions
            WHERE project_slug IN ({ph})
              AND status IN ('answered', 'pow_wow', 'resolved')
              AND (answer != '' OR comment != '')
              {dec_clause}
            ORDER BY updated_at ASC""",
        target_slugs,
    ).fetchall()
    decision_items = []
    for d in dec_rows:
        if _should_filter_mine(d["project_slug"]):
            if d["review_id"]:
                rev = conn.execute("SELECT * FROM reviews WHERE id = ?", (d["review_id"],)).fetchone()
                if not rev or not _matches_review_route(actor, conn, rev):
                    continue
            elif actor.kind == "agent" or not can_decide(permission_for_project(actor, d["project_slug"])):
                continue
        decision_items.append(serialize_decision(d))

    tk_clause = "" if include_collected else "AND collected_at IS NULL AND status = 'inbox'"
    tk_rows = conn.execute(
        f"""SELECT *, (SELECT count(*) FROM idea_votes WHERE ticket_id=tickets.id) AS votes FROM tickets
            WHERE project_slug IN ({ph})
              AND (COALESCE(advisory, 0) = 0 OR forwarded_at IS NOT NULL)
              {tk_clause}
            ORDER BY created_at ASC""",
        target_slugs,
    ).fetchall()
    ticket_items = []
    unclaimed_ticket_items = []
    for t in tk_rows:
        tk_claim = claims.active_claim_for_ticket(conn, t["project_slug"], t["id"])
        matches = _matches_claim_route(conn, actor, tk_claim)
        if actor.kind == "agent" and not matches:
            continue
        item = serialize_ticket(t)
        item["active_claim"] = claims.serialize_claim(tk_claim) if tk_claim else None
        item["markdown"] = render_ticket_markdown(t)
        if t["type"] == "idea":
            item["votes"] = t["votes"]
            item["markdown"] += f"\n\nIdea votes: {t['votes']}\n"
        item["suggested_filename"] = f"ticket_{t['id'].replace('T-', '')}_{slugify(t['title'])[:40]}.md"
        if _should_filter_mine(t["project_slug"]):
            if matches:
                ticket_items.append(item)
            elif not tk_claim:
                area = (t["area"] or "").strip().lower()
                if (
                    can_contribute(permission_for_project(actor, t["project_slug"]))
                    or not area
                    or area == "unsure"
                    or can_contribute(permission_for_dept(actor, t["project_slug"], area))
                ):
                    unclaimed_ticket_items.append(item)
        else:
            ticket_items.append(item)
            if not tk_claim:
                unclaimed_ticket_items.append(item)

    raw_replies = replies.inbox_replies(conn, target_slugs, include_collected)
    reply_items = []
    for rp in raw_replies:
        pslug = rp["project_slug"]
        if _should_filter_mine(pslug):
            if rp.get("target_type") == "ticket":
                tk_claim = claims.active_claim_for_ticket(conn, pslug, str(rp.get("target_id") or ""))
                if not _matches_claim_route(conn, actor, tk_claim):
                    continue
            elif rp.get("review_id"):
                rev = conn.execute("SELECT * FROM reviews WHERE id = ?", (rp["review_id"],)).fetchone()
                if not rev or not can_contribute(permission_for_review(actor, rev)) or not _matches_review_route(actor, conn, rev):
                    continue
            elif actor.kind == "agent":
                continue
        reply_items.append(rp)

    return {
        "project": project,
        "counts": {
            "feedback": len(feedback_items),
            "redlines": len(redline_items),
            "decisions": len(decision_items),
            "tickets": len(ticket_items),
            "unclaimed_tickets": len(unclaimed_ticket_items),
            "replies": len(reply_items),
            "total": len(feedback_items)
            + len(redline_items)
            + len(decision_items)
            + len(ticket_items)
            + len(reply_items),
        },
        "feedback": feedback_items,
        "redlines": redline_items,
        "decisions": decision_items,
        "tickets": ticket_items,
        "unclaimed_tickets": unclaimed_ticket_items,
        "replies": reply_items,
    }


def can_ack_review(conn: sqlite3.Connection, actor: Actor, rev: sqlite3.Row | None, team_slugs: set[str]) -> bool:
    """Whether this actor may acknowledge answers on a review. Agent keys stay scoped to their own routes."""
    if not rev or rev["project_slug"] not in team_slugs:
        return False
    if actor.kind == "setup_open" or (actor.kind != "agent" and can_decide(permission_for_review(actor, rev))):
        return True
    if not can_contribute(permission_for_review(actor, rev)):
        return False
    return _matches_review_route(actor, conn, rev)


@router.post("/api/inbox/ack")
def ack_inbox(body: InboxAckIn, request: Request) -> dict[str, Any]:
    now = utc_now()
    with get_conn(immediate=True) as conn:
        actor = resolve_actor(request, conn)
        require_authenticated(actor)
        if actor.kind == "share":
            raise HTTPException(403, "Share links cannot acknowledge inbox items")
        team_slugs = set(team_project_slugs(actor, "contributor")) if actor.kind != "setup_open" else {
            r["slug"] for r in conn.execute("SELECT slug FROM projects").fetchall()
        }
        if not team_slugs:
            return {"ok": True, "collected_at": now}

        def _can_ack_review(rev: sqlite3.Row | None) -> bool:
            return can_ack_review(conn, actor, rev, team_slugs)

        affected_projects: dict[str, int | None] = {}
        for fid in body.feedback_ids:
            row = conn.execute(
                "SELECT r.* FROM feedback_entries f JOIN reviews r ON r.id = f.review_id WHERE f.id = ?", (fid,)
            ).fetchone()
            if _can_ack_review(row):
                conn.execute(
                    "UPDATE feedback_entries SET collected_at = ?, collected_by = ? WHERE id = ? AND collected_at IS NULL",
                    (now, body.collected_by, fid),
                )
                affected_projects.setdefault(row["project_slug"], project_owner_id(conn, row["project_slug"]))
        for rid in body.redline_ids:
            row = conn.execute(
                "SELECT r.* FROM redlines rl JOIN reviews r ON r.id = rl.review_id WHERE rl.id = ?", (rid,)
            ).fetchone()
            if _can_ack_review(row):
                conn.execute(
                    "UPDATE redlines SET collected_at = ?, collected_by = ? WHERE id = ? AND collected_at IS NULL",
                    (now, body.collected_by, rid),
                )
                affected_projects.setdefault(row["project_slug"], project_owner_id(conn, row["project_slug"]))
        for did in body.decision_ids:
            drow = conn.execute("SELECT * FROM decisions WHERE id = ?", (did,)).fetchone()
            if not drow or drow["project_slug"] not in team_slugs:
                continue
            allowed = actor.kind == "setup_open" or (actor.kind != "agent" and can_decide(permission_for_project(actor, drow["project_slug"])))
            if not allowed and drow["review_id"]:
                rev = conn.execute("SELECT * FROM reviews WHERE id = ?", (drow["review_id"],)).fetchone()
                allowed = _can_ack_review(rev)
            if allowed:
                conn.execute(
                    "UPDATE decisions SET collected_at = ?, collected_by = ? WHERE id = ? AND collected_at IS NULL",
                    (now, body.collected_by, did),
                )
                affected_projects.setdefault(drow["project_slug"], project_owner_id(conn, drow["project_slug"]))
        for tid in body.ticket_ids:
            trow = conn.execute("SELECT * FROM tickets WHERE id = ?", (tid,)).fetchone()
            if not trow or trow["project_slug"] not in team_slugs:
                continue
            allowed = actor.kind == "setup_open" or (actor.kind != "agent" and ticket_team_allowed(actor, trow["project_slug"], trow["area"] or "", "lead"))
            if not allowed:
                tk_claim = claims.active_claim_for_ticket(conn, trow["project_slug"], tid)
                allowed = _matches_claim_route(conn, actor, tk_claim)
            if allowed:
                conn.execute(
                    """UPDATE tickets SET collected_at = ?, collected_by = ?,
                       status = CASE WHEN status = 'inbox' THEN 'collected' ELSE status END
                       WHERE id = ? AND collected_at IS NULL""",
                    (now, body.collected_by, tid),
                )
                affected_projects.setdefault(trow["project_slug"], project_owner_id(conn, trow["project_slug"]))
        ackable_reply_ids = []
        for rpid in body.reply_ids:
            rprow = conn.execute("SELECT * FROM replies WHERE id = ?", (rpid,)).fetchone()
            if not rprow or rprow["project_slug"] not in team_slugs:
                continue
            allowed = actor.kind == "setup_open" or (actor.kind != "agent" and can_decide(permission_for_project(actor, rprow["project_slug"])))
            if not allowed and rprow["target_type"] == "ticket":
                tk_claim = claims.active_claim_for_ticket(conn, rprow["project_slug"], rprow["target_id"])
                allowed = _matches_claim_route(conn, actor, tk_claim)
            elif not allowed and rprow["review_id"]:
                rev = conn.execute("SELECT * FROM reviews WHERE id = ?", (rprow["review_id"],)).fetchone()
                allowed = _can_ack_review(rev)
            if allowed:
                ackable_reply_ids.append(rpid)
                affected_projects.setdefault(rprow["project_slug"], project_owner_id(conn, rprow["project_slug"]))
        if ackable_reply_ids:
            replies.ack_replies(conn, sorted(team_slugs), ackable_reply_ids, body.collected_by, now)
        ack_uid = actor.user_id
    if affected_projects:
        for pslug, p_owner_uid in affected_projects.items():
            broadcast_event(
                "inbox_acked",
                {"project_slug": pslug, "collected_by": body.collected_by},
                owner_user_id=p_owner_uid,
            )
    else:
        broadcast_event("inbox_acked", {"collected_by": body.collected_by}, owner_user_id=ack_uid)
    return {"ok": True, "collected_at": now}


def _parse_bool_arg(val: Any, default: bool) -> bool:
    if val is None:
        return default
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return bool(val)
    s = str(val).strip().lower()
    if s in ("true", "1", "yes", "on"):
        return True
    if s in ("false", "0", "no", "off", ""):
        return False
    return default


