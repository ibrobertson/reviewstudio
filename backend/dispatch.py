"""Pull-based delivery. The studio never accepts commands or machine paths from the web."""
import os
from pathlib import Path
import re
import secrets
import subprocess
import time
from typing import Literal

from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel, Field

import claims
from auth import active_agent_key, can_contribute, permission_for_review, require_browser_user
from db import env_str, get_conn
from work_queue import context

router = APIRouter(prefix="/api/projects/{game}/dispatch")
LEASE = 120
_KIT_DIR = Path(env_str("REVIEW_STUDIO_KIT", str(Path(__file__).resolve().parent.parent / "kit")))
_SECRET_RE = re.compile(r"(rhk_[A-Za-z0-9_-]{8,}|Bearer\s+[A-Za-z0-9._-]{12,})")
_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def scrub_log_text(text: str, limit: int) -> str:
    if not text:
        return ""
    cleaned = _CTRL_RE.sub("", text.replace("\r\n", "\n").replace("\r", "\n"))
    cleaned = _SECRET_RE.sub("[redacted]", cleaned).strip()
    if len(cleaned) > limit:
        cleaned = cleaned[-limit:]
    return cleaned


def server_kit_commit() -> str:
    env = env_str("REVIEW_STUDIO_KIT_COMMIT", "").strip()
    if env:
        return env
    try:
        return subprocess.run(
            ["git", "-C", str(_KIT_DIR), "log", "-1", "--format=%H", "--", "."],
            capture_output=True, text=True, timeout=5, check=True, stdin=subprocess.DEVNULL,
        ).stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def kit_commits_match(listener_commit: str, hub_commit: str) -> bool:
    a = (listener_commit or "").strip().lower()
    b = (hub_commit or "").strip().lower()
    if not a or not b or a == "unknown" or b == "unknown":
        return True
    return a.startswith(b) or b.startswith(a)


class Setting(BaseModel):
    action: Literal["manual", "notify", "automatic", "test", "retry"]
    delivery_id: int | None = None


class Poll(BaseModel):
    client: Literal["notify", "codex", "claude", "agy", "custom"]
    key_id: int = Field(gt=0)
    kit_commit: str = Field(default="", max_length=64)


class Receipt(BaseModel):
    token: str = Field(min_length=16, max_length=100)
    state: Literal["working", "submitted", "notified", "failed"]
    error_summary: str = Field(default="", max_length=300)
    error_detail: str = Field(default="", max_length=8000)


def session(conn, request, game, key, browser):
    actor, _ = context(conn, request, game)
    if browser:
        require_browser_user(actor, "managing dispatch")
    elif actor.kind != "agent" or actor.api_key_id != key:
        raise HTTPException(403, "Listener key does not match")
    active_agent_key(conn, actor.user_id, game, key)
    conn.execute("INSERT OR IGNORE INTO listeners(game,key_id) VALUES (?,?)", (game, key))
    now = int(time.time())
    # Only retry a lease automatically before execution starts. A lost worker may have edited files.
    conn.execute("""UPDATE deliveries SET state=CASE WHEN state='working' OR attempts>=3
                 THEN 'failed' ELSE 'queued' END,
                 error_summary=CASE WHEN (state='working' OR attempts>=3) AND error_summary=''
                 THEN 'Listener lease expired before completion — check worktree before retrying.'
                 ELSE error_summary END,
                 token=NULL,updated=?
                 WHERE game=? AND key_id=? AND state IN ('received','working') AND updated<=?""",
                 (now, game, key, now-LEASE))
    listener = conn.execute("SELECT * FROM listeners WHERE game=? AND key_id=?", (game, key)).fetchone()
    return actor, listener, now


def latest_feedback(conn, rid):
    return conn.execute("""SELECT COALESCE(MAX(id),0) FROM feedback_entries
        WHERE review_id=? AND (COALESCE(advisory,0)=0 OR forwarded_at IS NOT NULL)""", (rid,)).fetchone()[0]


