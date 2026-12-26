"""Production sessions (docs/production-sessions.md), phases 1 and 2.

Phase 1 is a read-only production dashboard: work orders, claims, outstanding
answers, review rounds, blockers and runner capacity in one snapshot, read
through a read-only SQLite connection so a dashboard read can never mutate the
database or launch anything.

Phase 2 persists production state and portable handoffs: versioned work-order
imports from Git, ordered events, producer leases bound to a director's grant,
worker runs and checkpoints, and answer dispositions. Every mutation takes an
idempotency key, and changes to an order take its expected version.

Nothing here starts AI work. A grant is only issued by the game's owner from a
signed-in browser. An answer authorizes the work it asks for. Anything
else needs a session: a model, an API key, a login or a timer can ask for one,
never authorize it. Session limits also apply to automatic deliveries.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import time
from contextlib import contextmanager
from typing import Any, Iterator, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator

import claims
import events
import producer_pool
import producer_recovery
import review_flow
import session_limits
import workflow
from auth import (Actor, build_user_actor, can_contribute, can_decide, has_project_team_access, permission_for_project,
                  permission_for_review, require_authenticated, resolve_actor, team_project_slugs)
from db import get_conn, parse_utc, utc_now
import db

router = APIRouter(prefix="/api/projects/{game}/production")

SNAPSHOT_FORMAT = "reviewstudio.production-snapshot"
ORDERS_FORMAT = "reviewstudio.work-orders"
FORMAT_VERSION = 1
EVENT_VERSION = 1
LISTENER_LEASE = 120          # seconds; matches dispatch.LEASE
WORKER_STALE = 30 * 60        # a worker with no progress for this long is shown as stale, never as stopped
ProductionClient = Literal["codex", "claude", "agy", "opencode", "custom", "manual"]

STAGES = ("proposed", "ready", "claimed", "running", "in_progress", "awaiting_check", "awaiting_director",
          "awaiting_producer", "ready_to_integrate", "blocked", "done")
# Transitions a producer may record. "Never infer acceptance": done and
# ready_to_integrate carry their own evidence checks in advance_work_order.
TRANSITIONS = {
    "": set(STAGES),
    "proposed": {"ready", "blocked"},
    "ready": {"claimed", "running", "blocked", "proposed"},
    "claimed": {"running", "ready", "blocked", "awaiting_check"},
    "running": {"claimed", "awaiting_check", "awaiting_director", "ready", "blocked"},
    "in_progress": {"claimed", "running", "ready", "blocked", "awaiting_check"},
    "awaiting_check": {"ready", "claimed", "running", "awaiting_director", "ready_to_integrate", "blocked", "done"},
    "awaiting_director": {"awaiting_producer"},
    "awaiting_producer": {"ready", "claimed", "running", "awaiting_check", "awaiting_director",
                          "ready_to_integrate", "blocked"},
    "ready_to_integrate": {"done", "ready", "awaiting_check", "blocked"},
    "blocked": {"ready", "claimed", "awaiting_check", "proposed"},
    "done": set(),
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS production_orders (
    project_slug TEXT NOT NULL REFERENCES projects(slug) ON DELETE CASCADE,
    wo TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    dept TEXT NOT NULL DEFAULT '',
    owner TEXT NOT NULL DEFAULT '',
    milestone TEXT NOT NULL DEFAULT '',
    git_status TEXT NOT NULL DEFAULT '',
    git_json TEXT NOT NULL DEFAULT '{}',
    source_commit TEXT NOT NULL DEFAULT '',
    source_at TEXT NOT NULL DEFAULT '',
    stage TEXT NOT NULL DEFAULT '',
    next_actor TEXT NOT NULL DEFAULT '',
    next_step TEXT NOT NULL DEFAULT '',
    gate TEXT NOT NULL DEFAULT '',
    revision TEXT NOT NULL DEFAULT '',
    review_id TEXT NOT NULL DEFAULT '',
    branch TEXT NOT NULL DEFAULT '',
    evidence_json TEXT NOT NULL DEFAULT '[]',
    interruption TEXT NOT NULL DEFAULT '',
    last_progress_at TEXT NOT NULL DEFAULT '',
    version INTEGER NOT NULL DEFAULT 1,
    import_version INTEGER NOT NULL DEFAULT 0,
    ops_version INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL,
    updated_by TEXT NOT NULL DEFAULT '',
    PRIMARY KEY(project_slug, wo)
);

CREATE TABLE IF NOT EXISTS production_settings (
    project_slug TEXT PRIMARY KEY REFERENCES projects(slug) ON DELETE CASCADE,
    status_owner TEXT NOT NULL DEFAULT 'git' CHECK (status_owner IN ('git','reviewstudio')),
    changed_at TEXT NOT NULL,
    changed_by TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS production_events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    project_slug TEXT NOT NULL REFERENCES projects(slug) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    subject TEXT NOT NULL DEFAULT '',
    version INTEGER NOT NULL DEFAULT 1,
    payload_json TEXT NOT NULL DEFAULT '{}',
    actor_user_id INTEGER,
    actor_key_id INTEGER,
    actor_name TEXT NOT NULL DEFAULT '',
    lease_id INTEGER,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_production_events ON production_events(project_slug, seq);

CREATE TABLE IF NOT EXISTS production_idempotency (
    project_slug TEXT NOT NULL REFERENCES projects(slug) ON DELETE CASCADE,
    scope TEXT NOT NULL,
    key TEXT NOT NULL,
    op TEXT NOT NULL,
    request_hash TEXT NOT NULL,
    response_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY(project_slug, scope, key)
);

CREATE TABLE IF NOT EXISTS production_startups (
    project_slug TEXT NOT NULL REFERENCES projects(slug) ON DELETE CASCADE,
    key_id INTEGER NOT NULL REFERENCES api_keys(id) ON DELETE CASCADE,
    profile TEXT NOT NULL, nonce TEXT NOT NULL, started_at TEXT NOT NULL,
    PRIMARY KEY(project_slug,key_id)
);

CREATE TABLE IF NOT EXISTS production_session_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_slug TEXT NOT NULL REFERENCES projects(slug) ON DELETE CASCADE,
    state TEXT NOT NULL DEFAULT 'pending',
    client TEXT NOT NULL,
    holder_user_id INTEGER,
    holder_key_id INTEGER,
    runner_key_id INTEGER,
    scope_json TEXT NOT NULL DEFAULT '[]',
    scope_hash TEXT NOT NULL,
    max_workers INTEGER NOT NULL DEFAULT 1,
    duration_minutes INTEGER NOT NULL DEFAULT 60,
    reason TEXT NOT NULL DEFAULT '',
    requested_by_user_id INTEGER,
    requested_by_key_id INTEGER,
    requested_by_name TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    decided_at TEXT,
    decided_by_user_id INTEGER,
    decision_note TEXT NOT NULL DEFAULT ''
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_production_request_pending
    ON production_session_requests(project_slug, scope_hash) WHERE state = 'pending';

CREATE TABLE IF NOT EXISTS production_grants (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_slug TEXT NOT NULL REFERENCES projects(slug) ON DELETE CASCADE,
    request_id INTEGER REFERENCES production_session_requests(id) ON DELETE SET NULL,
    approved_by_user_id INTEGER NOT NULL,
    holder_user_id INTEGER NOT NULL,
    holder_key_id INTEGER NOT NULL,
    client TEXT NOT NULL,
    runner_key_id INTEGER,
    scope_json TEXT NOT NULL DEFAULT '[]',
    max_workers INTEGER NOT NULL DEFAULT 1,
    expires_at TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'approved',
    created_at TEXT NOT NULL,
    consumed_at TEXT,
    revoked_at TEXT,
    revoked_by_user_id INTEGER
);

CREATE TABLE IF NOT EXISTS production_leases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_slug TEXT NOT NULL REFERENCES projects(slug) ON DELETE CASCADE,
    grant_id INTEGER NOT NULL UNIQUE REFERENCES production_grants(id),
    fence INTEGER NOT NULL,
    holder_user_id INTEGER NOT NULL,
    holder_key_id INTEGER NOT NULL,
    client TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'active',
    acquired_at TEXT NOT NULL,
    heartbeat_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    ended_at TEXT,
    end_reason TEXT NOT NULL DEFAULT '',
    handoff_json TEXT NOT NULL DEFAULT '{}'
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_production_holder_lease
    ON production_leases(project_slug,holder_key_id) WHERE state = 'active';
DROP INDEX IF EXISTS idx_production_one_lease;

-- Bind delivery evidence to one reviewed round. Older rounds retain their existing approval.
CREATE TABLE IF NOT EXISTS delivery_reviews (
    review_id TEXT PRIMARY KEY REFERENCES reviews(id) ON DELETE CASCADE,
    project_slug TEXT NOT NULL REFERENCES projects(slug) ON DELETE CASCADE,
    claim_id INTEGER NOT NULL,
    assignment_revision TEXT NOT NULL,
    result_ids_json TEXT NOT NULL,
    paths_json TEXT NOT NULL,
    scope_json TEXT NOT NULL
);

-- Append one immutable report per return. The envelope includes the assignment
-- context at submission so later edits and transfers cannot rewrite its meaning.
CREATE TABLE IF NOT EXISTS department_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_slug TEXT NOT NULL REFERENCES projects(slug) ON DELETE CASCADE,
    wo TEXT NOT NULL,
    dept TEXT NOT NULL,
    claim_id INTEGER NOT NULL,
    worker_run_id INTEGER,
    assignment_revision TEXT NOT NULL,
    producer_user_id INTEGER NOT NULL,
    producer_key_id INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    record_json TEXT NOT NULL CHECK(json_valid(record_json)),
    role TEXT GENERATED ALWAYS AS (json_extract(record_json,'$.role')) VIRTUAL,
    status TEXT GENERATED ALWAYS AS (json_extract(record_json,'$.status')) VIRTUAL
);
CREATE INDEX IF NOT EXISTS results_by_order ON department_results(project_slug,wo,id DESC);
CREATE INDEX IF NOT EXISTS results_by_claim ON department_results(claim_id,id DESC);

CREATE TABLE IF NOT EXISTS production_worker_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_slug TEXT NOT NULL REFERENCES projects(slug) ON DELETE CASCADE,
    wo TEXT NOT NULL,
    lease_id INTEGER,
    claim_id INTEGER,
    role TEXT NOT NULL DEFAULT '',
    client TEXT NOT NULL DEFAULT '',
    agent_name TEXT NOT NULL DEFAULT '',
    branch TEXT NOT NULL DEFAULT '',
    revision TEXT NOT NULL DEFAULT '',
    paths_json TEXT NOT NULL DEFAULT '[]',
    state TEXT NOT NULL DEFAULT 'running',
    gate TEXT NOT NULL DEFAULT '',
    next_step TEXT NOT NULL DEFAULT '',
    incomplete_checks_json TEXT NOT NULL DEFAULT '[]',
    evidence_json TEXT NOT NULL DEFAULT '[]',
    interruption TEXT NOT NULL DEFAULT '',
    native_resume_id TEXT NOT NULL DEFAULT '',
    last_progress_at TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    created_by_user_id INTEGER,
    created_by_key_id INTEGER,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_production_runs ON production_worker_runs(project_slug, wo, id);

CREATE TABLE IF NOT EXISTS production_checkpoints (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_slug TEXT NOT NULL REFERENCES projects(slug) ON DELETE CASCADE,
    worker_run_id INTEGER NOT NULL REFERENCES production_worker_runs(id) ON DELETE CASCADE,
    wo TEXT NOT NULL,
    lease_id INTEGER,
    branch TEXT NOT NULL DEFAULT '',
    revision TEXT NOT NULL DEFAULT '',
    gate TEXT NOT NULL DEFAULT '',
    next_step TEXT NOT NULL DEFAULT '',
    incomplete_checks_json TEXT NOT NULL DEFAULT '[]',
    evidence_json TEXT NOT NULL DEFAULT '[]',
    interruption TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    actor_name TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_production_checkpoints ON production_checkpoints(project_slug, wo, id);

CREATE TABLE IF NOT EXISTS review_replacements (
    project_slug TEXT NOT NULL REFERENCES projects(slug) ON DELETE CASCADE,
    source_id TEXT PRIMARY KEY REFERENCES reviews(id) ON DELETE CASCADE,
    target_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
    CHECK(source_id <> target_id)
);

CREATE TABLE IF NOT EXISTS production_dispositions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_slug TEXT NOT NULL REFERENCES projects(slug) ON DELETE CASCADE,
    wo TEXT NOT NULL DEFAULT '',
    review_id TEXT NOT NULL,
    feedback_id INTEGER NOT NULL UNIQUE,
    thread_key TEXT NOT NULL DEFAULT '',
    round_label TEXT NOT NULL DEFAULT '',
    review_commit_sha TEXT NOT NULL DEFAULT '',
    answer_json TEXT NOT NULL DEFAULT '{}',
    disposition TEXT NOT NULL,
    next_actor TEXT NOT NULL DEFAULT '',
    next_step TEXT NOT NULL DEFAULT '',
    acked INTEGER NOT NULL DEFAULT 0,
    actor_name TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_production_dispositions ON production_dispositions(project_slug, review_id);

CREATE TABLE IF NOT EXISTS production_conflicts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_slug TEXT NOT NULL REFERENCES projects(slug) ON DELETE CASCADE,
    wo TEXT NOT NULL,
    kind TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    incoming_json TEXT NOT NULL DEFAULT '{}',
    stored_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    resolved_at TEXT,
    resolved_by_user_id INTEGER
);
CREATE INDEX IF NOT EXISTS idx_production_conflicts ON production_conflicts(project_slug, resolved_at);

-- Immutable source files, deliberately separate from live evidence and owner decisions.
CREATE TABLE IF NOT EXISTS studio_archive (
    project_slug TEXT NOT NULL REFERENCES projects(slug) ON DELETE CASCADE,
    path TEXT NOT NULL, kind TEXT NOT NULL, wo TEXT,
    source_commit TEXT NOT NULL, sha256 TEXT NOT NULL, body_md TEXT NOT NULL,
    PRIMARY KEY(project_slug,path),
    FOREIGN KEY(project_slug,wo) REFERENCES production_orders ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS backlog_revisions (
    project_slug TEXT NOT NULL REFERENCES projects(slug) ON DELETE CASCADE,
    item_id TEXT NOT NULL, revision INTEGER NOT NULL CHECK(revision>0), dept TEXT NOT NULL,
    item_md TEXT NOT NULL, pillar TEXT NOT NULL, size TEXT NOT NULL, depends TEXT NOT NULL,
    milestone TEXT NOT NULL, status TEXT NOT NULL, updated_at TEXT NOT NULL,
    author_user_id INTEGER NOT NULL, author_key_id INTEGER,
    PRIMARY KEY(project_slug,item_id,revision)
);
CREATE VIEW IF NOT EXISTS current_backlog AS
    SELECT b.* FROM backlog_revisions b JOIN (
      SELECT project_slug,item_id,max(revision) AS revision FROM backlog_revisions GROUP BY project_slug,item_id
    ) USING(project_slug,item_id,revision);
CREATE TABLE IF NOT EXISTS backlog_orders (
    project_slug TEXT NOT NULL, item_id TEXT NOT NULL, wo TEXT NOT NULL,
    initial_revision INTEGER NOT NULL DEFAULT 1 CHECK(initial_revision=1),
    PRIMARY KEY(project_slug,item_id,wo),
    FOREIGN KEY(project_slug,item_id,initial_revision) REFERENCES backlog_revisions ON DELETE CASCADE,
    FOREIGN KEY(project_slug,wo) REFERENCES production_orders ON DELETE CASCADE
);
"""


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA + producer_recovery.SCHEMA)


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def _loads(raw: str | None, default: Any) -> Any:
    try:
        value = json.loads(raw or "")
    except (TypeError, ValueError):
        return default
    return value if isinstance(value, type(default)) else default


def _age_seconds(ts: str | None, now: float) -> float | None:
    dt = parse_utc(ts)
    return None if dt is None else now - dt.timestamp()


def _stamp(epoch: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(epoch))


