"""MCP work discovery and assignment. A board is a snapshot, claims are live."""
from __future__ import annotations

import asyncio
import json
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

import claims
import notifications
import production
from auth import (can_contribute, permission_for_dept, permission_for_project,
                  permission_for_review, require_authenticated, resolve_actor, team_project_slugs)
from db import get_conn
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
    paths: list[str] = Field(default_factory=list)
    branch: str = ""
    agent_name: str = Field("", description="Checkout agent and computer, e.g. Codex on Avern. Omit if unknown.")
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
            and (not args.milestone or args.milestone.casefold() == milestone.casefold()))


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


def candidates(conn, actor, game, args, *, live=None):
    project = args.project
    if live is None:
        live = production.order_states(conn, project)
    managed = production.status_owner(conn, project) == "reviewstudio"
    milestones = {wo: o["milestone"] for wo, o in live.items()}
    history = conn.execute("""SELECT target_type, target_id, work_order, state FROM claims
                              WHERE project_slug = ? AND state IN ('active','in_review','completed')""", (project,))
    taken, busy_orders = set(), set()
    for c in history:
        taken.add((c["target_type"], c["target_id"]))
        if c["work_order"] and (c["state"] != "completed" or
                                (not managed and live.get(c["work_order"], {}).get("source") != "reviewstudio")):
            busy_orders.add(c["work_order"])

    # Only the newest round in a thread can create an assignment. A stale ready
    # board entry must not reopen work waiting for review or already approved.
    seen_threads, reviewed_orders = set(), set()
    rows = conn.execute("SELECT * FROM reviews WHERE project_slug = ? ORDER BY created_at DESC, rowid DESC", (project,))
    changes = []
    for r in rows:
        wo = claims.normalize_wo(r["work_order"])
        if wo:
            reviewed_orders.add(wo)
        thread = r["thread_key"] or r["id"]
        if thread in seen_threads:
            continue
        seen_threads.add(thread)
        if args.target_type not in ("all", "review") or r["status"] != "changes_requested":
            continue
        order = live.get(wo)
        if order and order["stage"] not in ("awaiting_producer", "untracked"):
            continue
        if order and (managed or order["source"] == "reviewstudio") and not any(f["review_id"] == r["id"] for f in order["pending_replies"]):
            continue
        ms = milestones.get(wo, "")
        if (("review", r["id"]) in taken or not matches(args, r["dept"], ms)
                or not can_contribute(permission_for_review(actor, r))
                or claims.active_claim_for_review(conn, r)):
            continue
        changes.append(dict(target_type="review", target_id=r["id"], title=r["title"], dept=r["dept"],
                            work_order=wo, milestone=ms, status=r["status"], **brief_reference(order)))
    yield from reversed(changes)

    if args.target_type in ("all", "ticket"):
        rows = conn.execute("""SELECT * FROM tickets WHERE project_slug = ? AND status='inbox'
            AND collected_at IS NULL AND (COALESCE(advisory,0)=0 OR forwarded_at IS NOT NULL)
            ORDER BY CASE priority WHEN 'urgent' THEN 0 WHEN 'now' THEN 0 WHEN 'soon' THEN 1 ELSE 2 END,
                     created_at, id""", (project,))
        for t in rows:
            area = t["area"] or "unsure"
            if t["review_id"]:
                linked = conn.execute("SELECT work_order FROM reviews WHERE project_slug=? AND id=?",
                                      (project, t["review_id"])).fetchone()
                if linked and live.get(claims.normalize_wo(linked["work_order"]), {}).get("stage") in ("blocked", "done"):
                    continue
            if (("ticket", t["id"]) in taken or not matches(args, area, t["milestone"])
                    or not ticket_team_allowed(actor, project, area, "contributor")
                    or claims.active_claim_for_ticket(conn, project, t["id"])):
                continue
            yield dict(target_type="ticket", target_id=t["id"], title=t["title"], dept=area,
                       author_name=t["author_name"], author_user_id=t["author_user_id"], priority=t["priority"], milestone=t["milestone"], review_id=t["review_id"], status=t["status"])

    if args.target_type in ("all", "wo"):
        # Preserve board priority, then consider newly imported orders absent from the board.
        priority = [claims.normalize_wo(o["id"]) for _, o, _ in orders(game)]
        for wo in dict.fromkeys([*priority, *live]):
            if wo not in live:
                continue
            order = live[wo]
            dept, ms = order["dept"], order["milestone"]
            if (not claims.WO_NUM_RE.fullmatch(wo) or order["stage"] != "ready" or wo in busy_orders or order["claims"]
                    or (not managed and order["source"] != "reviewstudio" and wo in reviewed_orders) or not matches(args, dept, ms)
                    or not can_contribute(permission_for_dept(actor, project, dept))):
                continue
            yield dict(target_type="wo", target_id=wo, work_order=wo, dept=dept, milestone=ms,
                       title=order["title"], status="ready", **brief_reference(order))