def discover(conn, actor, game, key, now):
    # Coalesce pending answers into one job for the current round. Never run a superseded round.
    rows = conn.execute("""SELECT * FROM claims WHERE project_slug=? AND claimed_by_user_id=?
        AND claimed_by_key_id=? AND state IN ('active','in_review')""", (game, actor.user_id, key))
    for c in rows.fetchall():
        rid = c["submitted_review"] or (c["target_id"] if c["target_type"] == "review" else None)
        if not rid:
            continue
        rev = conn.execute("SELECT * FROM reviews WHERE id=? AND project_slug=?", (rid, game)).fetchone()
        if not rev or not can_contribute(permission_for_review(actor, rev)):
            continue
        # A disconnected listener may still have a child editing this worktree.
        # After lease expiry, require inspection and explicit retry by the new holder.
        lost = conn.execute("""UPDATE deliveries SET state='cancelled',token=NULL
            WHERE claim_id=? AND state='stopping' AND updated<=?""", (c["id"], now-LEASE)).rowcount
        fid = latest_feedback(conn, rid)
        conn.execute("""UPDATE deliveries SET state='cancelled',token=NULL WHERE claim_id=?
            AND state IN ('queued','received','failed') AND (review_id!=? OR feedback_id!=?)""",
                     (c["id"], rid, fid))
        if c["state"] == "in_review" and not fid:
            continue
        if lost:
            conn.execute("""UPDATE deliveries SET state='failed',
                error_summary=CASE WHEN error_summary='' THEN 'Previous worker did not confirm stop before lease expiry — inspect worktree before retrying.' ELSE error_summary END,
                updated=?
                WHERE claim_id=? AND state='queued'""", (now,c["id"]))
        if conn.execute("""SELECT 1 FROM deliveries WHERE claim_id=? AND key_id=? AND review_id=?
                AND feedback_id=? AND state!='cancelled'""", (c["id"],key,rid,fid)).fetchone():
            continue
        conn.execute("""INSERT OR IGNORE INTO deliveries(game,key_id,claim_id,review_id,feedback_id,updated,state,error_summary)
                     VALUES (?,?,?,?,?,?,?,?)""",
                     (game, key, c["id"], rid, fid, now, "failed" if lost else "queued",
                      "Previous worker did not confirm stop before lease expiry — inspect worktree before retrying." if lost else ""))


def snapshot(conn, game, key, now):
    info = dict(conn.execute("SELECT mode,seen,client,kit_commit FROM listeners WHERE game=? AND key_id=?", (game,key)).fetchone())
    info["online"] = now-info["seen"] < LEASE
    hub_commit = server_kit_commit()
    info["server_kit_commit"] = hub_commit[:12] if hub_commit != "unknown" else ""
    info["kit_commit"] = (info.get("kit_commit") or "")[:12]
    info["update_available"] = bool(info["online"] and info["kit_commit"] and not kit_commits_match(info["kit_commit"], hub_commit))
    info["deliveries"] = [dict(r) for r in conn.execute("""SELECT id,claim_id,review_id,feedback_id,
        state,updated,attempts,error_summary,error_detail FROM deliveries WHERE game=? AND key_id=? AND state!='cancelled'
        ORDER BY updated DESC,id DESC LIMIT 20""", (game,key))]
    return info


@router.get("/{key}")
def status(game: str, key: int, request: Request):
    with get_conn(immediate=True) as conn:
        actor, listener, now = session(conn, request, game, key, True)
        if listener["mode"] != "manual":
            discover(conn, actor, game, key, now)
        return snapshot(conn, game, key, now)


@router.put("/{key}")
def configure(game: str, key: int, body: Setting, request: Request):
    with get_conn(immediate=True) as conn:
        actor, _, now = session(conn, request, game, key, True)
        if body.action == "test":
            conn.execute("INSERT INTO deliveries(game,key_id,updated) VALUES (?,?,?)", (game,key,now))
        elif body.action == "retry":
            changed = conn.execute("""UPDATE deliveries SET state='queued',attempts=0,updated=?,token=NULL,
                error_summary='',error_detail=''
                WHERE game=? AND key_id=? AND id=? AND state IN ('failed','notified')
                AND (claim_id IS NULL OR EXISTS (SELECT 1 FROM claims c WHERE c.id=deliveries.claim_id
                AND c.state='active' AND c.claimed_by_key_id=deliveries.key_id
                AND COALESCE(NULLIF(c.submitted_review,''),c.target_id)=deliveries.review_id))""",
                (now,game,key,body.delivery_id))
            if not changed.rowcount:
                raise HTTPException(409, "Delivery cannot be retried")
        else:
            conn.execute("UPDATE listeners SET mode=? WHERE game=? AND key_id=?", (body.action,game,key))
            if body.action != "automatic":
                conn.execute("""UPDATE deliveries SET state='failed',
                    error_summary=CASE WHEN error_summary='' THEN 'Paused by switching delivery mode away from Automatic.' ELSE error_summary END,
                    token=NULL,updated=?
                    WHERE game=? AND key_id=? AND state='working'""", (now,game,key))
            if body.action != "manual":
                discover(conn, actor, game, key, now)
        return snapshot(conn, game, key, now)