def norm_review(raw: Any) -> str:
    s = str(raw or "").strip().strip("`").strip()
    s = s.removeprefix("reviews/").strip("/")
    m = re.search(r"[?&]review=([^&#\s]+)", s)
    if m:
        s = m.group(1)
    # A Markdown path can be followed by a round label or historical note.
    return s.split()[0].rstrip("`/") if s else ""


def _actor_name(actor: Actor) -> str:
    return actor.api_key_name or actor.display_name or ""


def _status_n(raw: str) -> str:
    s = (raw or "").lower().strip("` *")
    for st in ("proposed", "ready", "in progress", "in review", "waiting on user", "blocked", "done"):
        if s.startswith(st):
            return st
    return s


def status_owner(conn: sqlite3.Connection, game: str) -> str:
    """Who writes an order's live status: 'git' (order headers, the default) or 'reviewstudio'."""
    row = conn.execute("SELECT status_owner FROM production_settings WHERE project_slug=?", (game,)).fetchone()
    return row["status_owner"] if row else "git"


def git_base(git: dict) -> tuple[str, str, str]:
    """The stage a Git header implies on its own, without live checkouts, rounds or answers.
    Used once per order when ReviewStudio takes over status."""
    st = git.get("status_n") or _status_n(git.get("status", ""))
    reviewer = (git.get("reviewer") or "").strip("` ")
    if st == "done":
        return "done", "none", "Done in Git."
    if st == "blocked":
        return "blocked", "producer", "Blocked: " + (git.get("status", "").split("(", 1)[-1].rstrip(")") or "see the work order")
    if st == "in review":
        if reviewer:
            return "awaiting_check", reviewer, f"{reviewer} owes the check" + (f": {git['gate']}" if git.get("gate") else "")
        return "awaiting_check", "producer", "No reviewer recorded. Assign the check and the evidence it must return."
    if st == "in progress":
        return "claimed", "worker", "Git said in progress when ReviewStudio took over status."
    if st == "waiting on user":
        return "awaiting_director", "director", "Waiting on the director."
    if st in ("ready", "proposed"):
        return st, "producer", "Ready to dispatch." if st == "ready" else "Triage the proposal."
    return "proposed", "producer", f"Unrecognized Git status {git.get('status')!r}; triage it."


# How each stage is written back into a Git order header (board.py --sync-status).
GIT_STATUS = {"proposed": "proposed", "ready": "ready", "claimed": "in progress", "running": "in progress",
              "in_progress": "in progress", "awaiting_check": "in review",
              "ready_to_integrate": "in review (approved; integrating)",
              "awaiting_producer": "in review (answered; producer acting)",
              "awaiting_director": "waiting on user", "blocked": "blocked", "done": "done"}


