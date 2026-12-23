"""A read-only project reconciliation, verified under the session writer's lock."""
import hashlib
import json
import secrets

from fastapi import HTTPException

import claims
import db
import production
import review_flow
from auth import can_contribute, can_decide, permission_for_dept, permission_for_project, permission_for_review


class StartupConflict(HTTPException):
    def __init__(self, code, detail):
        super().__init__(409, detail)
        self.diagnostic_code = code


def remember_setup(conn, project, key_id, profile):
    # One row per producer, also for legacy keys without a registered computer.
    conn.execute("""INSERT INTO production_startups(project_slug,key_id,profile,nonce,started_at)
        VALUES (?,?,?,?,?) ON CONFLICT(project_slug,key_id) DO UPDATE SET
        profile=excluded.profile,nonce=excluded.nonce,started_at=excluded.started_at""",
        (project, key_id, json.dumps(profile, sort_keys=True), secrets.token_hex(24), db.utc_now()))


def setup(conn, game, actor):
    row = conn.execute("""SELECT * FROM production_startups WHERE project_slug=? AND key_id=?
        AND started_at > strftime('%Y-%m-%dT%H:%M:%SZ','now','-24 hours')""",
        (game, actor.api_key_id)).fetchone()
    if row and json.loads(row["profile"]) == db.producer_profile(conn, game, actor.api_key_id):
        return row["nonce"]
    return None


