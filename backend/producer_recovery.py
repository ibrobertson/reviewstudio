"""Optional reconnect support for a paired, project-scoped production supervisor."""
from hashlib import sha256
from hmac import compare_digest
import json

from fastapi import HTTPException

import db
import session_limits

SCHEMA = """
CREATE TABLE IF NOT EXISTS producer_recovery (
    lease_id INTEGER PRIMARY KEY REFERENCES production_leases(id) ON DELETE CASCADE,
    computer TEXT NOT NULL,
    supervisor_hash TEXT NOT NULL,
    phase TEXT NOT NULL DEFAULT 'starting',
    reason TEXT NOT NULL DEFAULT '',
    attempt INTEGER NOT NULL DEFAULT 0,
    retry_at TEXT,
    updated_at TEXT NOT NULL,
    last_result TEXT NOT NULL DEFAULT '',
    last_result_at TEXT,
    publications_json TEXT NOT NULL DEFAULT '{}',
    locations_json TEXT NOT NULL DEFAULT '{}'
);
"""
SESSION = "X-ReviewStudio-Session"
SUPERVISOR = "X-ReviewStudio-Supervisor"


def proof(request):
    secret = request.headers.get(SUPERVISOR, "")
    if not 32 <= len(secret) <= 128:
        raise HTTPException(403, "Reconnect requires the original supervisor")
    return sha256(secret.encode()).hexdigest()


def identity(conn, actor, game, client, computer):
    profile = db.producer_profile(conn, game, actor.api_key_id)
    if (not profile or actor.scoped_project_slug != game or profile["harness"].lower() != client
            or profile["computer"].lower() != computer.lower()):
        raise HTTPException(403, "Check the original game, paired harness and computer")


def register(conn, request, actor, body, result):
    if not body.recovery_computer:
        return
    identity(conn, actor, body.project, body.client, body.recovery_computer)
    lease = session_limits.active(conn, body.project, key=actor.api_key_id)
    if not lease or lease["runner_key_id"] not in (None, actor.api_key_id):
        raise HTTPException(409, "Recovery needs a single paired producer and runner")
    conn.execute("""INSERT INTO producer_recovery(lease_id,computer,supervisor_hash,updated_at)
                    VALUES(?,?,?,?)""", (result["lease_id"], body.recovery_computer, proof(request), db.utc_now()))
    result["recovery_computer"] = body.recovery_computer


def verify(conn, request, actor, project, lease_id, fence):
    lease = session_limits.active(conn, project, key=actor.api_key_id)
    if (not lease or lease["id"] != lease_id or lease["fence"] != fence
            or lease["holder_key_id"] != actor.api_key_id or lease["holder_user_id"] != actor.user_id):
        raise HTTPException(409, "Session ended, expired or superseded")
    row = conn.execute("SELECT * FROM producer_recovery WHERE lease_id=?", (lease_id,)).fetchone()
    if not row or not compare_digest(row["supervisor_hash"], proof(request)):
        raise HTTPException(403, "Use the original supervisor")
    identity(conn, actor, project, lease["client"], row["computer"])
    return lease, row


def check_write(conn, request, actor):
    """Called on the handler's actual connection, including the post-upload transaction."""
    if not actor.api_key_id or request.method in ("GET", "HEAD", "OPTIONS"):
        return
    op = getattr(request.state, "operation", "") if request.url.path.rstrip("/") == "/mcp" else ""
    if op in ("rpc", "acquire_producer_session", "reconnect_producer_session") or op.startswith(("get_", "list_", "wait_")):
        return
    header = request.headers.get(SESSION)
    if not actor.scoped_project_slug and header is None:
        return
    # Deferred transactions (e.g. inbox acknowledgement) must not race a rotation.
    if header and not conn.in_transaction:
        conn.execute("BEGIN IMMEDIATE")
    row = conn.execute("""SELECT l.id,l.fence,l.client,l.expires_at,r.computer FROM production_leases l
        JOIN producer_recovery r ON r.lease_id=l.id WHERE l.project_slug=? AND l.holder_key_id=?
        AND l.state='active' AND l.expires_at>?""",
        (actor.scoped_project_slug, actor.api_key_id, db.utc_now())).fetchone()
    if not row and header is None:
        return
    if not row or header != f"{row['id']}:{row['fence']}":
        raise HTTPException(409, "Missing or stale producer generation. Reconnect the original supervisor.")
    identity(conn, actor, actor.scoped_project_slug, row["client"], row["computer"])
    if op in ("heartbeat_producer_session", "end_production_session", "report_producer_status"):
        verify(conn, request, actor, actor.scoped_project_slug, row["id"], row["fence"])


def view(conn, lease):
    row = conn.execute("""SELECT computer,phase,reason,attempt,retry_at,updated_at,last_result,last_result_at,
        publications_json, locations_json FROM producer_recovery WHERE lease_id=?""", (lease["id"],)).fetchone()
    if not row:
        return None
    info = dict(row)
    info["publications"] = json.loads(info.pop("publications_json"))
    info["locations"] = json.loads(info.pop("locations_json"))
    if lease["contact_lost"] and info["phase"] not in ("blocked", "quota"):
        info.update(phase="disconnected", reason="Contact lost. Check the original runner before restarting.", retry_at=None)
    return info


def record_publication(conn, request, game, wo, rid):
    """Pin the receipt in the transaction that commits the uploaded media and review."""
    if not wo or not request.headers.get(SESSION):
        return
    lease = next((s for s in session_limits.leases(conn, game)
                  if request.headers[SESSION] == f"{s['id']}:{s['fence']}"), None)
    if not lease:
        raise HTTPException(409, "Session changed while publishing")
    conn.execute("""UPDATE producer_recovery SET publications_json=json_set(publications_json,?,?),
        last_result=?,last_result_at=? WHERE lease_id=?""",
        ("$."+wo, rid, f"{wo} · Review submitted", db.utc_now(), lease["id"]))