@contextmanager
def read_only_conn() -> Iterator[sqlite3.Connection]:
    """A connection SQLite itself refuses to write through. Dashboard reads use only this."""
    conn = sqlite3.connect(str(db.DB_PATH), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    try:
        yield conn
    finally:
        conn.close()


def _authorize_read(request: Request, game: str) -> Actor:
    """Contributor access to one game, checked without the claim expiry other routes perform."""
    with get_conn() as conn:
        actor = resolve_actor(request, conn)
        require_authenticated(actor)
        if (actor.kind == "share" or actor.user_id is None
                or (actor.scoped_project_slug and actor.scoped_project_slug != game)
                or not has_project_team_access(actor, game, "contributor")):
            raise HTTPException(403, "Contributor access required for this game")
        if not conn.execute("SELECT 1 FROM projects WHERE slug=?", (game,)).fetchone():
            raise HTTPException(404, "Game not found")
        return actor


def _write_context(conn: sqlite3.Connection, request: Request, game: str, minimum: str = "contributor") -> Actor:
    actor = resolve_actor(request, conn)
    require_authenticated(actor)
    if (actor.kind == "share" or actor.user_id is None
            or (actor.scoped_project_slug and actor.scoped_project_slug != game)
            or game not in team_project_slugs(actor, "contributor", conn)):
        raise HTTPException(403, "Contributor access required for this game")
    if minimum == "lead" and not can_decide(permission_for_project(actor, game)):
        raise HTTPException(403, "Lead or owner permission required for this game")
    if not conn.execute("SELECT 1 FROM projects WHERE slug=?", (game,)).fetchone():
        raise HTTPException(404, "Game not found")
    return actor


def _require_director(conn: sqlite3.Connection, actor: Actor, game: str, action: str) -> None:
    """Only the game's owner, signed in from a browser, authorizes production.

    API keys (including the owner's own), share links, setup mode and other team
    members are refused, so no model or client can grant itself a session.
    """
    if actor.kind not in ("owner", "friend") or actor.api_key_id is not None:
        raise HTTPException(403, f"Sign in to ReviewStudio in a browser to {action}")
    row = conn.execute("SELECT owner_user_id FROM projects WHERE slug=?", (game,)).fetchone()
    if not row:
        raise HTTPException(404, "Game not found")
    if row["owner_user_id"] is None or row["owner_user_id"] != actor.user_id:
        raise HTTPException(403, f"Only the game's owner can {action}")


# ---------------------------------------------------------------------------
# Events and idempotency
# ---------------------------------------------------------------------------

def record_event(conn: sqlite3.Connection, game: str, kind: str, subject: str, payload: dict[str, Any],
                 actor: Actor | None = None, lease_id: int | None = None) -> int:
    cur = conn.execute(
        """INSERT INTO production_events(project_slug,kind,subject,version,payload_json,actor_user_id,
           actor_key_id,actor_name,lease_id,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (game, kind, subject, EVENT_VERSION, json.dumps(payload, sort_keys=True),
         actor.user_id if actor else None, actor.api_key_id if actor else None,
         _actor_name(actor) if actor else "", lease_id, utc_now()))
    return int(cur.lastrowid)


def _scope(actor: Actor) -> str:
    return f"u{actor.user_id}:k{actor.api_key_id or 0}"


def _request_hash(op: str, body: BaseModel, *, legacy=False) -> str:
    data = body.model_dump(exclude={"idempotency_key"})
    if op == "acquire_producer_session" and not data.get("recovery_computer"):
        data.pop("recovery_computer", None)
    # Omitted optional fields must preserve receipts issued to older producers.
    if op == "request_production_session":
        data.pop("startup_token", None)  # A refreshed startup does not change the requested work.
    prefix = ""
    if op == "record_worker_progress" and not data.get("department_request_id"):
        data.pop("department_request_id", None)
    if not legacy and op == "record_worker_progress" and body.worker_run_id:
        # Sending an empty list clears it. Omitting that field retains the saved checkpoint.
        changes = sorted(body.model_fields_set & {"gate", "note", "evidence", "incomplete_checks", "client"})
        prefix = "checkpoint-v2:"
        data["updated_fields"] = changes
    if op == "submit_department_result":
        for name in ("reviewed_result_ids", "editor_decision"):
            if not data["result"].get(name):
                data["result"].pop(name, None)
    if op == "roadmap.item" or op == "roadmap.featureorder":
        for name in ("supporting", "expected_decision_version", "expected_revision"):
            if data.get(name) is None:
                data.pop(name, None)
    return prefix + hashlib.sha256(json.dumps([op, data], sort_keys=True, default=str).encode()).hexdigest()


def replay(conn: sqlite3.Connection, game: str, actor: Actor, op: str, body: BaseModel) -> dict | None:
    """Return the stored result for a repeated idempotency key; refuse reuse for a different request."""
    row = conn.execute("SELECT * FROM production_idempotency WHERE project_slug=? AND scope=? AND key=?",
                       (game, _scope(actor), body.idempotency_key)).fetchone()
    if not row:
        return None
    legacy = op == "record_worker_progress" and not row["request_hash"].startswith("checkpoint-v2:")
    if row["op"] != op or row["request_hash"] != _request_hash(op, body, legacy=legacy):
        raise HTTPException(409, "This idempotency key was already used for a different request")
    result = json.loads(row["response_json"])
    result["replayed"] = True
    return result


def remember(conn: sqlite3.Connection, game: str, actor: Actor, op: str, body: BaseModel, result: dict) -> dict:
    conn.execute("""INSERT INTO production_idempotency(project_slug,scope,key,op,request_hash,response_json,created_at)
                    VALUES (?,?,?,?,?,?,?)""",
                 (game, _scope(actor), body.idempotency_key, op, _request_hash(op, body),
                  json.dumps(result, default=str), utc_now()))
    return result


# ---------------------------------------------------------------------------
# Leases: the fenced token a producer holds inside a director's grant
# ---------------------------------------------------------------------------

def _lease_live(row: sqlite3.Row | None, now_iso: str) -> bool:
    return bool(row and row["state"] == "active" and row["expires_at"] > now_iso)


def _order_writer(conn, game, wo, actor, lease_id, fence, *, integration=False):
    """A checkout owns its order. A director grant coordinates otherwise unclaimed work."""
    now = utc_now()
    producer_pool.sweep(conn, game, now)
    lead = can_decide(permission_for_project(actor, game))
    claim = conn.execute("""SELECT * FROM claims WHERE project_slug=? AND work_order=?
                            AND (state='in_review' OR (state='active' AND (pool_managed=1 OR expires_at>? OR id IN (SELECT claim_id FROM checkout_expiry_holds))))""",
                         (game, wo, now)).fetchone()
    held = claim is not None and claims.can_act_on_claim(conn, actor, claim)[0]
    if integration and not lead:
        raise HTTPException(403, "Only a lead or owner can integrate or finish work")
    if claim and not held and not integration:
        raise HTTPException(409, "Another producer holds this checkout. Request a handoff first.")
    if not held and not lead:
        raise HTTPException(403, "An active checkout for this work order is required")
    if lease_id is None:
        if fence is not None:
            raise HTTPException(409, "A producer fence needs its lease")
        lease = session_limits.authorize(conn, game, actor.api_key_id, wo,
            bound=claim["production_lease_id"] if held else None)
        if not lease and (not held or integration) and session_limits.active(conn, game):
            raise HTTPException(409, "Another producer session holds this game. Check out independent work first.")
    else:
        lease = conn.execute("SELECT * FROM production_leases WHERE project_slug=? AND id=?", (game, lease_id)).fetchone()
        if not lease:
            raise HTTPException(404, "Producer session not found")
        if lease["holder_user_id"] != actor.user_id or lease["holder_key_id"] != actor.api_key_id:
            raise HTTPException(403, "This producer session belongs to another key")
        if not _lease_live(lease, now):
            raise HTTPException(409, "This producer session has ended or expired. Ask the director for a new session.")
        if fence is not None and fence != lease["fence"]:
            raise HTTPException(409, "Stale producer fence")
        lease = session_limits.authorize(conn, game, actor.api_key_id, wo, bound=lease_id)
    return lease, claim


# ---------------------------------------------------------------------------
# Snapshot (phase 1): read-only
# ---------------------------------------------------------------------------

def _board_orders(board: dict) -> dict[str, dict]:
    """Orders from the published board. It omits done orders and carries only a few header fields."""
    out: dict[str, dict] = {}
    for dept, data in (board.get("depts") or board.get("departments") or {}).items():
        if not isinstance(data, dict):
            continue
        for order in data.get("orders") or []:
            if not isinstance(order, dict):
                continue
            wo = claims.normalize_wo(str(order.get("id") or ""))
            if not wo:
                continue
            out[wo] = {"id": wo, "title": order.get("title") or wo, "dept": dept,
                       "status": order.get("status") or "", "status_n": _status_n(str(order.get("status") or "")),
                       "owner": order.get("owner") or "", "gate": order.get("gate") or "",
                       "reviewer": order.get("reviewer") or "", "revision": order.get("revision") or "",
                       "review": order.get("review") or "",
                       "milestone": order.get("milestone") or board.get("milestone") or "",
                       "_source": "board"}
    return out


def _round_view(r: sqlite3.Row) -> dict:
    return {"id": r["id"], "title": r["title"], "thread": r["thread_key"] or r["id"],
            "round_label": r["round_label"], "status": r["status"], "created_at": r["created_at"],
            "commit_sha": r["commit_sha"], "branch": r["branch"], "dept": r["dept"],
            "is_study": bool(r["study_json"]), "questions": len(_loads(r["questions_json"], [])), "work_order": claims.normalize_wo(r["work_order"])}


# A correction replaces the earlier official answer even if a client already collected it.
# Forwarded advisory comments remain independent. Keep every entry in the review history.
_CURRENT_ANSWER = """(f.advisory=1 OR NOT EXISTS (
    SELECT 1 FROM feedback_entries newer WHERE newer.review_id=f.review_id
    AND newer.id>f.id AND COALESCE(newer.advisory,0)=0))"""


def _feedback_view(f: sqlite3.Row) -> dict:
    return {"id": f["id"], "review_id": f["review_id"], "decision": f["decision"],
            "answers": _loads(f["answers_json"], []), "comment": f["general_comment"],
            "author": f["author_name"], "created_at": f["created_at"], "collected_at": f["collected_at"],
            "collected_by": f["collected_by"]}


def _run_matches_claim(run, claim):
    if not claim or not run["claim_id"]:
        return not claim and not run["claim_id"]
    return (run["claim_id"] == claim["id"]
            and run["assignment_version"] == claim["assignment_version"]
            and run["created_by_user_id"] == claim["claimed_by_user_id"]
            and run["created_by_key_id"] == claim["claimed_by_key_id"])


def merge_queue(conn, project):
    return workflow.queue(conn, project)


class FeedbackPlan:
    """One game snapshot for producer inboxes, dashboard rows and assignments."""
    def __init__(self, conn, game, now_iso):
        self.conn, self.game, self.now = conn, game, now_iso
        self.routes = {}
        self.users = {}
        self.blocked = {r[0] for r in conn.execute(
            "SELECT DISTINCT waiting_wo FROM roadmap_active_blockers WHERE project_slug=?", (game,))}
        # An imported flag, a prior checkout or a producer report cannot confirm the current merge.
        self.integrated = {r["work_order"]: r for r in conn.execute("""
            SELECT c.work_order,c.submitted_review,c.verified_main FROM claims c
            JOIN reviews r ON r.project_slug=c.project_slug AND r.id=c.submitted_review AND r.commit_sha=c.merged_commit
            WHERE c.project_slug=? AND c.state='completed' AND c.verified_main!='' AND c.work_order!=''
            AND NOT EXISTS (SELECT 1 FROM claims newer WHERE newer.project_slug=c.project_slug
                            AND newer.work_order=c.work_order AND newer.id>c.id)""", (game,))}
        self.current = review_flow.current_rounds(conn, game)
        self.replaced = {r[0] for r in conn.execute("SELECT source_id FROM review_replacements WHERE project_slug=?", (game,))}
        self.integration = workflow.integration_checks(conn, game, self.current)
        self.queued = {entry["item"]["review_id"] for entry in self.integration.values() if not entry["reasons"]}

    def route(self, review):
        uid, key, source, claim_id = claims.review_assignment(self.conn, review, as_of=self.now)
        label = ""
        if uid not in self.users:
            user = self.conn.execute("SELECT * FROM users WHERE id=? AND active=1", (uid,)).fetchone()
            self.users[uid] = build_user_actor(self.conn, user) if user else None
        person = self.users[uid]
        if not person or not can_contribute(permission_for_review(person, review)):
            key, source = None, "unassigned"
        elif key is not None:
            agent = self.conn.execute("""SELECT name FROM api_keys WHERE id=? AND created_by=? AND revoked=0
                AND (COALESCE(project_slug,'')='' OR project_slug=?)
                AND (COALESCE(expires_at,'')='' OR expires_at>?)""", (key, uid, self.game, self.now)).fetchone()
            if agent:
                profile = db.producer_profile(self.conn, self.game, key)
                label = profile["label"] if profile else agent["name"]
            else:
                key, source = None, "unassigned"
        elif claim_id:
            source = "human"
        return dict(assigned_key_id=key, assigned_agent=label, routing=source, claim_id=claim_id)

    def describe(self, review, decision):
        rid = review["id"]
        if rid not in self.routes:
            self.routes[rid] = self.route(review)
        route = self.routes[rid]
        wo = claims.normalize_wo(review["work_order"])
        current = self.current.get(rid) == rid
        merged = self.integrated.get(wo)
        action, text = review_flow.next_action(review, decision, current=current, route=route["routing"],
            replaced=rid in self.replaced, checked_out=bool(route["claim_id"]),
            entry=self.integration.get(route["claim_id"]),
            verified=bool(merged and merged["submitted_review"] == rid), blocked=wo in self.blocked,
            queued=rid in self.queued)
        return dict(**route, round_live=current, next_action=action, next_step=text)


def build_snapshot(conn: sqlite3.Connection, game: str, actor: Actor | None = None,
                   include_done: bool = False, now: float | None = None) -> dict[str, Any]:
    """Read checkout, review, dependency and order rows at the same point in time."""
    if conn.in_transaction:
        return _build_snapshot(conn, game, actor, include_done, now)
    with conn:
        conn.execute("BEGIN")
        return _build_snapshot(conn, game, actor, include_done, now)


def _build_snapshot(conn, game, actor, include_done, now):
    """Assemble the production picture using SELECT only."""
    now = time.time() if now is None else now
    now_iso = _stamp(now)
    import department_exchange
    project = conn.execute("SELECT * FROM projects WHERE slug=?", (game,)).fetchone()
    if not project:
        raise HTTPException(404, "Game not found")
    board = _loads(project["board_json"], {})
    published = _board_orders(board)
    had_board_orders = bool(published)  # Converting the last WO must preserve the snapshot date for old review IDs.

    imported = {r["wo"]: r for r in conn.execute("SELECT * FROM production_orders WHERE project_slug=?", (game,))}
    owner = status_owner(conn, game)
    native = {r["wo"]: r["brief_revision"] for r in conn.execute(
        "SELECT wo,brief_revision FROM native_order_heads WHERE project_slug=?", (game,))}
    session = _session_view(conn, game, now_iso, actor.api_key_id if actor else None)
    active_sessions = session["sessions"]
    if actor and can_decide(permission_for_project(actor, game)):
        last = session["last_handoff"]
        if last:
            saved = producer_recovery.view(conn, {"id": last["lease_id"], "contact_lost": False})
            if saved:
                last["recovery"] = saved
    else:
        for active_session in active_sessions:
            active_session.pop("recovery", None)
    guidance = FeedbackPlan(conn, game, now_iso)
    integrated, live_round = guidance.integrated, guidance.current
    integration, queued_reviews = guidance.integration, guidance.queued
    statuses = workflow.checkout_states(conn, game, current=live_round, checks=integration)
    released_approvals = workflow.released_approvals(conn, game)
    departments = _loads(project["departments_json"], []) or db.DEFAULT_DEPARTMENTS
    names = {d.get("id"): d.get("name") for d in departments if isinstance(d, dict)}
    for wo in native:
        published.pop(wo, None)  # a stale board never supplies content for a native order

    def visible_review(r: sqlite3.Row) -> bool:
        return actor is None or can_contribute(permission_for_review(actor, r))

    # Round currency is resolved across the game before permission filtering.
    review_rows = {}
    rounds: dict[str, dict] = {}
    for r in conn.execute("""SELECT id,project_slug,thread_key,round_label,title,dept,work_order,status,
                             created_by_user_id,created_by_key_id,questions_json,created_at,commit_sha,branch,study_json FROM reviews WHERE project_slug=?
                             ORDER BY created_at DESC, rowid DESC""", (game,)):
        if not visible_review(r):
            continue
        review_rows[r["id"]] = r
        view = _round_view(r)
        rounds[view["id"]] = view

    feedback: dict[str, list[dict]] = {}
    for f in conn.execute(f"""SELECT f.* FROM feedback_entries f JOIN reviews r ON r.id=f.review_id
                             WHERE r.project_slug=? AND (COALESCE(f.advisory,0)=0 OR f.forwarded_at IS NOT NULL)
                             AND {_CURRENT_ANSWER} ORDER BY f.created_at, f.id""", (game,)):
        # Keep replaced answers in review history, never in pending work or a handoff.
        if f["review_id"] in rounds:
            feedback.setdefault(f["review_id"], []).append(_feedback_view(f))
    dispositions = {d["feedback_id"]: dict(d) for d in conn.execute(
        "SELECT * FROM production_dispositions WHERE project_slug=?", (game,))}

    claim_rows = [dict(c) for c in conn.execute(
        """SELECT c.*,k.name AS agent_key_name FROM claims c LEFT JOIN api_keys k
           ON k.id=c.claimed_by_key_id AND k.created_by=c.claimed_by_user_id
           WHERE c.project_slug=? AND c.state IN ('active','in_review')""", (game,))]
    held_ids = {r[0] for r in conn.execute("SELECT claim_id FROM checkout_expiry_holds")}
    for c in claim_rows:   # an expired lease is shown as expired without writing it
        if c["state"] == "active" and not c["pool_managed"] and c["expires_at"] <= now_iso and c["id"] not in held_ids:
            c["state"] = "expired"
    claim_rows = [c for c in claim_rows if c["state"] in claims.ACTIVE_STATES]
    listeners = [dict(r) for r in conn.execute(
        """SELECT l.*, k.name AS key_name FROM listeners l JOIN api_keys k ON k.id=l.key_id AND k.revoked=0
           WHERE l.game=?""", (game,))]
    for listener in listeners:
        listener["online"] = (now - (listener["seen"] or 0)) < LISTENER_LEASE
        listener["effective_mode"] = session_limits.delivery_mode(conn, game, listener["key_id"], listener["mode"])
    automatic_keys = {x["key_id"] for x in listeners if x["online"] and x["effective_mode"] == "automatic"
                      and x["client"] not in ("", "notify") and x["quota_until"] <= now}
    deliveries = [dict(r) for r in conn.execute(
        """SELECT id,key_id,claim_id,review_id,feedback_id,state,updated,attempts,error_summary,production_lease_id,execution FROM deliveries
           WHERE game=? AND state IN ('queued','received','working','stopping','failed')""", (game,))]
    runs = {}
    for r in conn.execute("SELECT * FROM production_worker_runs WHERE project_slug=? ORDER BY id", (game,)):
        runs.setdefault(r["wo"], []).append(dict(r))
    checkpoints, checkpoints_by_run = {}, {}
    for c in conn.execute("SELECT * FROM production_checkpoints WHERE project_slug=? ORDER BY id", (game,)):
        checkpoints[c["wo"]] = checkpoints_by_run[c["worker_run_id"]] = dict(c)
    conflicts = [dict(c) for c in conn.execute(
        "SELECT * FROM production_conflicts WHERE project_slug=? AND resolved_at IS NULL ORDER BY id", (game,))]

    # The newest Git snapshot we hold. Orders it does not know about are judged against it.
    latest_source = max([r["source_at"] for r in imported.values() if r["source_at"]] +
                        ([project["board_updated_at"]] if had_board_orders else []), default="")
    rounds_by_wo: dict[str, list[dict]] = {}
    for view in rounds.values():
        if view["work_order"]:
            rounds_by_wo.setdefault(view["work_order"], []).append(view)

    def pending_for(round_ids: list[str], settled_after: str, still_waiting: str = "") -> list[dict]:
        """Official answers without a recorded disposition. Uncollected answers always count. A
        collected legacy answer counts until Git records the order after it, unless Git still
        says it is waiting on the director for that same round: then the answer was never applied."""
        out = []
        for rid in round_ids:
            for f in feedback.get(rid, []):
                if f["id"] in dispositions:
                    continue
                if (f["collected_at"] and settled_after and f["created_at"] <= settled_after
                        and rid != still_waiting):
                    continue
                out.append({**f, **guidance.describe(review_rows[rid], f["decision"])})
        return out

    result_counts = {r[0]: r[1] for r in conn.execute("""SELECT wo,count(*) FROM department_results
        WHERE project_slug=? GROUP BY wo""", (game,))}
    wos = sorted(set(published) | set(imported) | set(rounds_by_wo) |
                 {claims.normalize_wo(c["work_order"]) for c in claim_rows if c["work_order"]} - {""},
                 key=lambda w: (int(re.sub(r"\D", "", w) or 0), w))
    rows = []
    for wo in wos:
        op = imported.get(wo)
        parent = op
        # A review-only WO supplies identity and a title. Until scheduled, derive its
        # progress from the board and actual rounds, just like legacy review history.
        if op and op["review_origin"] and not op["ops_version"] and not op["import_version"] and wo not in native:
            op = None
        rs_owned = owner == "reviewstudio" or wo in native
        git = _loads(op["git_json"], {}) if op else {}
        if not git and wo in published:
            git = published[wo]
        source_at = ((op["source_at"] if op else "") or (project["board_updated_at"] if wo in published else "")
                     or latest_source)
        if wo in native:
            source_at = op["source_at"]
        status_n = git.get("status_n") or _status_n(git.get("status", ""))
        if not git and not op:
            status_n = ""
        my_rounds = sorted(rounds_by_wo.get(wo, []), key=lambda x: x["created_at"])
        linked = norm_review(git.get("review")) or (op["review_id"] if op else "")
        live_ids = []
        for x in my_rounds:
            if live_round.get(x["id"]) == x["id"] and x["id"] not in live_ids:
                live_ids.append(x["id"])
        # Legacy Git references can point to a different order. Keep the link for
        # history, but never borrow that order's decision or pending replies.
        linked_here = linked in rounds and rounds[linked]["work_order"] in ("", wo)
        follows = linked_here and live_round.get(linked) in rounds
        if follows and live_round[linked] not in live_ids:
            live_ids.append(live_round[linked])
        live = [rounds[i] for i in live_ids]
        pending = pending_for([x["id"] for x in my_rounds] + ([linked] if linked_here and linked not in
                              [x["id"] for x in my_rounds] else []), source_at,
                              linked if status_n == "waiting on user" else "")
        later = [f for x in my_rounds for f in feedback.get(x["id"], []) if source_at and f["created_at"] > source_at]
        wo_claims = [c for c in claim_rows if claims.normalize_wo(c["work_order"]) == wo
                     or (c["target_type"] == "review" and c["target_id"] in {x["id"] for x in my_rounds})]
        holders = {c["id"]: c for c in wo_claims}
        wo_deliveries = [d for d in deliveries if d["claim_id"] in holders
                         and d["key_id"] == holders[d["claim_id"]]["claimed_by_key_id"]]
        wo_runs = runs.get(wo, [])
        # A finished parallel check must not hide the worker that is still running.
        active_run = max((r for r in wo_runs if r["state"] in ("running", "checkpointed") and
                          (any(_run_matches_claim(r, c) for c in wo_claims) if wo_claims else r["claim_id"] is None)),
                         key=lambda r: (r["last_progress_at"], r["id"]), default=None)
        checkpoint = checkpoints_by_run.get(active_run["id"]) if active_run else checkpoints.get(wo)
        run = active_run or next((r for r in reversed(wo_runs)
                                  if checkpoint and r["id"] == checkpoint["worker_run_id"]), None)
        if run is None and wo_runs:
            run = wo_runs[-1]

        # Worker state: live only on a recent signal. Silence is "unknown" or "stale", never "stopped".
        worker_state, worker_note = "none", ""
        working = [d for d in wo_deliveries if d["execution"] and d["state"] in ("received", "working")]
        if working:
            fresh = any(d["state"] == "working" and d["key_id"] in automatic_keys
                        and now - d["updated"] < LISTENER_LEASE
                        and session_limits.worker_current(d["production_lease_id"], active_sessions) for d in working)
            worker_state = "live" if fresh else "unknown"
            worker_note = "listener confirmed work" if fresh else "delivery recorded without a current worker heartbeat"
        elif active_run:
            age = _age_seconds(run["last_progress_at"], now)
            current = session_limits.worker_current(run["lease_id"], active_sessions)
            worker_state = "live" if current and age is not None and age < WORKER_STALE else "stale"
            worker_note = f"{run['client'] or 'worker'} run #{run['id']} last progress {run['last_progress_at']}"
        elif wo_claims:
            worker_state = "unknown"
            worker_note = "checkout held; no worker heartbeat recorded"
        elif status_n == "in progress":
            worker_state = "unknown"
            worker_note = "Git says in progress, but no checkout or worker heartbeat exists. A branch alone is not a worker."

        director = [x for x in live if x["status"] == "needs_review"]
        pow_wow = [x for x in live if x["status"] == "pow_wow"]
        approved = [x for x in live if x["status"] == "approved"]
        stale_link = bool(follows and live_round.get(linked) != linked)
        reviewer = (git.get("reviewer") or "").strip("` ")
        verified = integrated.get(wo)
        merged = bool(verified and (not live_ids or verified["submitted_review"] in live_ids) and not wo_claims)
        findings = list(git.get("findings") or [])
        since = source_at
        stage, actor_next, step = "", "", ""

        if op and op["stage"] and op["ops_version"] > op["import_version"]:
            stage, actor_next, step = op["stage"], op["next_actor"], op["next_step"]
            since = op["updated_at"]
        elif status_n == "done":
            stage, actor_next, step = "done", "none", "Done in Git."
        if stage == "done" and wo_claims:
            stage = ""
        if stage == "done" and not include_done:
            continue
        if stage != "done":
            # Live facts outrank a recorded stage: an open question or an undisposed answer
            # changes who acts next whatever the order header says.
            if director:
                r = director[-1]
                stage, actor_next = "awaiting_director", "director"
                step = f"Answer review {r['id']}" + (f" ({r['questions']} question(s))" if r["questions"] else " (preview)")
                since = r["created_at"]
            elif pending:
                p = max(pending, key=lambda f: (f["round_live"], f["created_at"], f["id"]))
                stage, actor_next = "awaiting_producer", "producer"
                step = p["next_step"]
                since = p["created_at"]
            elif pow_wow:
                stage, actor_next = "awaiting_producer", "producer"
                step, since = f"Start the pow wow the director asked for on {pow_wow[-1]['id']}", pow_wow[-1]["created_at"]
            # ReviewStudio owns status: events move the recorded stage without anyone writing it.
            elif rs_owned and stage in ("ready", "proposed") and worker_state == "live":
                stage, actor_next, step = "running", "worker", worker_note
            elif rs_owned and stage in ("ready", "proposed") and wo_claims:
                c = wo_claims[0]
                stage, actor_next = "claimed", "worker"
                step = f"Checkout #{c['id']} by {c['claimed_by_name'] or 'a teammate'}" + (
                    f" on {c['branch']}" if c["branch"] else "")
                since = c["claimed_at"]
            elif rs_owned and stage in ("claimed", "running") and worker_state == "none":
                stage, actor_next, step = "ready", "producer", "Checkout released without a submission; ready to dispatch."
            elif rs_owned and stage == "awaiting_director":
                stage, actor_next = "awaiting_producer", "producer"
                step = "No open round for the director. Publish the question or record what settled it."
            elif not stage:
                if worker_state == "live":
                    stage, actor_next, step = "running", "worker", worker_note
                elif status_n == "blocked":
                    stage, actor_next = "blocked", "producer"
                    step = "Blocked: " + (git.get("status", "").split("(", 1)[-1].rstrip(")") or "see the work order")
                    if wo_claims:
                        step += f" (checkout #{wo_claims[0]['id']} is still held)"
                elif wo_claims:
                    c = wo_claims[0]
                    stage, actor_next = "claimed", "worker"
                    step = f"Checkout #{c['id']} by {c['claimed_by_name'] or 'a teammate'}" + (
                        f" on {c['branch']}" if c["branch"] else "") + "; worker state unknown"
                    since = c["heartbeat_at"]
                elif status_n == "in review":
                    if approved and not merged and approved[-1]["commit_sha"]:
                        stage, actor_next = "ready_to_integrate", "producer"
                        step = (f"Approved round {approved[-1]['id']} at {approved[-1]['commit_sha'][:10]}: "
                                "verify required tests, then integrate")
                    elif merged:
                        stage, actor_next = "awaiting_check", "producer"
                        step = "GitHub main confirmed. Verify required tests and record the disposition."
                    elif reviewer:
                        stage, actor_next = "awaiting_check", reviewer
                        step = f"{reviewer} owes the check" + (f": {git['gate']}" if git.get("gate") else "")
                    else:
                        stage, actor_next = "awaiting_check", "producer"
                        step = "No reviewer recorded. Assign the check and the evidence it must return."
                elif status_n == "in progress":
                    stage, actor_next, step = "in_progress", "producer", "Confirm the live worker or return the order to ready."
                elif status_n == "waiting on user":
                    stage, actor_next = "awaiting_producer", "producer"
                    step = ("Waiting on the director with no open review round. Publish the question "
                            "or record the answer that settled it.")
                elif status_n == "ready":
                    stage, actor_next, step = "ready", "producer", "Ready to dispatch."
                elif status_n == "proposed":
                    stage, actor_next, step = "proposed", "producer", "Triage the proposal."
                elif not git and not op:
                    # Known only from old review rounds or checkouts. The published board omits done
                    # orders, so with nothing open this is settled history, not a follow-up.
                    stage, actor_next, step = "untracked", "none", "No Git record; import orders to see it."
                else:
                    stage, actor_next, step = "unknown", "producer", f"Unrecognized status {git.get('status')!r}"
        if not director and not pending and not pow_wow and not merged:
            queued = next((r for r in approved if r["id"] in queued_reviews), None)
            if queued:
                stage, actor_next = "ready_to_integrate", "producer"
                step = f"Merge queue · awaiting GitHub confirmation of {queued['commit_sha'][:10]} on main."
        hold = next((integration[c["id"]]["reasons"] for c in wo_claims
                     if c["id"] in integration and integration[c["id"]]["reasons"]), [])
        if hold and stage == "ready_to_integrate":
            stage, actor_next, step = "awaiting_check", "producer", hold[0]
        if stale_link:
            findings.append(f"Git links {linked}, an older round; the live round is {live_round[linked]}.")
        if stage == "untracked" and not include_done:
            continue
        category = ("done" if stage in ("done", "untracked") else "director" if actor_next == "director"
                    else "queue" if stage in ("ready", "proposed") else "internal")
        reservations = [statuses[c["id"]] for c in wo_claims]
        display = workflow.display_status(stage, worker_state, reservations, wo in guidance.blocked)
        error = next((c["error_code"] for c in reservations if c["error_code"]),
                     "STATE_ORDER_UNKNOWN" if display == "stuck" else None)
        if (rs_owned and stage == "awaiting_producer" and not wo_claims and not merged
                and any(f["round_live"] and f["decision"] == "approved"
                        and (wo, f["review_id"]) in released_approvals for f in pending)):
            display, error = "stuck", "STATE_APPROVED_CHECKOUT_CLOSED"
            step = "Approval arrived after checkout closed. Verify the reviewed commit and reconcile its submission."
        order = {
            "wo": wo, "title": (op["title"] if op else "") or git.get("title") or (parent["title"] if parent else "") or wo,
            "dept": (op["dept"] if op else "") or git.get("dept") or published.get(wo, {}).get("dept", "") or (parent["dept"] if parent else ""),
            "owner": (op["owner"] if op else "") or git.get("owner", ""),
            "milestone": (op["milestone"] if op else "") or git.get("milestone") or published.get(wo, {}).get("milestone", ""),
            "git_status": git.get("status", ""), "stage": stage, "category": category,
            "display_status": display,
            "next_actor": actor_next, "next_step": step, "since": since,
            "worker_state": worker_state, "worker_note": worker_note,
            "version": parent["version"] if parent else 0,
            "source": "reviewstudio" if wo in native else "import" if op else ("board" if wo in published else "reviews"),
            "brief_revision": native.get(wo),
            "source_commit": op["source_commit"] if op else "", "source_at": source_at,
            "branch": (op["branch"] if op and op["branch"] else "") or git.get("branch", ""),
            "revision": (op["revision"] if op and op["revision"] else "") or git.get("revision", ""),
            "gate": (op["gate"] if op and op["gate"] else "") or git.get("gate", ""),
            "reviewer": reviewer, "merged": merged, "findings": findings,
            "review": {"linked": linked, "live": [{k: x[k] for k in ("id", "status", "round_label", "created_at",
                                                                      "commit_sha", "questions", "is_study")} for x in live],
                       "rounds": len(my_rounds), "stale_link": stale_link},
            "result_count": result_counts.get(wo, 0), "integration_holds": hold,
            "pending_replies": pending, "later_answers": later,
            "claims": [dict(claims.serialize_claim(c, as_of=now), **statuses[c["id"]], agent_key_name=c["agent_key_name"] or "")
                       for c in wo_claims],
            "deliveries": wo_deliveries,
            "handoff": _handoff(op, run, checkpoint, live, feedback),
        }
        order["card"] = workflow.order_card(order, names, error)
        rows.append(order)

    # A partial view cannot close a diagnostic for a review outside its permissions.
    if actor is not None and can_decide(permission_for_project(actor, game)):
        import state_tracking
        request_state = state_tracking.request_state.get()
        if request_state is not None:
            request_state.order_scan = workflow.order_scan(rows)

    # Director queue: each live round once, whether or not it belongs to an order.
    queue = []
    for rid, live in rounds.items():
        if live_round.get(rid) != rid or live["status"] != "needs_review":
            continue
        queue.append({"review_id": live["id"], "title": live["title"], "wo": live["work_order"],
                      "kind": "decision" if live["questions"] else "preview", "questions": live["questions"],
                      "since": live["created_at"], "dept": live["dept"]})
    queue.sort(key=lambda x: x["since"])
    order_wos = {r["wo"] for r in rows}
    unlinked_pending = [f for rid, items in feedback.items() for f in items
                        if not rounds[rid]["work_order"] or rounds[rid]["work_order"] not in order_wos
                        if f["id"] not in dispositions and not f["collected_at"]]

    for item in unlinked_pending:
        item.update(guidance.describe(review_rows[item["review_id"]], item["decision"]))

    busy = {d["key_id"] for d in deliveries if d["execution"] and d["state"] in ("received", "working")}
    runners = [{"key_id": x["key_id"], "name": x["key_name"] or "", "client": x["client"], "mode": x["mode"], "effective_mode": x["effective_mode"],
                "online": x["online"], "busy": x["key_id"] in busy,
                "quota_until": x["quota_until"] if x["quota_until"] > now else 0,
                "last_seen": _stamp(x["seen"]) if x["seen"] else ""} for x in listeners]
    automatic = [r for r in runners if r["key_id"] in automatic_keys]
    counts: dict[str, int] = {}
    for r in rows:
        counts[r["stage"]] = counts.get(r["stage"], 0) + 1
    cursor = conn.execute("SELECT COALESCE(MAX(seq),0) FROM production_events WHERE project_slug=?",
                          (game,)).fetchone()[0]
    return {
        "format": SNAPSHOT_FORMAT, "version": FORMAT_VERSION, "project": game, "generated_at": now_iso,
        "cursor": cursor, "status_owner": owner,
        "idle_pool": (producer_pool.inspect_pool(conn, game, db.parse_utc(now_iso))
                      if actor is None or can_decide(permission_for_project(actor, game)) else None),
        "authorization": {
            "mode": "paused" if not session["active"] else "authorized_session",
            "session": session["active"], "sessions": active_sessions, "pending_requests": session["pending"], "grants": session["grants"],
            "last_handoff": session["last_handoff"],
            # An answer is permission to act on it, so these run on answers whether or not a session is active.
            "answer_runners": automatic,
        },
        "capacity": {"runners": runners, "online": sum(r["online"] for r in runners),
                     "busy": sum(r["busy"] for r in runners),
                     "free": sum(not r["busy"] for r in automatic),
                     "note": "Free counts idle automatic listeners. Reported quota pauses are excluded. Native client workers report through worker runs."},
        "counts": counts,
        "director_queue": queue,
        "orders": rows,
        "unlinked_pending_replies": unlinked_pending,
        "conflicts": [{k: c[k] for k in ("id", "wo", "kind", "detail", "created_at")} for c in conflicts],
        "can_author_orders": bool(actor and can_decide(permission_for_project(actor, game))),
        "departments": departments,
        "department_requests": department_exchange.queue(conn, game, actor) if actor else [],
        "sources": {"board_updated_at": project["board_updated_at"], "imported_orders": len(imported)-len(native),
                    "native_orders": len(native),
                    "import_commit": max(((r["source_at"], r["source_commit"]) for r in imported.values() if r["wo"] not in native),
                                         default=("", ""))[1]},
    }


def order_states(conn, game):
    """Use the same stages as Production, including completed orders missing from the board."""
    snapshot = build_snapshot(conn, game, None, include_done=True)
    return {o["wo"]: o for o in snapshot["orders"]}


def _handoff(op, run, checkpoint, live, feedback) -> dict:
    """Everything a different client needs to resume, without a chat transcript."""
    latest_reply = None
    for x in reversed(live):
        if feedback.get(x["id"]):
            latest_reply = feedback[x["id"]][-1]
            break
    src = checkpoint or run
    return {
        "branch": (src or {}).get("branch") or (run or {}).get("branch") or (op["branch"] if op else ""),
        "revision": (src or {}).get("revision") or (op["revision"] if op else ""),
        "gate": (src or {}).get("gate") or (op["gate"] if op else ""),
        "next_step": (src or {}).get("next_step") or (op["next_step"] if op else ""),
        "incomplete_checks": _loads((src or {}).get("incomplete_checks_json"), []),
        "evidence": _loads((src or {}).get("evidence_json"), []) or (_loads(op["evidence_json"], []) if op else []),
        "interruption": (src or {}).get("interruption") or (op["interruption"] if op else ""),
        "worker_run": {k: run[k] for k in ("id", "role", "client", "agent_name", "state", "claim_id",
                                           "native_resume_id", "last_progress_at", "version")} if run else None,
        "checkpoint_id": checkpoint["id"] if checkpoint else None,
        "note": checkpoint["note"] if checkpoint else "",
        "latest_reply": latest_reply,
    }


def _session_view(conn: sqlite3.Connection, game: str, now_iso: str, key=None) -> dict:
    sessions = []
    for lease in session_limits.leases(conn, game, now_iso):
        active = {k: lease[k] for k in ("id", "fence", "client", "holder_user_id", "holder_key_id", "acquired_at",
                                        "heartbeat_at", "expires_at", "grant_id")}
        active["expired"] = lease["expires_at"] <= now_iso
        active["scope"] = json.loads(lease["scope_json"])
        active["max_workers"] = lease["max_workers"]
        active["occupied_workers"] = session_limits.occupied(conn, lease)
        active["contact_lost"] = session_limits.contact_lost(lease, now_iso)
        active["recovery"] = producer_recovery.view(conn, active)
        sessions.append(active)
    active = next((s for s in sessions if s["holder_key_id"] == key), sessions[0] if sessions else None)
    pending = [{**{k: r[k] for k in ("id", "client", "holder_key_id", "runner_key_id", "max_workers",
                                     "duration_minutes", "reason", "requested_by_name", "created_at")},
                "scope": _loads(r["scope_json"], [])}
               for r in conn.execute("""SELECT * FROM production_session_requests
                                        WHERE project_slug=? AND state='pending' ORDER BY id""", (game,))]
    grants = [{**{k: r[k] for k in ("id", "client", "holder_key_id", "runner_key_id", "max_workers",
                                    "expires_at", "request_id")}, "scope": _loads(r["scope_json"], [])}
              for r in conn.execute("""SELECT * FROM production_grants WHERE project_slug=? AND state='approved'
                                       AND expires_at>? ORDER BY id""", (game, now_iso))]
    last = conn.execute("""SELECT id,client,COALESCE(ended_at,expires_at) AS ended_at,
                           CASE WHEN state='active' THEN 'Authorization expired' ELSE end_reason END AS end_reason,
                           handoff_json FROM production_leases
                           WHERE project_slug=? AND (state!='active' OR expires_at<=?) ORDER BY id DESC LIMIT 1""", (game, now_iso)).fetchone()
    last_handoff = ({"lease_id": last["id"], "client": last["client"], "ended_at": last["ended_at"],
                     "reason": last["end_reason"], **_loads(last["handoff_json"], {})} if last else None)
    return {"active": active, "sessions": sessions, "pending": pending, "grants": grants, "last_handoff": last_handoff}


def snapshot_for(request: Request, game: str, include_done: bool = False) -> dict:
    actor = _authorize_read(request, game)
    with read_only_conn() as conn:
        return build_snapshot(conn, game, actor, include_done=include_done)


class Replacement(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_id: str = Field(min_length=1)
    remove: bool = False


@router.put("/reviews/{review_id}/replacement")
def replace_round(game: str, review_id: str, body: Replacement, request: Request):
    """Retire one decision explicitly. The other WO never inherits its approval."""
    from events import broadcast_event
    with get_conn(immediate=True) as conn:
        actor = _write_context(conn, request, game)
        _require_director(conn, actor, game, "link replacement reviews")
        row = conn.execute("SELECT * FROM reviews WHERE project_slug=? AND id=?", (game, review_id)).fetchone()
        if not row:
            raise HTTPException(404, "Review not found")
        options = review_flow.replacement_options(conn, row)
        if body.remove:
            if options["target"] != body.target_id:
                raise HTTPException(409, "The replacement has changed. Refresh the review.")
            conn.execute("DELETE FROM review_replacements WHERE source_id=?", (review_id,))
        elif body.target_id in options["choices"]:
            conn.execute("INSERT INTO review_replacements(project_slug,source_id,target_id) VALUES(?,?,?)",
                         (game, review_id, body.target_id))
        else:
            raise HTTPException(409, "Check the current rounds, work orders and checkout before linking a replacement.")
        record_event(conn, game, "review_replacement", review_id, body.model_dump(), actor)
    broadcast_event("review_updated", {"project_slug": game, "review_id": review_id}, owner_user_id=actor.user_id)
    return {"target": None if body.remove else body.target_id}


@router.get("")
def get_snapshot(game: str, request: Request, include_done: bool = False):
    return snapshot_for(request, game, include_done)


@router.get("/events")
def list_events(game: str, request: Request, after: int = 0, limit: int = 200):
    """Replay ordered production events after a cursor (for reconnects)."""
    _authorize_read(request, game)
    limit = max(1, min(500, limit))
    with read_only_conn() as conn:
        rows = conn.execute("""SELECT seq,kind,subject,version,payload_json,actor_name,lease_id,created_at
                               FROM production_events WHERE project_slug=? AND seq>? ORDER BY seq LIMIT ?""",
                            (game, after, limit)).fetchall()
    events = [{**{k: r[k] for k in ("seq", "kind", "subject", "version", "actor_name", "lease_id", "created_at")},
               "payload": _loads(r["payload_json"], {})} for r in rows]
    return {"events": events, "cursor": events[-1]["seq"] if events else after}


# ---------------------------------------------------------------------------
# Versioned work-order import (phase 2)
# ---------------------------------------------------------------------------

_ORDER_LIMITS = {"title": 300, "status": 500, "owner": 120, "dept": 80, "milestone": 200, "gate": 2000,
                 "reviewer": 120, "revision": 80, "review": 300, "review_started": 40, "gate_activity": 40,
                 "branch": 200, "depends": 500, "backlog": 500, "file": 300}


class OrderIn(BaseModel):
    """One work order as Git records it. Overlong prose is shortened, never a reason to drop the import."""
    model_config = ConfigDict(extra="ignore")

    @model_validator(mode="before")
    @classmethod
    def _shorten(cls, data: Any) -> Any:
        if isinstance(data, dict):
            data = dict(data)
            for k, n in _ORDER_LIMITS.items():
                if isinstance(data.get(k), str) and len(data[k]) > n:
                    data[k] = data[k][: n - 1] + "…"
            if isinstance(data.get("findings"), list):
                data["findings"] = [str(x)[:500] for x in data["findings"][:30]]
        return data

    id: str = Field(min_length=1, max_length=40)
    title: str = Field("", max_length=300)
    status: str = Field("", max_length=500)
    owner: str = Field("", max_length=120)
    dept: str = Field("", max_length=80)
    milestone: str = Field("", max_length=200)
    gate: str = Field("", max_length=2000)
    reviewer: str = Field("", max_length=120)
    revision: str = Field("", max_length=80)
    review: str = Field("", max_length=300)
    review_started: str = Field("", max_length=40)
    gate_activity: str = Field("", max_length=40)
    branch: str = Field("", max_length=200)
    merged: bool = False
    live: bool = False
    stale: bool = False
    reported: bool = False
    depends: str = Field("", max_length=500)
    backlog: str = Field("", max_length=500)
    file: str = Field("", max_length=300)
    findings: list[str] = Field(default_factory=list, max_length=30)
    base_version: int | None = Field(None, description="The ReviewStudio version this Git record was based on")


class OrdersImport(BaseModel):
    model_config = ConfigDict(extra="ignore")
    format: Literal["reviewstudio.work-orders"]
    version: int = Field(ge=1, le=FORMAT_VERSION)
    source: dict[str, Any] = Field(default_factory=dict)
    orders: list[OrderIn] = Field(max_length=5000)
    idempotency_key: str = Field(min_length=8, max_length=100)


_GIT_KEYS = ("title", "status", "owner", "dept", "milestone", "gate", "reviewer", "revision", "review",
             "review_started", "gate_activity", "branch", "merged", "live", "stale", "reported", "depends",
             "backlog", "file", "findings")


def _older_round(conn, game: str, incoming: str, stored: str) -> bool:
    """Compare revisions only within one work order and thread."""
    if not incoming or not stored or incoming == stored:
        return False
    rows = {r["id"]: r for r in conn.execute(
        "SELECT rowid,id,thread_key,work_order,created_at FROM reviews WHERE project_slug=? AND id IN (?,?)", (game, incoming, stored))}
    a, b = rows.get(incoming), rows.get(stored)
    return bool(a and b and review_flow.scope(a) == review_flow.scope(b)
                and (a["created_at"], a["rowid"]) < (b["created_at"], b["rowid"]))


def _requires_planned_order(conn, game):
    # Legacy Git projects can still seed a board before switching to Studio.
    return status_owner(conn, game) == "reviewstudio" and conn.execute(
        "SELECT 1 FROM roadmap_current WHERE project_slug=? AND kind='feature' AND state='confirmed' LIMIT 1",
        (game,)).fetchone() is not None


def import_orders(conn: sqlite3.Connection, game: str, actor: Actor, body: OrdersImport) -> dict:
    src = body.source or {}
    commit = re.sub(r"[^0-9a-fA-F]", "", str(src.get("commit") or ""))[:40].lower()
    source_at = str(src.get("committed_at") or "")
    if source_at and not parse_utc(source_at):
        raise HTTPException(422, "source.committed_at must be an ISO time")
    source_at = parse_utc(source_at).strftime("%Y-%m-%dT%H:%M:%SZ") if source_at else utc_now()
    now = utc_now()
    applied, unchanged, conflicts = [], [], []
    rs_owned = status_owner(conn, game) == "reviewstudio"
    shown = {}
    if rs_owned:   # what the last sync wrote, so hand edits to status can be told apart from it
        shown = {r["wo"]: _status_n(GIT_STATUS.get(r["stage"], "")) for r in
                 build_snapshot(conn, game, None, include_done=True)["orders"]}
    native = {r[0] for r in conn.execute("SELECT wo FROM native_work_orders WHERE project_slug=?", (game,))}
    archived = {(r["wo"], r["source_path"]) for r in conn.execute(
        "SELECT wo,source_path FROM work_order_sources WHERE project_slug=?", (game,))}
    planned = _requires_planned_order(conn, game)
    skipped = []
    for o in body.orders:
        wo = claims.normalize_wo(o.id)
        if (wo, o.file) in archived:
            # Older kits still include frozen files in every full board publication.
            skipped.append(wo)
            continue
        if wo in native:
            conflicts.append({"wo": wo, "reason": "ReviewStudio owns this work order. Git content was ignored."})
            continue
        if not claims.WO_NUM_RE.fullmatch(wo):
            continue
        git = {k: getattr(o, k) for k in _GIT_KEYS}
        git["id"], git["status_n"] = wo, _status_n(o.status)
        review = norm_review(o.review)
        row = conn.execute("SELECT * FROM production_orders WHERE project_slug=? AND wo=?", (game, wo)).fetchone()
        if not row and planned:
            conflicts.append({"wo": wo, "reason": "Create new orders in ReviewStudio with a milestone and feature."})
            continue
        if not row and rs_owned:
            # A new order takes its starting status from Git once; ReviewStudio owns it from then on.
            stage, nxt, step = git_base(git)
            conn.execute("""INSERT INTO production_orders(project_slug,wo,title,dept,owner,milestone,git_status,
                git_json,source_commit,source_at,review_id,revision,branch,gate,stage,next_actor,next_step,
                version,import_version,ops_version,updated_at,updated_by) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,0,1,?,?)""",
                (game, wo, o.title, o.dept, o.owner, o.milestone, o.status, json.dumps(git), commit, source_at,
                 review, o.revision, o.branch, o.gate, stage, nxt, step, now, _actor_name(actor)))
            applied.append(wo)
            continue
        if rs_owned:
            old_git = _loads(row["git_json"], {})
            if row["source_at"] and source_at < row["source_at"]:
                unchanged.append(wo)   # an older snapshot carries nothing newer
                continue
            old_n, new_n = old_git.get("status_n", ""), git["status_n"]
            if new_n != old_n and new_n != shown.get(wo, new_n):
                reason = (f"Git's Status changed from {old_n or 'empty'!r} to {new_n!r} outside ReviewStudio, which owns "
                          f"status (stage {row['stage']}). Record the change with advance_work_order, then run "
                          "board.py --sync-status.")
                conn.execute("""INSERT INTO production_conflicts(project_slug,wo,kind,detail,incoming_json,stored_json,created_at)
                                VALUES (?,?,?,?,?,?,?)""",
                             (game, wo, "live_field_edited", reason, json.dumps({**git, "commit": commit, "at": source_at}),
                              json.dumps({"version": row["version"], "stage": row["stage"]}), now))
                conflicts.append({"wo": wo, "reason": reason})
            if old_git == git and row["source_commit"] == commit:
                unchanged.append(wo)
                continue
            # Content only. Stage, round, revision and branch stay as ReviewStudio recorded them.
            conn.execute("""UPDATE production_orders SET title=?,dept=?,owner=?,milestone=?,git_status=?,git_json=?,
                source_commit=?,source_at=?,gate=COALESCE(NULLIF(?,''),gate) WHERE project_slug=? AND wo=?""",
                (o.title, o.dept, o.owner, o.milestone, o.status, json.dumps(git), commit, source_at, o.gate, game, wo))
            applied.append(wo)
            continue
        if not row:
            conn.execute("""INSERT INTO production_orders(project_slug,wo,title,dept,owner,milestone,git_status,
                git_json,source_commit,source_at,review_id,revision,branch,gate,version,import_version,ops_version,
                updated_at,updated_by) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,1,0,?,?)""",
                (game, wo, o.title, o.dept, o.owner, o.milestone, o.status, json.dumps(git), commit, source_at,
                 review, o.revision, o.branch, o.gate, now, _actor_name(actor)))
            applied.append(wo)
            continue
        old_git = _loads(row["git_json"], {})
        reason = ""
        if row["source_at"] and source_at < row["source_at"]:
            reason = f"Git snapshot from {source_at} is older than the stored one from {row['source_at']}"
        elif o.base_version is not None and o.base_version != row["version"]:
            reason = f"Based on version {o.base_version}; ReviewStudio has version {row['version']}"
        elif o.base_version is None and row["ops_version"] > row["import_version"] and (
                old_git.get("status") != o.status or norm_review(old_git.get("review")) != review):
            reason = ("ReviewStudio recorded production changes since the last import; "
                      "this Git record would overwrite them")
        elif _older_round(conn, game, review, row["review_id"]):
            reason = f"Git names round {review}, older than the stored round {row['review_id']}"
        if reason:
            conn.execute("""INSERT INTO production_conflicts(project_slug,wo,kind,detail,incoming_json,stored_json,created_at)
                            VALUES (?,?,?,?,?,?,?)""",
                         (game, wo, "stale_import", reason, json.dumps({**git, "commit": commit, "at": source_at}),
                          json.dumps({"version": row["version"], "stage": row["stage"], "git": old_git}), now))
            conflicts.append({"wo": wo, "reason": reason})
            continue
        if old_git == git and row["source_commit"] == commit:
            unchanged.append(wo)
            continue
        version = row["version"] + 1
        conn.execute("""UPDATE production_orders SET title=?,dept=?,owner=?,milestone=?,git_status=?,git_json=?,
            source_commit=?,source_at=?,review_id=?,revision=?,branch=?,gate=?,stage='',next_actor='',next_step='',
            version=?,import_version=?,updated_at=?,updated_by=? WHERE project_slug=? AND wo=?""",
            (o.title, o.dept, o.owner, o.milestone, o.status, json.dumps(git), commit, source_at, review,
             o.revision, o.branch, o.gate, version, version, now, _actor_name(actor), game, wo))
        applied.append(wo)
    seq = record_event(conn, game, "orders_imported", commit or "uncommitted",
                       {"commit": commit, "committed_at": source_at, "applied": len(applied),
                        "unchanged": len(unchanged), "skipped_native": skipped, "conflicts": conflicts}, actor)
    return {"applied": applied, "unchanged": len(unchanged), "skipped_native": skipped, "conflicts": conflicts, "event": seq,
            "source": {"commit": commit, "committed_at": source_at}}


@router.post("/orders/import")
def post_import(game: str, body: OrdersImport, request: Request):
    """Import the Git export from board.py --export-orders. Lead or owner, like publishing the board."""
    with get_conn(immediate=True) as conn:
        actor = _write_context(conn, request, game, "lead")
        done = replay(conn, game, actor, "import_orders", body)
        if done:
            return done
        return remember(conn, game, actor, "import_orders", body, import_orders(conn, game, actor, body))


def _resolve_conflict(conn, game: str, actor: Actor, conflict_id: int) -> dict:
    row = conn.execute("SELECT * FROM production_conflicts WHERE project_slug=? AND id=?", (game, conflict_id)).fetchone()
    if not row:
        raise HTTPException(404, "Conflict not found")
    if row["resolved_at"]:
        return {"id": conflict_id, "resolved_at": row["resolved_at"]}
    now = utc_now()
    conn.execute("UPDATE production_conflicts SET resolved_at=?,resolved_by_user_id=? WHERE id=?",
                 (now, actor.user_id, conflict_id))
    record_event(conn, game, "conflict_resolved", row["wo"], {"conflict": conflict_id}, actor)
    return {"id": conflict_id, "resolved_at": now}


@router.post("/conflicts/{conflict_id}/resolve")
def resolve_conflict(game: str, conflict_id: int, request: Request):
    """Mark a reconciled import conflict resolved. The stored state is kept; reimport after fixing Git."""
    with get_conn(immediate=True) as conn:
        actor = _write_context(conn, request, game, "lead")
        return _resolve_conflict(conn, game, actor, conflict_id)


class OwnerChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status_owner: Literal["git", "reviewstudio"]


class PoolPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool
    warning_minutes: int = Field(15, ge=1, le=1439)
    return_minutes: int = Field(30, ge=2, le=1440)


@router.put("/idle-pool")
def set_pool_policy(game: str, body: PoolPolicy, request: Request):
    with get_conn(immediate=True) as conn:
        actor = resolve_actor(request, conn)
        require_authenticated(actor)
        _require_director(conn, actor, game, "change the idle checkout policy")
        if body.warning_minutes >= body.return_minutes:
            raise HTTPException(422, "The warning must precede automatic return")
        return producer_pool.configure(conn, game, body, actor)


@router.post("/status-owner")
def set_status_owner(game: str, body: OwnerChange, request: Request):
    """Choose who writes live status. Browser sign-in, game owner only.

    To ReviewStudio: every imported order's current Git status becomes its recorded stage, and imports
    carry content only from then on. Back to Git: imports overwrite status again; Git already holds the
    last synced copy, so the old workflow resumes from it."""
    with get_conn(immediate=True) as conn:
        actor = resolve_actor(request, conn)
        require_authenticated(actor)
        _require_director(conn, actor, game, "change who owns status")
        current = status_owner(conn, game)
        if current == body.status_owner:
            return {"status_owner": current, "seeded": 0}
        now, seeded = utc_now(), 0
        rows = conn.execute("""SELECT * FROM production_orders WHERE project_slug=? AND wo NOT IN
                               (SELECT wo FROM native_work_orders WHERE project_slug=?)""", (game, game)).fetchall()
        if body.status_owner == "reviewstudio":
            if not any(r["import_version"] for r in rows):
                raise HTTPException(409, "Import the orders from Git first (send_review.py --import-orders)")
            for r in rows:
                if r["stage"] and r["ops_version"] > r["import_version"]:
                    continue   # ReviewStudio already recorded this order's stage
                stage, nxt, step = git_base(_loads(r["git_json"], {}))
                v = r["version"] + 1
                conn.execute("""UPDATE production_orders SET stage=?,next_actor=?,next_step=?,version=?,ops_version=?,
                    updated_at=?,updated_by=? WHERE project_slug=? AND wo=?""",
                    (stage, nxt, step, v, v, now, _actor_name(actor), game, r["wo"]))
                seeded += 1
        else:
            conn.execute("""UPDATE production_orders SET import_version=version WHERE project_slug=? AND wo NOT IN
                            (SELECT wo FROM native_work_orders WHERE project_slug=?)""", (game, game))
        conn.execute("""INSERT INTO production_settings(project_slug,status_owner,changed_at,changed_by) VALUES (?,?,?,?)
                        ON CONFLICT(project_slug) DO UPDATE SET status_owner=excluded.status_owner,
                        changed_at=excluded.changed_at,changed_by=excluded.changed_by""",
                     (game, body.status_owner, now, _actor_name(actor)))
        record_event(conn, game, "status_owner_changed", game,
                     {"from": current, "to": body.status_owner, "seeded": seeded}, actor)
        return {"status_owner": body.status_owner, "seeded": seeded}


STATUS_FORMAT = "reviewstudio.order-status"


def status_export(conn: sqlite3.Connection, game: str, actor: Actor | None) -> dict:
    """The live header fields for every order, in Git's words, for board.py --sync-status."""
    snap = build_snapshot(conn, game, actor, include_done=True)
    out = []
    for o in snap["orders"]:
        if o["source"] == "reviewstudio" or o["stage"] in ("untracked", "unknown"):
            continue
        status = GIT_STATUS.get(o["stage"], "")
        blocked = o["next_step"].removeprefix("Blocked: ") if o["stage"] == "blocked" else ""
        if blocked:
            status = f"blocked ({blocked.split(' (checkout #')[0]})"
        live = o["review"]["live"][-1] if o["review"]["live"] else None
        reviewer = o["next_actor"] if o["stage"] == "awaiting_check" and o["next_actor"] not in ("producer", "director") \
            else o["reviewer"]
        out.append({"wo": o["wo"], "version": o["version"], "stage": o["stage"], "status": status,
                    "reviewer": reviewer, "revision": o["revision"],
                    "review": live["id"] if live else o["review"]["linked"],
                    "review_started": live["created_at"] if live else "",
                    "gate_activity": o["since"] or "", "blocked_by": blocked.split(" (checkout #")[0],
                    "next_actor": o["next_actor"], "next_step": o["next_step"]})
    return {"format": STATUS_FORMAT, "version": FORMAT_VERSION, "project": game, "generated_at": snap["generated_at"],
            "status_owner": snap["status_owner"], "cursor": snap["cursor"], "orders": out}


