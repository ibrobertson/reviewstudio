"""Pull-based delivery. The studio never accepts commands or machine paths from the web."""
import json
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
import review_flow
import session_limits
from auth import active_agent_key, can_contribute, permission_for_review, require_browser_user, resolve_actor
from db import env_str, get_conn, parse_utc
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
    action: Literal["manual", "notify", "automatic", "test", "retry", "kit_update", "kit_auto_on", "kit_auto_off"]
    delivery_id: int | None = None


class Poll(BaseModel):
    quota_until: int = Field(default=0, ge=0)
    client: Literal["notify", "codex", "claude", "agy", "opencode", "custom"]
    key_id: int = Field(gt=0)
    kit_commit: str = Field(default="", max_length=64)
    features: list[str] = Field(default_factory=list, max_length=10)


class KitUpdateResult(BaseModel):
    ok: bool
    from_commit: str = Field(default="", max_length=64)
    to_commit: str = Field(default="", max_length=64)
    updated: list[str] = Field(default_factory=list, max_length=300)
    skipped: list[str] = Field(default_factory=list, max_length=300)
    backed_up: list[str] = Field(default_factory=list, max_length=300)
    install_ok: bool = True
    error: str = Field(default="", max_length=1000)


class Receipt(BaseModel):
    quota_until: int = Field(default=0, ge=0)
    retry_unchanged: bool = False
    token: str = Field(min_length=16, max_length=100)
    state: Literal["working", "submitted", "notified", "failed"]
    channel: Literal["", "desktop", "log"] = ""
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


def discover_questions(conn, actor, game, key, now, current):
    """Notify a WO holder of each current, unrouted answer without starting a writer."""
    pending = set()
    for rev in conn.execute("""SELECT r.*, c.id AS checkout FROM reviews r JOIN claims c
            ON r.project_slug=c.project_slug AND r.work_order=c.work_order
            WHERE r.project_slug=? AND r.study_json IS NOT NULL AND c.claimed_by_user_id=?
            AND c.claimed_by_key_id=? AND c.state IN ('active','in_review')""", (game, actor.user_id, key)):
        rid = rev["id"]
        if current.get(rid) != rid or not can_contribute(permission_for_review(actor, rev)):
            continue
        fid = latest_feedback(conn, rid)
        if not fid or conn.execute("SELECT 1 FROM production_dispositions WHERE feedback_id=?", (fid,)).fetchone():
            continue
        pending.add((rev["checkout"], rid, fid))
    for old in conn.execute("""SELECT d.* FROM deliveries d JOIN reviews r ON r.id=d.review_id
            WHERE d.game=? AND d.key_id=? AND r.study_json IS NOT NULL AND d.state IN ('queued','failed')""",
            (game, key)).fetchall():
        if (old["claim_id"], old["review_id"], old["feedback_id"]) not in pending:
            conn.execute("UPDATE deliveries SET state='cancelled' WHERE id=?", (old["id"],))
    conn.executemany("""INSERT OR IGNORE INTO deliveries(game,key_id,claim_id,review_id,feedback_id,updated)
                        VALUES (?,?,?,?,?,?)""", [(game, key, *item, now) for item in sorted(pending)])


