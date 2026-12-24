"""Bounded, local diagnostics independent of application commits and rollbacks.

Only record known fields. Never persist arbitrary messages, URLs, bodies,
headers, exception values, source lines or local variables.
"""
import asyncio
from contextlib import closing
import json
import logging
from pathlib import Path
import re
import secrets
import sqlite3
import time
import traceback
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

import db
import handoff_log
import state_tracking
from auth import resolve_actor, require_site_admin

router = APIRouter()
logger = logging.getLogger("reviewstudio.diagnostics")
MAX_ROWS = 50000
DAYS = 14
SCHEMA = """
CREATE TABLE IF NOT EXISTS logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL, version TEXT NOT NULL,
    trace_id TEXT NOT NULL, level TEXT NOT NULL, source TEXT NOT NULL, project TEXT NOT NULL,
    operation TEXT NOT NULL, code TEXT NOT NULL, status INTEGER, elapsed_ms INTEGER,
    user_id INTEGER, key_id INTEGER, claim_id INTEGER, wo TEXT, location TEXT,
    resolved_at TEXT
);
CREATE INDEX IF NOT EXISTS logs_trace ON logs(trace_id);
CREATE INDEX IF NOT EXISTS logs_project ON logs(project,id);
CREATE INDEX IF NOT EXISTS logs_time ON logs(created_at);
CREATE UNIQUE INDEX IF NOT EXISTS open_checkout_issue ON logs(project,claim_id)
    WHERE source='checkout' AND resolved_at IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS open_order_issue ON logs(project,wo)
    WHERE source='order' AND resolved_at IS NULL;
"""


def connect():
    conn = sqlite3.connect(db.DATA_DIR / "diagnostics.sqlite", timeout=1)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.executescript(SCHEMA + handoff_log.SCHEMA)
        return conn
    except Exception:
        conn.close()
        raise


def location(exc):
    # File and line numbers refer to the deployed build. No exception text.
    frames = traceback.extract_tb(exc.__traceback__)
    return type(exc).__name__ + " " + " > ".join(
        f"{Path(f.filename).name}:{f.lineno} {f.name}" for f in frames[-8:])


