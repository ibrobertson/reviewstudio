"""Opt-in return of unused WO reservations and coalescing producer wake signals."""
import asyncio
import logging
import sqlite3
from fastapi import HTTPException
from datetime import timedelta
import db
import session_limits

LOG = logging.getLogger(__name__)


def install(conn):
    sql = """
    CREATE TABLE IF NOT EXISTS checkout_locations (
      claim_id INTEGER PRIMARY KEY REFERENCES claims(id) ON DELETE CASCADE,
      assignment_version INTEGER NOT NULL, machine TEXT NOT NULL, worktree TEXT NOT NULL,
      branch TEXT NOT NULL, revision TEXT NOT NULL, dirty INTEGER NOT NULL,
      remote_verified INTEGER NOT NULL, recorded_at TEXT NOT NULL, returned_at TEXT
    );

    CREATE TABLE IF NOT EXISTS checkout_verified_tips (
      claim_id INTEGER PRIMARY KEY REFERENCES claims(id) ON DELETE CASCADE,
      assignment_version INTEGER NOT NULL, revision TEXT NOT NULL, verified_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS producer_pool (
      project_slug TEXT PRIMARY KEY REFERENCES projects(slug) ON DELETE CASCADE,
      warning_minutes INTEGER NOT NULL, return_minutes INTEGER NOT NULL
    );
    CREATE TABLE IF NOT EXISTS producer_signals (
      project_slug TEXT PRIMARY KEY REFERENCES projects(slug) ON DELETE CASCADE,
      revision INTEGER NOT NULL DEFAULT 0
    );
    -- Only the current round in a direction thread can keep a checkout waiting.
    CREATE VIEW IF NOT EXISTS open_direction_reviews AS
      SELECT r.id,r.project_slug,r.work_order FROM reviews r
      WHERE r.study_json IS NOT NULL AND r.status IN ('needs_review','pow_wow')
        AND NOT EXISTS (SELECT 1 FROM review_replacements WHERE source_id=r.id)
        AND r.id=(SELECT newer.id FROM reviews newer
          WHERE newer.project_slug=r.project_slug AND newer.work_order=r.work_order
            AND newer.thread_key=r.thread_key AND newer.status!='superseded'
          ORDER BY newer.created_at DESC,newer.rowid DESC LIMIT 1);
    -- Ordinary expiry and read-only eligibility must respect the same writers.
    CREATE VIEW IF NOT EXISTS checkout_expiry_holds AS
      SELECT claim_id FROM production_worker_runs WHERE state IN ('running','checkpointed') AND claim_id IS NOT NULL
      UNION SELECT claim_id FROM deliveries WHERE claim_id IS NOT NULL AND execution=1 AND state IN ('received','working','stopping','failed')
      UNION SELECT claim_id FROM merge_locks
      UNION SELECT c.id FROM claims c JOIN open_direction_reviews r
        ON c.project_slug=r.project_slug AND c.work_order=r.work_order WHERE c.state='active';
    CREATE INDEX IF NOT EXISTS runs_by_claim ON production_worker_runs(claim_id,last_progress_at);
    CREATE INDEX IF NOT EXISTS reviews_by_order ON reviews(project_slug,work_order);
    CREATE TRIGGER IF NOT EXISTS pool_enroll AFTER INSERT ON claims
    WHEN NEW.target_type='wo' AND NEW.claimed_by_key_id IS NOT NULL
      AND EXISTS(SELECT 1 FROM producer_pool WHERE project_slug=NEW.project_slug)
    BEGIN
      UPDATE claims SET pool_managed=1 WHERE id=NEW.id;
    END;
    """
    statement = ""
    for line in sql.splitlines(True):
        statement += line
        if sqlite3.complete_statement(statement):
            conn.execute(statement)
            statement = ""
    # A single counter per game. A rollback rolls back the signal too. No message
    # bodies, path data or identity information cross the notification channel.
    for table, changes in {
        "feedback_entries": ["INSERT"], "redlines": ["INSERT", "UPDATE OF annotations_json,overall_comment"],
        "decisions": ["UPDATE OF answer,status"], "tickets": ["INSERT"], "replies": ["INSERT"],
        "production_events": ["INSERT"], "reviews": ["INSERT", "UPDATE OF status"],
        "claims": ["INSERT", "UPDATE OF state,assignment_version"],
    }.items():
        game = ("(SELECT project_slug FROM reviews WHERE id=NEW.review_id)"
                if table in ("feedback_entries", "redlines") else "NEW.project_slug")
        for op in changes:
            predicate = ""
            if table == "claims" and op.startswith("UPDATE"):
                predicate = " AND (NEW.state<>OLD.state OR NEW.assignment_version<>OLD.assignment_version)"
            conn.execute(f"""CREATE TRIGGER IF NOT EXISTS wake_{table}_{op.split()[0]}
                AFTER {op} ON {table} WHEN {game} IS NOT NULL{predicate}
                BEGIN
                  INSERT INTO producer_signals(project_slug,revision) VALUES ({game},1)
                  ON CONFLICT(project_slug) DO UPDATE SET revision=revision+1;
                END""")


