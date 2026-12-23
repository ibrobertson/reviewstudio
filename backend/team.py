"""Team dashboard and serialized, human-approved Git integrations."""
from __future__ import annotations

import uuid
from fastapi import APIRouter, HTTPException, Request
from pydantic import Field

import claims
import events
import production
import review_flow
import workflow
from production import merge_queue as queue
import github_main
from auth import build_user_actor, can_contribute, can_decide, permission_for_dept, permission_for_project, project_team_user_ids
from db import get_conn, utc_now
from work_queue import Available, Project, candidates, context, tool, visible

router = APIRouter()


def lead(actor, project):
    return can_decide(permission_for_project(actor, project))


def lock_info(conn, project):
    r = conn.execute("SELECT claim_id,review_id,commit_sha,started_at FROM merge_locks WHERE project_slug=?", (project,)).fetchone()
    return dict(r) if r else None


@router.get("/api/projects/{project}/team")
def dashboard(project: str, request: Request):
    with get_conn() as conn:
        actor, game = context(conn, request, project)
        items = []
        teams = {}
        recipients = {}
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
            holder, manager = claims.can_act_on_claim(conn, actor, row, orders=orders)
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
            # Display labels alone do not determine transfer eligibility.
            order = orders.get(item["work_order"])
            if order and not can_contribute(permission_for_dept(actor, project, order["dept"])):
                order = None
            title = order["title"] if order and order["title"] != item["work_order"] else ""
            dept = item["dept"] if item["dept"] != "unsure" else ""
            item["card"] = order["card"] if order and item["is_active"] else None
            item.update(can_manage=manage and item["is_active"], review_id=row["submitted_review"],
                        merged_commit=row["merged_commit"] if row["verified_main"] else "",
                        verified_main=row["verified_main"],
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
                    if uid not in recipients:
                        user = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
                        recipients[uid] = build_user_actor(conn, user)
                    name = recipients[uid].display_name or recipients[uid].username
                    options.append(dict(user_id=uid, key_id=None, label=name))
                    keys = conn.execute("""SELECT id,name FROM api_keys WHERE created_by=? AND revoked=0
                        AND (COALESCE(project_slug,'')='' OR project_slug=?)
                        AND (COALESCE(expires_at,'')='' OR expires_at>?)""", (uid, project, utc_now()))
                    for key in keys:
                        options.append(dict(user_id=uid, key_id=key["id"], label=f"{name} · {key['name']} #{key['id']}"))
                teams[row["dept"]] = options
            if manage and item["is_active"]:
                scope = claims.claim_departments(conn, row, orders)
                item["can_transfer"] = row["target_type"] != "ticket" or claims.can_assign_ticket(actor, project, scope)
                item["transfer_user_ids"] = sorted({option["user_id"] for option in teams[row["dept"]]
                    if claims.can_checkout(recipients[option["user_id"]], project, scope)})
            items.append(item)
        latest = {}
        for item in sorted(items, key=lambda item: item["id"], reverse=True):
            key = ("wo", item["work_order"]) if item["work_order"] else (item["target_type"], item["target_id"])
            item["recoverable"] = item["target_type"] != "ticket" and item["state"] == "expired" and key not in latest
            latest[key] = item["id"]
        ids = {i["id"] for i in items}
        lock = lock_info(conn, project)
        if lock and lock["claim_id"] not in ids:
            lock = None
        current = review_flow.current_rounds(conn, project)
        checks = workflow.integration_checks(conn, project, current)
        statuses = workflow.checkout_states(conn, project, current=current, checks=checks)
        pending = [entry["item"] for cid, entry in checks.items() if cid in ids and not entry["reasons"]]
        positions = {r["claim_id"]: pos for pos, r in enumerate(pending, 1)}
        for item in items:
            if item["is_active"]:
                item["handoff"] = workflow.handoff(conn, item["id"])
                item["integration_holds"] = checks.get(item["id"], {}).get("reasons", [])
            item["queue_position"] = positions.get(item["id"])
            if item["is_active"]:
                item.update(statuses[item["id"]])
            else:
                item["checkout_status"] = "merged" if item["state"] == "completed" and item["merged_commit"] else None
        request.state.checkout_scan = [(i["id"], i["work_order"], i.get("error_code")) for i in items]
        return dict(claims=items, teams=teams, lock=lock, can_unlock=lead(actor, project) and actor.kind != "agent",
                    queue=pending,
                    available=list(candidates(conn, actor, game, Available(project=project), live=orders)))


class MergeResult(Project):
    attempt: str = Field(min_length=1)
    merged: bool
    integration_commit: str | None = Field(None, description="Legacy client hint only. The server reads GitHub main.", pattern=r"^[0-9a-f]{40}([0-9a-f]{24})?$")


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
        github_main.configured(conn, args.project)
        item = pending[0]
        lease, _ = production._order_writer(conn, args.project, item["work_order"], actor, None, None,
                                             integration=True)
        attempt = uuid.uuid4().hex
        conn.execute("""INSERT INTO merge_locks
            (project_slug,claim_id,review_id,commit_sha,started_at,user_id,key_id,attempt,production_lease_id)
            VALUES (?,?,?,?,?,?,?,?,?)""", (args.project,item["claim_id"],item["review_id"],item["commit_sha"],
                                         utc_now(),actor.user_id,actor.api_key_id,attempt,lease["id"] if lease else None))
    events.broadcast_event("merge_started", {"project_slug": args.project}, game["owner_user_id"])
    return {"item": item, "attempt": attempt}


def _attempt(conn, args, req):
    actor, game = context(conn, req, args.project)
    lock = conn.execute("SELECT * FROM merge_locks WHERE project_slug=?", (args.project,)).fetchone()
    if (not lock or lock["attempt"] != args.attempt or lock["user_id"] != actor.user_id
            or lock["key_id"] != actor.api_key_id or not lead(actor, args.project)):
        raise HTTPException(409, "No matching integration for this producer")
    if args.merged:
        wo = conn.execute("SELECT work_order FROM claims WHERE id=?", (lock["claim_id"],)).fetchone()[0]
        production._order_writer(conn, args.project, wo, actor, lock["production_lease_id"], None, integration=True)
    return actor, game, lock


def _record_merge(conn, project, lock, actor, settings, head):
    item = next((r for r in queue(conn, project) if r["claim_id"] == lock["claim_id"]
                 and r["review_id"] == lock["review_id"] and r["commit_sha"] == lock["commit_sha"]), None)
    if not item or github_main.configured(conn, project) != settings:
        raise HTTPException(409, "The pinned review or GitHub connection changed during verification")
    now = utc_now()
    conn.execute("""UPDATE claims SET state='completed',closed_at=?,closed_by_user_id=?,merged_commit=?,verified_main=?
                    WHERE id=? AND state='in_review'""",
                 (now, actor.user_id, lock["commit_sha"], head, lock["claim_id"]))
    conn.execute("UPDATE game_github SET main_head=?,checked_at=? WHERE project_slug=?", (head, now, project))
    if item["work_order"] and (item["brief_revision"] is not None or production.status_owner(conn, project) == "reviewstudio"):
        conn.execute("""UPDATE production_orders SET stage='done',next_actor='none',next_step='Verified on GitHub main.',
                     revision=?,review_id=?,branch=?,version=version+1,ops_version=version+1,
                     updated_at=?,updated_by=? WHERE project_slug=? AND wo=?""",
                     (head, lock["review_id"], item["branch"], now,
                      production._actor_name(actor), project, item["work_order"]))
    production.record_event(conn, project, "work_order_integrated", item["work_order"],
                            {"claim_id": lock["claim_id"], "review_id": lock["review_id"],
                             "brief_revision": item["brief_revision"], "reviewed_commit": lock["commit_sha"],
                             "integration_commit": head, "repository": settings["repository"]}, actor)


@tool(MergeResult)
def finish_merge(args, req):
    """Ask ReviewStudio to verify the approved commit on GitHub main. Pass merged=false to cancel."""
    # Never hold a SQLite write lock while contacting GitHub. Recheck the exact reservation afterwards.
    head, failure = "", None
    if args.merged:
        with get_conn() as conn:
            _, _, attempt = _attempt(conn, args, req)
            settings = github_main.configured(conn, args.project)
        try:
            head = github_main.verify(settings, attempt["commit_sha"])
        except HTTPException as exc:
            failure = exc
    with get_conn(immediate=True) as conn:
        actor, game, lock = _attempt(conn, args, req)
        if head:
            _record_merge(conn, args.project, lock, actor, settings, head)
        conn.execute("DELETE FROM merge_locks WHERE project_slug=?", (args.project,))
    events.broadcast_event("merge_finished", {"project_slug": args.project}, game["owner_user_id"])
    if failure:
        raise failure
    return {"merged": bool(head), "claim_id": lock["claim_id"], "verified_main": head}


@router.post("/api/projects/{project}/unlock/{claim_id}")
def unlock(project: str, claim_id: int, request: Request):
    with get_conn(immediate=True) as conn:
        actor, game = context(conn, request, project)
        if actor.kind == "agent" or not lead(actor, project):
            raise HTTPException(403, "A signed-in project lead must confirm recovery")
        lock = lock_info(conn, project)
        if not lock or lock["claim_id"] != claim_id:
            raise HTTPException(409, "Refresh the integration queue")
        conn.execute("DELETE FROM merge_locks WHERE project_slug=?", (project,))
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
