"""Team dashboard and serialized, human-approved Git integrations."""
from __future__ import annotations

import uuid
from fastapi import APIRouter, HTTPException, Request
from pydantic import Field

import claims
import events
import production
from auth import can_contribute, can_decide, permission_for_dept, permission_for_project, project_team_user_ids
from db import get_conn, utc_now
from work_queue import Available, Project, candidates, context, tool, visible

router = APIRouter()


def queue(conn, project):
    # Only the exact round submitted on this checkout can authorize integration.
    return [dict(r) for r in conn.execute("""
        SELECT c.id AS claim_id,c.branch,c.work_order,c.dept,c.claimed_by_name,c.paths_json,
               r.id AS review_id,r.title,r.commit_sha,r.answered_at,r.answered_by_name,b.revision AS brief_revision
        FROM claims c JOIN reviews r ON r.id=c.submitted_review AND r.project_slug=c.project_slug
        LEFT JOIN native_review_briefs b ON b.review_id=r.id AND b.project_slug=c.project_slug AND b.wo=c.work_order
        LEFT JOIN native_order_heads h ON h.project_slug=c.project_slug AND h.wo=c.work_order
        WHERE c.project_slug=? AND c.state='in_review' AND r.status='approved'
          AND (h.wo IS NULL OR h.brief_revision=b.revision)
          AND r.answered_by_user_id IS NOT NULL AND r.answered_by_key_id IS NULL
          AND r.commit_sha!='' AND c.branch!='' AND c.branch=r.branch
        ORDER BY r.answered_at,c.id""", (project,))]


def lead(actor, project):
    return can_decide(permission_for_project(actor, project))


def lock_info(conn, project):
    r = conn.execute("SELECT claim_id,review_id,commit_sha,started_at FROM merge_locks WHERE project_slug=?", (project,)).fetchone()
    return dict(r) if r else None


def checkout_status(item, queued):
    """Keep lease state separate from the last confirmed review or merge outcome."""
    if not item["is_active"]:
        return "merged" if item["state"] == "completed" and item["merged_commit"] else None
    if queued:
        return "merge_queue"
    if item["review_status"] in ("approved", "changes_requested"):
        return item["review_status"]
    return "awaiting_review"


