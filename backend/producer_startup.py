"""A read-only project reconciliation, verified under the session writer's lock."""
import hashlib
import json
import secrets

from fastapi import HTTPException

import claims
import db
import production
import session_limits
import review_flow
import state_tracking
import workflow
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


def select(row, *names):
    return {name: row[name] for name in names}


def handoff_flags(conn, game, orders, checkouts, feedback, plan, now, session=None):
    """Rebuild the same open flags on every authorized startup. Never consume a handoff on read."""
    flags = []
    held = {c["wo"]: c for c in checkouts}
    for wo, order in orders.items():
        if order["stage"] in ("done", "untracked"):
            continue
        claim = held.get(wo)
        if order["claims"] and not claim:
            continue
        item = dict(wo=wo, version=order["version"], status=order["display_status"],
                    claim_id=claim["claim_id"] if claim else None, mine=bool(claim and claim["mine"]))
        error = order["card"]["error_code"]
        if error:
            if error == "STATE_APPROVED_CHECKOUT_CLOSED":
                replies = [f["feedback_id"] for f in feedback if f["wo"] == wo and f["decision"] == "approved"]
                if not replies:
                    continue
                item["feedback_ids"] = replies
                step = "Verify the approved revision against main. Reconcile the released checkout before integration."
            elif claim:
                step = "Check the submission and current review for this checkout. Keep it out of dispatch."
            else:
                step = "Compare the stored stage with the source and inspect the game log."
            flags.append(dict(item, code=error, kind="stuck", next_step=step))
            continue
        finished = [dep for dep in plan.waits_for.get(wo, ()) if dep in orders and orders[dep]["stage"] == "done"]
        if finished:
            flags.append(dict(item, code="DEPENDENCY_RECHECK", kind="dependency", prerequisites=finished,
                              next_step="Verify the completed prerequisite against the dependency before resolving it."))
        handoff = order["handoff"]
        if not handoff["worker_run"] and handoff["interruption"] and (not claim or claim["state"] == "active"):
            flags.append(dict(item, code="ORDER_INTERRUPTED", kind="handoff",
                              next_step="Check the recorded interruption and remaining checks before resuming."))
        elif (order["stage"] == "awaiting_check" and not claim and not order["reviewer"]
              and order["worker_state"] == "none" and not handoff["worker_run"]):
            flags.append(dict(item, code="CHECK_UNASSIGNED", kind="check",
                              next_step="Identify the reviewer and evidence required for the pending check."))

    # A newer run supersedes the same role only. Another role can still need a handoff.
    last = {}
    for row in conn.execute("""SELECT w.id,w.wo,w.role,w.claim_id,w.lease_id,w.state,w.version,w.last_progress_at,p.checkpoint_id
            FROM production_worker_runs w LEFT JOIN (
                SELECT worker_run_id,max(id) AS checkpoint_id FROM production_checkpoints
                WHERE project_slug=? GROUP BY worker_run_id
            ) p ON p.worker_run_id=w.id WHERE w.project_slug=? ORDER BY w.id""", (game, game)):
        last[row["wo"], row["role"]] = row
    for (wo, _), run in last.items():
        order = orders.get(wo)
        if not order or order["card"]["error_code"] or order["stage"] in (
                "done", "untracked", "awaiting_director", "ready_to_integrate"):
            continue
        claim = held.get(wo)
        if order["claims"] and (not claim or claim["claim_id"] != run["claim_id"] or claim["state"] != "active"):
            continue
        if run["state"] == "interrupted":
            code, step = "WORKER_INTERRUPTED", "Check the saved progress and remaining checks before resuming."
        elif run["state"] == "abandoned" and order["stage"] == "awaiting_check":
            code, step = "CHECK_INTERRUPTED", "Confirm the outstanding check and arrange a new run if still required."
        elif run["state"] in ("running", "checkpointed"):
            age = production._age_seconds(run["last_progress_at"], now)
            current = session_limits.worker_current(run["lease_id"], session)
            if current and age is not None and age < production.WORKER_STALE:
                continue
            code, step = "WORKER_UNCONFIRMED", "Verify the worker is still running before retrying or transferring."
        else:
            continue
        flags.append(dict(wo=wo, version=order["version"], status=order["display_status"], kind="handoff",
                          code=code, next_step=step, claim_id=claim["claim_id"] if claim else None,
                          mine=bool(claim and claim["mine"]), worker_run_id=run["id"],
                          worker_claim_id=run["claim_id"], worker_version=run["version"], checkpoint_id=run["checkpoint_id"]))
    priority = {"stuck": 0, "handoff": 1, "dependency": 2, "check": 3}
    return sorted(flags, key=lambda flag: (priority[flag["kind"]], flag["wo"]))