@tool(Available)
def list_available_work(args, req):
    """List available work in dispatch order. Use get_work_order for items with a brief_revision."""
    with get_conn() as conn:
        actor, game = context(conn, req, args.project)
        return page("items", list(candidates(conn, actor, game, args)), args)


@tool(Next)
def claim_next_work(args, req):
    """Atomically reserve the first eligible item. Returns claim=null when empty. Reserve paths before editing."""
    with get_conn(immediate=True) as conn:
        actor, game = context(conn, req, args.project)
        item = next(candidates(conn, actor, game, args), None)
        if not item:
            return {"claim": None, "item": None}
        body = claims.ClaimCreateIn(project_slug=args.project, target_type=item["target_type"],
                                    target_id=item["target_id"], dept=item["dept"], paths=args.paths,
                                    branch=args.branch, note=args.note, agent_name=args.agent_name)
        claim = claims.insert_claim(conn, actor, body)
    claims.publish_claim(claim, game["owner_user_id"])
    return {"claim": claim, "item": item}


@tool(Browse)
def list_reviews(args, req):
    """Search review rounds by department, status or published work-order milestone, including human review."""
    with get_conn() as conn:
        actor, game = context(conn, req, args.project)
        milestones = {claims.normalize_wo(o["id"]): ms for _, o, ms in orders(game)}
        result = []
        for row in conn.execute("""SELECT r.*, b.revision AS brief_revision, p.milestone AS native_milestone
                                 FROM reviews r LEFT JOIN native_review_briefs b ON b.review_id=r.id
                                 LEFT JOIN production_orders p ON p.project_slug=b.project_slug AND p.wo=b.wo
                                 WHERE r.project_slug=? ORDER BY r.created_at DESC, r.rowid DESC""", (args.project,)):
            ms = (row["native_milestone"] if row["brief_revision"] is not None
                  else milestones.get(claims.normalize_wo(row["work_order"]), ""))
            if ((not args.status or row["status"] == args.status) and matches(args, row["dept"], ms)
                    and can_contribute(permission_for_review(actor, row))):
                result.append({**{k: row[k] for k in ("id", "title", "thread_key", "dept", "work_order", "status", "updated_at", "answered_by_name", "answered_by_user_id", "answered_at")},
                               "milestone": ms, "brief_revision": row["brief_revision"]})
        return page("reviews", result, args)


@tool(Browse)
def list_tickets(args, req):
    """Browse team tickets by department, status or milestone, including details for resumed work."""
    with get_conn() as conn:
        actor, _ = context(conn, req, args.project)
        result = []
        for row in conn.execute("SELECT * FROM tickets WHERE project_slug=? ORDER BY created_at DESC, id DESC", (args.project,)):
            if ((not args.status or row["status"] == args.status) and matches(args, row["area"], row["milestone"])
                    and ticket_team_allowed(actor, args.project, row["area"], "contributor")
                    and (not row["advisory"] or row["forwarded_at"])):
                result.append({k: row[k] for k in ("id", "title", "details", "area", "milestone", "priority", "status", "review_id", "author_name", "author_user_id", "author_key_id", "author_role")})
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
            if row["brief_revision"] is not None:
                item.update(source="reviewstudio", brief_revision=row["brief_revision"])
            items.append(item)
        result = page("claims", items, args)
        if personal and actor.kind == "agent":
            result["agent"] = {"key_id": actor.api_key_id, "name": actor.api_key_name}
        return result


@tool(Page)
def get_my_work(args, req):
    """Resume this key's checkouts. For a brief_revision, fetch the instructions with get_work_order."""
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