@router.get("/orders/export")
def get_status_export(game: str, request: Request):
    actor = _authorize_read(request, game)
    with read_only_conn() as conn:
        return status_export(conn, game, actor)


# ---------------------------------------------------------------------------
# Advancing an order and routing answers (phase 2)
# ---------------------------------------------------------------------------

class Advance(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    project: str = Field(min_length=1)
    wo: str = Field(min_length=1, max_length=40)
    claim_id: int | None = Field(None, description="Current checkout from get_my_work. Reject a stale checkout after release.")
    expected_version: int = Field(ge=0, description="The order's version from the snapshot; 0 for an order not yet recorded")
    to_stage: Literal["proposed", "ready", "claimed", "running", "awaiting_check", "awaiting_director",
                      "awaiting_producer", "ready_to_integrate", "blocked", "done"] | None = Field(
        None, description="Omit to route current feedback without moving the order.")
    next_actor: str = Field("", max_length=80)
    next_step: str = Field(min_length=1, max_length=2000)
    review_id: str = Field("", max_length=120)
    feedback_ids: list[int] = Field(default_factory=list, max_length=50,
                                    description="Answers this transition disposes of; acknowledged in the same commit")
    disposition: str = Field("", max_length=40, description="accepted, revise, verify, declined, superseded or noted")
    revision: str = Field("", max_length=80, description="Commit the stage refers to")
    branch: str = Field("", max_length=200)
    gate: str = Field("", max_length=1000)
    evidence: list[str] = Field(default_factory=list, max_length=40)
    integration_commit: str = Field("", max_length=80)
    interruption: str = Field("", max_length=1000)
    lease_id: int | None = None
    fence: int | None = None
    idempotency_key: str = Field(min_length=8, max_length=100)


DISPOSITIONS = ("accepted", "revise", "verify", "declined", "superseded", "noted")


def advance(conn: sqlite3.Connection, actor: Actor, body: Advance) -> dict:
    game, wo = body.project, claims.normalize_wo(body.wo)
    if not claims.WO_NUM_RE.fullmatch(wo):
        raise HTTPException(422, "Use a WO-### id")
    integration = body.to_stage in ("ready_to_integrate", "done")
    lease, claim = _order_writer(conn, game, wo, actor, body.lease_id, body.fence, integration=integration)
    if actor.kind == "agent" and not claim and producer_pool.recovery(conn, game, wo):
        raise HTTPException(409, "Restore the returned order before advancing it")
    if actor.kind == "agent" and claim and claim["pool_managed"]:
        if integration and not claims.can_act_on_claim(conn, actor, claim)[0] and claim["state"] != "in_review":
            raise HTTPException(409, "Verify the current checkout before advancing")
        # Recording a current answer does not start a writer or lift a hold.
        # All ownership, version, recipient and round checks still apply.
        if body.to_stage is not None:
            producer_pool.require_current(conn, game, claim["id"])
        if not integration and body.claim_id is None:
            raise HTTPException(409, "Include the managed checkout id")
    if body.claim_id is not None and (not claim or body.claim_id != claim["id"]):
        raise HTTPException(409, "Checkout is no longer active for this work order")
    row = conn.execute("SELECT * FROM production_orders WHERE project_slug=? AND wo=?", (game, wo)).fetchone()
    creating = not row or bool(row["review_origin"] and not row["ops_version"] and not row["import_version"])
    if creating and not can_decide(permission_for_project(actor, game)):
        raise HTTPException(403, "Only a project lead or owner can create a Production record")
    if creating and _requires_planned_order(conn, game):
        raise HTTPException(409, "Create the order first with a milestone and feature")
    version = row["version"] if row else 0
    if body.expected_version != version:
        raise HTTPException(409, {"error": "version_conflict", "wo": wo, "expected": body.expected_version,
                                  "current": version})
    current = row["stage"] if row and row["ops_version"] > row["import_version"] else ""
    allowed = set(TRANSITIONS.get(current, set()))
    native = conn.execute("SELECT 1 FROM native_work_orders WHERE project_slug=? AND wo=?", (game, wo)).fetchone()
    if body.to_stage == "done" and (workflow.managed(conn, game, wo) or conn.execute(
            "SELECT 1 FROM reviews WHERE project_slug=? AND work_order=? AND commit_sha!=''", (game, wo)).fetchone()):
        raise HTTPException(409, "Complete this implementation through the approved integration queue")
    route_only = body.to_stage is None
    if route_only:
        if not row or not body.feedback_ids:
            raise HTTPException(422, "Without to_stage, supply feedback IDs for an existing order")
        if body.revision or body.branch or body.gate or body.evidence or body.integration_commit or body.interruption:
            raise HTTPException(422, "Routing feedback alone cannot change progress or integration evidence")
    elif current and (native or status_owner(conn, game) == "reviewstudio"):
        # Events move the shown stage without a write (a checkout, a round, an answer); accept a move from it too.
        shown = next((o["stage"] for o in build_snapshot(conn, game, None, include_done=True)["orders"]
                      if o["wo"] == wo), current)
        allowed |= TRANSITIONS.get(shown, set())
    if body.to_stage in ("running", "ready_to_integrate", "done"):
        claims.require_clear_dependencies(conn, game, wo)
    if not route_only and body.to_stage not in allowed:
        steps = ", ".join(sorted(allowed)) or "no direct moves"
        raise HTTPException(409, f"{wo} cannot move from {current or 'its Git status'} to {body.to_stage}. "
                            f"Allowed transitions subject to checks: {steps}. "
                            "For a cleared visual question, check get_assignment.workflow.creative_question first. "
                            "It needs no stage change.")

    review = None
    rid = norm_review(body.review_id)
    if rid:
        review = conn.execute("SELECT * FROM reviews WHERE id=? AND project_slug=?", (rid, game)).fetchone()
        if not review or not can_contribute(permission_for_review(actor, review)):
            raise HTTPException(404, "Review not found")
        if not review["work_order"] and not can_decide(permission_for_project(actor, game)):
            linked = claims.active_claim_for_review(conn, review)
            if not linked or linked["id"] != claim["id"]:
                raise HTTPException(409, "Review is not linked to this checkout")
        if claims.normalize_wo(review["work_order"]) not in ("", wo):
            raise HTTPException(409, f"Review {rid} belongs to {review['work_order']}")
    if review is not None:
        exact_live = review_flow.current_rounds(conn, game).get(review["id"]) == review["id"]
    else:
        exact_live = False

    # Never infer acceptance from an answer, an age or a merge.
    if body.to_stage == "awaiting_director":
        if not review or not exact_live or review["status"] != "needs_review":
            raise HTTPException(409, "Awaiting the director needs the live, unanswered review round")
    if body.to_stage == "ready_to_integrate":
        if not review or not exact_live or review["status"] != "approved":
            raise HTTPException(409, "Ready to integrate needs the director's approval of the live round")
        if review["commit_sha"] and body.revision and not review["commit_sha"].startswith(body.revision.lower()) \
                and not body.revision.lower().startswith(review["commit_sha"]):
            raise HTTPException(409, f"Approved commit {review['commit_sha'][:12]} does not match {body.revision}")
        if not body.evidence:
            raise HTTPException(422, "List the passing test evidence for the approved revision")
        if (workflow.managed(conn, game, wo) or review["commit_sha"]) and not any(
                item["work_order"] == wo and item["review_id"] == rid for item in merge_queue(conn, game)):
            raise HTTPException(409, "Only the approved, eligible delivery in the merge queue can be integrated")
    if body.to_stage == "done":
        if not body.integration_commit or not body.evidence:
            raise HTTPException(422, "Done needs the pushed integration commit and the test evidence")

    acked, disposed = [], []
    if body.feedback_ids:
        if not review:
            raise HTTPException(422, "Name the review round these answers belong to")
        if route_only and (not exact_live or claims.normalize_wo(review["work_order"]) != wo):
            raise HTTPException(409, "Route feedback on the current round of this work order")
        if body.disposition not in DISPOSITIONS:
            raise HTTPException(422, f"disposition must be one of {', '.join(DISPOSITIONS)}")
        from routers.tickets_inbox import can_ack_review
        team = set(team_project_slugs(actor, "contributor", conn))
        for fid in body.feedback_ids:
            f = conn.execute(f"SELECT f.*, {_CURRENT_ANSWER} AS current_answer FROM feedback_entries f WHERE f.id=?",
                             (fid,)).fetchone()
            if not f or f["review_id"] != review["id"]:
                raise HTTPException(409, f"Answer {fid} is not on round {review['id']}")
            if not f["current_answer"]:
                raise HTTPException(409, "This answer was replaced. Refresh the inbox before routing.")
            if f["advisory"] and not f["forwarded_at"]:
                raise HTTPException(409, f"Answer {fid} is advisory and was not forwarded")
            if conn.execute("SELECT 1 FROM production_dispositions WHERE feedback_id=?", (fid,)).fetchone():
                raise HTTPException(409, f"Answer {fid} already has a disposition")
            if not can_ack_review(conn, actor, review, team):
                raise HTTPException(403, "Only the assigned producer can route this answer. Check the current checkout.")
            conn.execute("""INSERT INTO production_dispositions(project_slug,wo,review_id,feedback_id,thread_key,
                round_label,review_commit_sha,answer_json,disposition,next_actor,next_step,acked,actor_name,created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (game, wo, review["id"], fid, review["thread_key"], review["round_label"], review["commit_sha"],
                 json.dumps({"decision": f["decision"], "answers": _loads(f["answers_json"], []),
                             "comment": f["general_comment"], "author": f["author_name"],
                             "created_at": f["created_at"]}),
                 body.disposition, body.next_actor, body.next_step, 1, _actor_name(actor), utc_now()))
            disposed.append(fid)
            # The routed answer and its next action are written in this same transaction, so an
            # acknowledgement can never exist without them. Acknowledge only what this key could ack anyway.
            if not f["collected_at"]:
                conn.execute("UPDATE feedback_entries SET collected_at=?,collected_by=? WHERE id=? AND collected_at IS NULL",
                             (utc_now(), f"production:{_actor_name(actor)[:60]}", fid))
            acked.append(fid)

    now = utc_now()
    new_version = version + 1
    evidence = json.dumps(body.evidence + ([f"integration {body.integration_commit}"] if body.integration_commit else []))
    stage = body.to_stage
    if route_only:
        # The disposition owns its follow-up. Preserve the existing blocker, evidence
        # and Git / Studio status precedence even when the pending-answer overlay lifts.
        conn.execute("UPDATE production_orders SET version=? WHERE project_slug=? AND wo=?",
                     (new_version, game, wo))
        stage = next(o["stage"] for o in build_snapshot(conn, game, None, include_done=True)["orders"]
                     if o["wo"] == wo)
    elif row:
        conn.execute("""UPDATE production_orders SET stage=?,next_actor=?,next_step=?,gate=COALESCE(NULLIF(?,''),gate),
            revision=COALESCE(NULLIF(?,''),revision),review_id=COALESCE(NULLIF(?,''),review_id),
            branch=COALESCE(NULLIF(?,''),branch),evidence_json=?,interruption=?,last_progress_at=?,version=?,
            ops_version=?,updated_at=?,updated_by=? WHERE project_slug=? AND wo=?""",
            (body.to_stage, body.next_actor, body.next_step, body.gate, body.revision, rid, body.branch, evidence,
             body.interruption, now, new_version, new_version, now, _actor_name(actor), game, wo))
    else:
        conn.execute("""INSERT INTO production_orders(project_slug,wo,stage,next_actor,next_step,gate,revision,review_id,
            branch,evidence_json,interruption,last_progress_at,version,import_version,ops_version,updated_at,updated_by)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,0,?,?,?)""",
            (game, wo, body.to_stage, body.next_actor, body.next_step, body.gate, body.revision, rid, body.branch,
             evidence, body.interruption, now, new_version, new_version, now, _actor_name(actor)))
    seq = record_event(conn, game, "feedback_routed" if route_only else "order_advanced", wo,
                       {"from": current, "to": current if route_only else stage, "version": new_version, "review_id": rid,
                        "dispositions": disposed, "acked": acked, "next_actor": body.next_actor},
                       actor, lease["id"] if lease else None)
    return {"wo": wo, "stage": stage, "version": new_version, "dispositions": disposed, "acked": acked,
            "not_acked": [f for f in disposed if f not in acked], "event": seq}


def advance_work_order(body: Advance, request: Request) -> dict:
    with get_conn(immediate=True) as conn:
        actor = _write_context(conn, request, body.project)
        done = replay(conn, body.project, actor, "advance_work_order", body)
        if done:
            return done
        return remember(conn, body.project, actor, "advance_work_order", body, advance(conn, actor, body))


@router.post("/orders/advance")
def post_advance(game: str, body: Advance, request: Request):
    if body.project != game:
        raise HTTPException(422, "project does not match the URL")
    return advance_work_order(body, request)


# ---------------------------------------------------------------------------
# Worker progress and checkpoints (phase 2)
# ---------------------------------------------------------------------------

class Progress(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    project: str = Field(min_length=1)
    wo: str = Field(min_length=1, max_length=40)
    worker_run_id: int | None = Field(None, description="Omit to start a new run")
    department_request_id: int | None = Field(None, gt=0, description="Supply the open department request ID when starting a visiting specialist")
    expected_version: int | None = Field(None, description="Required when updating an existing run")
    role: str = Field("", max_length=60)
    client: ProductionClient = "custom"
    agent_name: str = Field("", max_length=80)
    claim_id: int | None = None
    branch: str = Field("", max_length=200)
    revision: str = Field("", max_length=80)
    paths: list[str] = Field(default_factory=list, max_length=40)
    state: Literal["running", "checkpointed", "interrupted", "submitted", "done", "abandoned"] = "running"
    gate: str = Field("", max_length=1000)
    next_step: str = Field(min_length=1, max_length=2000)
    incomplete_checks: list[str] = Field(default_factory=list, max_length=40)
    evidence: list[str] = Field(default_factory=list, max_length=40)
    interruption: str = Field("", max_length=1000)
    native_resume_id: str = Field("", max_length=200, description="Optional client-native session id; a convenience only")
    note: str = Field("", max_length=4000)
    lease_id: int | None = None
    fence: int | None = None
    idempotency_key: str = Field(min_length=8, max_length=100)


def _worker_update(conn, body, claim, wo, paths, run):
    """Validate the live reservation and preserve fields omitted from a partial checkpoint."""
    import producer_brief

    updates = {}
    if run:
        if run["role"] and body.role and run["role"] != body.role:
            raise HTTPException(409, "Worker role changed. Start a separate run for the new role.")
        defaults = dict(client=run["client"], gate=run["gate"], evidence=_loads(run["evidence_json"], []),
                        incomplete_checks=_loads(run["incomplete_checks_json"], []))
        if "note" not in body.model_fields_set:
            last = conn.execute("""SELECT note FROM production_checkpoints WHERE project_slug=?
                AND wo=? AND worker_run_id=? ORDER BY id DESC LIMIT 1""", (body.project, wo, run["id"])).fetchone()
            defaults["note"] = last[0] if last else ""
        updates = {k: v for k, v in defaults.items() if k not in body.model_fields_set}
    if not claim or not workflow.managed(conn, body.project, wo):
        return body.model_copy(update=updates)
    order = conn.execute("""SELECT p.dept,p.owner,g.departments_json FROM production_orders p
        JOIN projects g ON g.slug=p.project_slug WHERE p.project_slug=? AND p.wo=?""", (body.project, wo)).fetchone()
    registry = producer_brief.departments({"departments": _loads(order["departments_json"], []) or db.DEFAULT_DEPARTMENTS})
    dept = order["dept"] or claim["dept"]
    role = body.role or (run and run["role"]) or producer_brief.route(registry, dept, order["owner"])["role"] or ""
    active = body.state in ("running", "checkpointed")
    if (not run or active) and role and role not in producer_brief.result_roles(registry, dept):
        import department_exchange
        if role not in department_exchange.invited(conn, body.project, wo, dept, registry):
            raise HTTPException(422, "Choose a registered result role from get_assignment")
        if not run and not body.department_request_id:
            raise HTTPException(422, "Include department_request_id to reserve a visiting specialist")
        if paths or (not run and body.state != "running"):
            raise HTTPException(422, "Visiting specialists start a tracked read-only run with no edit paths")
    if not run or active or body.branch:
        branch = body.branch or (run and run["branch"]) or claim["branch"]
        if branch != claim["branch"]:
            raise HTTPException(409, "Worker branch differs from the checkout reservation")
        updates["branch"] = branch
    if not run or active or paths:
        reserved = _loads(claim["paths_json"], [])
        for path in paths or (_loads(run["paths_json"], []) if run else []):
            if not any(path == p or path.startswith(p + "/") for p in reserved):
                raise HTTPException(409, "Worker path is outside the checkout reservation")
    if active:
        handoff = workflow.handoff(conn, claim["id"])
        if handoff["state"] == "locked":
            raise HTTPException(409, "Integration is in progress on this checkout")
        for worker in handoff["workers"]:
            if (worker["id"] != body.worker_run_id and
                    (not role or not worker["role"] or role == worker["role"])):
                raise HTTPException(409, "A worker already holds this role. Resume its current run or interrupt it first.")
    return body.model_copy(update=dict(updates, role=role))


def progress(conn: sqlite3.Connection, actor: Actor, body: Progress) -> dict:
    game, wo = body.project, claims.normalize_wo(body.wo)
    if not claims.WO_NUM_RE.fullmatch(wo):
        raise HTTPException(422, "Use a WO-### id")
    lease, claim = _order_writer(conn, game, wo, actor, body.lease_id, body.fence)
    claim_id = claim["id"] if claim else None
    if claim and claim["pool_managed"] and body.claim_id is None:
        raise HTTPException(409, "Include the current checkout id with worker progress")
    if not claim and actor.kind == "agent" and conn.execute("""SELECT 1 FROM claims
            WHERE project_slug=? AND work_order=? AND pool_managed=1""", (game, wo)).fetchone():
        raise HTTPException(409, "Check out this returned work order before dispatch")
    if claim and claim["pool_managed"] and actor.kind == "agent" and (
            not body.worker_run_id or body.state not in ("interrupted", "abandoned")):
        producer_pool.require_current(conn, game, claim_id)
    if body.claim_id is not None and body.claim_id != claim_id:
        raise HTTPException(409, "Checkout is no longer active for this work order")
    # A dependency can be added to an existing checkout. Still allow a worker to
    # record its checkpoint or interruption while the producer resolves the blocker.
    if body.state == "running":
        if (actor.kind == "agent" and body.worker_run_id is None
                and session_limits.compute_paused(conn, game, actor.api_key_id)):
            raise HTTPException(409, "Compute paused. Wait for reset before dispatch")
        claims.require_clear_dependencies(conn, game, wo)
    paths = claims.normalize_paths(body.paths, validate=bool(body.paths))
    now = utc_now()
    lease_id = lease["id"] if lease else None
    if body.state in ("running", "checkpointed"):
        session_limits.check_worker(conn, lease, claim_id, body.worker_run_id)
    import department_exchange
    if body.worker_run_id is None:
        body = _worker_update(conn, body, claim, wo, paths, None)
        cur = conn.execute("""INSERT INTO production_worker_runs(project_slug,wo,lease_id,claim_id,assignment_version,role,client,agent_name,
            branch,revision,paths_json,state,gate,next_step,incomplete_checks_json,evidence_json,interruption,
            native_resume_id,last_progress_at,version,created_by_user_id,created_by_key_id,created_at,updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,?,?,?,?)""",
            (game, wo, lease_id, claim_id, claim["assignment_version"] if claim else 0,
             body.role, body.client, body.agent_name, body.branch, body.revision,
             json.dumps(paths), body.state, body.gate, body.next_step, json.dumps(body.incomplete_checks),
             json.dumps(body.evidence), body.interruption, body.native_resume_id, now, actor.user_id,
             actor.api_key_id, now, now))
        run_id, version = int(cur.lastrowid), 1
        department_exchange.bind_worker(conn, body, claim, run_id)
    else:
        run = conn.execute("SELECT * FROM production_worker_runs WHERE id=? AND project_slug=? AND wo=?",
                           (body.worker_run_id, game, wo)).fetchone()
        if not run:
            raise HTTPException(404, "Worker run not found")
        if run["lease_id"] and not lease:
            raise HTTPException(409, "This worker needs a new authorized session to resume.")
        if run["lease_id"] and run["lease_id"] != lease_id and (body.lease_id is None or body.fence is None):
            raise HTTPException(409, "Pass the new lease and fence to resume an earlier session's worker.")
        if not _run_matches_claim(run, claim):
            raise HTTPException(409, "Checkout or holder changed. Start a new worker run from the handoff.")
        if body.expected_version is None or body.expected_version != run["version"]:
            raise HTTPException(409, {"error": "version_conflict", "worker_run_id": run["id"],
                                      "expected": body.expected_version, "current": run["version"]})
        if run["state"] in ("done", "abandoned"):
            raise HTTPException(409, "This worker run is closed. Start a new run.")
        linked_request = department_exchange.worker_link(conn, run["id"], active=body.state not in ("abandoned","interrupted"))
        if body.department_request_id and body.department_request_id != linked_request:
            raise HTTPException(409, "This worker belongs to a different request")
        if linked_request and paths:
            raise HTTPException(422, "Visiting specialists cannot edit files")
        body = _worker_update(conn, body, claim, wo, paths, run)
        run_id, version = run["id"], run["version"] + 1
        conn.execute("""UPDATE production_worker_runs SET lease_id=COALESCE(?,lease_id),claim_id=COALESCE(?,claim_id),
            role=COALESCE(NULLIF(?,''),role),client=?,agent_name=COALESCE(NULLIF(?,''),agent_name),
            branch=COALESCE(NULLIF(?,''),branch),revision=COALESCE(NULLIF(?,''),revision),paths_json=?,state=?,gate=?,
            next_step=?,incomplete_checks_json=?,evidence_json=?,interruption=?,
            native_resume_id=COALESCE(NULLIF(?,''),native_resume_id),last_progress_at=?,version=?,updated_at=?
            WHERE id=?""",
            (lease_id, claim_id, body.role, body.client, body.agent_name, body.branch, body.revision,
             json.dumps(paths) if body.paths else run["paths_json"], body.state, body.gate, body.next_step,
             json.dumps(body.incomplete_checks), json.dumps(body.evidence), body.interruption, body.native_resume_id,
             now, version, now, run_id))
    run = conn.execute("SELECT * FROM production_worker_runs WHERE id=?", (run_id,)).fetchone()
    cur = conn.execute("""INSERT INTO production_checkpoints(project_slug,worker_run_id,wo,lease_id,branch,revision,gate,
        next_step,incomplete_checks_json,evidence_json,interruption,note,actor_name,created_at)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (game, run_id, wo, lease_id, run["branch"], run["revision"], body.gate, body.next_step,
         json.dumps(body.incomplete_checks), json.dumps(body.evidence), body.interruption, body.note,
         _actor_name(actor), now))
    dispatch = {}
    if version == 1 and claim:
        import producer_brief
        order = conn.execute("SELECT dept FROM production_orders WHERE project_slug=? AND wo=?", (game, wo)).fetchone()
        dept = (order and order["dept"]) or claim["dept"]
        dispatch = {"claim_id": claim_id, "editions": producer_brief.editions(conn, game, wo, dept)}
        if body.department_request_id:
            dispatch["department_request_id"] = body.department_request_id
    if claim and not claim["pool_managed"] and claim["state"] == "active":
        # Returning from a long run must not expose its files at the old deadline.
        conn.execute("UPDATE claims SET heartbeat_at=?,expires_at=MAX(expires_at,?) WHERE id=?",
                     (utc_now(), claims.lease_expiry(), claim_id))
    seq = record_event(conn, game, "worker_progress", wo,
                       {"worker_run_id": run_id, "version": version, "state": body.state, "checkpoint": cur.lastrowid,
                        "client": body.client, "branch": run["branch"], "revision": run["revision"], **dispatch},
                       actor, lease_id)
    return {"worker_run_id": run_id, "version": version, "checkpoint_id": int(cur.lastrowid), "event": seq,
            "authorization_extended": False}