@router.get("/api/projects/{project}/team")
def dashboard(project: str, request: Request):
    with get_conn() as conn:
        actor, game = context(conn, request, project)
        items = []
        teams = {}
        orders = production.order_states(conn, project)
        for row in conn.execute("""SELECT c.*,r.title AS review_title,r.status AS review_status,
                r.round_label,r.answered_at,r.answered_by_name,r.commit_sha,r.dept AS review_dept,
                t.title AS ticket_title,t.author_name AS ticket_author,k.name AS key_name
                FROM claims c LEFT JOIN reviews r ON r.project_slug=c.project_slug AND
                    r.id=COALESCE(NULLIF(c.submitted_review,''), CASE WHEN c.target_type='review' THEN c.target_id END)
                LEFT JOIN api_keys k ON k.id=c.claimed_by_key_id AND k.created_by=c.claimed_by_user_id
                LEFT JOIN tickets t ON c.target_type='ticket' AND t.id=c.target_id AND t.project_slug=c.project_slug
                WHERE c.project_slug=? ORDER BY COALESCE(c.closed_at,c.heartbeat_at) DESC,c.id DESC""", (project,)):
            if not visible(actor, row):
                continue
            holder, manager = claims.can_act_on_claim(actor, row)
            manage = (holder or manager) and actor.kind != "agent"
            item = claims.serialize_claim(row)
            fail_row = None
            if item["is_active"]:
                latest_deliv = conn.execute(
                    """SELECT id,state,error_summary,error_detail,updated FROM deliveries
                       WHERE game=? AND claim_id=? AND state!='cancelled'
                       ORDER BY updated DESC,id DESC LIMIT 1""",
                    (project, row["id"]),
                ).fetchone()
                if latest_deliv and latest_deliv["state"] == "failed":
                    fail_row = dict(latest_deliv)
            # A claim may have no department or carry a different one. Never change its
            # permission or transfer scope to match the order shown on the card.
            order = orders.get(item["work_order"])
            if order and not can_contribute(permission_for_dept(actor, project, order["dept"])):
                order = None
            title = order["title"] if order and order["title"] != item["work_order"] else ""
            dept = item["dept"] if item["dept"] != "unsure" else ""
            item.update(can_manage=manage and item["is_active"], review_id=row["submitted_review"],
                        merged_commit=row["merged_commit"],
                        title=title or row["ticket_title"] or row["review_title"] or "",
                        display_dept=dept or (order and order["dept"]) or row["review_dept"] or "",
                        agent_key_name=row["key_name"] or "", round_label=row["round_label"] or "",
                        updated_at=row["closed_at"] or max(row["heartbeat_at"], row["answered_at"] or ""),
                        ticket_author=row["ticket_author"], review_status=row["review_status"],
                        responder=row["answered_by_name"], commit_sha=row["commit_sha"],
                        latest_failure=fail_row)
            if manage and item["is_active"] and row["dept"] not in teams:
                ids = project_team_user_ids(conn, project, row["dept"], "contributor")
                options = []
                for uid in sorted(ids):
                    user = conn.execute("SELECT display_name,username FROM users WHERE id=?", (uid,)).fetchone()
                    name = user["display_name"] or user["username"]
                    options.append(dict(user_id=uid, key_id=None, label=name))
                    keys = conn.execute("""SELECT id,name FROM api_keys WHERE created_by=? AND revoked=0
                        AND (COALESCE(project_slug,'')='' OR project_slug=?)
                        AND (COALESCE(expires_at,'')='' OR expires_at>?)""", (uid, project, utc_now()))
                    for key in keys:
                        options.append(dict(user_id=uid, key_id=key["id"], label=f"{name} · {key['name']} #{key['id']}"))
                teams[row["dept"]] = options
            items.append(item)
        latest = {}
        for item in sorted(items, key=lambda item: item["id"], reverse=True):
            key = ("wo", item["work_order"]) if item["work_order"] else (item["target_type"], item["target_id"])
            item["recoverable"] = item["state"] == "expired" and key not in latest
            latest[key] = item["id"]
        ids = {i["id"] for i in items}
        lock = lock_info(conn, project)
        if lock and lock["claim_id"] not in ids:
            lock = None
        pending = [r for r in queue(conn, project) if r["claim_id"] in ids]
        positions = {r["claim_id"]: pos for pos, r in enumerate(pending, 1)}
        for item in items:
            item["queue_position"] = positions.get(item["id"])
            item["checkout_status"] = checkout_status(item, item["id"] in positions)
        return dict(claims=items, teams=teams, lock=lock, can_unlock=lead(actor, project) and actor.kind != "agent",
                    queue=pending,
                    available=list(candidates(conn, actor, game, Available(project=project), live=orders)))


class MergeResult(Project):
    attempt: str = Field(min_length=1)
    merged: bool
    integration_commit: str | None = Field(None, pattern=r"^[0-9a-f]{40}([0-9a-f]{24})?$")


@tool(Project)
def list_merge_queue(args, req):
    """List approved commits in integration order and any in-flight integration. Project leads only."""
    with get_conn() as conn:
        actor, _ = context(conn, req, args.project)
        if not lead(actor, args.project):
            raise HTTPException(403, "Project lead required")
        return {"queue": queue(conn, args.project), "lock": lock_info(conn, args.project)}


@tool(Project)
def begin_merge(args, req):
    """Producer only. Reserve one approved commit. Finish this attempt before another integration."""
    with get_conn(immediate=True) as conn:
        actor, game = context(conn, req, args.project)
        if not lead(actor, args.project):
            raise HTTPException(403, "Project lead required")
        if lock_info(conn, args.project):
            raise HTTPException(409, "Another integration is in progress")
        pending = queue(conn, args.project)
        if not pending:
            return {"item": None}
        item = pending[0]
        attempt = uuid.uuid4().hex
        conn.execute("""INSERT INTO merge_locks
            (project_slug,claim_id,review_id,commit_sha,started_at,user_id,key_id,attempt)
            VALUES (?,?,?,?,?,?,?,?)""", (args.project,item["claim_id"],item["review_id"],item["commit_sha"],
                                         utc_now(),actor.user_id,actor.api_key_id,attempt))
    events.broadcast_event("merge_started", {"project_slug": args.project}, game["owner_user_id"])
    return {"item": item, "attempt": attempt}