def digest(*parts):
    return hashlib.sha256(json.dumps(parts, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def checkout_status(state, review_id, status, current, queued):
    """Shared by Checkouts and producer startup. A reservation alone says nothing about review."""
    if queued:
        return "merge_queue", None
    if not review_id:
        if state == "active":
            return "checked_out", None
        return "stuck", "CHECKOUT_NO_REVIEW"
    if not status:
        return "stuck", "CHECKOUT_REVIEW_MISSING"
    if current.get(review_id) != review_id:
        return "stuck", "CHECKOUT_REVIEW_STALE"
    if status == "needs_review":
        return "awaiting_review", None
    if status in ("approved", "changes_requested", "answered", "pow_wow"):
        return status, None
    return "stuck", "CHECKOUT_STATUS_UNKNOWN"


def select(row, *names):
    return {name: row[name] for name in names}


def reconcile(conn, game, actor, snapshot, plan):
    """Only expose operational metadata. Never share another key's answers, notes or worker data."""
    project_role = permission_for_project(actor, game)
    lead = can_decide(project_role)
    orders = {o["wo"]: o for o in snapshot["orders"] if can_contribute(permission_for_dept(actor, game, o["dept"]))}
    reviews = {r["id"]: r for r in conn.execute("""SELECT id,project_slug,thread_key,dept,work_order,status
        FROM reviews WHERE project_slug=? ORDER BY id""", (game,)) if can_contribute(permission_for_review(actor, r))}
    current = review_flow.current_rounds(conn, game)
    queue = [select(e, "claim_id", "work_order", "review_id", "commit_sha", "branch")
             for e in production.merge_queue(conn, game)] if lead else []
    positions = {entry["claim_id"]: pos for pos, entry in enumerate(queue, 1)}
    lock = conn.execute("SELECT claim_id FROM merge_locks WHERE project_slug=?", (game,)).fetchone() if lead else None
    checkouts = []
    for c in conn.execute("""SELECT * FROM claims WHERE project_slug=?
            AND (state='in_review' OR (state='active' AND expires_at>?)) ORDER BY id""",
            (game, snapshot["generated_at"])):
        wo = claims.normalize_wo(c["work_order"])
        if not can_contribute(permission_for_dept(actor, game, c["dept"])) or (wo and wo not in orders):
            continue
        rid = c["submitted_review"] or (c["target_id"] if c["target_type"] == "review" else "")
        if rid and rid not in reviews and not can_contribute(project_role):
            continue
        pos = positions.get(c["id"])
        status, code = checkout_status(c["state"], rid, reviews[rid]["status"] if rid in reviews else None, current, pos)
        order = orders.get(wo)
        checkouts.append(dict(claim_id=c["id"], wo=wo, holder_key_id=c["claimed_by_key_id"],
            paths_reserved=bool(json.loads(c["paths_json"] or "[]")),
            holder_user_id=c["claimed_by_user_id"], mine=c["claimed_by_key_id"] == actor.api_key_id,
            **select(c, "state", "assignment_version", "agent_name", "branch", "target_type", "target_id"),
            checkout_status=status, error_code=code, review_id=rid, queue_position=pos,
            **(select(order, "stage", "next_actor", "worker_state", "version") if order else {})))

    pending = {}
    for group in [snapshot["unlinked_pending_replies"], *(o["pending_replies"] for o in snapshot["orders"])]:
        for f in group:
            r = reviews.get(f["review_id"])
            if r:
                pending[f["id"]] = dict(feedback_id=f["id"], wo=claims.normalize_wo(r["work_order"]),
                    **select(f, "review_id", "claim_id", "decision", "round_live", "assigned_key_id", "routing", "next_action"))
    # The full snapshot also carries replies retained after merge and replacement.
    # Keep them inspectable without sending a producer back to settled work.
    completed = {o["wo"] for o in snapshot["orders"] if o["stage"] == "done"}
    feedback, history = [], []
    for item in sorted(pending.values(), key=lambda x: x["feedback_id"]):
        if item["wo"] in completed:
            history.append(dict(item, reason="completed_order"))
        elif not item["round_live"]:
            history.append(dict(item, reason="earlier_round"))
        else:
            feedback.append(item)
    interrupted, checks = [], []
    for o in orders.values():
        if o["stage"] in ("done", "untracked"):
            continue
        run = o["handoff"]["worker_run"] or {}
        if run.get("state") == "interrupted" or (not run and o["handoff"]["interruption"]):
            interrupted.append(select(o, "wo", "stage", "next_actor", "worker_state", "version"))
        if o["stage"] in ("awaiting_check", "ready_to_integrate"):
            checks.append(select(o, "wo", "stage", "next_actor", "worker_state", "version"))

    auth = snapshot["authorization"]
    def session(row):
        if not row:
            return None
        scope = [wo for wo in row["scope"] if wo in orders or can_contribute(project_role)]
        timing = "duration_minutes" if "duration_minutes" in row else "expires_at"
        return dict(**select(row, "id", "client", "holder_key_id", "max_workers", timing), scope=scope,
                    scope_filtered=len(scope) != len(row["scope"]))
    result = dict(
        checkouts=checkouts, pending_feedback=feedback, feedback_history=history,
        interrupted=interrupted, internal_checks=checks,
        director_queue=[select(r, "review_id", "wo", "kind") for r in snapshot["director_queue"]
                        if r["review_id"] in reviews],
        pow_wows=[rid for rid, r in reviews.items() if r["status"] == "pow_wow" and current.get(rid) == rid],
        merge_queue=queue if lead else None, merge_lock_claim_id=lock[0] if lock else None,
        pending_requests=[session(r) for r in auth["pending_requests"]],
        grants=[session(r) for r in auth["grants"]], active_session=session(auth["session"]))
    # Existing overlaps (including requests made before this check shipped) remain for the owner.
    result["overlaps"] = [
        {"request_ids": [earlier["id"], later["id"]], "orders": overlap}
        for i, later in enumerate(result["pending_requests"])
        for earlier in result["pending_requests"][:i]
        if (overlap := sorted(set(earlier["scope"]).intersection(later["scope"])))
    ]
    nonce = setup(conn, game, actor)
    result["revision"] = digest(nonce, game, actor.api_key_id, snapshot["cursor"], plan.priority, result) if nonce else None
    result["next_action"] = (
        "get_game_setup" if not nonce else
        "route_feedback" if any(f["assigned_key_id"] == actor.api_key_id for f in feedback) else
        "check_merge_queue" if queue else
        "check_assignments" if any(c["mine"] for c in checkouts) else
        "check_routing" if any(f["routing"] == "unassigned" for f in feedback) else
        "check_interruptions" if interrupted else
        "check_existing_session" if auth["session"] or auth["grants"] or auth["pending_requests"] else
        "plan_scope")
    return result


def inbox_token(conn, actor, game, revision, inbox):
    nonce = setup(conn, game, actor)
    if not nonce:
        raise StartupConflict("SETUP_REQUIRED", "Run get_game_setup for this game and key, then refresh get_producer_brief.")
    # Omit volatile lease countdowns, Markdown and attachments.
    items = {k: [[x["id"], x.get("updated_at"), x.get("status")] for x in inbox[k]]
             for k in ("feedback", "redlines", "decisions", "tickets", "replies")}
    return digest(nonce, game, actor.api_key_id, revision, items)


def verify(conn, actor, body, scope):
    from producer_brief import DispatchPlan
    from routers.tickets_inbox import build_inbox
    game = body.project
    if not actor.api_key_id or not body.startup_token:
        raise StartupConflict("STARTUP_REQUIRED", "Run get_game_setup, get_producer_brief and get_inbox with startup_revision. "
                                 "Pass the returned startup_token to request_production_session.")
    snapshot = production.build_snapshot(conn, game, include_done=True)
    startup = reconcile(conn, game, actor, snapshot, DispatchPlan(conn, game))
    inbox = build_inbox(conn, actor, game, False, True)
    if inbox_token(conn, actor, game, startup["revision"], inbox) != body.startup_token:
        raise StartupConflict("STARTUP_STALE", "Producer startup is stale. Refresh get_producer_brief and get_inbox for this key.")
    for request in snapshot["authorization"]["pending_requests"]:
        if set(scope).intersection(request["scope"]) or (not scope and not request["scope"]):
            raise StartupConflict("SESSION_OVERLAP", f"Production request #{request['id']} already covers this work. Check pending_requests.")
    # Check the complete roster, including reservations excluded from the personalized view.
    if any(o["wo"] in scope and any(c["claimed_by_key_id"] != actor.api_key_id for c in o["claims"])
           for o in snapshot["orders"]):
        raise StartupConflict("SESSION_RESERVED", "Another producer or human holds this work. Check ownership and handoff first.")
    if any(c["wo"] in scope and c["error_code"] for c in startup["checkouts"]):
        raise StartupConflict("SESSION_STUCK", "A checkout is stuck. Resolve its error in Checkouts before requesting that work.")