def revision(conn, game):
    row = conn.execute("SELECT revision FROM producer_signals WHERE project_slug=?", (game,)).fetchone()
    return row[0] if row else 0


def policy(conn, game):
    row = conn.execute("SELECT * FROM producer_pool WHERE project_slug=?", (game,)).fetchone()
    return dict(enabled=bool(row), warning_minutes=row["warning_minutes"] if row else 15,
                return_minutes=row["return_minutes"] if row else 30)


def configure(conn, game, config, actor):
    import production
    conn.execute("DELETE FROM producer_pool WHERE project_slug=?", (game,))
    if config.enabled:
        conn.execute("INSERT INTO producer_pool VALUES (?,?,?)",
                     (game, config.warning_minutes, config.return_minutes))
    # Enroll new reservations only. Disabling stops returns immediately but
    # never silently removes the protection from an existing workspace.
    production.record_event(conn, game, "pool_policy", "", policy(conn, game), actor)
    return policy(conn, game)


def inspect_pool(conn, game, now):
    settings = policy(conn, game)
    items = []
    for c in conn.execute("""SELECT c.*, COALESCE(NULLIF(p.stage,''),p.git_status) AS stage, l.heartbeat_at AS contact, l.state AS session_state, l.expires_at AS session_end,
        runner.quota_until, tip.revision AS verified_tip, tip.verified_at, loc.machine,loc.worktree,loc.revision,loc.dirty,loc.remote_verified,loc.recorded_at,
        (SELECT revision FROM production_worker_runs w WHERE w.claim_id=c.id AND w.revision<>'' ORDER BY w.last_progress_at DESC,w.id DESC LIMIT 1) AS worker_revision,
        (SELECT MAX(last_progress_at) FROM production_worker_runs w WHERE w.claim_id=c.id) AS progress,
        EXISTS(SELECT 1 FROM production_worker_runs w WHERE w.project_slug=c.project_slug
          AND w.wo=c.work_order AND w.state IN ('running','checkpointed')) AS live,
        EXISTS(SELECT 1 FROM deliveries d WHERE d.claim_id=c.id AND d.execution=1
               AND d.state IN ('received','working','stopping','failed')) AS delivery,
        EXISTS(SELECT 1 FROM open_direction_reviews r
               WHERE r.project_slug=c.project_slug AND r.work_order=c.work_order) AS waiting,
        EXISTS(SELECT 1 FROM merge_locks m WHERE m.claim_id=c.id) AS merging
        FROM claims c LEFT JOIN production_orders p ON p.project_slug=c.project_slug AND p.wo=c.work_order
        LEFT JOIN production_leases l ON l.id=c.production_lease_id
        LEFT JOIN listeners runner ON runner.game=c.project_slug AND runner.key_id=c.claimed_by_key_id
        LEFT JOIN checkout_locations loc ON loc.claim_id=c.id AND loc.assignment_version=c.assignment_version
        LEFT JOIN checkout_verified_tips tip ON tip.claim_id=c.id AND tip.assignment_version=c.assignment_version
        WHERE c.project_slug=? AND c.pool_managed=1 AND c.state='active'""", (game,)):
        last = db.parse_utc(max(c["progress"] or "", c["heartbeat_at"]))
        if not last:
            continue
        deadline = last + timedelta(minutes=settings["return_minutes"])
        alert = ""
        if c["production_lease_id"] and (c["session_state"] != "active" or db.parse_utc(c["session_end"]) <= now):
            alert = "Session ended"
        elif c["contact"] and (now - db.parse_utc(c["contact"])).total_seconds() >= session_limits.HEARTBEAT_GRACE:
            alert = "Producer disconnected"
        elif (c["quota_until"] or 0) > now.timestamp():
            alert = "Compute paused"
        if not c["worktree"] and not c["assignment_version"]:
            saved = recovery(conn, game, c["work_order"])
            if saved:
                items.append(dict(wo=c["work_order"], claim_id=c["id"], state="held",
                                  machine=saved["machine"], worktree=saved["worktree"], branch=saved["branch"],
                                  revision=saved["revision"], verified_revision=saved["revision"], verified_at=saved["recorded_at"], dirty=False,
                                  recorded_at=saved["recorded_at"], alert=alert or "Restore required",
                                  reason="Run prepare_worktree and verify the exact saved revision", deadline=None))
                continue
        # The director's response time is not worker inactivity.
        if not alert and c["waiting"] and not c["live"] and not c["delivery"]:
            continue
        if not alert and now < last + timedelta(minutes=settings["warning_minutes"]):
            continue
        if c["live"] or c["delivery"]:
            reason = "Verify worker shutdown"
        elif c["submitted_review"] or c["waiting"] or c["merging"]:
            reason = "Preserve review and integration"
        elif (c["stage"] != "ready" or c["branch"] or c["paths_json"] != "[]" or c["pr_url"]
              or c["progress"] or c["worktree"] or c["assignment_version"] or not c["claimed_by_key_id"]):
            reason = "Verify workspace and checkpoint"
        else:
            reason = ""
        # An idle, unstarted reservation may time out. Early disconnection
        # by itself is insufficient evidence that even this holder stopped.
        if alert and not reason and now < deadline:
            reason = "Confirm shutdown or wait for idle return"
        if not settings["enabled"]:
            reason = "Automatic return disabled"
        state = "warning" if not alert and now < deadline else ("held" if reason else "return_due")
        profile = db.producer_profile(conn, game, c["claimed_by_key_id"]) or {}
        items.append(dict(wo=c["work_order"], claim_id=c["id"], state=state,
                          machine=c["machine"] or profile.get("computer"), worktree=c["worktree"],
                          branch=c["branch"], revision=c["worker_revision"] or c["revision"],
                          verified_revision=c["verified_tip"], verified_at=c["verified_at"],
                          dirty=c["dirty"], recorded_at=c["recorded_at"], alert=alert,
                          reason=reason or "Unused reservation", deadline=deadline.strftime("%Y-%m-%dT%H:%M:%SZ")))
    for row in conn.execute("""SELECT c.id,c.work_order,loc.* FROM checkout_locations loc
            JOIN claims c ON c.id=loc.claim_id WHERE c.project_slug=? AND loc.returned_at IS NOT NULL
            AND NOT EXISTS(SELECT 1 FROM claims newer WHERE newer.project_slug=c.project_slug
              AND newer.work_order=c.work_order AND newer.id>c.id)""", (game,)):
        items.append(dict(wo=row["work_order"], claim_id=row["id"], state="returned", alert="",
                          machine=row["machine"], worktree=row["worktree"], branch=row["branch"],
                          revision=row["revision"], verified_revision=row["revision"], verified_at=row["recorded_at"], dirty=False,
                          recorded_at=row["recorded_at"], reason="Verify branch and commit before resuming", deadline=None))
    return dict(**settings, items=items)


