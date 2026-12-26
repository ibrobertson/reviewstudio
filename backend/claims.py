"""Team work checkouts (renewable leases), exclusive path reservations, and sequential WO minting (v1.15.0)."""
from __future__ import annotations

import activity_log

import json
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from auth import (
    Actor,
    active_agent_key,
    default_agents,
    can_contribute,
    can_decide,
    has_project_team_access,
    owns_project,
    permission_for_dept,
    permission_for_project,
    project_owner_id,
    build_user_actor,
    require_authenticated,
    resolve_actor,
    team_project_slugs,
)
from db import producer_profile, get_conn, utc_now
import events
import notifications
import session_limits
from security import validate_http_url

router = APIRouter()

DEFAULT_LEASE_HOURS = 24
TARGET_TYPES = ("review", "ticket", "wo")
ACTIVE_STATES = ("active", "in_review")
VALID_LIST_STATES = ("active", "in_review", "completed", "released", "expired", "all")
WO_NUM_RE = re.compile(r"\bWO[-_ ]?(\d+)\b", re.IGNORECASE)

_broadcast_fn: Callable[[str, dict[str, Any], int | None], None] = events.broadcast_event


def configure(broadcast_fn: Callable[[str, dict[str, Any], int | None], None]) -> None:
    global _broadcast_fn
    _broadcast_fn = broadcast_fn


def _broadcast(event: str, payload: dict[str, Any], owner_uid: int | None = None) -> None:
    if _broadcast_fn:
        _broadcast_fn(event, payload, owner_uid)


def normalize_wo(raw: str) -> str:
    s = (raw or "").strip().upper()
    if not s:
        return ""
    m = WO_NUM_RE.search(s)
    if m:
        return f"WO-{int(m.group(1)):03d}"
    return s[:40]


def _extract_wo_int(raw: str) -> int:
    m = WO_NUM_RE.search(raw or "")
    return int(m.group(1)) if m else 0


def normalize_paths(paths: list[str] | None, *, validate: bool = False) -> list[str]:
    # Older rows may have noncanonical paths. Keep them readable during upgrades.
    out = []
    for raw in paths or []:
        path = str(raw).strip().replace(chr(92), "/")
        parts = [part for part in path.split("/") if part and part != "."]
        normalized = "/".join(parts)
        if validate and (not normalized or path.startswith("/") or ":" in path
                         or ".." in parts or len(normalized) > 240
                         or any(c in path for c in "*?[]")):
            raise HTTPException(422, "Use literal repository-relative paths of 1–240 characters")
        if normalized and normalized not in out:
            out.append(normalized)
    if validate and len(out) > 40:
        raise HTTPException(422, "Reserve at most 40 paths or use a parent folder")
    return out


def paths_overlap(a: str, b: str) -> bool:
    al, bl = a.lower(), b.lower()
    return al == bl or al.startswith(bl + "/") or bl.startswith(al + "/")


def manual_completion(conn, row):
    import workflow
    return not (workflow.managed(conn, row["project_slug"], row["work_order"])
                or conn.execute("SELECT 1 FROM reviews WHERE id=? AND project_slug=? AND commit_sha!=''",
                                (row["submitted_review"], row["project_slug"])).fetchone())