def write(event, checkouts=(), orders=(), *, scan=None, username=None, harness=None):
    try:
        with closing(connect()) as conn, conn:
            now = db.utc_now()
            row = dict(created_at=now, version=db.env_str("REVIEW_STUDIO_VERSION", "dev"),
                       trace_id=secrets.token_hex(12), project="", elapsed_ms=None, status=None,
                       user_id=None, key_id=None, claim_id=None, wo="", location="")
            row.update(event)
            sql = """INSERT INTO logs(created_at,version,trace_id,level,source,project,operation,code,
                status,elapsed_ms,user_id,key_id,claim_id,wo,location) VALUES
                (:created_at,:version,:trace_id,:level,:source,:project,:operation,:code,:status,
                 :elapsed_ms,:user_id,:key_id,:claim_id,:wo,:location)"""
            username = handoff_log.username(username)
            if harness not in ("Codex", "Claude", "Agy", "OpenCode"):
                harness = None

            def append(entry, before=None, after=None):
                log_id = conn.execute(sql, entry).lastrowid
                if username or harness or before or after:
                    conn.execute("""INSERT INTO log_context(log_id,username,harness,previous_flag,current_flag)
                                 VALUES (?,?,?,?,?)""", (log_id, username, harness,
                                 json.dumps(before) if before else None, json.dumps(after) if after else None))

            # This first write serializes readers of the previous flag set with other writers.
            append(row)
            if scan is not None and row["project"]:
                for wo, action, before, after in handoff_log.transitions(conn, row["project"], scan):
                    details = after or before
                    severity = "error" if details["kind"] == "stuck" else "warning"
                    append(dict(row, source="handoff", operation="flag_" + action, wo=wo,
                                code=details["code"], claim_id=details.get("claim_id"), status=None,
                                elapsed_ms=None, level="info" if action == "resolved" else severity),
                           before, after)
                conn.execute("DELETE FROM handoff_observations WHERE observed_ns<?",
                             (time.time_ns() - DAYS * 86400 * 10**9,))
            if checkouts and row["project"]:
                open_errors = dict(conn.execute("""SELECT claim_id,code FROM logs
                    WHERE source='checkout' AND resolved_at IS NULL AND project=?""", (row["project"],)))
                for claim_id, wo, code in checkouts:
                    if open_errors.get(claim_id) == code:
                        continue
                    if claim_id in open_errors:
                        conn.execute("""UPDATE logs SET resolved_at=? WHERE project=? AND claim_id=?
                            AND source='checkout' AND resolved_at IS NULL""", (now, row["project"], claim_id))
                    if code:
                        append(dict(row, source="checkout", level="error", code=code,
                            claim_id=claim_id, wo=wo if re.fullmatch("WO-[0-9]{1,12}", wo or "") else "",
                            operation="checkout_status", status=None, elapsed_ms=None))
            if orders and row["project"]:
                active = dict(conn.execute("""SELECT wo,code FROM logs
                    WHERE source='order' AND resolved_at IS NULL AND project=?""", (row["project"],)))
                for wo, code in orders:
                    if not re.fullmatch("WO-[0-9]{1,12}", wo):
                        continue
                    if active.get(wo) == code:
                        continue
                    if wo in active:
                        conn.execute("""UPDATE logs SET resolved_at=? WHERE project=? AND wo=?
                            AND source='order' AND resolved_at IS NULL""", (now, row["project"], wo))
                    if code:
                        append(dict(row, source="order", level="error", code=code, wo=wo,
                            operation="order_status", status=None, elapsed_ms=None))
            conn.execute("DELETE FROM logs WHERE created_at < strftime('%Y-%m-%dT%H:%M:%SZ','now',?)",
                         (f"-{DAYS} days",))
            conn.execute("DELETE FROM logs WHERE id <= (SELECT max(id) FROM logs) - ?", (MAX_ROWS,))
    except Exception:
        # Losing diagnostic storage must not change the result of an operation.
        logger.error("DIAGNOSTICS_WRITE_FAILED trace=%s", event.get("trace_id", "background"))


def project_for(request):
    state = request.state
    params = request.path_params
    project = (getattr(state, "game", None) or params.get("game") or params.get("project")
               or params.get("slug") or params.get("project_slug") or request.query_params.get("project"))
    review = params.get("review_id") or getattr(state, "review", None)
    claim = params.get("claim_id") or getattr(state, "claim", None)
    ticket = params.get("ticket_id")
    if not (project or review or claim or ticket):
        return ""
    with db.get_conn() as conn:
        if isinstance(claim, (str, int)) and re.fullmatch(r"[0-9]{1,18}", str(claim)):
            row = conn.execute("SELECT project_slug FROM claims WHERE id=?", (claim,)).fetchone()
            if row:
                return row[0]
        if ticket:
            row = conn.execute("SELECT project_slug FROM tickets WHERE id=?", (ticket,)).fetchone()
            if row:
                return row[0]
        if isinstance(review, str) and review:
            row = conn.execute("SELECT project_slug FROM reviews WHERE id=?", (review,)).fetchone()
            if row:
                return row[0]
        if isinstance(project, str) and conn.execute("SELECT 1 FROM projects WHERE slug=?", (project,)).fetchone():
            return project
    return ""