def discover(conn, actor, game, key, now):
    current = review_flow.current_rounds(conn, game)
    discover_questions(conn, actor, game, key, now, current)
    # Coalesce pending answers into one job for the current round. Never run a superseded round.
    rows = conn.execute("""SELECT * FROM claims WHERE project_slug=? AND claimed_by_user_id=?
        AND claimed_by_key_id=? AND state IN ('active','in_review')""", (game, actor.user_id, key))
    for c in rows.fetchall():
        rid = c["submitted_review"] or (c["target_id"] if c["target_type"] == "review" else None)
        if not rid:
            continue
        if current.get(rid) != rid:
            conn.execute("""UPDATE deliveries SET state='cancelled',token=NULL WHERE claim_id=?
                            AND review_id NOT IN (SELECT id FROM reviews WHERE study_json IS NOT NULL)
                            AND state IN ('queued','received','failed')""", (c["id"],))
            continue
        rev = conn.execute("SELECT * FROM reviews WHERE id=? AND project_slug=?", (rid, game)).fetchone()
        if not rev or rev["study_json"] or not can_contribute(permission_for_review(actor, rev)):
            continue
        # A disconnected listener may still have a child editing this worktree.
        # After lease expiry, require inspection and explicit retry by the new holder.
        lost = conn.execute("""UPDATE deliveries SET state='cancelled',token=NULL
            WHERE claim_id=? AND state='stopping' AND updated<=?""", (c["id"], now-LEASE)).rowcount
        fid = latest_feedback(conn, rid)
        conn.execute("""UPDATE deliveries SET state='cancelled',token=NULL WHERE claim_id=?
            AND review_id NOT IN (SELECT id FROM reviews WHERE study_json IS NOT NULL)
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


def _features(row) -> set[str]:
    return {f for f in (row["features"] or "").split(",") if f}


def _clean_commit(value: str) -> str:
    return re.sub(r"[^0-9a-fA-F]", "", value or "")[:40].lower()


def kit_update_awaiting_report(row, now) -> bool:
    """Handed to the listener recently, and it hasn't reported how it went yet."""
    if not row["kit_update_sent"] or now - row["kit_update_sent"] >= LEASE:
        return False
    try:
        reported = json.loads(row["kit_update_result"] or "{}").get("at", 0)
    except ValueError:
        reported = 0
    return reported < row["kit_update_sent"]


def kit_update_pending(row, now) -> bool:
    """Requested and not yet handed out, or handed out and not yet reported back."""
    return bool(row["kit_update_requested"]) or kit_update_awaiting_report(row, now)


def offer_kit_update(conn, listener, game, key, hub_commit, kit_commit, now):
    """Decide whether this poll should tell the listener to update its kit. Only when it's idle,
    supports it, is behind, and its owner asked (or turned on automatic updates for a new commit)."""
    if hub_commit == "unknown" or "kit_update" not in _features(listener):
        return None
    if not kit_commit or kit_commits_match(kit_commit, hub_commit):
        if listener["kit_update_requested"]:
            conn.execute("UPDATE listeners SET kit_update_requested=0 WHERE game=? AND key_id=?", (game, key))
        return None
    if kit_update_awaiting_report(listener, now):
        return None  # already handed out; wait for the report
    wanted = bool(listener["kit_update_requested"]) or (
        bool(listener["kit_auto_update"]) and listener["kit_update_target"] != hub_commit)
    if not wanted:
        return None
    if conn.execute("SELECT 1 FROM deliveries WHERE game=? AND key_id=? AND state IN ('received','working')",
                    (game, key)).fetchone():
        return None
    conn.execute("""UPDATE listeners SET kit_update_requested=0,kit_update_sent=?,kit_update_target=?
                 WHERE game=? AND key_id=?""", (now, hub_commit, game, key))
    return {"commit": hub_commit}


def snapshot(conn, game, key, now):
    row = conn.execute("SELECT * FROM listeners WHERE game=? AND key_id=?", (game,key)).fetchone()
    info = {k: row[k] for k in ("mode", "seen", "client", "kit_commit")}
    info["effective_mode"] = session_limits.delivery_mode(conn, game, key, row["mode"])
    info["quota_until"] = row["quota_until"] if row["quota_until"] > now else 0
    info["online"] = now-info["seen"] < LEASE
    hub_commit = server_kit_commit()
    info["server_kit_commit"] = hub_commit[:12] if hub_commit != "unknown" else ""
    info["kit_commit"] = (info.get("kit_commit") or "")[:12]
    info["update_available"] = bool(info["online"] and info["kit_commit"] and not kit_commits_match(info["kit_commit"], hub_commit))
    info["kit_update_supported"] = "kit_update" in _features(row)
    info["kit_auto_update"] = bool(row["kit_auto_update"])
    info["kit_update_pending"] = kit_update_pending(row, now)
    try:
        info["kit_update_result"] = json.loads(row["kit_update_result"]) if row["kit_update_result"] else None
    except ValueError:
        info["kit_update_result"] = None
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
        elif body.action == "kit_update":
            row = conn.execute("SELECT * FROM listeners WHERE game=? AND key_id=?", (game,key)).fetchone()
            if "kit_update" not in _features(row):
                raise HTTPException(409, "This listener can't update itself yet. Run the update command once.")
            if not row["kit_commit"] or kit_commits_match(row["kit_commit"], server_kit_commit()):
                raise HTTPException(409, "The listener's kit is already up to date")
            conn.execute("UPDATE listeners SET kit_update_requested=? WHERE game=? AND key_id=?", (now,game,key))
        elif body.action in ("kit_auto_on", "kit_auto_off"):
            conn.execute("UPDATE listeners SET kit_auto_update=? WHERE game=? AND key_id=?",
                         (int(body.action == "kit_auto_on"),game,key))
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
                conn.execute("""UPDATE deliveries SET state='queued', token=NULL, execution=0
                    WHERE game=? AND key_id=? AND state='received' AND execution=1""", (game, key))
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
    if rev["study_json"]:
        return False
    c = claims.active_claim_for_review(conn, rev)
    return bool(review_flow.current_rounds(conn, job["game"]).get(rev["id"]) == rev["id"]
                and c and c["id"] == job["claim_id"] and c["claimed_by_key_id"] == job["key_id"]
                and claims.can_act_on_claim(conn, actor, c)[0]
                and (not c["submitted_review"] or c["submitted_review"] == job["review_id"])
                and latest_feedback(conn, job["review_id"]) == job["feedback_id"]
                and c["state"] == "active" and rev["status"] in ("changes_requested","needs_review","answered"))


def execution_window(conn, job, listener, *, starting):
    """Keep an offer tied to the same checkout and producer authorization through every renewal."""
    claim = conn.execute("SELECT * FROM claims WHERE id=?", (job["claim_id"],)).fetchone()
    lease = session_limits.authorize(conn, job["game"], job["key_id"], claim["work_order"],
                                     bound=claim["production_lease_id"])
    if starting and session_limits.delivery_mode(conn, job["game"], job["key_id"], "automatic") != "automatic":
        raise HTTPException(409, "A direct producer or paired supervisor handles this checkout. Use notification mode.")
    if starting:
        import producer_pool
        producer_pool.require_current(conn, job["game"], claim["id"])
    if not starting and (not job["execution"] or job["production_lease_id"] != (lease["id"] if lease else None)):
        raise HTTPException(409, "Delivery authorization changed")
    if lease and session_limits.contact_lost(lease):
        raise HTTPException(409, "Producer heartbeat overdue")
    if not starting:
        return lease
    if conn.execute("""SELECT 1 FROM production_worker_runs WHERE claim_id=?
            AND state IN ('running','checkpointed')""", (claim["id"],)).fetchone():
        raise HTTPException(409, "Checkout already has an unfinished worker")
    if lease:
        if (lease["client"] != listener["client"] or lease["runner_key_id"] not in (None, job["key_id"])
                or "session_deadline" not in _features(listener)):
            raise HTTPException(409, "Session requires the selected runner and a deadline-aware listener")
        session_limits.check_worker(conn, lease, claim["id"], None)
    return lease


def publication_claim(conn, actor, game, token):
    """Recheck a listener upload under the same transaction that creates its round."""
    job = conn.execute("""SELECT d.*,l.mode FROM deliveries d JOIN listeners l
        ON l.game=d.game AND l.key_id=d.key_id WHERE d.game=? AND d.key_id=? AND d.token=?
        AND d.state='working' AND d.updated>?""",
        (game, actor.api_key_id, token, int(time.time()) - LEASE)).fetchone()
    if not job or not executable(conn, actor, job, job["mode"]):
        raise HTTPException(409, "Listener delivery changed before publication")
    execution_window(conn, job, None, starting=False)
    return job["claim_id"]


@router.post("/{key}/poll")
def poll(game: str, key: int, body: Poll, request: Request):
    with get_conn(immediate=True) as conn:
        actor, listener, now = session(conn, request, game, key, False)
        if body.key_id != key:
            raise HTTPException(403, "Wrong key")
        clean_commit = _clean_commit(body.kit_commit)
        features = ",".join(sorted({f for f in body.features if re.fullmatch(r"[a-z_]{1,32}", f)}))
        # Preserve a known pause across log rotation and listener restarts.
        until = listener["quota_until"] if listener["quota_until"] > now else 0
        if body.client in ("agy", "codex", "claude") and now < body.quota_until <= now + 7*86400 + 60:
            until = max(until, body.quota_until)
        conn.execute("UPDATE listeners SET seen=?,client=?,kit_commit=?,features=?,quota_until=? WHERE game=? AND key_id=?",
                     (now, body.client, clean_commit, features, until, game, key))
        listener = conn.execute("SELECT * FROM listeners WHERE game=? AND key_id=?", (game, key)).fetchone()
        mode = session_limits.delivery_mode(conn, game, key, listener["mode"])
        if mode != "manual":
            discover(conn, actor, game, key, now)
        # Keep automatic work queued. Connection tests and notifications still work.
        delivery_mode = "manual" if mode == "automatic" and until > now else mode
        jobs = conn.execute("""SELECT * FROM deliveries WHERE game=? AND key_id=? AND state='queued'
            AND (claim_id IS NULL OR ?!='manual' OR (?!='manual' AND
                 review_id IN (SELECT id FROM reviews WHERE study_json IS NOT NULL)))
            AND NOT EXISTS (SELECT 1 FROM deliveries WHERE game=? AND key_id=? AND state IN ('received','working'))
            AND NOT EXISTS (SELECT 1 FROM deliveries old WHERE old.claim_id=deliveries.claim_id AND old.state='stopping')
            ORDER BY claim_id IS NOT NULL,id""", (game,key,delivery_mode,mode,game,key))
        hub_commit = server_kit_commit()
        result = {
            "mode": mode,
            "quota_until": until,
            "job": None,
            "server_kit_commit": hub_commit[:12] if hub_commit != "unknown" else "",
            "update_available": bool(clean_commit and not kit_commits_match(clean_commit, hub_commit)),
        }
        for job in jobs:
            execute = executable(conn, actor, job, mode)
            lease = None
            if execute and body.client == "notify":
                return result
            if execute:
                try:
                    lease = execution_window(conn, job, listener, starting=True)
                except HTTPException as exc:
                    if exc.status_code not in (403, 409):
                        raise
                    continue  # Leave blocked work queued without starving later eligible rounds.
            token = secrets.token_hex(24)
            conn.execute("""UPDATE deliveries SET state='received',token=?,updated=?,attempts=attempts+1,
                execution=?,production_lease_id=? WHERE id=?""",
                (token,now,execute,lease["id"] if lease else None,job["id"]))
            result["job"] = {**{k:job[k] for k in ("id","claim_id","review_id","feedback_id")},
                             "token":token,"execute":execute}
            if lease:
                result["job"]["session_seconds"] = max(0, int(parse_utc(lease["expires_at"]).timestamp() - time.time()))
            return result
        if "review_orders" in _features(listener):
            result["can_check_out"] = delivery_mode == "automatic" and not conn.execute(
                """SELECT 1 FROM deliveries WHERE game=? AND key_id=?
                   AND state IN ('received','working','stopping') LIMIT 1""", (game, key)).fetchone()
        update = offer_kit_update(conn, listener, game, key, hub_commit, clean_commit, now)
        if update:
            result["kit_update"] = update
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
        if body.state == "working":
            if not executable(conn, actor, job, listener["mode"]):
                raise HTTPException(409, "Execution no longer authorized")
            execution_window(conn, job, listener, starting=False)
        if body.state == "submitted":
            row = conn.execute("SELECT * FROM claims WHERE id=?", (job["claim_id"],)).fetchone()
            if job["state"] != "working" or not row or not row["submitted_review"] or row["submitted_review"] == job["review_id"]:
                raise HTTPException(409, "Missing new review round")
        conn.execute("UPDATE listeners SET seen=? WHERE game=? AND key_id=?", (now,game,key))
        if body.state == "failed":
            if (job["state"] == "working" and job["execution"] and listener["client"] in ("agy","claude","codex")
                    and now < body.quota_until <= now + 7*86400 + 60):
                conn.execute("UPDATE listeners SET quota_until=MAX(quota_until,?) WHERE game=? AND key_id=?",
                             (body.quota_until, game, key))
                if body.retry_unchanged and executable(conn, actor, job, listener["mode"]):
                    conn.execute("""UPDATE deliveries SET state='queued',token=NULL,updated=?,execution=0,
                        error_summary='',error_detail='' WHERE id=?""", (now, delivery))
                    return {"state": "queued"}
            request.state.error_code = "DELIVERY_FAILED"
            request.state.claim = job["claim_id"]
            summary = scrub_log_text(body.error_summary, 300)
            detail = scrub_log_text(body.error_detail, 8000)
            conn.execute("UPDATE deliveries SET state=?,updated=?,error_summary=?,error_detail=? WHERE id=?",
                         (body.state, now, summary, detail, delivery))
        else:
            unseen = ("Written to the listener's log. No desktop notification was shown."
                      if body.state == "notified" and body.channel == "log" else "")
            conn.execute("UPDATE deliveries SET state=?,updated=?,error_summary=?,error_detail='' WHERE id=?",
                         (body.state, now, unseen, delivery))
        return {"state":body.state}


@router.post("/{key}/kit-update")
def kit_update_result(game: str, key: int, body: KitUpdateResult, request: Request):
    """The listener reports how an update went; the Agent setup page shows it."""
    with get_conn(immediate=True) as conn:
        actor, listener, now = session(conn, request, game, key, False)
        report = body.model_dump()
        if not body.ok or not body.install_ok:
            request.state.error_code = "KIT_UPDATE_FAILED"
        report["error"] = scrub_log_text(report["error"], 1000)
        report["from_commit"] = _clean_commit(report["from_commit"])
        report["to_commit"] = _clean_commit(report["to_commit"])
        report["at"] = now
        conn.execute("UPDATE listeners SET kit_update_result=?,seen=? WHERE game=? AND key_id=?",
                     (json.dumps(report), now, game, key))
        return {"ok": True}


kit_router = APIRouter(prefix="/api/kit")


@kit_router.get("/status")
def kit_status(request: Request):
    """For the site header: is any of my listeners, or the kit I last downloaded, behind the server?"""
    with get_conn() as conn:
        actor = resolve_actor(request, conn)
        require_browser_user(actor, "checking kit updates")
        hub_commit = server_kit_commit()
        now = int(time.time())
        behind = []
        if actor.user_id:
            rows = conn.execute("""SELECT l.game, l.key_id, l.kit_commit, l.seen, l.features, k.name
                FROM listeners l JOIN api_keys k ON k.id=l.key_id
                WHERE k.created_by=? AND k.revoked=0 AND l.kit_commit!=''""", (actor.user_id,)).fetchall()
            for r in rows:
                if now - r["seen"] < LEASE and not kit_commits_match(r["kit_commit"], hub_commit):
                    behind.append({"game": r["game"], "key_id": r["key_id"], "key_name": r["name"],
                                   "kit_commit": r["kit_commit"][:12],
                                   "one_click": "kit_update" in _features(r)})
        download = conn.execute("SELECT kit_commit, downloaded_at FROM kit_downloads WHERE user_id=?",
                                (actor.user_id,)).fetchone() if actor.user_id else None
        downloaded = download["kit_commit"] if download else ""
        return {
            "server_kit_commit": hub_commit[:12] if hub_commit != "unknown" else "",
            "listeners_behind": behind,
            "downloaded_commit": downloaded[:12],
            "download_behind": bool(downloaded and not kit_commits_match(downloaded, hub_commit)),
        }


def record_kit_download(conn, actor) -> None:
    """Remember which kit a signed-in person downloaded, so the header can tell them when it's stale."""
    if actor.kind in ("owner", "friend") and actor.user_id:
        commit = _clean_commit(server_kit_commit())
        if commit:
            conn.execute("""INSERT INTO kit_downloads(user_id,kit_commit,downloaded_at) VALUES (?,?,?)
                ON CONFLICT(user_id) DO UPDATE SET kit_commit=excluded.kit_commit,
                downloaded_at=excluded.downloaded_at""", (actor.user_id, commit, int(time.time())))