def lease_expiry(hours: int = DEFAULT_LEASE_HOURS) -> str:
    h = max(1, min(168, int(hours or DEFAULT_LEASE_HOURS)))
    return (datetime.now(timezone.utc) + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")


def expire_stale_claims(conn: sqlite3.Connection, project_slug: str = "") -> int:
    """Expire 'active' claims past their lease. Claims in 'in_review' wait for human approval without expiring."""
    now = utc_now()
    if project_slug:
        import producer_pool
        producer_pool.sweep(conn, project_slug, now)
        cur = conn.execute(
            """UPDATE claims SET state = 'expired', closed_at = expires_at
               WHERE project_slug = ? AND state = 'active' AND pool_managed=0 AND expires_at <= ?
                 AND id NOT IN (SELECT claim_id FROM checkout_expiry_holds WHERE claim_id IS NOT NULL)""",
            (project_slug, now),
        )
    else:
        cur = conn.execute(
            """UPDATE claims SET state = 'expired', closed_at = expires_at
               WHERE state = 'active' AND pool_managed=0 AND expires_at <= ?
                 AND id NOT IN (SELECT claim_id FROM checkout_expiry_holds WHERE claim_id IS NOT NULL)""",
            (now,),
        )
    return cur.rowcount or 0


def serialize_claim(row: sqlite3.Row | dict[str, Any], *, as_of: float | None = None) -> dict[str, Any]:
    d = dict(row)
    try:
        paths = json.loads(d.get("paths_json") or "[]")
        if not isinstance(paths, list):
            paths = []
    except Exception:
        paths = []
    remaining_sec = 0
    if d.get("state") == "active" and d.get("expires_at"):
        try:
            exp_dt = datetime.strptime(d["expires_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            now = datetime.now(timezone.utc) if as_of is None else datetime.fromtimestamp(as_of, timezone.utc)
            remaining_sec = max(0, int((exp_dt - now).total_seconds()))
        except ValueError:
            remaining_sec = 0
    return {
        "id": d["id"],
        "project_slug": d["project_slug"],
        "target_type": d["target_type"],
        "target_id": d["target_id"],
        "work_order": d.get("work_order") or "",
        "dept": d.get("dept") or "",
        "claimed_by_user_id": d["claimed_by_user_id"],
        "claimed_by_key_id": d.get("claimed_by_key_id"),
        "pool_managed": bool(d.get("pool_managed")),
        "assignment_version": d.get("assignment_version", 0),
        "claimed_by_name": d.get("claimed_by_name") or "",
        "claimed_by_username": d.get("claimed_by_username") or "",
        "agent_name": d.get("agent_name") or "",
        "branch": d.get("branch") or "",
        "pr_url": d.get("pr_url") or "",
        "paths": paths,
        "note": d.get("note") or "",
        "state": d["state"],
        "is_active": d["state"] in ACTIVE_STATES,
        "claimed_at": d["claimed_at"],
        "heartbeat_at": d["heartbeat_at"],
        "expires_at": d["expires_at"],
        "remaining_seconds": remaining_sec,
        "closed_at": d.get("closed_at"),
    }


def find_path_warnings(
    conn: sqlite3.Connection,
    project_slug: str,
    paths: list[str],
    exclude_claim_id: int | None = None,
) -> list[dict[str, Any]]:
    if not paths:
        return []
    rows = conn.execute(
        """SELECT * FROM claims
           WHERE project_slug = ? AND state IN ('active', 'in_review')""",
        (project_slug,),
    ).fetchall()
    warnings: list[dict[str, Any]] = []
    for r in rows:
        if exclude_claim_id is not None and r["id"] == exclude_claim_id:
            continue
        try:
            raw_other = json.loads(r["paths_json"] or "[]")
        except Exception:
            raw_other = []
        other_paths = normalize_paths(raw_other if isinstance(raw_other, list) else [])
        if not other_paths:
            continue
        overlaps: list[str] = []
        for a in paths:
            for b in other_paths:
                if paths_overlap(a, b):
                    label = a if a == b else f"{a} ↔ {b}"
                    if label not in overlaps:
                        overlaps.append(label)
        if overlaps:
            warnings.append({
                "claim_id": r["id"],
                "target_type": r["target_type"],
                "target_id": r["target_id"],
                "work_order": r["work_order"] or "",
                "claimed_by_user_id": r["claimed_by_user_id"],
                "claimed_by_name": r["claimed_by_name"] or "",
                "branch": r["branch"] or "",
                "pr_url": r["pr_url"] or "",
                "overlapping_paths": overlaps,
            })
    return warnings


def active_claim_for_review(conn: sqlite3.Connection, review_row: sqlite3.Row | dict[str, Any],
                            *, as_of: str | None = None) -> sqlite3.Row | None:
    proj = review_row["project_slug"]
    if as_of is None:
        expire_stale_claims(conn, proj)
    rid = review_row["id"]
    wo = normalize_wo(review_row["work_order"] or "")
    # A discussion can span multiple orders. Only unnumbered rounds share a thread reservation.
    thread = review_row["thread_key"] or ""
    return conn.execute(
        """WITH rounds AS (
               SELECT id FROM reviews WHERE project_slug = :project
               AND (id = :rid OR (:wo = '' AND :thread != '' AND thread_key = :thread
                    AND coalesce(work_order, '') = ''))
           )
           SELECT claims.*, users.username AS claimed_by_username
           FROM claims JOIN users ON users.id = claims.claimed_by_user_id
           WHERE project_slug = :project AND state IN ('active', 'in_review')
           AND (state='in_review' OR pool_managed=1 OR expires_at > :now OR claims.id IN (SELECT claim_id FROM checkout_expiry_holds))
           AND ((:wo != '' AND work_order = :wo)
                OR (target_type = 'review' AND target_id IN (SELECT id FROM rounds))
                OR (target_type = 'ticket' AND target_id IN (
                    SELECT id FROM tickets WHERE project_slug = :project
                    AND review_id IN (SELECT id FROM rounds))))
           ORDER BY (target_type = 'review' AND target_id = :rid) DESC, claims.id DESC LIMIT 1""",
        {"project": proj, "rid": rid, "thread": thread, "wo": wo, "now": as_of or utc_now()},
    ).fetchone()


def review_assignment(conn, review, *, as_of=None):
    """An explicit checkout always wins, including one assigned to a human alone."""
    claim = active_claim_for_review(conn, review, as_of=as_of)
    if claim:
        return claim["claimed_by_user_id"], claim["claimed_by_key_id"], "checkout", claim["id"]
    game = review["project_slug"]
    uid = review["created_by_user_id"] or project_owner_id(conn, game)
    key = review["created_by_key_id"]
    if key is not None:
        return uid, key, "poster", None
    key = default_agents(conn, uid).get(game) if uid else None
    return uid, key, "default" if key else "unassigned", None


def review_recipient(conn, review, *, as_of=None):
    return review_assignment(conn, review, as_of=as_of)[:2]


def active_claim_for_ticket(conn: sqlite3.Connection, project_slug: str, ticket_id: str) -> sqlite3.Row | None:
    return conn.execute(
        """SELECT * FROM claims
           WHERE project_slug = ? AND target_type = 'ticket' AND target_id = ?
             AND (state='in_review' OR (state='active' AND (pool_managed=1 OR expires_at>? OR id IN (SELECT claim_id FROM checkout_expiry_holds))))
           ORDER BY id DESC LIMIT 1""",
        (project_slug, ticket_id, utc_now()),
    ).fetchone()


def assigned_ticket(conn, actor, ticket):
    active = active_claim_for_ticket(conn, ticket["project_slug"], ticket["id"])
    return active is not None and can_act_on_claim(conn, actor, active)[0]


def ticket_assignment(conn, actor, ticket):
    project = ticket["project_slug"]
    if not can_checkout(actor, project, checkout_departments(ticket["area"])):
        return {"active_claim": None, "can_assign": False}
    active = active_claim_for_ticket(conn, project, ticket["id"])
    return {"active_claim": serialize_claim(active) if active else None,
            "can_assign": not active and ticket["status"] != "filed" and can_assign_ticket(
                actor, ticket["project_slug"], checkout_departments(ticket["area"]))}


def annotate_status(conn, items):
    """Resolve in batches so a list request and its detail use the same classification."""
    import workflow
    games = {item["project_slug"] for item in items if item["is_active"]}
    for game in games:
        states = workflow.checkout_states(conn, game)
        for item in items:
            if item["project_slug"] == game and item["is_active"]:
                item.update(states.get(item["id"], {}))
    return items


def active_claims_for_project(conn: sqlite3.Connection, project_slug: str) -> list[dict[str, Any]]:
    expire_stale_claims(conn, project_slug)
    rows = conn.execute(
        """SELECT * FROM claims
           WHERE project_slug = ? AND state IN ('active', 'in_review')
           ORDER BY claimed_at DESC, id DESC""",
        (project_slug,),
    ).fetchall()
    return [serialize_claim(r) for r in rows]


def reserve_branch(conn, project, branch, exclude_id=None):
    name = branch.strip()
    if len(name) > 160:
        raise HTTPException(422, "Branch names must fit in 160 characters")
    if name and conn.execute(
        """SELECT 1 FROM claims WHERE project_slug=? AND branch=? COLLATE NOCASE
           AND state IN ('active','in_review') AND id != ?""", (project, name, exclude_id or -1)
    ).fetchone():
        raise HTTPException(409, "Another checkout already holds this branch")
    return name


def ensure_idle(conn, *, claim_id=None, review_id=None):
    if conn.execute("SELECT 1 FROM merge_locks WHERE claim_id=? OR review_id=?", (claim_id, review_id)).fetchone():
        raise HTTPException(409, "An integration is in progress. Finish or recover it first.")


def on_review_uploaded(
    conn: sqlite3.Connection,
    review_row: sqlite3.Row,
    actor: Actor,
    branch: str = "",
    pr_url: str = "",
) -> dict[str, Any] | None:
    """Only a submission takes the checkout into review. A study keeps its current owner and state."""
    cand = active_claim_for_review(conn, review_row)
    if not cand:
        return None
    ensure_idle(conn, claim_id=cand["id"])
    holder, lead = can_act_on_claim(conn, actor, cand)
    if not (holder or lead):
        raise HTTPException(409, "Another checkout holds this review. Request a handoff before uploading.")
    now = utc_now()
    if review_row["study_json"]:
        return serialize_claim(cand)
    new_branch = reserve_branch(conn, cand["project_slug"], branch or cand["branch"], cand["id"])
    new_pr = (pr_url or "").strip() or cand["pr_url"]
    conn.execute(
        """UPDATE claims
           SET state = 'in_review', submitted_review=?, heartbeat_at = ?, expires_at = ?, branch = ?, pr_url = ?
           WHERE id = ?""",
        (review_row["id"], now, lease_expiry(DEFAULT_LEASE_HOURS), new_branch, new_pr, cand["id"]),
    )
    updated = conn.execute("SELECT * FROM claims WHERE id = ?", (cand["id"],)).fetchone()
    return serialize_claim(updated) if updated else None


def _max_wo_in_board(board: dict[str, Any]) -> int:
    max_num = 0
    if not isinstance(board, dict):
        return 0
    for dept_data in (board.get("depts") or board.get("departments") or {}).values():
        if isinstance(dept_data, dict):
            for order in dept_data.get("orders") or []:
                if isinstance(order, dict):
                    max_num = max(max_num, _extract_wo_int(str(order.get("id") or "")))
    for item in board.get("attention") or []:
        if isinstance(item, dict):
            max_num = max(max_num, _extract_wo_int(str(item.get("id") or "")))
    return max_num


def bump_wo_counter_from_board(conn: sqlite3.Connection, project_slug: str, board: dict[str, Any]) -> None:
    """Keep projects.next_wo_number ahead of any WO already present in the repo's published board."""
    max_num = _max_wo_in_board(board)
    if max_num > 0:
        conn.execute(
            "UPDATE projects SET next_wo_number = MAX(COALESCE(next_wo_number, 1), ?) WHERE slug = ?",
            (max_num + 1, project_slug),
        )


def _seed_wo_counter(conn: sqlite3.Connection, project_slug: str) -> int:
    prow = conn.execute("SELECT next_wo_number, board_json FROM projects WHERE slug = ?", (project_slug,)).fetchone()
    if not prow:
        raise HTTPException(404, f"Project '{project_slug}' not found")
    current = int(prow["next_wo_number"] or 1)
    max_seen = current - 1
    # Production includes orders that have never been claimed, reviewed or published on the board.
    for r in conn.execute("SELECT wo FROM production_orders WHERE project_slug = ?", (project_slug,)):
        max_seen = max(max_seen, _extract_wo_int(r["wo"]))
    for r in conn.execute("SELECT work_order FROM reviews WHERE project_slug = ? AND work_order != ''", (project_slug,)):
        max_seen = max(max_seen, _extract_wo_int(r["work_order"]))
    for r in conn.execute("SELECT work_order, target_id FROM claims WHERE project_slug = ?", (project_slug,)):
        max_seen = max(max_seen, _extract_wo_int(r["work_order"]), _extract_wo_int(r["target_id"]))
    try:
        board = json.loads(prow["board_json"] or "{}")
        max_seen = max(max_seen, _max_wo_in_board(board))
    except Exception:
        pass
    return max(current, max_seen + 1)


def mint_next_wo(conn: sqlite3.Connection, project_slug: str) -> tuple[str, int]:
    num = _seed_wo_counter(conn, project_slug)
    conn.execute("UPDATE projects SET next_wo_number = ? WHERE slug = ?", (num + 1, project_slug))
    return f"WO-{num:03d}", num


class ClaimCreateIn(BaseModel):
    project_slug: str
    target_type: str = Field(..., description="'review' | 'ticket' | 'wo'")
    target_id: str
    work_order: str = ""
    dept: str = ""
    agent_name: str = ""
    branch: str = ""
    pr_url: str = ""
    paths: list[str] = Field(default_factory=list)
    note: str = ""
    lease_hours: int = DEFAULT_LEASE_HOURS
    # Omit for the saved default. Explicit null keeps this checkout human-only.
    assign_key_id: int | None = Field(None, ge=1)
    strict_paths: bool = True  # Legacy input. Reservations are always exclusive.


class ClaimHeartbeatIn(BaseModel):
    branch: str | None = None
    pr_url: str | None = None
    paths: list[str] | None = None
    note: str | None = None
    agent_name: str | None = None
    state: str | None = None  # 'active' | 'in_review'
    lease_hours: int = DEFAULT_LEASE_HOURS


class ConfirmStopped(BaseModel):
    stopped_workers: dict[str, int] = Field(default_factory=dict)


class ReleaseIn(ConfirmStopped):
    unstarted: bool = False


class ClaimReassignIn(ConfirmStopped):
    user_id: int
    key_id: int | None = None
    note: str = ""


def can_act_on_claim(
    conn: sqlite3.Connection,
    actor: Actor,
    claim_row: sqlite3.Row,
    *,
    allow_revoked_holder: bool = False,
    orders=None,
) -> tuple[bool, bool]:
    """Return (is_holder, is_lead_or_owner) for this claim, enforcing project scoping and active access."""
    proj = claim_row["project_slug"]
    if actor.scoped_project_slug and actor.scoped_project_slug != proj:
        return False, False
    dept = (claim_row["dept"] or "").strip().lower()
    perm = permission_for_dept(actor, proj, dept) if dept and dept != "unsure" else permission_for_project(actor, proj)
    is_lead = owns_project(actor, proj) or can_decide(perm)
    raw_holder = actor.user_id is not None and claim_row["claimed_by_user_id"] == actor.user_id
    if actor.kind == "agent":
        raw_holder = raw_holder and actor.api_key_id is not None and actor.api_key_id == claim_row["claimed_by_key_id"]
        is_lead = False  # Only an interactive user can override a checkout.
    if (raw_holder or is_lead) and not can_contribute(permission_for_project(actor, proj)):
        scope = claim_departments(conn, claim_row, orders)
        if not can_checkout(actor, proj, scope):
            return raw_holder and allow_revoked_holder, False
    return raw_holder, is_lead


def _actor_display_name(conn: sqlite3.Connection, actor: Actor) -> str:
    if actor.user_id is not None:
        u = conn.execute("SELECT display_name, username FROM users WHERE id = ?", (actor.user_id,)).fetchone()
        if u:
            return u["display_name"] or u["username"]
    return actor.display_name or actor.username or "Owner"


@router.get("/api/claims")
def list_claims(
    request: Request,
    project: str = Query("all"),
    state: str = Query("active"),
) -> dict[str, Any]:
    if state not in VALID_LIST_STATES:
        raise HTTPException(400, f"state must be one of: {', '.join(VALID_LIST_STATES)}")
    with get_conn() as conn:
        actor = resolve_actor(request, conn)
        require_authenticated(actor)
        if actor.kind == "share":
            raise HTTPException(403, "Team member access required to view checkouts")
        expire_stale_claims(conn, "" if project in ("", "all") else project)
        allowed = team_project_slugs(actor, "contributor", conn)
        if project and project != "all":
            if project not in allowed:
                raise HTTPException(403, "Team member access required for this project's checkouts")
            slugs = [project]
        else:
            slugs = sorted(allowed)
        if not slugs:
            return {"claims": []}
        ph = ",".join("?" for _ in slugs)
        clauses = [f"project_slug IN ({ph})"]
        params: list[Any] = list(slugs)
        if state == "active":
            clauses.append("state IN ('active', 'in_review')")
        elif state in ("in_review", "completed", "released", "expired"):
            clauses.append("state = ?")
            params.append(state)
        rows = conn.execute(
            f"SELECT * FROM claims WHERE {' AND '.join(clauses)} ORDER BY claimed_at DESC, id DESC",
            params,
        ).fetchall()
        # Filter dept-scoped grants cleanly before applying the 200-item cap
        visible = []
        for r in rows:
            if owns_project(actor, r["project_slug"]) or can_contribute(permission_for_project(actor, r["project_slug"])):
                visible.append(r)
            elif r["dept"] and can_contribute(permission_for_dept(actor, r["project_slug"], r["dept"])):
                visible.append(r)
            elif r["claimed_by_user_id"] == actor.user_id:
                visible.append(r)
            if len(visible) >= 200:
                break
        return {"claims": annotate_status(conn, [serialize_claim(r) for r in visible])}


@router.post("/api/claims")
def create_claim(body: ClaimCreateIn, request: Request) -> dict[str, Any]:
    request.state.game = body.project_slug
    with get_conn(immediate=True) as conn:
        actor = resolve_actor(request, conn)
        require_authenticated(actor)
        claim = insert_claim(conn, actor, body)
        request.state.claim = claim["id"]
        request.state.wo = claim["work_order"]
        owner_uid = project_owner_id(conn, claim["project_slug"])
    publish_claim(claim, owner_uid)
    return {"claim": claim, "path_warnings": []}


def publish_claim(claim: dict, owner_uid: int | None) -> None:
    _broadcast("claim_created", {"project_slug": claim["project_slug"], "claim": claim}, owner_uid)


def require_clear_dependencies(conn, project: str, wo: str) -> None:
    """Recheck the shared roadmap inside the write transaction, including direct checkouts."""
    waiting = [r[0] for r in conn.execute("""SELECT prerequisite_wo FROM roadmap_active_blockers
        WHERE project_slug=? AND waiting_wo=? ORDER BY prerequisite_wo""", (project, wo))]
    if waiting:
        raise HTTPException(409, f"{wo} is waiting for {', '.join(waiting)}. Refresh the roadmap.")


def checkout_departments(*values: str) -> tuple[str, ...]:
    """All recorded departments apply. Never use the caller's department as evidence."""
    return tuple(sorted({(v or "").strip().lower() for v in values} - {"", "unsure"}))


def can_checkout(actor: Actor, project: str, departments: tuple[str, ...]) -> bool:
    if not departments:
        return can_contribute(permission_for_project(actor, project))
    return all(can_contribute(permission_for_dept(actor, project, d)) for d in departments)


def require_checkout_access(conn, actor, project, departments, label, *, transfer=False, action="check out"):
    if can_checkout(actor, project, departments):
        return
    if transfer:
        raise HTTPException(403, f"Cannot transfer {label}. The recipient needs contributor access "
                            "to every department involved, or game-wide access for unassigned work.")
    if not has_project_team_access(actor, project, "contributor"):
        raise HTTPException(403, "You need contributor access for this work. Contact the game owner.")
    registry = json.loads(conn.execute("SELECT departments_json FROM projects WHERE slug=?", (project,)).fetchone()[0])
    names = {d["id"]: d["name"] for d in registry if isinstance(d, dict) and d.get("id") and d.get("name")}
    def describe(ids):
        return ", ".join(names.get(d, d.replace("-", " ").title()) for d in sorted(ids))
    allowed = {g.scope_value for g in actor.grants if g.scope_type == "dept" and g.project_slug == project
               and can_contribute(g.permission)}
    missing = [d for d in departments if not can_contribute(permission_for_dept(actor, project, d))]
    reason = (f"This work requires contributor access to {describe(missing)}." if missing else
              "This work has no confirmed department and requires game-wide contributor access.")
    help_text = ("Use file_ticket only for a specific issue outside your departments. A denial alone needs no ticket."
                 if actor.kind == "agent" else "Contact the game owner to request access.")
    denial = "We're not allowed to" if actor.kind == "agent" else "You are not authorized to"
    raise HTTPException(403, f"{denial} {action} {label}. {reason} "
                        f"Your authorized departments: {describe(allowed)}. {help_text}")


def claim_departments(conn, row, orders=None):
    """Check the original target, submitted review and current order, even after a grant changes."""
    project = row["project_slug"]
    values = []
    work_orders = {row["work_order"]}
    reviews = {row["submitted_review"]}
    if row["target_type"] == "ticket":
        ticket = conn.execute("SELECT area, review_id FROM tickets WHERE project_slug=? AND id=?",
                              (project, row["target_id"])).fetchone()
        if ticket:
            values.append(ticket["area"])
            reviews.add(ticket["review_id"])
    elif row["target_type"] == "review":
        reviews.add(row["target_id"])
    for rid in filter(None, reviews):
        review = conn.execute("SELECT dept, work_order FROM reviews WHERE project_slug=? AND id=?",
                              (project, rid)).fetchone()
        if review:
            values.append(review["dept"])
            work_orders.add(normalize_wo(review["work_order"]))
    work_orders.discard("")
    if work_orders:
        if orders is None:
            from production import order_states
            orders = order_states(conn, project)
        values.extend(orders.get(wo, {}).get("dept") for wo in work_orders)
    # A free-form department on an otherwise unassigned checkout cannot authorize a transfer.
    if not checkout_departments(*values):
        return ()
    return checkout_departments(row["dept"], *values)


def can_assign_ticket(actor, project, departments):
    if actor.kind not in ("owner", "friend"):
        return False
    if not departments:
        return can_decide(permission_for_project(actor, project))
    return all(can_decide(permission_for_dept(actor, project, d)) for d in departments)


TICKET_ASSIGNMENT_REQUIRED = "Tickets require manual assignment by a human lead or owner in Tickets & Ideas."


def insert_claim(conn: sqlite3.Connection, actor: Actor, body: ClaimCreateIn, *, ticket_assigner=None, live=None) -> dict:
    """Caller holds BEGIN IMMEDIATE through selection and insertion, publishes after commit."""
    ttype = body.target_type.strip().lower()
    if ttype not in TARGET_TYPES:
        raise HTTPException(400, f"target_type must be one of {', '.join(TARGET_TYPES)}")
    tid = body.target_id.strip()
    if not tid:
        raise HTTPException(400, "target_id is required")
    proj = body.project_slug.strip()
    if not proj:
        raise HTTPException(400, "project_slug is required")
    pr_url = validate_http_url(body.pr_url, max_len=400, field="PR URL")

    if actor.kind == "share" or actor.user_id is None:
        raise HTTPException(403, "Signed-in team member or agent API key required to check out work")
    if actor.scoped_project_slug and actor.scoped_project_slug != proj:
        raise HTTPException(403, f"API key is scoped to '{actor.scoped_project_slug}', not '{proj}'")
    if not conn.execute("SELECT 1 FROM projects WHERE slug = ?", (proj,)).fetchone():
        raise HTTPException(404, f"Project '{proj}' not found")

    expire_stale_claims(conn, proj)

    rev = None
    req_dept = body.dept.strip().lower()
    wo = normalize_wo(body.work_order)

    if ttype == "review":
        rev = conn.execute("SELECT * FROM reviews WHERE id = ? AND project_slug = ?", (tid, proj)).fetchone()
        if not rev:
            raise HTTPException(404, f"Review '{tid}' not found in '{proj}'")
        dept = (rev["dept"] or "").strip().lower()
        linked_wo = normalize_wo(rev["work_order"] or "")
        if linked_wo and wo and wo != linked_wo:
            raise HTTPException(409, "Work order differs from the linked review")
        wo = linked_wo or wo
    elif ttype == "ticket":
        tk = conn.execute("SELECT * FROM tickets WHERE id = ? AND project_slug = ?", (tid, proj)).fetchone()
        if not tk:
            raise HTTPException(404, f"Ticket '{tid}' not found in '{proj}'")
        if ticket_assigner is None or ticket_assigner.kind not in ("owner", "friend"):
            raise HTTPException(403, TICKET_ASSIGNMENT_REQUIRED)
        dept = (tk["area"] or "").strip().lower()
        if tk["review_id"]:
            rev = conn.execute("SELECT * FROM reviews WHERE id = ? AND project_slug = ?", (tk["review_id"], proj)).fetchone()
            if rev:
                linked_wo = normalize_wo(rev["work_order"] or "")
                if linked_wo and wo and wo != linked_wo:
                    raise HTTPException(409, "Work order differs from the linked ticket")
                wo = linked_wo or wo
    else:  # 'wo'
        tid = normalize_wo(tid)
        wo = tid
        dept = ""

    # Check the entire chain before disclosing any checkout, dependency or stage information.
    order = None
    if wo:
        from production import order_states, status_owner
        order = (live if live is not None else order_states(conn, proj)).get(wo)
    order_dept = (order or {}).get("dept", "")
    review_dept = rev["dept"] if rev else ""
    departments = checkout_departments(dept, review_dept, order_dept)
    label = tid if ttype == "wo" else f"this {ttype}"
    if ttype == "ticket":
        if not can_assign_ticket(ticket_assigner, proj, departments):
            raise HTTPException(403, TICKET_ASSIGNMENT_REQUIRED)
        require_checkout_access(conn, actor, proj, departments, label, transfer=True)
    else:
        require_checkout_access(conn, actor, proj, departments, label)
    if not dept or dept == "unsure":
        dept = next((d for d in (order_dept, review_dept, req_dept) if d and d != "unsure"), dept)

    if rev is not None:
        existing = active_claim_for_review(conn, rev)
        if existing:
            raise HTTPException(409, {
                "message": "This review thread or work order is already checked out",
                "existing_claim": serialize_claim(existing),
            })

    if wo:
        if (order and order["stage"] in ("blocked", "done")
                and (order["source"] == "reviewstudio" or status_owner(conn, proj) == "reviewstudio")):
            raise HTTPException(409, f"{wo} is {order['stage']}. Refresh the board before checkout.")
        require_clear_dependencies(conn, proj, wo)

    import producer_pool
    saved = producer_pool.recovery(conn, proj, wo) if wo else None
    if saved:
        if ttype != "wo" or body.branch and body.branch != saved["branch"]:
            raise HTTPException(409, "Resume this work order on its saved branch")
        body = body.model_copy(update={"branch": saved["branch"],
                                       "paths": list(dict.fromkeys(json.loads(saved["paths_json"]) + body.paths))})
    paths = normalize_paths(body.paths, validate=True)
    warnings = find_path_warnings(conn, proj, paths)
    if warnings:
        raise HTTPException(
            409,
            {
                "message": "Path overlap with another active checkout",
                "path_warnings": warnings,
            },
        )

    now = utc_now()
    exp = lease_expiry(body.lease_hours)
    holder_name = _actor_display_name(conn, actor)
    holder_key_id = actor.api_key_id
    agent_name = body.agent_name.strip() or actor.api_key_name
    if actor.kind == "agent":
        if "assign_key_id" in body.model_fields_set:
            raise HTTPException(403, "Only a signed-in person can select a checkout agent")
    else:
        holder_key_id = (body.assign_key_id if "assign_key_id" in body.model_fields_set
                         else default_agents(conn, actor.user_id).get(proj))
        if holder_key_id is not None:
            agent_name = active_agent_key(conn, actor.user_id, proj, holder_key_id)["name"]
    if holder_key_id and session_limits.compute_paused(conn, proj, holder_key_id):
        raise HTTPException(409, "Compute paused. Choose an available producer or wait for reset before checkout.")
    lease = session_limits.authorize(conn, proj, holder_key_id, wo)
    profile = producer_profile(conn, proj, holder_key_id)
    if profile:
        agent_name = profile["label"]
    try:
        cur = conn.execute(
            """INSERT INTO claims
               (project_slug, target_type, target_id, work_order, dept, claimed_by_user_id, claimed_by_key_id,
                claimed_by_name, agent_name, branch, pr_url, paths_json, note, state, claimed_at, heartbeat_at, expires_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)""",
            (
                proj,
                ttype,
                tid,
                wo,
                dept,
                actor.user_id,
                holder_key_id,
                holder_name,
                agent_name,
                reserve_branch(conn, proj, body.branch),
                pr_url,
                json.dumps(paths),
                body.note.strip()[:500],
                now,
                now,
                exp,
            ),
        )
    except sqlite3.IntegrityError:
        existing = conn.execute(
            """SELECT * FROM claims
               WHERE project_slug = ? AND state IN ('active', 'in_review')
                 AND ((target_type = ? AND target_id = ?) OR (? != '' AND work_order = ?))
               ORDER BY id DESC LIMIT 1""",
            (proj, ttype, tid, wo, wo),
        ).fetchone()
        if not existing:
            raise
        holder_info = serialize_claim(existing)
        who = holder_info["claimed_by_name"] or "another teammate"
        raise HTTPException(
            409,
            {
                "message": f"Already checked out by {who}",
                "existing_claim": holder_info,
            },
        )

    if saved:
        conn.execute("UPDATE claims SET pool_managed=1 WHERE id=?", (cur.lastrowid,))
    if lease:
        conn.execute("UPDATE claims SET production_lease_id=? WHERE id=?", (lease["id"], cur.lastrowid))
    row = conn.execute("SELECT * FROM claims WHERE id = ?", (cur.lastrowid,)).fetchone()
    activity_log.record(conn, ticket_assigner or actor, proj, "agents",
                        "Assigned ticket" if ticket_assigner else "Opened checkout",
                        f"{tid} · checkout #{row['id']} · @{actor.username}")
    return serialize_claim(row)


@router.post("/api/claims/{claim_id}/heartbeat")
def heartbeat_claim(claim_id: int, body: ClaimHeartbeatIn, request: Request) -> dict[str, Any]:
    if body.state is not None and body.state not in ACTIVE_STATES:
        raise HTTPException(400, f"state must be one of: {', '.join(ACTIVE_STATES)}")
    new_pr_val = validate_http_url(body.pr_url, max_len=400, field="PR URL") if body.pr_url is not None else None
    with get_conn(immediate=True) as conn:
        actor = resolve_actor(request, conn)
        require_authenticated(actor)
        row = conn.execute("SELECT * FROM claims WHERE id = ?", (claim_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Checkout not found")
        ensure_idle(conn, claim_id=claim_id)
        expire_stale_claims(conn, row["project_slug"])
        row = conn.execute("SELECT * FROM claims WHERE id = ?", (claim_id,)).fetchone()
        if row["state"] not in ACTIVE_STATES:
            raise HTTPException(409, f"Checkout is already {row['state']}")
        is_holder, is_lead = can_act_on_claim(conn, actor, row)
        if not (is_holder or is_lead):
            raise HTTPException(403, "Only the checkout holder or a lead/owner can update this checkout")

        now = utc_now()
        session_limits.authorize(conn, row["project_slug"], actor.api_key_id, row["work_order"],
                                 bound=row["production_lease_id"])
        if row["pool_managed"] and actor.kind == "agent":
            import producer_pool
            producer_pool.require_current(conn, row["project_slug"], claim_id, preparing=True)
        exp = lease_expiry(body.lease_hours)
        new_branch = reserve_branch(conn, row["project_slug"],
                                    row["branch"] if body.branch is None else body.branch, claim_id)
        if row["pool_managed"] and row["branch"] and new_branch != row["branch"]:
            raise HTTPException(409, "Keep the managed worktree on its recorded branch")
        new_pr = row["pr_url"] if new_pr_val is None else new_pr_val
        new_note = row["note"] if body.note is None else body.note.strip()[:500]
        new_agent = row["agent_name"] if body.agent_name is None else body.agent_name.strip()[:80]
        if body.agent_name is not None:
            profile = producer_profile(conn, row["project_slug"], row["claimed_by_key_id"])
            if profile:
                new_agent = profile["label"]
        if body.paths is None:
            try:
                raw_p = json.loads(row["paths_json"] or "[]")
            except Exception:
                raw_p = []
            new_paths = normalize_paths(raw_p if isinstance(raw_p, list) else [])
        else:
            new_paths = normalize_paths(body.paths, validate=True)
        new_state = body.state if body.state is not None else row["state"]
        # A heartbeat renews an existing lease. Only an actual submission enters review.
        if new_state == "in_review" and (row["state"] != "in_review" or not row["submitted_review"]):
            from state_tracking import StateConflict
            raise StateConflict("STATE_SUBMISSION_REQUIRED", "Publish a new review to submit the checkout.")

        warnings = find_path_warnings(conn, row["project_slug"], new_paths, exclude_claim_id=claim_id)
        if warnings and body.paths is not None:
            raise HTTPException(409, {"message": "Path overlap with another active checkout", "path_warnings": warnings})
        conn.execute(
            """UPDATE claims
               SET branch = ?, pr_url = ?, note = ?, agent_name = ?, paths_json = ?,
                   state = ?, heartbeat_at = ?, expires_at = ?
               WHERE id = ?""",
            (new_branch, new_pr, new_note, new_agent, json.dumps(new_paths), new_state, now, exp, claim_id),
        )
        updated = conn.execute("SELECT * FROM claims WHERE id = ?", (claim_id,)).fetchone()
        claim = serialize_claim(updated)
        owner_uid = project_owner_id(conn, row["project_slug"])

    _broadcast("claim_updated", {"project_slug": row["project_slug"], "claim": claim}, owner_uid)
    return {"claim": claim, "path_warnings": warnings}


@router.post("/api/claims/{claim_id}/release")
def release_claim(claim_id: int, request: Request, body: ReleaseIn | None = None) -> dict[str, Any]:
    with get_conn(immediate=True) as conn:
        actor = resolve_actor(request, conn)
        require_authenticated(actor)
        row = conn.execute("SELECT * FROM claims WHERE id = ?", (claim_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Checkout not found")
        ensure_idle(conn, claim_id=claim_id)
        expire_stale_claims(conn, row["project_slug"])
        row = conn.execute("SELECT * FROM claims WHERE id = ?", (claim_id,)).fetchone()
        if row["state"] not in ACTIVE_STATES:
            raise HTTPException(409, f"Checkout is already {row['state']}")
        is_holder, is_lead = can_act_on_claim(conn, actor, row, allow_revoked_holder=True)
        if not (is_holder or is_lead):
            raise HTTPException(403, "Only the checkout holder or a lead/owner can release this checkout")
        if row["pool_managed"] and actor.kind == "agent" and (row["branch"] or row["paths_json"] != "[]"):
            import producer_pool
            if not (is_holder and body and body.unstarted and producer_pool.unstarted(conn, row)):
                raise HTTPException(409, "Use pause_worktree to verify saved work or confirm an unstarted reservation")
        import workflow
        workflow.confirm_handoff(conn, actor, row, body.stopped_workers if body else {})
        now = utc_now()
        conn.execute(
            "UPDATE claims SET state = 'released', closed_at = ?, closed_by_user_id = ? WHERE id = ?",
            (now, actor.user_id, claim_id),
        )
        updated = conn.execute("SELECT * FROM claims WHERE id = ?", (claim_id,)).fetchone()
        claim = serialize_claim(updated)
        owner_uid = project_owner_id(conn, row["project_slug"])
        notified: set[int] = set()
        if not is_holder and row["claimed_by_user_id"]:
            label = row["work_order"] or row["target_id"]
            notified = notifications.notify(
                conn,
                [row["claimed_by_user_id"]],
                "reply",
                title=f"{actor.display_name or 'A lead'} released your checkout on {label}",
                body=f"Project: {row['project_slug']}",
                actor_user_id=None if actor.kind == "agent" else actor.user_id,
                actor_name=actor.display_name or "",
                project_slug=row["project_slug"],
                review_id=row["target_id"] if row["target_type"] == "review" else "",
                target_type="claim",
                target_id=str(claim_id),
            )

    _broadcast("claim_closed", {"project_slug": row["project_slug"], "claim": claim}, owner_uid)
    notifications.push(notified)
    return {"claim": claim}


@router.post("/api/claims/{claim_id}/complete")
def complete_claim(claim_id: int, request: Request) -> dict[str, Any]:
    with get_conn(immediate=True) as conn:
        actor = resolve_actor(request, conn)
        require_authenticated(actor)
        row = conn.execute("SELECT * FROM claims WHERE id = ?", (claim_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Checkout not found")
        ensure_idle(conn, claim_id=claim_id)
        expire_stale_claims(conn, row["project_slug"])
        row = conn.execute("SELECT * FROM claims WHERE id = ?", (claim_id,)).fetchone()
        if row["state"] not in ACTIVE_STATES:
            raise HTTPException(409, f"Checkout is already {row['state']}")
        is_holder, is_lead = can_act_on_claim(conn, actor, row)
        if not (is_holder or is_lead):
            raise HTTPException(403, "Only the checkout holder or a lead/owner can complete this checkout")
        if not manual_completion(conn, row):
            raise HTTPException(409, "Complete this work order through the approved merge queue")
        now = utc_now()
        conn.execute(
            "UPDATE claims SET state = 'completed', closed_at = ?, closed_by_user_id = ? WHERE id = ?",
            (now, actor.user_id, claim_id),
        )
        updated = conn.execute("SELECT * FROM claims WHERE id = ?", (claim_id,)).fetchone()
        claim = serialize_claim(updated)
        owner_uid = project_owner_id(conn, row["project_slug"])

    _broadcast("claim_closed", {"project_slug": row["project_slug"], "claim": claim}, owner_uid)
    return {"claim": claim}


@router.post("/api/claims/{claim_id}/reassign")
def reassign_claim(claim_id: int, body: ClaimReassignIn, request: Request) -> dict[str, Any]:
    with get_conn(immediate=True) as conn:
        actor = resolve_actor(request, conn)
        require_authenticated(actor)
        row = conn.execute("SELECT * FROM claims WHERE id = ?", (claim_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Checkout not found")
        ensure_idle(conn, claim_id=claim_id)
        expire_stale_claims(conn, row["project_slug"])
        row = conn.execute("SELECT * FROM claims WHERE id = ?", (claim_id,)).fetchone()
        if row["state"] not in ACTIVE_STATES:
            raise HTTPException(409, f"Checkout is already {row['state']}")
        is_holder, is_lead = can_act_on_claim(conn, actor, row)
        if not (is_holder or is_lead):
            raise HTTPException(403, "Only the checkout holder or a lead/owner can reassign this checkout")
        if actor.kind == "agent":
            raise HTTPException(403, "A human must confirm checkout handoffs")
        import workflow
        workflow.confirm_handoff(conn, actor, row, body.stopped_workers)
        target_user = conn.execute(
            "SELECT id, username, display_name, role, active FROM users WHERE id = ?",
            (body.user_id,),
        ).fetchone()
        if not target_user or not target_user["active"]:
            raise HTTPException(404, "Target user not found or inactive")
        proj = row["project_slug"]
        from production import order_states
        departments = claim_departments(conn, row, order_states(conn, proj))
        if row["target_type"] == "ticket" and not can_assign_ticket(actor, proj, departments):
            raise HTTPException(403, TICKET_ASSIGNMENT_REQUIRED)
        require_checkout_access(conn, build_user_actor(conn, target_user), proj, departments,
                                row["work_order"] or "this checkout", transfer=True)

        now = utc_now()
        exp = lease_expiry(DEFAULT_LEASE_HOURS)
        new_name = target_user["display_name"] or target_user["username"]
        new_note = body.note.strip()[:500] if body.note.strip() else row["note"]
        agent_name = ""
        if body.key_id is not None:
            agent_name = active_agent_key(conn, body.user_id, proj, body.key_id)["name"]
            if session_limits.compute_paused(conn, proj, body.key_id):
                raise HTTPException(409, "Compute paused. Choose an available producer or wait for reset before transfer.")
            profile = producer_profile(conn, proj, body.key_id)
            if profile:
                agent_name = profile["label"]
        activity_log.record(conn, actor, proj, "agents", "Transferred checkout",
                            f"#{claim_id} · {row['target_id']} to @{target_user['username']}")
        prev_uid = row["claimed_by_user_id"]
        # Preserve the previous worker's token solely for shutdown acknowledgement.
        # The invalidation trigger cancels the remaining unstarted deliveries.
        if body.key_id != row["claimed_by_key_id"]:
            conn.execute("""UPDATE deliveries SET state='stopping'
                WHERE claim_id=? AND state='working'""", (claim_id,))
        lease = session_limits.authorize(conn, proj, body.key_id, row["work_order"])
        conn.execute(
            """UPDATE claims
               SET production_lease_id=?, claimed_by_user_id = ?, claimed_by_key_id = ?, claimed_by_name = ?, agent_name = ?,
                   note = ?, heartbeat_at = ?, expires_at = ?, assigned_at = ?, assignment_version = assignment_version + 1
               WHERE id = ?""",
            (lease["id"] if lease else None, target_user["id"], body.key_id, new_name, agent_name, new_note, now, exp, now, claim_id),
        )
        updated = conn.execute("SELECT * FROM claims WHERE id = ?", (claim_id,)).fetchone()
        claim = serialize_claim(updated)
        owner_uid = project_owner_id(conn, proj)
        label = row["work_order"] or row["target_id"]
        notified = notifications.notify(
            conn,
            [target_user["id"], prev_uid],
            "reply",
            title=f"{actor.display_name or 'A teammate'} assigned checkout {label} to {new_name}",
            body=notifications.preview(new_note or f"Project: {proj}"),
            actor_user_id=None if actor.kind == "agent" else actor.user_id,
            actor_name=actor.display_name or "",
            project_slug=proj,
            review_id=row["target_id"] if row["target_type"] == "review" else "",
            target_type="claim",
            target_id=str(claim_id),
        )

    _broadcast("claim_updated", {"project_slug": proj, "claim": claim}, owner_uid)
    notifications.push(notified)
    return {"claim": claim}


@router.post("/api/projects/{slug}/next-wo")
def api_next_wo(slug: str, request: Request) -> dict[str, Any]:
    with get_conn(immediate=True) as conn:
        actor = resolve_actor(request, conn)
        require_authenticated(actor)
        if actor.kind == "share":
            raise HTTPException(403, "Share links cannot mint work orders")
        if actor.scoped_project_slug and actor.scoped_project_slug != slug:
            raise HTTPException(403, f"API key is scoped to '{actor.scoped_project_slug}', not '{slug}'")
        if not can_decide(permission_for_project(actor, slug)):
            raise HTTPException(403, f"Project lead or owner permission required for '{slug}'")
        wo_id, num = mint_next_wo(conn, slug)
        return {"project_slug": slug, "work_order": wo_id, "number": num}