def executable(conn, actor, job, mode):
    if not job["claim_id"] or mode != "automatic":
        return False
    rev = conn.execute("SELECT * FROM reviews WHERE id=? AND project_slug=?", (job["review_id"],job["game"])).fetchone()
    if not rev or not can_contribute(permission_for_review(actor, rev)):
        raise HTTPException(403, "Review unavailable")
    c = claims.active_claim_for_review(conn, rev)
    return bool(c and c["id"] == job["claim_id"] and c["claimed_by_key_id"] == job["key_id"]
                and (not c["submitted_review"] or c["submitted_review"] == job["review_id"])
                and latest_feedback(conn, job["review_id"]) == job["feedback_id"]
                and c["state"] == "active" and rev["status"] in ("changes_requested","needs_review","answered"))


@router.post("/{key}/poll")
def poll(game: str, key: int, body: Poll, request: Request):
    with get_conn(immediate=True) as conn:
        actor, listener, now = session(conn, request, game, key, False)
        if body.key_id != key:
            raise HTTPException(403, "Wrong key")
        clean_commit = re.sub(r"[^0-9a-fA-F]", "", body.kit_commit or "")[:40].lower()
        conn.execute("UPDATE listeners SET seen=?,client=?,kit_commit=? WHERE game=? AND key_id=?",
                     (now, body.client, clean_commit, game, key))
        mode = listener["mode"]
        if mode != "manual":
            discover(conn, actor, game, key, now)
        job = conn.execute("""SELECT * FROM deliveries WHERE game=? AND key_id=? AND state='queued'
            AND (claim_id IS NULL OR ?!='manual')
            AND NOT EXISTS (SELECT 1 FROM deliveries WHERE game=? AND key_id=? AND state IN ('received','working'))
            AND NOT EXISTS (SELECT 1 FROM deliveries old WHERE old.claim_id=deliveries.claim_id AND old.state='stopping')
            ORDER BY claim_id IS NOT NULL,id LIMIT 1""", (game,key,mode,game,key)).fetchone()
        hub_commit = server_kit_commit()
        result = {
            "mode": mode,
            "job": None,
            "server_kit_commit": hub_commit[:12] if hub_commit != "unknown" else "",
            "update_available": bool(clean_commit and not kit_commits_match(clean_commit, hub_commit)),
        }
        if job:
            execute = executable(conn, actor, job, mode)
            if execute and body.client == "notify":
                return result
            token = secrets.token_hex(24)
            conn.execute("UPDATE deliveries SET state='received',token=?,updated=?,attempts=attempts+1 WHERE id=?",
                         (token,now,job["id"]))
            result["job"] = {**{k:job[k] for k in ("id","claim_id","review_id","feedback_id")},
                             "token":token,"execute":execute}
        return result


@router.post("/{key}/receipt/{delivery}")
def receipt(game: str, key: int, delivery: int, body: Receipt, request: Request):
    with get_conn(immediate=True) as conn:
        actor, listener, now = session(conn, request, game, key, False)
        job = conn.execute("SELECT * FROM deliveries WHERE game=? AND key_id=? AND id=? AND token=?",
                           (game,key,delivery,body.token)).fetchone()
        if job and job["state"] == "stopping" and body.state in ("failed", "submitted"):
            # The listener sends a terminal receipt only after its child exits.
            conn.execute("UPDATE deliveries SET state='cancelled',token=NULL,updated=? WHERE id=?", (now,delivery))
            return {"state":"cancelled"}
        if job and body.state != "working" and job["state"] == body.state:
            return {"state": body.state}
        if not job or job["state"] not in ("received","working"):
            raise HTTPException(409, "Delivery expired or reassigned")
        if body.state == "working" and not executable(conn, actor, job, listener["mode"]):
            raise HTTPException(409, "Execution no longer authorized")
        if body.state == "submitted":
            row = conn.execute("SELECT * FROM claims WHERE id=?", (job["claim_id"],)).fetchone()
            if job["state"] != "working" or not row or not row["submitted_review"] or row["submitted_review"] == job["review_id"]:
                raise HTTPException(409, "Missing new review round")
        conn.execute("UPDATE listeners SET seen=? WHERE game=? AND key_id=?", (now,game,key))
        if body.state == "failed":
            summary = scrub_log_text(body.error_summary, 300)
            detail = scrub_log_text(body.error_detail, 8000)
            conn.execute("UPDATE deliveries SET state=?,updated=?,error_summary=?,error_detail=? WHERE id=?",
                         (body.state, now, summary, detail, delivery))
        else:
            conn.execute("UPDATE deliveries SET state=?,updated=?,error_summary='',error_detail='' WHERE id=?",
                         (body.state, now, delivery))
        return {"state":body.state}
