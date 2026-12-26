"""Authorization shared by checkout, production and dispatch. Writers hold BEGIN IMMEDIATE."""
import json

from fastapi import HTTPException

from db import parse_utc, utc_now

# The grant remains reserved after a missed heartbeat. An offline producer
# cannot prove that every child stopped or safely hand over its worktree.
HEARTBEAT_GRACE = 120


def contact_lost(lease, now=None):
    last = parse_utc(lease["heartbeat_at"])
    return not last or (parse_utc(now or utc_now()) - last).total_seconds() >= HEARTBEAT_GRACE


def compute_paused(conn, game, key):
    return bool(conn.execute("SELECT 1 FROM listeners WHERE game=? AND key_id=? AND quota_until>?",
                             (game, key, parse_utc(utc_now()).timestamp())).fetchone())


def interactive(conn, game, key):
    """Direct requests are the default unless the listener owns automatic execution.
    An explicit owner choice takes precedence. This never starts a process.
    """
    return bool(conn.execute("""SELECT 1 FROM producer_profiles p JOIN api_keys k ON k.id=p.key_id
        LEFT JOIN listeners l ON l.game=p.project_slug AND l.key_id=p.key_id
        WHERE p.project_slug=? AND p.key_id=? AND k.project_slug=p.project_slug
        AND k.revoked=0 AND (COALESCE(k.expires_at,'')='' OR k.expires_at>?)
        AND CASE WHEN p.policy_explicit THEN p.interactive=1
                 ELSE COALESCE(l.mode,'manual')<>'automatic' END""", (game, key, utc_now())).fetchone())


def supervised(conn, game, key):
    return bool(conn.execute("""SELECT 1 FROM producer_recovery r JOIN production_leases l ON l.id=r.lease_id
        WHERE l.project_slug=? AND l.holder_key_id=? AND l.state='active' AND l.expires_at>?""",
        (game, key, utc_now())).fetchone())


def delivery_mode(conn, game, key, configured):
    """One execution owner per producer. Preserve the saved listener preference."""
    if configured == "automatic" and (interactive(conn, game, key) or supervised(conn, game, key)):
        return "notify"
    return configured


def worker_current(lease_id, sessions):
    if not isinstance(sessions, list):
        sessions = [sessions] if sessions else []
    return lease_id is None or any(s["id"] == lease_id and not s["contact_lost"] for s in sessions)


def leases(conn, game, now=None):
    return conn.execute("""SELECT l.*,g.scope_json,g.max_workers,g.runner_key_id
        FROM production_leases l JOIN production_grants g ON g.id=l.grant_id
        WHERE l.project_slug=? AND l.state='active' AND l.expires_at>? ORDER BY l.id""",
        (game, now or utc_now())).fetchall()


def active(conn, game, now=None, *, key=None):
    return next((s for s in leases(conn, game, now) if key is None or s["holder_key_id"] == key), None)


def for_key(auth, key):
    return next((s for s in auth.get("sessions", []) if s["holder_key_id"] == key), auth["session"])


def relevant(rows, key, wo):
    # Enforce the caller's scope first. A different key's named work is reserved.
    return next((r for r in rows if r["holder_key_id"] == key), None) or next(
        (r for r in rows if wo in json.loads(r["scope_json"])), None)


def restriction(lease, key, wo):
    """Independent checkouts outside another producer's named scope remain independent."""
    if not lease or not key:
        return None
    scope = json.loads(lease["scope_json"])
    if key == lease["holder_key_id"]:
        if scope and wo not in scope:
            return "Work order outside this session's approved scope"
    elif wo in scope:
        return "Another producer session holds this work order"
    return None


def authorize(conn, game, key, wo, *, bound=None):
    if not key:
        return None
    lease = relevant(leases(conn, game), key, wo)
    reason = restriction(lease, key, wo)
    if reason:
        raise HTTPException(403 if key == lease["holder_key_id"] else 409, reason)
    own = lease if lease and key == lease["holder_key_id"] else None
    if bound and (not own or bound != own["id"]):
        raise HTTPException(409, "Checkout session ended or expired. Renew authorization or request a handoff.")
    return own


def bind_claims(conn, game, key, lease_id, scope):
    # Bind under the acquisition lock. Only a new grant or a human handoff can
    # change this binding, so omitting the lease cannot revive stopped work.
    conn.execute("""UPDATE claims SET production_lease_id=?
        WHERE project_slug=? AND claimed_by_key_id=? AND state IN ('active','in_review')
        AND (?='[]' OR work_order IN (SELECT value FROM json_each(?)))""",
        (lease_id, game, key, scope, scope))


def occupied(conn, lease, *, exclude_run=None):
    """Count reservations, including silent workers. Rechecking an existing run costs no extra slot."""
    args = dict(game=lease["project_slug"], key=lease["holder_key_id"], scope=lease["scope_json"],
                lease=lease["id"], skip=exclude_run or 0)
    return conn.execute("""SELECT
        (SELECT COUNT(*) FROM production_worker_runs w
         WHERE w.project_slug=:game AND w.state IN ('running','checkpointed') AND w.id<>:skip
           AND (w.lease_id=:lease OR (w.created_by_key_id=:key AND
                (:scope='[]' OR w.wo IN (SELECT value FROM json_each(:scope))))))
        + (SELECT COUNT(*) FROM deliveries d WHERE d.game=:game AND d.key_id=:key
           AND d.execution=1 AND d.state IN ('received','working','stopping'))""", args).fetchone()[0]


def check_worker(conn, lease, claim_id, run_id):
    if claim_id and conn.execute("""SELECT 1 FROM deliveries WHERE claim_id=?
            AND execution=1 AND state IN ('received','working','stopping')""", (claim_id,)).fetchone():
        raise HTTPException(409, "A listener already has this checkout. Confirm it stopped before starting a worker.")
    if lease and contact_lost(lease):
        raise HTTPException(409, "Producer heartbeat overdue. Reconnect before starting or resuming work.")
    if lease and occupied(conn, lease, exclude_run=run_id) >= lease["max_workers"]:
        raise HTTPException(409, "Session worker limit reached. Finish or interrupt an existing run first.")