def record_worker_progress(body: Progress, request: Request) -> dict:
    with get_conn(immediate=True) as conn:
        actor = _write_context(conn, request, body.project)
        done = replay(conn, body.project, actor, "record_worker_progress", body)
        if done:
            return done
        return remember(conn, body.project, actor, "record_worker_progress", body, progress(conn, actor, body))


@router.post("/progress")
def post_progress(game: str, body: Progress, request: Request):
    if body.project != game:
        raise HTTPException(422, "project does not match the URL")
    return record_worker_progress(body, request)


# ---------------------------------------------------------------------------
# Session requests, director grants and producer leases (phase 2 records)
# ---------------------------------------------------------------------------

class SessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    project: str = Field(min_length=1)
    client: ProductionClient
    startup_token: str = Field("", max_length=64, description="Required for new requests. From get_inbox with the producer brief's startup.revision.")
    scope: list[str] = Field(default_factory=list, max_length=100,
                             description="Exact work-order IDs. An empty list requests game-wide authorization.")
    max_workers: int = Field(1, ge=1, le=16)
    duration_minutes: int = Field(60, ge=5, le=24 * 60)
    runner_key_id: int | None = None
    reason: str = Field("", max_length=1000)
    idempotency_key: str = Field(min_length=8, max_length=100)