def sweep(conn, game, now=None):
    """Caller owns the SQLite write lock. A returned id cannot be renewed."""
    import production
    now = now or db.utc_now()
    if not policy(conn, game)["enabled"]:
        return 0
    if not conn.in_transaction:
        conn.execute("BEGIN IMMEDIATE")
    changed = 0
    for item in inspect_pool(conn, game, db.parse_utc(now))["items"]:
        if item["state"] != "return_due":
            continue
        cur = conn.execute("""UPDATE claims SET state='expired',closed_at=?
            WHERE id=? AND project_slug=? AND state='active' AND pool_managed=1""",
            (now, item["claim_id"], game))
        if cur.rowcount:
            production.record_event(conn, game, "unused_reservation_returned", item["wo"], item)
            changed += 1
    return changed


def sweep_all():
    with db.get_conn() as conn:
        games = [r[0] for r in conn.execute("SELECT project_slug FROM producer_pool")]
    for game in games:
        with db.get_conn(immediate=True) as conn:
            sweep(conn, game)


async def maintenance():
    while True:
        try:
            await asyncio.to_thread(sweep_all)
        except Exception:
            LOG.exception("Could not check idle reservations")
        await asyncio.sleep(15)


def recovery(conn, game, wo):
    row = conn.execute("""SELECT l.branch,l.revision,l.machine,l.worktree,l.recorded_at,c.paths_json,l.claim_id FROM checkout_locations l
        JOIN claims c ON l.claim_id=c.id WHERE c.project_slug=? AND c.work_order=?
        AND l.returned_at IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM claims n WHERE n.project_slug=c.project_slug AND n.work_order=c.work_order
        AND n.id>c.id AND n.state IN ('completed','released')) ORDER BY c.id DESC LIMIT 1""",
        (game, wo)).fetchone()
    if row:
        return dict(row)


