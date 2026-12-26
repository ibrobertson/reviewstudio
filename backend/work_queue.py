"""MCP work discovery and assignment. A board is a snapshot, claims are live."""
from __future__ import annotations

import asyncio
import json
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

import assignments
import claims
import review_flow
import document_library
import db
import game_setup
import handoff_log
import producer_brief
import producer_pool
import producer_startup
import notifications
import production
import session_limits
import workflow
from auth import (can_contribute, can_decide, permission_for_dept, permission_for_project,
                  permission_for_review, require_authenticated, resolve_actor, team_project_slugs)
from db import get_conn, utc_now
from deps import ticket_team_allowed
from routers import reviews

TOOLS = []
HANDLERS = {}


def tool(model):
    def register(fn):
        TOOLS.append({"name": fn.__name__, "description": fn.__doc__, "inputSchema": model.model_json_schema()})
        HANDLERS[fn.__name__] = lambda args, request: fn(model(**args), request)
        return fn
    return register


class Project(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    project: str = Field(min_length=1, description="One game slug")


class Page(Project):
    dept: str = ""
    limit: int = Field(50, ge=1, le=200)
    offset: int = Field(0, ge=0)


class Browse(Page):
    status: str = ""
    milestone: str = ""


class Filter(Project):
    dept: str = ""
    target_type: Literal["review", "ticket", "wo", "all"] = "all"
    milestone: str = ""


class Available(Filter, Page):
    pass


class Next(Filter):
    interactive: bool = Field(False, description="Set true for a direct request on a specific WO. Never for automatic runs.")
    wo: str = Field("", description="With target_type=wo, recheck this exact previewed order. Never substitute another.")
    paths: list[str] = Field(default_factory=list)
    branch: str = ""
    agent_name: str = Field("", description="Checkout agent and computer, e.g. Codex on Studio. Omit if unknown.")
    note: str = ""


class Check(Project):
    paths: list[str] = Field(min_length=1)
    claim_id: int | None = Field(None, description="Ignore this checkout of yours during a proposed update")


class Handoff(Project):
    claim_id: int
    reason: str = Field(min_length=1, max_length=500)


class Submit(Project):
    claim_id: int
    title: str = Field(min_length=1, max_length=200, description="For a work order, copy its exact title without the WO number. Keep it across rounds.")
    note: str = Field(min_length=1, description="What changed and what the reviewer should evaluate.")
    round_label: str = Field("", description="Review iteration, e.g. Round 2 or Round 2 · Side view.")
    commit_sha: str = Field("", description="Full reviewed Git commit ID for the merge queue")
    pr_url: str = ""
    dept: str = Field("", description="Department for a checkout with no specific department")
    diff_stat: str = Field("", max_length=4096, description="Optional git diff --stat summary for inline review")
    diff_text: str = Field("", max_length=65536, description="Optional capped unified git diff for inline review")


def context(conn, req, project):
    actor = resolve_actor(req, conn)
    require_authenticated(actor)
    if (actor.kind == "share" or actor.user_id is None or project not in team_project_slugs(actor, "contributor", conn)
            or (actor.scoped_project_slug and actor.scoped_project_slug != project)):
        raise HTTPException(403, "Contributor access required for this game")
    row = conn.execute("SELECT * FROM projects WHERE slug = ?", (project,)).fetchone()
    if not row:
        raise HTTPException(404, "Game not found")
    claims.expire_stale_claims(conn, project)
    return actor, row


def page(key, items, args):
    return {key: items[args.offset:args.offset + args.limit], "total": len(items)}


def matches(args, dept, milestone):
    return ((not args.dept or args.dept.casefold() == dept.casefold())
            and (not args.milestone or args.milestone.casefold() == (milestone or "").casefold()))


def orders(game):
    board = json.loads(game["board_json"] or "{}")
    for dept, data in (board.get("depts") or board.get("departments") or {}).items():
        if not isinstance(data, dict):
            continue
        for order in data.get("orders") or []:
            if isinstance(order, dict) and claims.WO_NUM_RE.fullmatch(str(order.get("id", ""))):
                yield dept, order, str(order.get("milestone") or board.get("milestone") or "")


def brief_reference(order):
    if order and order.get("source") == "reviewstudio":
        return {"source": "reviewstudio", "brief_revision": order["brief_revision"]}
    return {}


def candidates(conn, actor, game, args, *, live=None, plan=None, as_of=None):
    project = args.project
    if live is None:
        live = production.order_states(conn, project)
    managed = production.status_owner(conn, project) == "reviewstudio"
    plan = plan or producer_brief.DispatchPlan(conn, project)
    history = conn.execute("""SELECT target_type, target_id, work_order, state FROM claims
                              WHERE project_slug = ? AND state IN ('active','in_review','completed')
                              AND (state!='active' OR ? IS NULL OR pool_managed=1 OR expires_at>? OR id IN (SELECT claim_id FROM checkout_expiry_holds))""", (project, as_of, as_of))
    taken, busy_orders = set(), set()
    for c in history:
        taken.add((c["target_type"], c["target_id"]))
        if c["work_order"] and (c["state"] != "completed" or
                                (not managed and live.get(c["work_order"], {}).get("source") != "reviewstudio")):
            busy_orders.add(c["work_order"])

    sessions = session_limits.leases(conn, project, as_of)
    own = next((s for s in sessions if s["holder_key_id"] == actor.api_key_id), None)
    reserved = {wo for s in sessions for wo in json.loads(s["scope_json"])}
    scope = set(json.loads(own["scope_json"])) if own else set()

    def excluded(wo):
        return (bool(scope) and wo not in scope) if own else (actor.api_key_id and wo in reserved)

    # A newer round on a different order never hides an outstanding change request.
    reviewed_orders = set()
    current = {} if args.target_type == "wo" else review_flow.current_rounds(conn, project)
    rows = () if args.target_type == "wo" and managed else conn.execute(
        "SELECT * FROM reviews WHERE project_slug = ? ORDER BY created_at DESC, rowid DESC", (project,))
    changes = []
    for r in rows:
        wo = claims.normalize_wo(r["work_order"])
        if wo and not r["study_json"]:
            reviewed_orders.add(wo)
        if current.get(r["id"]) != r["id"]:
            continue
        if args.target_type not in ("all", "review") or r["status"] != "changes_requested":
            continue
        order = live.get(wo)
        if order and order["stage"] not in ("awaiting_producer", "untracked"):
            continue
        if order and (managed or order["source"] == "reviewstudio"):
            pending = [f for f in order["pending_replies"] if f["review_id"] == r["id"]]
            if not pending or (actor.kind == "agent" and not any(
                    f["assigned_key_id"] == actor.api_key_id for f in pending)):
                continue
        if plan.waits_for.get(wo):
            continue
        ms = plan.selection(wo, (order or {}).get("milestone", ""), args.milestone)
        if (excluded(wo) or ("review", r["id"]) in taken or not matches(args, r["dept"], ms)
                or not can_contribute(permission_for_review(actor, r))
                or not claims.can_checkout(actor, project, claims.checkout_departments(
                    r["dept"], (order or {}).get("dept")))
                or claims.active_claim_for_review(conn, r)):
            continue
        changes.append(dict(target_type="review", target_id=r["id"], title=r["title"], dept=r["dept"],
                            targets=plan.targets.get(wo, []),
                            work_order=wo, milestone=ms, status=r["status"], **brief_reference(order)))
    yield from reversed(changes)

    if args.target_type in ("all", "wo"):
        priority = [claims.normalize_wo(o["id"]) for _, o, _ in orders(game)]
        for wo in sorted(dict.fromkeys([*priority, *live]), key=plan.rank):
            if wo not in live or excluded(wo):
                continue
            order = live[wo]
            dept = order["dept"]
            if not plan.ready(wo) or order["worker_state"] != "none":
                continue
            ms = plan.selection(wo, order["milestone"], args.milestone)
            if (not claims.WO_NUM_RE.fullmatch(wo) or order["stage"] != "ready" or wo in busy_orders or order["claims"]
                    or (not managed and order["source"] != "reviewstudio" and wo in reviewed_orders
                        and not producer_pool.recovery(conn, project, wo))
                    or not matches(args, dept, ms)
                    or not claims.can_checkout(actor, project, claims.checkout_departments(dept))):
                continue
            yield dict(target_type="wo", target_id=wo, work_order=wo, dept=dept, milestone=ms,
                       title=order["title"], status="ready", targets=plan.targets.get(wo, []), **brief_reference(order))


class SetupQuery(Project):
    expected_key_id: int | None = Field(None, ge=1)


class BriefQuery(SetupQuery):
    compact: bool = Field(False, description="Personal choices, holds and changed work. Use the full brief for session startup.")
    limit: int = Field(8, ge=1, le=50, description="Maximum available orders. Your checkouts and answers are separate.")
    offset: int = Field(0, ge=0)


class AssignmentQuery(Project):
    claim_id: int = Field(gt=0)
    expected_key_id: int | None = Field(None, ge=1)
    include_document_text: bool = False


def _producer(args, req):
    return _verify_producer(production._authorize_read(req, args.project), args)


def _verify_producer(actor, args):
    if actor.kind != "agent" or not actor.api_key_id:
        raise HTTPException(403, "Use the producer's own API key")
    if args.expected_key_id is not None and actor.api_key_id != args.expected_key_id:
        raise HTTPException(409, "Producer key changed. Verify your connection before continuing.")
    return actor


@tool(AssignmentQuery)
def get_assignment(args, req):
    """Read the current holder's standard assignment after checkout, transfer and before resume or dispatch.
    Includes workflow.review, workflow.integration and workflow.handoff with exact holds, plus the brief, paths,
    checks, reviews and pending feedback. No write or authorization."""
    actor = _producer(args, req)
    with production.read_only_conn() as conn:
        conn.execute("BEGIN")
        return assignments.build(conn, actor, args.project, args.claim_id, args.include_document_text)


@tool(SetupQuery)
def get_game_setup(args, req):
    """Fetch game rules, effective /kit roles, skills, GitHub main and your registered machine at startup.
    Read handoff_flags before fresh work. Records setup without granting a session or claiming work."""
    with db.get_conn(immediate=True) as conn:
        actor = production._write_context(conn, req, args.project)
        _verify_producer(actor, args)
        scan = handoff_log.Scan()
        data = game_setup.for_producer(conn, args.project, actor)
        producer_startup.remember_setup(conn, args.project, actor.api_key_id, data["agent"]["profile"])
        snapshot = production.build_snapshot(conn, args.project, include_done=True)
        startup = producer_startup.reconcile(conn, args.project, actor, snapshot,
                                             producer_brief.DispatchPlan(conn, args.project), scan=scan)
        _scan_issues(req, actor, snapshot, startup, scan, data["agent"]["profile"])
        data["handoff_flags"] = startup["handoff_flags"]
        data["next_action"] = "get_producer_brief"
        return data


def _scan_issues(req, actor, snapshot, startup, scan, profile):
    req.state.handoff_scan = scan
    req.state.harness = (profile or {}).get("harness")
    if can_decide(permission_for_project(actor, snapshot["project"])):
        req.state.order_scan = workflow.order_scan(snapshot["orders"])
    req.state.checkout_scan = [(c["claim_id"], c["wo"], c["error_code"]) for c in startup["checkouts"]]


def producer_needs(startup, mine, feedback, available, session, own, departments, pool, *, interactive=False):
    """Prioritized, revision-specific hints only. Claiming and publication recheck live state."""
    scope = set(session["scope"]) if own else set()
    unsafe = {f["wo"] for f in startup["handoff_flags"]
              if f["kind"] == "stuck" or f["code"] in ("DEPENDENCY_RECHECK", "WORKER_UNCONFIRMED")}
    protected = unsafe | {r["wo"] for r in departments if r["required"] or r["state"] == "escalated"}
    returned = {i["wo"]: i for i in (pool or {}).get("items", []) if i["state"] == "returned"}
    protected.update(item["wo"] for item in (pool or {}).get("items", []) if item["state"] in ("return_due", "held") and (pool or {}).get("enabled"))
    # A verified return resolves its own worker interruption only. Keep the
    # checkpoint visible and retain all unrelated dependency and safety holds.
    for flag in startup["handoff_flags"]:
        wo = flag["wo"]
        if (wo in returned and flag["code"] == "WORKER_INTERRUPTED"
                and flag.get("worker_claim_id") == returned[wo]["claim_id"]):
            continue
        protected.add(wo)
    needs = []
    for item in feedback:
        wo = item["wo"]
        if wo and wo not in unsafe and (not scope or wo in scope) and item["round_live"] and item["next_action"] != "history":
            needs.append(dict(kind="feedback", wo=wo, feedback_id=item["feedback_id"],
                              review_id=item["review_id"]))
    for item in mine:
        question = (item.get("workflow") or {}).get("creative_question")
        wo = item["wo"]
        if question and question["state"] == "ready" and wo not in unsafe and (not scope or wo in scope):
            needs.append(dict(kind="creative_question", wo=wo, claim_id=item["claim_id"],
                              editor_result_id=question["editor_result_id"], media=question["media"]))
    # Existing checkouts never enter the ready queue. Offer a continuation only
    # to the current producer, who can compare it with the last observed turn.
    occupied = {n["wo"] for n in needs}
    for item in mine:
        wo = item["wo"]
        if ((own or interactive) and wo and wo not in protected and wo not in occupied
                and not item.get("waiting_study") and (not scope or wo in scope)
                and item["state"] == "active" and item.get("stage") in ("claimed", "running", "awaiting_check", "ready")
                and item.get("workflow") and item["workflow"]["handoff"]["state"] == "ready"
                and not item["resume"]["edit_holds"]):
            needs.append(dict(kind="resume", wo=wo, claim_id=item["claim_id"], branch=item["branch"],
                              assignment_version=item["assignment_version"], version=item["version"],
                              results=item["result_count"]))
    for item in available:
        wo = item["wo"]
        if wo not in protected and (not scope or wo in scope):
            if wo in returned:
                needs.append(dict(kind="restore", wo=wo, version=item["version"],
                                  revision=returned[wo]["verified_revision"], branch=returned[wo]["branch"]))
            else:
                needs.append(dict(kind="ready", wo=wo, version=item["version"]))
    return needs


@tool(BriefQuery)
def get_producer_brief(args, req):
    """After get_game_setup, reconcile project checkouts, answers, department requests, interrupted work, merges and sessions.
    Use needs for ranked feedback, cleared questions, resumable checkouts and available orders. Verify agent.key_id. Use compact for ordinary work. For supervised startup pass the full brief startup.revision to get_inbox as startup_revision. No checkout or dispatch authorization."""
    actor = _producer(args, req)
    with production.read_only_conn() as conn:
        conn.execute("BEGIN")
        scan = handoff_log.Scan()
        game = conn.execute("SELECT board_json FROM projects WHERE slug=?", (args.project,)).fetchone()
        # Use the full team state for eligibility, then enforce permissions on each returned item.
        snapshot = production.build_snapshot(conn, args.project, include_done=True)
        live = {o["wo"]: o for o in snapshot["orders"]}
        plan = producer_brief.DispatchPlan(conn, args.project)
        plan.documents = document_library.catalog(conn, args.project)
        registry = producer_brief.departments(snapshot)
        startup = producer_startup.reconcile(conn, args.project, actor, snapshot, plan, scan=scan)
        profile = db.producer_profile(conn, args.project, actor.api_key_id)
        _scan_issues(req, actor, snapshot, startup, scan, profile)
        import department_exchange
        mine, feedback = producer_brief.personal(conn, actor, snapshot, live, plan, registry)
        checks = workflow.integration_checks(conn, args.project) if mine else None
        personal_states = {c["claim_id"]: c for c in startup["checkouts"] if c["mine"]}
        for item in mine:
            if item["claim_id"] in personal_states:
                match = personal_states[item["claim_id"]]
                item.update(checkout_status=match["checkout_status"], error_code=match["error_code"])
            if "version" not in item:
                continue
            try:
                current = assignments.build(conn, actor, args.project, item["claim_id"], False,
                                            snapshot=snapshot, plan=plan, checks=checks)
                item["workflow"] = current["workflow"]
                item["direction"] = current["direction"]
                question = current["workflow"].get("creative_question") or {}
                if question.get("state") == "waiting":
                    item["waiting_study"] = question["review_id"]
                item["assignment_version"] = current["checkout"]["assignment_version"]
                item["result_count"] = live[item["wo"]]["result_count"]
                item["resume"] = {
                    "next_step": current["order"]["next_step"], "checkpoint": current["handoff"],
                    "latest_result": current["latest_result"], "edit_holds": current["edit_holds"],
                    "document_changes": current["document_changes"],
                }
            except HTTPException as exc:
                if exc.status_code not in (403, 409):
                    raise
                item["workflow"] = None  # Changed or inaccessible. A refresh is required.
        session = session_limits.for_key(snapshot["authorization"], actor.api_key_id)
        own = bool(session and session["holder_user_id"] == actor.user_id
                   and session["holder_key_id"] == actor.api_key_id)
        available = []
        for item in candidates(conn, actor, game, Filter(project=args.project, target_type="wo"),
                               live=live, plan=plan, as_of=snapshot["generated_at"]):
            wo = item["work_order"]
            # Off-page orders only need a WO and version for the watch signal.
            if args.compact and not args.offset <= len(available) < args.offset + args.limit:
                available.append(live[wo])
            else:
                available.append(producer_brief.describe(plan, registry, live[wo]))
        departments = department_exchange.queue(conn, args.project, actor)
        interactive = not own and session_limits.interactive(conn, args.project, actor.api_key_id)
        needs = producer_needs(startup, mine, feedback, available, session, own, departments, snapshot["idle_pool"],
                               interactive=interactive)
        paused = session_limits.compute_paused(conn, args.project, actor.api_key_id)
        result = {
            "interactive": interactive,
            "supervised": own and session_limits.supervised(conn, args.project, actor.api_key_id),
            "needs": [] if paused else needs,
            "ready_revision": producer_startup.digest([n for n in needs if n["kind"] in ("ready", "restore")]),
            "compute_paused": paused,
            "project": args.project, "agent": {"key_id": actor.api_key_id, "name": actor.api_key_name,
                "profile": profile},
            "setup_tool": "get_game_setup", "startup": startup,
            "wake_revision": producer_pool.revision(conn, args.project),
            "idle_pool": snapshot["idle_pool"] if can_decide(permission_for_project(actor, args.project)) else None,
            "department_requests": departments,
            "generated_at": snapshot["generated_at"], "cursor": snapshot["cursor"],
            "priority": plan.priority, "status_owner": snapshot["status_owner"],
            "session": {"state": "mine" if own else "another_producer" if session else "paused",
                        **({"lease_id": session["id"], "fence": session["fence"], "scope": session["scope"],
                            "max_workers": session["max_workers"], "occupied_workers": session["occupied_workers"],
                            "contact_lost": session["contact_lost"],
                            "compute_paused": paused,
                            "expires_at": session["expires_at"]} if own else {})},
            "pending_feedback": feedback, "checkouts": mine, "available": page("orders", available, args),
            "instructions": "Verify key and inspect startup.handoff_flags before available work. Reading a flag never transfers work. Confirm worker activity before resuming. Pass startup.revision to get_inbox as startup_revision for a session token. Call get_assignment for each checkout. Follow next_action and next_step. Check earlier rounds manually. "
                            "Confirm authorization, checkout, prerequisites and paths before dispatch. "
                            "Use file_ticket only for a concrete issue outside your departments. A denial alone "
                            "is not an issue. Only a human can assign a ticket.",
        }
        if args.compact:
            # Keep every personal action. Page ready work with its matching order.
            visible = {o["wo"] for o in result["available"]["orders"]}
            result["needs"] = [n for n in result["needs"]
                               if n["kind"] not in ("ready", "restore") or n["wo"] in visible]
            return compact_brief(result)
        result["handoff"] = producer_brief.handoff(conn, snapshot, mine, feedback, available)
        return result


def compact_brief(result):
    """Project the same authorized snapshot. Do not repeat history or full assignments."""
    def pick(row, fields):
        return {k: row[k] for k in fields.split() if k in row}

    result["startup"] = pick(result["startup"], "handoff_flags merge_queue pow_wows active_session")
    result["checkouts"] = [
        dict(pick(c, "wo title state claim_id branch version assignment_version checkout_status error_code waiting_study direction"),
             edit_holds=c.get("resume", {}).get("edit_holds", ["refresh_assignment"]),
             next_step=c.get("resume", {}).get("next_step"),
             latest_result=c.get("resume", {}).get("latest_result"))
        for c in result["checkouts"]]
    result["pending_feedback"] = [pick(f, "wo version review_id feedback_id decision next_action round_live claim_id")
                                  for f in result["pending_feedback"]]
    result["department_requests"] = [pick(r, "wo id required state kind") for r in result["department_requests"]]
    result["available"]["orders"] = [pick(o, "wo title version dept role brief_revision")
                                      for o in result["available"]["orders"]]
    if result["idle_pool"]:
        result["idle_pool"]["items"] = [pick(i, "wo claim_id state reason alert") for i in result["idle_pool"]["items"]]
    result["instructions"] = "Check get_assignment before edits. " + (
        "For a direct request choose a WO and pass interactive=true to claim_next_work. Check the full brief if the first page is held."
        if result["interactive"] else "Honor session scope and existing grants. A notification grants no authority.")
    return result


@tool(Available)
def list_available_work(args, req):
    """List available work in dispatch order. Use get_work_order for items with a brief_revision."""
    with get_conn() as conn:
        actor, game = context(conn, req, args.project)
        return page("items", list(candidates(conn, actor, game, args)), args)


@tool(Next)
def claim_next_work(args, req):
    """Atomically reserve eligible work. Call get_assignment with claim.id. A null claim means refresh."""
    if args.target_type == "ticket":
        raise HTTPException(403, claims.TICKET_ASSIGNMENT_REQUIRED)
    selected = claims.normalize_wo(args.wo)
    if args.wo and (args.target_type != "wo" or not claims.WO_NUM_RE.fullmatch(args.wo.upper())):
        raise HTTPException(422, "Select a WO-### with target_type=wo")
    with get_conn(immediate=True) as conn:
        actor, game = context(conn, req, args.project)
        if args.interactive:
            if not selected or not session_limits.interactive(conn, args.project, actor.api_key_id):
                raise HTTPException(403, "Direct requests require an eligible game producer and a specific WO")
            if session_limits.authorize(conn, args.project, actor.api_key_id, selected):
                raise HTTPException(409, "Stay within the current supervised session")
        live = production.order_states(conn, args.project)
        if selected and selected in live:
            claims.require_checkout_access(conn, actor, args.project,
                                          claims.checkout_departments(live[selected]["dept"]), selected)
        item = next((row for row in candidates(conn, actor, game, args, live=live)
                     if not selected or row["target_id"] == selected), None)
        if not item:
            return {"claim": None, "item": None}
        body = claims.ClaimCreateIn(project_slug=args.project, target_type=item["target_type"],
                                    target_id=item["target_id"], dept=item["dept"], paths=args.paths,
                                    branch=args.branch, note=args.note, agent_name=args.agent_name)
        claim = claims.insert_claim(conn, actor, body, live=live)
    req.state.claim = claim["id"]
    req.state.wo = claim["work_order"]
    claims.publish_claim(claim, game["owner_user_id"])
    return {"claim": claim, "item": item}


@tool(Browse)
def list_reviews(args, req):
    """Search review rounds by department, status or confirmed work-order milestone, including human review."""
    with get_conn() as conn:
        actor, game = context(conn, req, args.project)
        plan = producer_brief.DispatchPlan(conn, args.project)
        milestones = {claims.normalize_wo(o["id"]): ms for _, o, ms in orders(game)}
        result = []
        for row in conn.execute("""SELECT r.*, b.revision AS brief_revision, p.milestone AS native_milestone
                                 FROM reviews r LEFT JOIN native_review_briefs b ON b.review_id=r.id
                                 LEFT JOIN production_orders p ON p.project_slug=r.project_slug AND p.wo=r.work_order
                                 WHERE r.project_slug=? ORDER BY r.created_at DESC, r.rowid DESC""", (args.project,)):
            wo = claims.normalize_wo(row["work_order"])
            ms = plan.selection(wo, row["native_milestone"] or milestones.get(wo, ""), args.milestone)
            if ((not args.status or row["status"] == args.status) and matches(args, row["dept"], ms)
                    and can_contribute(permission_for_review(actor, row))):
                result.append({**{k: row[k] for k in ("id", "title", "thread_key", "dept", "work_order", "status", "updated_at", "answered_by_name", "answered_by_user_id", "answered_at")},
                               "milestone": ms, "targets": plan.targets.get(wo, []), "brief_revision": row["brief_revision"]})
        return page("reviews", result, args)


@tool(Browse)
def list_tickets(args, req):
    """Browse tickets manually assigned to this key by department, status or milestone."""
    with get_conn() as conn:
        actor, _ = context(conn, req, args.project)
        result = []
        plan = producer_brief.DispatchPlan(conn, args.project)
        for row in conn.execute("""SELECT t.*,r.work_order AS linked_wo FROM tickets t
                                   LEFT JOIN reviews r ON r.project_slug=t.project_slug AND r.id=t.review_id
                                   WHERE t.project_slug=? ORDER BY t.created_at DESC, t.id DESC""", (args.project,)):
            wo = claims.normalize_wo(row["linked_wo"])
            ms = plan.selection(wo, row["milestone"], args.milestone) if wo else row["milestone"]
            if ((not args.status or row["status"] == args.status) and matches(args, row["area"], ms)
                    and ticket_team_allowed(actor, args.project, row["area"], "contributor")
                    and (actor.kind != "agent" or claims.assigned_ticket(conn, actor, row))
                    and (not row["advisory"] or row["forwarded_at"])):
                result.append({**{k: row[k] for k in ("id", "title", "details", "area", "priority", "status",
                               "review_id", "author_name", "author_user_id", "author_key_id", "author_role")},
                               "milestone": ms, "targets": plan.targets.get(wo, [])})
        return page("tickets", result, args)


def mine(actor, row):
    return (row["claimed_by_user_id"] == actor.user_id and
            (actor.kind != "agent" or row["claimed_by_key_id"] == actor.api_key_id))


def visible(actor, row):
    return (mine(actor, row) or can_contribute(permission_for_project(actor, row["project_slug"]))
            or bool(row["dept"] and can_contribute(permission_for_dept(actor, row["project_slug"], row["dept"]))))


def activity(args, req, personal):
    with get_conn() as conn:
        actor, _ = context(conn, req, args.project)
        rows = conn.execute("""SELECT c.*, h.brief_revision FROM claims c
            LEFT JOIN native_order_heads h ON h.project_slug=c.project_slug AND h.wo=c.work_order
            WHERE c.project_slug=?
            ORDER BY COALESCE(NULLIF(closed_at,''),heartbeat_at) DESC, id DESC""", (args.project,))
        items = []
        for row in rows:
            if args.dept and row["dept"] != args.dept:
                continue
            if personal:
                if not mine(actor, row) or row["state"] not in claims.ACTIVE_STATES:
                    continue
            elif not visible(actor, row):
                continue
            item = claims.serialize_claim(row)
            if personal and row["pool_managed"]:
                old = producer_pool.recovery(conn, args.project, row["work_order"])
                if old and not producer_pool.restored(conn, row):
                    item["restore_revision"] = old["revision"]
            if row["brief_revision"] is not None:
                item.update(source="reviewstudio", brief_revision=row["brief_revision"])
            items.append(item)
        result = page("claims", claims.annotate_status(conn, items), args)
        if personal and actor.kind == "agent":
            result["agent"] = {"key_id": actor.api_key_id, "name": actor.api_key_name}
        return result


@tool(Page)
def get_my_work(args, req):
    """Resume this key's checkouts. Use get_assignment with each current claim ID."""
    return activity(args, req, True)


@tool(Page)
def get_team_activity(args, req):
    """List visible checkouts including closed work, most recently updated first."""
    return activity(args, req, False)


def checkout(conn, actor, args, *, own=True):
    row = conn.execute("SELECT * FROM claims WHERE project_slug=? AND id=?", (args.project, args.claim_id)).fetchone()
    if not row or not visible(actor, row):
        raise HTTPException(404, "Checkout not found")
    if own and not mine(actor, row):
        raise HTTPException(403, "Use the holding agent or request a handoff")
    if row["state"] not in claims.ACTIVE_STATES:
        raise HTTPException(409, "Checkout is closed")
    return row


@tool(Check)
def check_conflicts(args, req):
    """Preview path overlaps without reserving files. Only successful checkout or heartbeat reserves paths."""
    with get_conn() as conn:
        actor, _ = context(conn, req, args.project)
        if args.claim_id is not None:
            checkout(conn, actor, args)
        paths = claims.normalize_paths(args.paths, validate=True)
        conflicts = claims.find_path_warnings(conn, args.project, paths, args.claim_id)
        return {"available": not conflicts, "conflicts": conflicts}


@tool(Handoff)
def request_handoff(args, req):
    """Notify the current human holder of a transfer request. Ownership stays unchanged until human reassignment."""
    with get_conn(immediate=True) as conn:
        actor, _ = context(conn, req, args.project)
        row = checkout(conn, actor, args, own=False)
        sender = actor.api_key_name or actor.display_name
        notified = notifications.notify(conn, [row["claimed_by_user_id"]], "reply",
            title=f"{sender} requests checkout #{args.claim_id} ({row['target_id']})",
            body=f"{args.reason} (user {actor.user_id}, key {actor.api_key_id})",
            actor_name=sender, project_slug=args.project, target_type="claim", target_id=str(args.claim_id))
    notifications.push(notified)
    return {"claim_id": args.claim_id, "notified": bool(notified), "transferred": False}


@tool(Submit)
async def submit_for_review(args, req):
    """Create a text review on your checkout and move it to in_review. Use local create_review for media."""
    def metadata():
        with get_conn() as conn:
            actor, game = context(conn, req, args.project)
            row = checkout(conn, actor, args)
            thread = ""
            if row["target_type"] == "review":
                prior = conn.execute("SELECT * FROM reviews WHERE id=?", (row["target_id"],)).fetchone()
            elif row["target_type"] == "ticket":
                prior = conn.execute("""SELECT r.* FROM tickets t JOIN reviews r ON t.review_id=r.id
                                        WHERE t.id=? AND r.project_slug=?""", (row["target_id"], args.project)).fetchone()
            else:
                prior = None
            if prior:
                thread = prior["thread_key"]
            dept = row["dept"]
            if row["work_order"]:
                # A linked ticket or historical review can have a different department.
                order = production.order_states(conn, args.project).get(row["work_order"])
                if order and order["dept"]:
                    dept = order["dept"]
            if not dept or dept == "unsure":
                dept = args.dept or "general"
            return json.dumps(dict(project=game["name"], project_slug=args.project, title=args.title,
                                   note=args.note, round_label=args.round_label, dept=dept,
                                   agent=row["agent_name"], commit_sha=args.commit_sha,
                                   work_order=row["work_order"], thread_key=thread, branch=row["branch"],
                                   pr_url=args.pr_url or row["pr_url"], diff_stat=args.diff_stat,
                                   diff_text=args.diff_text, supersede_previous=True))

    return await reviews.publish_review(req, await asyncio.to_thread(metadata), files=[], attachments=[],
                                        expected_claim=args.claim_id)


class WaitForChange(Project):
    expected_key_id: int = Field(gt=0)
    after: int = Field(ge=0)
    timeout_seconds: int = Field(20, ge=0, le=25)


@tool(WaitForChange)
async def wait_for_producer_change(args, req):
    """Wait for a game change after get_producer_brief.wake_revision. Lead only.
    An invalidation hint only. Refresh the brief and inbox on change. Never renews a lease."""
    def check():
        actor = _producer(args, req)
        if not can_decide(permission_for_project(actor, args.project)):
            raise HTTPException(403, "Producer notifications require lead access")
        return current()

    def current():
        with production.read_only_conn() as conn:
            return producer_pool.revision(conn, args.project)

    revision = await asyncio.to_thread(check)
    loop = asyncio.get_running_loop()
    deadline = loop.time() + args.timeout_seconds
    while revision == args.after and (remaining := deadline - loop.time()) > 0:
        if await req.is_disconnected():
            break
        await asyncio.sleep(min(1, remaining))
        revision = await asyncio.to_thread(current)
    # Recheck access after a long wait, including a revoked or replaced key.
    revision = await asyncio.to_thread(check)
    return {"changed": revision != args.after, "wake_revision": revision}


class Workspace(Project):
    claim_id: int = Field(gt=0)
    assignment_version: int = Field(ge=0)
    machine: str = Field(min_length=1, max_length=160, pattern=r"^[a-zA-Z0-9_.-]+$")
    worktree: str = Field(min_length=1, max_length=1024, pattern=r"^[^\r\n]+$")
    branch: str = Field(min_length=1, max_length=160)
    revision: str = Field(pattern=r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
    dirty: bool
    remote_verified: bool
    stopped: bool = False
    recover_run_id: int | None = Field(None, gt=0, description="Explicit recovery of one confirmed stopped, quota-blocked worker.")
    recover_version: int | None = Field(None, gt=0)


class ComputePause(Project):
    client: Literal["agy", "claude", "codex"]
    reset_at: int = Field(gt=0)


@tool(ComputePause)
def report_compute_pause(args, req):
    """Report a confirmed limit for the calling pairing only. Does not renew, stop or transfer work."""
    with get_conn(immediate=True) as conn:
        actor = production._write_context(conn, req, args.project)
        profile = db.producer_profile(conn, args.project, actor.api_key_id)
        if not profile or profile["harness"].lower() != args.client or actor.scoped_project_slug != args.project:
            raise HTTPException(403, "Use your own paired harness")
        now = int(db.parse_utc(utc_now()).timestamp())
        if not now < args.reset_at <= now + 7*86400 + 60:
            raise HTTPException(422, "Expected a future reset within one week")
        key = actor.api_key_id
        row = conn.execute("SELECT quota_until FROM listeners WHERE game=? AND key_id=?",
                           (args.project, key)).fetchone()
        until = max(row[0] if row else 0, args.reset_at)
        if not row or row[0] != until:
            # No fake poll, no listener availability and no delivery claim.
            conn.execute("""INSERT INTO listeners(game,key_id,client,quota_until) VALUES (?,?,?,?)
                ON CONFLICT(game,key_id) DO UPDATE SET quota_until=excluded.quota_until""",
                         (args.project, key, args.client, until))
            production.record_event(conn, args.project, "compute_paused", "",
                                    dict(client=args.client, key_id=key, reset_at=until), actor)
        return {"quota_until": until}


@tool(Workspace)
def record_checkout_location(args, req):
    """Report the local adapter's Git inspection. Only confirm stopped after every writer has exited."""
    with get_conn(immediate=True) as conn:
        actor = production._write_context(conn, req, args.project)
        return producer_pool.save(conn, actor, args)