def request_session(conn: sqlite3.Connection, actor: Actor, body: SessionRequest) -> dict:
    game = body.project
    scope = sorted({claims.normalize_wo(s) for s in body.scope if claims.normalize_wo(s)})
    holder_key = actor.api_key_id
    digest = hashlib.sha256(json.dumps([body.client, holder_key, body.runner_key_id, scope, body.max_workers],
                                       sort_keys=True).encode()).hexdigest()
    existing = conn.execute("""SELECT id FROM production_session_requests WHERE project_slug=? AND scope_hash=?
                               AND state='pending'""", (game, digest)).fetchone()
    if existing:
        return {"request_id": existing["id"], "state": "pending", "reused": True, "authorized": False}
    import producer_startup
    producer_startup.verify(conn, actor, body, scope)
    cur = conn.execute("""INSERT INTO production_session_requests(project_slug,client,holder_user_id,holder_key_id,
        runner_key_id,scope_json,scope_hash,max_workers,duration_minutes,reason,requested_by_user_id,
        requested_by_key_id,requested_by_name,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (game, body.client, actor.user_id, holder_key, body.runner_key_id, json.dumps(scope), digest,
         body.max_workers, body.duration_minutes, body.reason, actor.user_id, actor.api_key_id,
         _actor_name(actor), utc_now()))
    rid = int(cur.lastrowid)
    record_event(conn, game, "session_requested", f"request:{rid}",
                 {"request_id": rid, "client": body.client, "scope": scope, "max_workers": body.max_workers,
                  "duration_minutes": body.duration_minutes}, actor)
    return {"request_id": rid, "state": "pending", "reused": False, "authorized": False,
            "note": "Only the game's owner can approve this in ReviewStudio. Nothing runs until then."}


def request_production_session(body: SessionRequest, request: Request) -> dict:
    with get_conn(immediate=True) as conn:
        actor = _write_context(conn, request, body.project)
        done = replay(conn, body.project, actor, "request_production_session", body)
        if done:
            return done
        result = remember(conn, body.project, actor, "request_production_session", body,
                          request_session(conn, actor, body))
        owner = conn.execute("SELECT owner_user_id FROM projects WHERE slug=?", (body.project,)).fetchone()[0]
    # Notify only after commit, so a listening browser always sees the new state.
    if owner and not result["reused"]:
        events.push_notification_ping({owner})
    return result


@router.post("/requests")
def post_request(game: str, body: SessionRequest, request: Request):
    if body.project != game:
        raise HTTPException(422, "project does not match the URL")
    return request_production_session(body, request)


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    approve: bool
    holder_key_id: int | None = Field(None, description="The agent key that may start the session; defaults to the requester")
    client: ProductionClient | None = None
    max_workers: int | None = Field(None, ge=1, le=16)
    duration_minutes: int | None = Field(None, ge=5, le=24 * 60)
    note: str = Field("", max_length=500)


@router.post("/requests/{request_id}/decide")
def decide_request(game: str, request_id: int, body: Decision, request: Request):
    """The director approves or declines a session request. Browser sign-in, game owner only."""
    with get_conn(immediate=True) as conn:
        actor = resolve_actor(request, conn)
        require_authenticated(actor)
        _require_director(conn, actor, game, "approve production")
        req = conn.execute("SELECT * FROM production_session_requests WHERE project_slug=? AND id=?",
                           (game, request_id)).fetchone()
        if not req:
            raise HTTPException(404, "Request not found")
        if req["state"] != "pending":
            raise HTTPException(409, f"Request is already {req['state']}")
        now = utc_now()
        if not body.approve:
            conn.execute("""UPDATE production_session_requests SET state='declined',decided_at=?,decided_by_user_id=?,
                            decision_note=? WHERE id=?""", (now, actor.user_id, body.note, request_id))
            record_event(conn, game, "session_declined", f"request:{request_id}", {"request_id": request_id}, actor)
            result = {"request_id": request_id, "state": "declined"}
        else:
            holder_key = body.holder_key_id or req["holder_key_id"]
            if not holder_key:
                raise HTTPException(422, "Choose the agent key that will run this session")
            key = conn.execute("""SELECT id,created_by FROM api_keys WHERE id=? AND revoked=0
                AND (COALESCE(project_slug,'')='' OR project_slug=?) AND (COALESCE(expires_at,'')='' OR expires_at>?)""",
                (holder_key, game, now)).fetchone()
            if not key or key["created_by"] is None or not can_decide(
                    permission_for_project(_key_owner_actor(conn, key["created_by"]), game)):
                raise HTTPException(422, "That agent key cannot run production for this game")
            import producer_startup
            producer_startup.recheck_scope(conn, game, req["scope_json"], key["created_by"], holder_key)
            minutes = body.duration_minutes or req["duration_minutes"]
            expires = _stamp(time.time() + minutes * 60)
            conn.execute("""UPDATE production_session_requests SET state='approved',decided_at=?,decided_by_user_id=?,
                            decision_note=? WHERE id=?""", (now, actor.user_id, body.note, request_id))
            cur = conn.execute("""INSERT INTO production_grants(project_slug,request_id,approved_by_user_id,holder_user_id,
                holder_key_id,client,runner_key_id,scope_json,max_workers,expires_at,created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (game, request_id, actor.user_id, key["created_by"], holder_key, body.client or req["client"],
                 req["runner_key_id"], req["scope_json"], body.max_workers or req["max_workers"], expires, now))
            gid = int(cur.lastrowid)
            record_event(conn, game, "session_approved", f"grant:{gid}",
                         {"request_id": request_id, "grant_id": gid, "client": body.client or req["client"],
                          "holder_key_id": holder_key, "expires_at": expires}, actor)
            result = {"request_id": request_id, "state": "approved", "grant_id": gid, "expires_at": expires}
    events.push_notification_ping({actor.user_id})
    return result


def _key_owner_actor(conn, user_id: int) -> Actor:
    from auth import build_user_actor
    row = conn.execute("SELECT * FROM users WHERE id=? AND active=1", (user_id,)).fetchone()
    if not row:
        raise HTTPException(422, "The key's owner is not an active user")
    return build_user_actor(conn, row)


@router.post("/grants/{grant_id}/revoke")
def revoke_grant(game: str, grant_id: int, request: Request):
    """Stop a session: revoke its grant and any lease issued from it. Browser sign-in, game owner only."""
    with get_conn(immediate=True) as conn:
        actor = resolve_actor(request, conn)
        require_authenticated(actor)
        _require_director(conn, actor, game, "stop production")
        grant = conn.execute("SELECT * FROM production_grants WHERE project_slug=? AND id=?", (game, grant_id)).fetchone()
        if not grant:
            raise HTTPException(404, "Grant not found")
        now = utc_now()
        conn.execute("""UPDATE production_grants SET state='revoked',revoked_at=?,revoked_by_user_id=?
                        WHERE id=? AND state IN ('approved','consumed')""", (now, actor.user_id, grant_id))
        ended = conn.execute("""UPDATE production_leases SET state='revoked',ended_at=?,end_reason='revoked by the director'
                                WHERE grant_id=? AND state='active'""", (now, grant_id)).rowcount
        record_event(conn, game, "session_revoked", f"grant:{grant_id}", {"grant_id": grant_id, "lease_ended": bool(ended)},
                     actor)
        return {"grant_id": grant_id, "state": "revoked", "lease_ended": bool(ended)}


class Acquire(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    project: str = Field(min_length=1)
    grant_id: int
    recovery_computer: str = Field("", max_length=120)
    client: ProductionClient
    idempotency_key: str = Field(min_length=8, max_length=100)


def acquire(conn: sqlite3.Connection, actor: Actor, body: Acquire) -> dict:
    game, now = body.project, utc_now()
    grant = conn.execute("SELECT * FROM production_grants WHERE project_slug=? AND id=?", (game, body.grant_id)).fetchone()
    if not grant:
        raise HTTPException(404, "Grant not found")
    if grant["holder_user_id"] != actor.user_id or grant["holder_key_id"] != actor.api_key_id:
        raise HTTPException(403, "This grant was issued to another agent key")
    if grant["client"] != body.client:
        raise HTTPException(403, f"This grant is for {grant['client']}, not {body.client}")
    if grant["state"] != "approved":
        raise HTTPException(409, f"Grant is {grant['state']}")
    if grant["expires_at"] <= now:
        conn.execute("UPDATE production_grants SET state='expired' WHERE id=?", (grant["id"],))
        raise HTTPException(409, "Grant expired before it was used")
    conn.execute("""UPDATE production_leases SET state='ended',ended_at=?,end_reason='authorization expired'
                    WHERE project_slug=? AND state='active' AND expires_at<=?""", (now, game, now))
    scope = set(_loads(grant["scope_json"], []))
    keys = {grant["holder_key_id"], grant["runner_key_id"]} - {None}
    for active in session_limits.leases(conn, game, now):
        reserved = set(_loads(active["scope_json"], []))
        if (not scope or not reserved or scope & reserved
                or keys.intersection((active["holder_key_id"], active["runner_key_id"]))):
            raise HTTPException(409, "Another producer session is active for this scope or producer")
    import producer_startup
    producer_startup.recheck_scope(conn, game, grant["scope_json"], actor.user_id, actor.api_key_id)
    fence = conn.execute("SELECT COALESCE(MAX(fence),0)+1 FROM production_leases WHERE project_slug=?",
                         (game,)).fetchone()[0]
    try:
        cur = conn.execute("""INSERT INTO production_leases(project_slug,grant_id,fence,holder_user_id,holder_key_id,client,
            acquired_at,heartbeat_at,expires_at) VALUES (?,?,?,?,?,?,?,?,?)""",
            (game, grant["id"], fence, actor.user_id, actor.api_key_id, body.client, now, now, grant["expires_at"]))
    except sqlite3.IntegrityError:
        raise HTTPException(409, "Another producer session is active")
    conn.execute("UPDATE production_grants SET state='consumed',consumed_at=? WHERE id=?", (now, grant["id"]))
    lid = int(cur.lastrowid)
    session_limits.bind_claims(conn, game, actor.api_key_id, lid, grant["scope_json"])
    record_event(conn, game, "session_started", f"lease:{lid}",
                 {"lease_id": lid, "grant_id": grant["id"], "fence": fence, "client": body.client}, actor, lid)
    return {"lease_id": lid, "fence": fence, "expires_at": grant["expires_at"], "max_workers": grant["max_workers"],
            "scope": _loads(grant["scope_json"], []), "client": body.client,
            "note": "The session enforces scope and worker capacity. Acquisition does not start a worker."}


def acquire_producer_session(body: Acquire, request: Request) -> dict:
    with get_conn(immediate=True) as conn:
        actor = _write_context(conn, request, body.project, "lead")
        if actor.kind != "agent":
            raise HTTPException(403, "A producer session is held by an agent key")
        done = replay(conn, body.project, actor, "acquire_producer_session", body)
        if done:
            if body.recovery_computer:
                producer_recovery.verify(conn, request, actor, body.project, done["lease_id"], done["fence"])
            return done
        result = acquire(conn, actor, body)
        producer_recovery.register(conn, request, actor, body, result)
        return remember(conn, body.project, actor, "acquire_producer_session", body, result)


class LeaseRef(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    project: str = Field(min_length=1)
    lease_id: int
    fence: int


class Reconnect(LeaseRef):
    client: ProductionClient
    computer: str = Field(min_length=1, max_length=120)
    previous_stopped: Literal[True]
    idempotency_key: str = Field(min_length=8, max_length=100)


def reconnect_producer_session(body: Reconnect, request: Request) -> dict:
    """Rotate only the writer generation. Never reopen a closed grant or extend its time."""
    import producer_startup
    with get_conn(immediate=True) as conn:
        actor = _write_context(conn, request, body.project, "lead")
        done = replay(conn, body.project, actor, "reconnect_producer_session", body)
        lease, row = producer_recovery.verify(conn, request, actor, body.project, body.lease_id,
                                               done["fence"] if done else body.fence)
        if done:
            return done
        if (lease["client"] != body.client or lease["runner_key_id"] not in (None, actor.api_key_id)
                or row["computer"].lower() != body.computer.lower()):
            raise HTTPException(403, "Reconnect on the original runner")
        if session_limits.occupied(conn, lease) or session_limits.compute_paused(conn, body.project, actor.api_key_id):
            raise HTTPException(409, "Verify the worker, delivery or compute pause before reconnecting")
        producer_startup.recheck_scope(conn, body.project, lease["scope_json"], actor.user_id, actor.api_key_id)
        now = utc_now()
        seq = conn.execute("""UPDATE production_leases SET fence=fence+1,heartbeat_at=?
            WHERE id=? AND fence=? AND state='active' AND expires_at>?""",
            (now, body.lease_id, body.fence, now)).rowcount
        if seq != 1:
            raise HTTPException(409, "Session changed during reconnect")
        conn.execute("""UPDATE producer_recovery SET phase='recovering',reason='Checking the saved worktree',
            retry_at=NULL,updated_at=? WHERE lease_id=?""", (now, body.lease_id))
        result = dict(lease_id=body.lease_id, fence=body.fence+1, expires_at=lease["expires_at"],
                      client=lease["client"], scope=json.loads(lease["scope_json"]),
                      max_workers=lease["max_workers"], recovery_computer=row["computer"])
        record_event(conn, body.project, "producer_reconnected", f"lease:{body.lease_id}",
                     {"fence": result["fence"]}, actor, body.lease_id)
        return remember(conn, body.project, actor, "reconnect_producer_session", body, result)


class RecoveryLocation(BaseModel):
    worktree: str = Field(min_length=1, max_length=500)
    branch: str = Field(max_length=255)
    revision: str = Field(pattern="^[a-f0-9]{40,64}$")
    dirty: bool


class ProducerStatus(LeaseRef):
    phase: Literal["starting", "working", "waiting", "recovering", "blocked", "quota", "idle"]
    reason: str = Field("", max_length=300)
    attempt: int = Field(0, ge=0)
    retry_at: str | None = Field(None, pattern=r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
    last_result: str = Field("", max_length=300)
    locations: dict[str, RecoveryLocation] = Field(default_factory=dict, max_length=100)


def report_producer_status(body: ProducerStatus, request: Request) -> dict:
    """Set the current supervisor status. Does not renew a lease or advance a work order."""
    with get_conn(immediate=True) as conn:
        actor = _write_context(conn, request, body.project, "lead")
        lease, row = producer_recovery.verify(conn, request, actor, body.project, body.lease_id, body.fence)
        scope = json.loads(lease["scope_json"])
        if any(not claims.WO_NUM_RE.fullmatch(wo) or (scope and wo not in scope) for wo in body.locations):
            raise HTTPException(409, "Location outside approved session")
        if body.retry_at and (not parse_utc(body.retry_at) or parse_utc(body.retry_at) > parse_utc(lease["expires_at"])):
            raise HTTPException(422, "Retry must fit the existing approval")
        now = utc_now()
        locations = json.loads(row["locations_json"])
        locations.update(body.model_dump()["locations"])
        conn.execute("""UPDATE producer_recovery SET phase=?,reason=?,attempt=?,retry_at=?,updated_at=?,
            last_result=?,last_result_at=?,locations_json=? WHERE lease_id=?""",
            (body.phase,body.reason,body.attempt,body.retry_at,now,body.last_result or row["last_result"],
             now if body.last_result else row["last_result_at"],json.dumps(locations),body.lease_id))
        if row["phase"] != body.phase or row["attempt"] != body.attempt:
            record_event(conn, body.project, "producer_status", f"lease:{body.lease_id}",
                         {"phase": body.phase, "attempt": body.attempt, "retry_at": body.retry_at}, actor, body.lease_id)
        return {"phase": body.phase, "expires_at": lease["expires_at"]}


class Heartbeat(LeaseRef):
    paused_standby: bool = False
    standby_client: str = Field("", max_length=80, description="Dedicated idle CLI only. Requires fresh contact and no active work.")


def heartbeat_producer_session(body: Heartbeat, request: Request) -> dict:
    """Renew liveness only. The authorization window never moves."""
    with get_conn(immediate=True) as conn:
        actor = _write_context(conn, request, body.project)
        lease = conn.execute("SELECT * FROM production_leases WHERE project_slug=? AND id=?",
                             (body.project, body.lease_id)).fetchone()
        if not lease or lease["holder_user_id"] != actor.user_id or lease["holder_key_id"] != actor.api_key_id:
            raise HTTPException(404, "Producer session not found")
        now = utc_now()
        live = _lease_live(lease, now) and lease["fence"] == body.fence
        standby = bool(body.standby_client)
        renew = live
        if live and standby:
            # Check under the same write lock as checkout and worker admission.
            # An idle supervisor must never reconnect a missing producer.
            if (lease["client"].lower() != body.standby_client.lower()
                    or session_limits.contact_lost(lease, now)
                    or session_limits.compute_paused(conn, body.project, actor.api_key_id) != body.paused_standby):
                raise HTTPException(409, "Standby requires the same available client and fresh producer contact")
            active = session_limits.active(conn, body.project, now, key=actor.api_key_id)
            renew = not (session_limits.occupied(conn, active) or conn.execute(
                "SELECT 1 FROM claims WHERE production_lease_id=? AND state='active' LIMIT 1",
                (lease["id"],)).fetchone())
        if renew:
            conn.execute("UPDATE production_leases SET heartbeat_at=? WHERE id=?", (now, lease["id"]))
        remaining = max(0, int((parse_utc(lease["expires_at"]).timestamp() - time.time()))) if live else 0
        if lease["fence"] != body.fence:
            state = "superseded"
        elif lease["state"] == "active" and not live:
            state = "expired"
        else:
            state = lease["state"]
        return {"lease_id": lease["id"], "cancel": not live, "state": state, "expires_at": lease["expires_at"],
                "remaining_seconds": remaining, "authorization_extended": False,
                **({"standby_renewed": renew} if standby else {})}


class EndSession(LeaseRef):
    summary: str = Field("", max_length=4000, description="Optional context for the automatic session handoff.")
    next_steps: list[str] = Field(default_factory=list, max_length=40)
    idempotency_key: str = Field(min_length=8, max_length=100)


def end(conn: sqlite3.Connection, actor: Actor, body: EndSession) -> dict:
    lease = conn.execute("SELECT * FROM production_leases WHERE project_slug=? AND id=?",
                         (body.project, body.lease_id)).fetchone()
    if not lease or lease["holder_user_id"] != actor.user_id or lease["holder_key_id"] != actor.api_key_id:
        raise HTTPException(404, "Producer session not found")
    if lease["fence"] != body.fence:
        raise HTTPException(409, "Stale producer fence")
    open_runs = [dict(r) for r in conn.execute(
        """SELECT id,wo,state,branch,revision,next_step FROM production_worker_runs
           WHERE project_slug=? AND lease_id=? AND state IN ('running','checkpointed','interrupted')""",
        (body.project, lease["id"]))]
    steps = list(dict.fromkeys(f'{r["wo"]} · {r["next_step"] or r["state"]}' for r in open_runs))
    generated = "\n".join(steps) or "No unfinished worker runs in this session. Refresh your producer brief."
    handoff = {"summary": body.summary.strip() or generated, "next_steps": body.next_steps or steps,
               "open_worker_runs": open_runs}
    now = utc_now()
    if lease["state"] == "active":
        conn.execute("""UPDATE production_leases SET state='ended',ended_at=?,end_reason='ended by producer',
                        handoff_json=? WHERE id=?""", (now, json.dumps(handoff), lease["id"]))
    else:   # revoked or expired: still keep the handoff so the next client can resume
        conn.execute("UPDATE production_leases SET handoff_json=? WHERE id=?", (json.dumps(handoff), lease["id"]))
    seq = record_event(conn, body.project, "session_ended", f"lease:{lease['id']}",
                       {"lease_id": lease["id"], "open_worker_runs": [r["id"] for r in open_runs]}, actor, lease["id"])
    return {"lease_id": lease["id"], "state": "ended" if lease["state"] == "active" else lease["state"],
            "handoff": handoff, "event": seq}


def end_production_session(body: EndSession, request: Request) -> dict:
    with get_conn(immediate=True) as conn:
        actor = _write_context(conn, request, body.project)
        done = replay(conn, body.project, actor, "end_production_session", body)
        if done:
            return done
        return remember(conn, body.project, actor, "end_production_session", body, end(conn, actor, body))


# ---------------------------------------------------------------------------
# MCP tools (registered in app.py next to work_queue.HANDLERS)
# ---------------------------------------------------------------------------

class SnapshotArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    project: str = Field(min_length=1, description="One game slug")
    include_done: bool = False


class EventsArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    project: str = Field(min_length=1)
    after: int = Field(0, ge=0, description="Cursor from a snapshot or an earlier call")
    limit: int = Field(200, ge=1, le=500)


def _events(args: EventsArgs, req: Request) -> dict:
    return list_events(args.project, req, args.after, args.limit)


TOOLS: list[dict] = []
HANDLERS: dict = {}


def _tool(name: str, model: type[BaseModel], fn, description: str) -> None:
    TOOLS.append({"name": name, "description": description, "inputSchema": model.model_json_schema()})
    HANDLERS[name] = lambda args, req: fn(model(**args), req)


_tool("get_production_snapshot", SnapshotArgs, lambda a, req: snapshot_for(req, a.project, a.include_done),
      "Read-only production picture: work orders with stage, next actor and next step, the director's queue "
      "(each live round once), outstanding answers, checkouts, runner capacity, the current session, the last "
      "handoff and the next event cursor. Never reserves, mutates or launches anything.")
_tool("get_production_events", EventsArgs, _events,
      "Replay ordered production events after a cursor, for resuming after a disconnect.")
_tool("request_production_session", SessionRequest, request_production_session,
      "Run get_game_setup, get_producer_brief and get_inbox with startup_revision first. Supply startup_token to create a "
      "pending request. It cannot authorize anything; only the game's owner approves in ReviewStudio.")
_tool("acquire_producer_session", Acquire, acquire_producer_session,
      "Consume a grant the director approved for this agent key and client. Returns a fenced lease. "
      "Fails if another session is active.")
_tool("reconnect_producer_session", Reconnect, reconnect_producer_session,
      "Original supervisor only. Rotate the generation of an existing live session after verifying shutdown.")
_tool("report_producer_status", ProducerStatus, report_producer_status,
      "Original supervisor only. Record recovery, retry and worktree details without renewing authorization.")
_tool("heartbeat_producer_session", Heartbeat, heartbeat_producer_session,
      "Call every 30 seconds. Contact is overdue after 120 seconds. Stop on cancel. Never extends the authorization window.")
_tool("record_worker_progress", Progress, record_worker_progress,
      "Before dispatch, record progress with claim_id and one of get_assignment's result_roles. Use the reserved branch and paths. "
      "Update a run with worker_run_id and expected_version. Omitted checks, evidence and note are retained. "
      "Start a new run after transfer. Does not extend a session.")
_tool("advance_work_order", Advance, advance_work_order,
      "Advance your checkout at its expected version. Routes assigned answers on the exact "
      "round and acknowledges them in the same commit. Omit to_stage for feedback alone, including on blocked orders. "
      "Only a lead or owner can mark ready_to_integrate or done, with evidence.")
_tool("end_production_session", EndSession, end_production_session,
      "Release the lease and generate the handoff from worker runs. Summary and next steps are optional.")