def finish(conn, project, lock, actor, merged, integration_commit=None):
    if merged:
        item = next((r for r in queue(conn, project) if r["claim_id"] == lock["claim_id"]
                     and r["review_id"] == lock["review_id"] and r["commit_sha"] == lock["commit_sha"]), None)
        if not item:
            raise HTTPException(409, "The pinned review is no longer eligible for integration")
        if item["brief_revision"] is not None:
            if not integration_commit:
                raise HTTPException(422, "Report the integrated Git HEAD for this native work order")
            conn.execute("""UPDATE production_orders SET stage='done',next_actor='none',next_step='Integrated.',
                         revision=?,review_id=?,branch=?,version=version+1,ops_version=version+1,
                         updated_at=?,updated_by=? WHERE project_slug=? AND wo=?""",
                         (integration_commit, lock["review_id"], item["branch"], utc_now(),
                          production._actor_name(actor), project, item["work_order"]))
            production.record_event(conn, project, "work_order_integrated", item["work_order"],
                                    {"claim_id": lock["claim_id"], "review_id": lock["review_id"],
                                     "brief_revision": item["brief_revision"], "reviewed_commit": lock["commit_sha"],
                                     "integration_commit": integration_commit}, actor)
        conn.execute("""UPDATE claims SET state='completed',closed_at=?,closed_by_user_id=?,merged_commit=?
                        WHERE id=? AND state='in_review'""",
                     (utc_now(), actor.user_id, lock["commit_sha"], lock["claim_id"]))
    conn.execute("DELETE FROM merge_locks WHERE project_slug=?", (project,))


@tool(MergeResult)
def finish_merge(args, req):
    """Report a successful Git merge, or pass merged=false to keep the checkout and retry later."""
    with get_conn(immediate=True) as conn:
        actor, game = context(conn, req, args.project)
        lock = conn.execute("SELECT * FROM merge_locks WHERE project_slug=?", (args.project,)).fetchone()
        if (not lock or lock["attempt"] != args.attempt or lock["user_id"] != actor.user_id
                or lock["key_id"] != actor.api_key_id or not lead(actor, args.project)):
            raise HTTPException(409, "No matching integration for this producer")
        finish(conn, args.project, lock, actor, args.merged, args.integration_commit)
    events.broadcast_event("merge_finished", {"project_slug": args.project}, game["owner_user_id"])
    return {"merged": args.merged, "claim_id": lock["claim_id"]}


@router.post("/api/projects/{project}/unlock/{claim_id}")
def unlock(project: str, claim_id: int, request: Request):
    with get_conn(immediate=True) as conn:
        actor, game = context(conn, request, project)
        if actor.kind == "agent" or not lead(actor, project):
            raise HTTPException(403, "A signed-in project lead must confirm recovery")
        lock = lock_info(conn, project)
        if not lock or lock["claim_id"] != claim_id:
            raise HTTPException(409, "Refresh the integration queue")
        finish(conn, project, lock, actor, False)
    events.broadcast_event("merge_recovered", {"project_slug": project}, game["owner_user_id"])
    return {"unlocked": claim_id}


@router.post("/api/claims/{claim_id}/recover")
def recover(claim_id: int, request: Request):
    """Reacquire abandoned work under a fresh lease. Preserve the old checkout as history."""
    with get_conn(immediate=True) as conn:
        old = conn.execute("SELECT * FROM claims WHERE id=?", (claim_id,)).fetchone()
        if not old:
            raise HTTPException(404, "Checkout not found")
        actor, game = context(conn, request, old["project_slug"])
        old = conn.execute("SELECT * FROM claims WHERE id=?", (claim_id,)).fetchone()
        if not visible(actor, old) or old["state"] != "expired":
            raise HTTPException(409, "Only expired checkouts can be recovered")
        if conn.execute("""SELECT 1 FROM claims WHERE project_slug=? AND id>?
            AND ((target_type=? AND target_id=?) OR (work_order!='' AND work_order=?))""",
            (old["project_slug"],claim_id,old["target_type"],old["target_id"],old["work_order"])).fetchone():
            raise HTTPException(409, "This checkout has already been replaced")
        previous = claims.serialize_claim(old)
        body = claims.ClaimCreateIn(**{k:previous[k] for k in (
            "project_slug","target_type","target_id","work_order","dept","branch","pr_url","note","paths")})
        claim = claims.insert_claim(conn, actor, body)
    claims.publish_claim(claim, game["owner_user_id"])
    return {"claim": claim}