def record_request(request, status, elapsed):
    state = request.state
    route = getattr(request.scope.get("route"), "path", "unmatched")
    source = getattr(state, "source", "http")
    method = request.method if request.method in ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS") else "OTHER"
    operation = getattr(state, "operation", f"{method} {route}")
    code = getattr(state, "error_code", "") or (f"HTTP_{status}" if status >= 400 else "")
    failed = status >= 500 or source == "browser" or code in ("DELIVERY_FAILED", "KIT_UPDATE_FAILED")
    level = "error" if failed else "warning" if code else "info"
    try:
        project = project_for(request)
    except Exception:
        project = ""
    claim = request.path_params.get("claim_id") or getattr(state, "claim", None)
    wo = request.path_params.get("wo") or getattr(state, "wo", "")
    write(dict(trace_id=state.trace_id, level=level, source=source, project=project,
               operation=operation, code=code, status=status, elapsed_ms=elapsed,
               claim_id=int(claim) if re.fullmatch("[0-9]{1,18}", str(claim)) else None,
               wo=wo if isinstance(wo, str) and re.fullmatch("WO-[0-9]{1,12}", wo) else "",
               location=getattr(state, "location", ""), user_id=getattr(state, "user_id", None),
               key_id=getattr(state, "key_id", None)),
          getattr(state, "checkout_scan", ()), getattr(state, "order_scan", ()),
          scan=getattr(state, "handoff_scan", None) if status < 400 and not code else None,
          username=getattr(state, "username", None), harness=getattr(state, "harness", None))