def recover_worker(conn, actor, claim, body):
    """One explicit, versioned return by the paused holder, inside save's transaction."""
    import production
    game, key = body.project, actor.api_key_id
    profile = db.producer_profile(conn, game, key)
    if (not profile or actor.scoped_project_slug != game or key != claim["claimed_by_key_id"]
            or profile["computer"].lower() != body.machine.lower()):
        raise HTTPException(403, "Recover from the original paired producer and machine")
    if (not body.stopped or body.dirty or not body.remote_verified or not body.recover_version
            or not policy(conn, game)["enabled"] or not session_limits.compute_paused(conn, game, key)
            or claim["target_type"] != "wo" or claim["production_lease_id"]
            or (not claim["pool_managed"] and claim["expires_at"] <= db.utc_now())):
        raise HTTPException(409, "Recovery needs an active checkout, confirmed pause, stopped writer and clean remote checkpoint")
    run = conn.execute("""SELECT * FROM production_worker_runs WHERE id=? AND project_slug=? AND claim_id=?
                          AND version=? AND state IN ('running','checkpointed') AND lease_id IS NULL""",
                       (body.recover_run_id, game, claim["id"], body.recover_version)).fetchone()
    if (not run or run["client"].lower() != profile["harness"].lower()
            or run["branch"] != body.branch or not production._run_matches_claim(run, claim)
            or (run["revision"] and run["revision"] != body.revision)):
        raise HTTPException(409, "Worker changed. Verify the original checkout and checkpoint")
    production.progress(conn, actor, production.Progress(
        project=game, wo=run["wo"], claim_id=claim["id"], worker_run_id=run["id"],
        expected_version=run["version"], state="interrupted", branch=body.branch, revision=body.revision,
        next_step=run["next_step"], interruption="Quota exhausted. Writer stopped and remote checkpoint verified. "
        "Inspect saved changes and remaining checks before resuming.",
        idempotency_key=f"return-{claim['id']}-{run['id']}-{run['version']}"))
    if not claim["pool_managed"]:
        conn.execute("UPDATE claims SET pool_managed=1 WHERE id=?", (claim["id"],))
        production.record_event(conn, game, "paused_checkout_enrolled", claim["work_order"],
                                dict(claim_id=claim["id"], worker_run_id=run["id"]), actor)