def reconcile(conn, game, actor, snapshot, plan, *, scan=None):
    """Only expose operational metadata. Never share another key's answers, notes or worker resume data."""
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
    states = workflow.checkout_states(conn, game, current=current)
    checkouts = []
    for c in conn.execute("""SELECT c.*,u.username AS holder_username FROM claims c
            LEFT JOIN users u ON u.id=c.claimed_by_user_id WHERE c.project_slug=?
            AND (c.state='in_review' OR (c.state='active' AND (c.pool_managed=1 OR c.expires_at>? OR c.id IN (SELECT claim_id FROM checkout_expiry_holds)))) ORDER BY c.id""",
            (game, snapshot["generated_at"])):
        wo = claims.normalize_wo(c["work_order"])
        if not can_contribute(permission_for_dept(actor, game, c["dept"])) or (wo and wo not in orders):
            continue
        rid = c["submitted_review"] or (c["target_id"] if c["target_type"] == "review" else "")
        if rid and rid not in reviews and not can_contribute(project_role):
            continue
        if scan is not None:
            scan.holders[c["id"]] = (c["claimed_by_user_id"], c["claimed_by_key_id"], c["holder_username"])
        pos = positions.get(c["id"])
        order = orders.get(wo)
        checkouts.append(dict(claim_id=c["id"], wo=wo, holder_key_id=c["claimed_by_key_id"],
            paths_reserved=bool(json.loads(c["paths_json"] or "[]")),
            holder_user_id=c["claimed_by_user_id"], mine=c["claimed_by_key_id"] == actor.api_key_id,
            **select(c, "state", "assignment_version", "agent_name", "branch", "target_type", "target_id"),
            **states[c["id"]], review_id=rid, queue_position=pos,
            **(select(order, "display_status", "stage", "next_actor", "worker_state", "version") if order else {})))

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
        handoff_flags=handoff_flags(conn, game, orders, checkouts, feedback, plan,
                                    db.parse_utc(snapshot["generated_at"]).timestamp(), auth["sessions"]),
        interrupted=interrupted, internal_checks=checks,
        director_queue=[select(r, "review_id", "wo", "kind") for r in snapshot["director_queue"]
                        if r["review_id"] in reviews],
        pow_wows=[rid for rid, r in reviews.items() if r["status"] == "pow_wow" and current.get(rid) == rid],
        merge_queue=queue if lead else None, merge_lock_claim_id=lock[0] if lock else None,
        pending_requests=[session(r) for r in auth["pending_requests"]],
        grants=[session(r) for r in auth["grants"]], active_session=session(session_limits.for_key(auth, actor.api_key_id)),
        active_sessions=[session(s) for s in auth["sessions"]])
    if scan is not None:
        scan.flags = result["handoff_flags"]
        if not can_contribute(project_role):
            # A hidden claim, approval or prerequisite can make an apparently empty list incomplete.
            scan.scope = {wo for wo, o in orders.items()
                          if all(c["id"] in scan.holders for c in o["claims"])
                          and all(dep in orders for dep in plan.waits_for.get(wo, ()))
                          and all(f["review_id"] in reviews for f in o["pending_replies"] if f["round_live"])}
    # Existing overlaps (including requests made before this check shipped) remain for the owner.
    result["overlaps"] = [
        {"request_ids": [earlier["id"], later["id"]], "orders": overlap}
        for i, later in enumerate(result["pending_requests"])
        for earlier in result["pending_requests"][:i]
        if (overlap := sorted(set(earlier["scope"]).intersection(later["scope"])))
    ]
    nonce = setup(conn, game, actor)
    # A peer taking unrelated work need not invalidate setup. Requested orders
    # are checked again under the writer lock, including late changes of holder.
    relevant = dict(result, checkouts=[c for c in checkouts if c["mine"] or c["error_code"]])
    result["revision"] = digest(nonce, game, actor.api_key_id, snapshot["cursor"], plan.priority, relevant) if nonce else None
    result["next_action"] = (
        "get_game_setup" if not nonce else
        "route_feedback" if any(f["assigned_key_id"] == actor.api_key_id for f in feedback) else
        "check_handoff_flags" if any(f["kind"] == "stuck" for f in result["handoff_flags"]) else
        "check_merge_queue" if queue else
        "check_assignments" if any(c["mine"] for c in checkouts) else
        "check_routing" if any(f["routing"] == "unassigned" for f in feedback) else
        "check_interruptions" if interrupted else
        "check_handoff_flags" if result["handoff_flags"] else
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
    verify_scope(snapshot, scope, actor.user_id, actor.api_key_id)


def verify_scope(snapshot, scope, user_id, key_id):
    """Check the intended holder against all live reservations inside the writer transaction."""
    targets = set(scope)
    for order in snapshot["orders"]:
        if order["wo"] not in targets:
            continue
        conflict = next((c for c in order["claims"] if (c["claimed_by_user_id"], c["claimed_by_key_id"])
                         != (user_id, key_id)), None)
        stuck = next((c for c in order["claims"] if c["error_code"]), None)
        if not conflict and not stuck and order["display_status"] != "stuck":
            continue
        state = state_tracking.request_state.get()
        if state is not None:
            state.wo = order["wo"]
            state.claim = (conflict or stuck or {}).get("id")
        if conflict:
            raise StartupConflict("SESSION_RESERVED", f"{order['wo']}: Another producer or human holds this work. "
                                  "Check ownership and handoff first.")
        raise StartupConflict("SESSION_STUCK", f"{order['wo']} is Stuck. Resolve its error before starting this session.")


def recheck_scope(conn, game, scope_json, user_id, key_id):
    """A request or grant can wait while a checkout changes. Empty scope names no specific orders."""
    scope = json.loads(scope_json)
    if scope:
        snapshot = production.build_snapshot(conn, game, include_done=True)
        verify_scope(snapshot, scope, user_id, key_id)