class TraceRequests:
    """Keep streaming responses streaming. MCP failures may have HTTP status 200."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        request = Request(scope)
        state = request.state
        state.trace_id = secrets.token_hex(12)
        token = state_tracking.request_state.set(state)
        start = time.monotonic()
        status = None

        async def traced_send(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                message["headers"].append((b"x-request-id", state.trace_id.encode()))
            await send(message)

        try:
            await self.app(scope, receive, traced_send)
        except Exception as exc:
            state.location = location(exc)
            state.error_code = "SERVER_EXCEPTION"
            state.failure_status = 500
            if status is not None:
                raise
            response = JSONResponse({"detail": "Internal server error", "request_id": state.trace_id}, status_code=500)
            await response(scope, receive, traced_send)
        finally:
            state_tracking.request_state.reset(token)
            result = getattr(state, "failure_status", status or 499)
            if result >= 400 or (scope["path"].startswith(("/api/", "/mcp")) and
                                 scope["path"] not in ("/api/health", "/api/admin/logs", "/api/admin/state-history",
                                                       "/api/admin/browser-issues")):
                await asyncio.to_thread(record_request, request, result, round((time.monotonic() - start) * 1000))


class BrowserError(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Literal["UI_RENDER", "UI_EXCEPTION", "UI_REJECTION"]
    project: str = Field("", max_length=100)
    line: int = Field(0, ge=0, le=10000000)
    column: int = Field(0, ge=0, le=10000000)
    error_type: Literal["Error", "TypeError", "RangeError", "ReferenceError", "SyntaxError", "Unknown"]


@router.post("/api/diagnostics/browser")
def browser_error(body: BrowserError, request: Request):
    with db.get_conn() as conn:
        actor = resolve_actor(request, conn)
        if actor.kind not in ("owner", "friend"):
            raise HTTPException(403, "Sign in to report browser errors")
    request.state.game = body.project
    request.state.source = "browser"
    request.state.error_code = body.code
    request.state.location = f"{body.error_type} {body.line}:{body.column}"
    return {"request_id": request.state.trace_id}


def _require_admin(request):
    with db.get_conn() as conn:
        actor = resolve_actor(request, conn)
        require_site_admin(actor)
        if actor.kind != "owner":
            raise HTTPException(403, "Sign in as site administrator")


@router.get("/api/admin/browser-issues")
def browser_issues(request: Request, response: Response, project: str = "", before: int = 0):
    _require_admin(request)
    response.headers["Cache-Control"] = "no-store"
    # Group by the safe fields reported by the UI. Never collect exception messages.
    with closing(connect()) as conn:
        rows = conn.execute("""WITH groups AS (
            SELECT max(id) AS id, count(*) AS total, count(*) FILTER (WHERE resolved_at IS NULL) AS pending,
                   min(created_at) AS first_at FROM logs
            WHERE source='browser' AND (?='' OR project=?)
            GROUP BY project,version,code,location HAVING ?=0 OR max(id)<?
            ORDER BY max(id) DESC LIMIT 51)
            SELECT g.*, l.created_at, l.trace_id, l.version, l.project, l.code, l.location, l.resolved_at
            FROM groups g JOIN logs l ON g.id=l.id ORDER BY g.id DESC""",
            (project, project, before, before)).fetchall()
    return {"items": [dict(r) for r in rows[:50]], "next": rows[49]["id"] if len(rows)>50 else None}


@router.post("/api/admin/browser-issues/{issue_id}/resolve")
def resolve_browser_issue(issue_id: int, request: Request):
    _require_admin(request)
    with closing(connect()) as conn, conn:
        # Only resolve through the occurrence the admin actually saw.
        row = conn.execute("""SELECT project,version,code,location FROM logs
                              WHERE id=? AND source='browser'""", (issue_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Browser report no longer available")
        changed = conn.execute("""UPDATE logs SET resolved_at=? WHERE source='browser' AND id<=?
            AND resolved_at IS NULL AND project=? AND version=? AND code=? AND location IS ?""",
            (db.utc_now(), issue_id, *row)).rowcount
        return {"resolved": changed}


@router.get("/api/admin/logs")
def logs(request: Request, response: Response, project: str = "", level: str = "", source: str = "",
         q: str = "", before: int = 0, limit: int = 60):
    _require_admin(request)
    response.headers["Cache-Control"] = "no-store"
    clauses, args = ["1=1"], []
    for key, value in (("project", project), ("level", level), ("source", source)):
        if value:
            clauses.append(key + "=?")
            args.append(value)
    if before:
        clauses.append("id<?")
        args.append(before)
    if q.strip():
        clauses.append("""instr(lower(trace_id||' '||operation||' '||code||' '||coalesce(wo,'')||' '||
            coalesce(location,'')||' #'||coalesce(claim_id,'')||' key:'||coalesce(key_id,'')||
            ' user:'||coalesce(user_id,'')||' @'||coalesce(username,'')||' '||coalesce(harness,'')||
            ' '||coalesce(previous_flag,'')||' '||coalesce(current_flag,'')),lower(?))>0""")
        args.append(q.strip()[:128])
    limit = max(1, min(200, limit))
    with closing(connect()) as conn:
        rows = conn.execute("""SELECT logs.*,username,harness,previous_flag,current_flag FROM logs
                            LEFT JOIN log_context ON log_id=logs.id WHERE """
                            + " AND ".join(clauses) + " ORDER BY id DESC LIMIT ?", [*args, limit + 1]).fetchall()
    items = [dict(r) for r in rows[:limit]]
    for item in items:
        for field in ("previous_flag", "current_flag"):
            if item[field]:
                item[field] = json.loads(item[field])
    return {"items": items, "next": rows[limit-1]["id"] if len(rows) > limit else None,
            "days": DAYS, "max_rows": MAX_ROWS}


@router.get("/api/admin/state-history")
def state_history(request: Request, response: Response, project: str, stream: str = "", q: str = "",
                  before: int = 0, limit: int = 60, baseline: bool = False):
    response.headers["Cache-Control"] = "no-store"
    with db.get_conn() as conn:
        actor = resolve_actor(request, conn)
        require_site_admin(actor)
        if actor.kind != "owner":
            raise HTTPException(403, "Sign in as site administrator")
        if not conn.in_transaction:
            conn.execute("BEGIN")
        if not conn.execute("SELECT 1 FROM projects WHERE slug=?", (project,)).fetchone():
            raise HTTPException(404, "Game not found")
        return state_tracking.history(conn, project, stream, q, before, limit, baseline)