def save(conn, actor, body):
    import production
    import claims
    game = body.project
    c = conn.execute("SELECT * FROM claims WHERE project_slug=? AND id=?", (game, body.claim_id)).fetchone()
    recovering = body.recover_run_id is not None
    if not c or not (c["pool_managed"] or recovering) or not claims.can_act_on_claim(conn, actor, c)[0]:
        raise HTTPException(403, "Use your managed checkout")
    if c["assignment_version"] != body.assignment_version or c["branch"] != body.branch:
        raise HTTPException(409, "Checkout changed. Refresh your assignment.")
    last = conn.execute("SELECT * FROM checkout_locations WHERE claim_id=?", (body.claim_id,)).fetchone()
    if last and last["returned_at"] and body.stopped and body.revision == last["revision"]:
        return dict(returned=True, revision=last["revision"])
    if c["state"] != "active":
        raise HTTPException(409, "Checkout is no longer active")
    session_limits.authorize(conn, game, actor.api_key_id, c["work_order"], bound=c["production_lease_id"])
    now = db.utc_now()
    old = recovery(conn, game, c["work_order"])
    if old and not restored(conn, c) and (body.dirty or body.revision != old["revision"] or not body.remote_verified):
        raise HTTPException(409, "Restore and verify the exact saved revision before resuming")
    if recovering:
        recover_worker(conn, actor, c, body)
    reason = ""
    if body.stopped:
        latest = conn.execute("""SELECT revision FROM production_worker_runs WHERE claim_id=?
            AND revision<>'' ORDER BY last_progress_at DESC,id DESC LIMIT 1""", (c["id"],)).fetchone()
        if latest and latest[0] != body.revision:
            reason = "Resolve the worker checkpoint mismatch before returning"
        elif not policy(conn, game)["enabled"]:
            reason = "Automatic return disabled"
        elif body.dirty or not body.remote_verified:
            reason = "Local changes or unverified remote"
        elif c["submitted_review"] or conn.execute("""SELECT 1 FROM open_direction_reviews WHERE project_slug=? AND work_order=?
                UNION ALL SELECT 1 FROM merge_locks WHERE claim_id=?
                UNION ALL SELECT 1 FROM deliveries WHERE claim_id=? AND execution=1
                    AND state IN ('received','working','stopping')
                UNION ALL SELECT 1 FROM production_worker_runs WHERE project_slug=? AND wo=?
                AND state IN ('running','checkpointed')""",
                (game, c["work_order"], c["id"], c["id"], game, c["work_order"])).fetchone():
            reason = "Verify worker shutdown and resolve the current review or integration"
    if recovering and reason:
        # Roll back the interruption and enrollment as well as the failed return.
        raise HTTPException(409, reason)
    returned = body.stopped and not reason
    conn.execute("""INSERT OR REPLACE INTO checkout_locations VALUES (?,?,?,?,?,?,?,?,?,?)""",
                 (c["id"], c["assignment_version"], body.machine, body.worktree, body.branch,
                  body.revision, body.dirty, body.remote_verified, now, now if returned else None))
    if body.remote_verified:
        conn.execute("INSERT OR REPLACE INTO checkout_verified_tips VALUES (?,?,?,?)",
                     (c["id"], c["assignment_version"], body.revision, now))
    if returned:
        conn.execute("UPDATE claims SET state='released',closed_at=?,closed_by_user_id=? WHERE id=?",
                     (now, actor.user_id, c["id"]))
        production.record_event(conn, game, "workspace_returned", c["work_order"],
                                {"claim_id": c["id"], "revision": body.revision}, actor)
    return dict(returned=returned, revision=body.revision, hold=reason)


def restored(conn, claim):
    return bool(conn.execute("""SELECT 1 FROM checkout_locations WHERE claim_id=? AND assignment_version=?
        AND branch=? AND returned_at IS NULL""", (claim["id"], claim["assignment_version"], claim["branch"])).fetchone())


def unstarted(conn, claim):
    """The holder must separately confirm no local edits or worktree exist."""
    return (claim["state"] == "active" and not claim["assignment_version"]
            and not claim["submitted_review"] and not claim["pr_url"]
            and not recovery(conn, claim["project_slug"], claim["work_order"])
            and not conn.execute("""SELECT 1 FROM checkout_expiry_holds WHERE claim_id=:id
                UNION ALL SELECT 1 FROM checkout_locations WHERE claim_id=:id
                UNION ALL SELECT 1 FROM production_worker_runs WHERE claim_id=:id
                UNION ALL SELECT 1 FROM deliveries WHERE claim_id=:id AND execution=1
                UNION ALL SELECT 1 FROM department_results WHERE claim_id=:id""", {"id": claim["id"]}).fetchone())


def require_current(conn, game, claim_id, *, preparing=False):
    """Hold paths separately from write authority. Never restart from a timer."""
    claim = conn.execute("SELECT * FROM claims WHERE project_slug=? AND id=? AND pool_managed=1",
                         (game, claim_id)).fetchone()
    if not claim:
        return
    if claim["state"] not in ("active", "in_review"):
        raise HTTPException(409, "Checkout ended. Refresh the shared pool.")
    if recovery(conn, game, claim["work_order"]) and not restored(conn, claim):
        if preparing:
            return
        raise HTTPException(409, "Restore the saved revision with prepare_worktree before starting")
    pool = inspect_pool(conn, game, db.parse_utc(db.utc_now()))
    if pool["enabled"] and any(i["claim_id"] == claim_id and i["state"] in ("returned","return_due","held")
                               for i in pool["items"]):
        raise HTTPException(409, "Checkout paused for recovery. Verify shutdown and the saved revision.")
