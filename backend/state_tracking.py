"""Committed workflow transitions. SQLite owns the journal, even for offline writers."""
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
import sqlite3

from fastapi import HTTPException


request_state = ContextVar("state_request", default=None)


class StateConflict(HTTPException):
    def __init__(self, code, message="This change conflicts with the stored state. Refresh and check State history."):
        self.diagnostic_code = code
        super().__init__(409, f"{code} · {message}")


def attach_origin(conn):
    """Optional connection-local attribution. Permanent triggers need no Python functions."""
    state = request_state.get()
    if state is None or not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='state_origin'").fetchone():
        return
    conn.create_function("rs_trace", 0, lambda: state.trace_id)
    conn.create_function("rs_user", 0, lambda: getattr(state, "user_id", None))
    conn.create_function("rs_key", 0, lambda: getattr(state, "key_id", None))
    conn.execute("""CREATE TEMP TRIGGER rs_origin AFTER INSERT ON main.state_history
        BEGIN
          INSERT INTO state_origin VALUES(NEW.seq, rs_trace(), rs_user(), rs_key());
        END""")


@dataclass(frozen=True)
class Stream:
    table: str
    key: str
    value: str
    allowed: tuple = ()
    wo: str = "NULL"
    version: str = "NULL"
    game: str = "@.project_slug"
    # Append-only streams use the previous revision as the before value.
    revisions: bool = False
    more: tuple = ()


def streams():
    from production import DISPOSITIONS, STAGES
    from serializers import VALID_REVIEW_STATUSES
    review_project = "(SELECT project_slug FROM reviews WHERE id=@.review_id)"
    review_wo = "(SELECT work_order FROM reviews WHERE id=@.review_id)"
    return (
        Stream("department_requests", "@.id", "@.state", ("open", "escalated", "resolved", "cancelled"),
               "@.wo", "@.version"),
        Stream("production_orders", "@.wo", "@.stage", ("", *STAGES), "@.wo", "@.version",
               more=("review_id", "import_version", "ops_version")),
        Stream("claims", "@.id", "@.state", ("active", "in_review", "released", "completed", "expired"),
               "@.work_order", "@.assignment_version", more=("submitted_review", "claimed_by_key_id", "claimed_by_user_id")),
        Stream("roadmap_revisions", "@.item_id||' / '||@.milestone_id", "@.state",
               ("proposed", "confirmed", "retired"), version="@.revision", revisions=True),
        Stream("roadmap_priorities", "'priority'", "coalesce(@.current_milestone,'unset')",
               version="@.revision", revisions=True),
        Stream("roadmap_feature_orders", "@.feature_id||' / '||@.milestone_id||' / '||@.wo", "@.state",
               ("proposed", "confirmed", "removed"), "@.wo", "@.version"),
        Stream("roadmap_dependencies", "@.waiting_wo||' / '||@.prerequisite_wo", "@.state",
               ("proposed", "confirmed", "resolved", "removed"), "@.waiting_wo", "@.version"),
        Stream("studio_decisions", """coalesce(@.item_id||' / '||@.milestone_id,'document '||@.document_id)
               ||' r'||@.revision""", "@.decision", ("accepted", "changes_requested", "reopened"),
               version="@.version", revisions=True),
        Stream("studio_document_revisions", "@.document_id", "'published'", version="@.revision", revisions=True),
        # Backlog status and imported Git labels are free text. Keep their prose out of the journal.
        Stream("backlog_revisions", "@.item_id", "'recorded'", version="@.revision", revisions=True),
        Stream("reviews", "@.id", "@.status", tuple(sorted(VALID_REVIEW_STATUSES)), "@.work_order"),
        Stream("review_replacements", "@.source_id", "@.target_id"),
        Stream("feedback_entries", "@.id", "@.decision",
               ("advisory", "answered", "approved", "changes_requested", "pow_wow"),
               review_wo, game=review_project),
        Stream("decisions", "@.id", "@.status", ("pending", "answered", "resolved", "pow_wow")),
        Stream("tickets", "@.id", "@.status", ("inbox", "collected", "filed")),
        Stream("production_dispositions", "@.feedback_id", "@.disposition", DISPOSITIONS, "@.wo"),
        Stream("production_worker_runs", "@.id", "@.state",
               ("running", "checkpointed", "interrupted", "submitted", "done", "abandoned"), "@.wo", "@.version"),
        Stream("department_results", "@.id", "@.status", ("done", "partial", "blocked"), "@.wo"),
        Stream("production_conflicts", "@.id", "CASE WHEN @.resolved_at IS NULL THEN 'open' ELSE 'resolved' END",
               wo="@.wo"),
        Stream("production_settings", "'status owner'", "@.status_owner", ("git", "reviewstudio")),
        Stream("production_session_requests", "@.id", "@.state", ("pending", "approved", "declined")),
        Stream("production_grants", "@.id", "@.state", ("approved", "consumed", "expired", "revoked")),
        Stream("production_leases", "@.id", "@.state", ("active", "ended", "revoked")),
        Stream("merge_locks", "@.claim_id", "'locked'", wo="(SELECT work_order FROM claims WHERE id=@.claim_id)"),
        Stream("listeners", "@.key_id", "@.mode", ("manual", "notify", "automatic"), game="@.game"),
        Stream("deliveries", "@.id", "@.state",
               ("queued", "received", "working", "failed", "submitted", "notified", "stopping", "cancelled"),
               game="@.game", wo="(SELECT work_order FROM claims WHERE id=@.claim_id)"),
    )


def sql_list(values):
    return "(" + ",".join("'" + s.replace("'", "''") + "'" for s in values) + ")"


def install_stream(conn, s, seed):
    # Only static expressions in streams() are interpolated. No dynamic input from the request.
    table = s.table
    columns = "project_slug,stream,entity,wo,version,previous,value,action"
    fields = f"{s.game},'{table}',{s.key},{s.wo},{s.version}"
    if seed:
        conn.execute(f"""INSERT INTO state_history({columns})
            SELECT {fields},NULL,{s.value},'baseline' FROM {table} AS src
            WHERE EXISTS(SELECT 1 FROM projects WHERE slug={s.game}) ORDER BY src.rowid""".replace("@.", "src."))
    for op in ("INSERT", "UPDATE", "DELETE"):
        row = "OLD" if op == "DELETE" else "NEW"
        new = s.value.replace("@.", "NEW.") if op != "DELETE" else "NULL"
        old = s.value.replace("@.", "OLD.") if op != "INSERT" else "NULL"
        game = s.game.replace("@.", row + ".")
        entity = s.key.replace("@.", row + ".")
        if op == "INSERT" and s.revisions:
            old = f"""(SELECT value FROM state_history WHERE project_slug={game} AND stream='{table}'
                      AND entity={entity} ORDER BY seq DESC LIMIT 1)"""
        condition = f"EXISTS (SELECT 1 FROM projects WHERE slug={game})"
        if op == "UPDATE":
            watched = [s.value, s.wo, s.version, s.key, *("@."+column for column in s.more)]
            changed = " OR ".join(f"({field.replace('@.', 'NEW.')}) IS NOT ({field.replace('@.', 'OLD.')})"
                                  for field in watched if field != "NULL")
            condition += f" AND ({changed})"
        guard = ""
        if s.allowed and op != "DELETE":
            guard = f"""SELECT RAISE(ABORT,'STATE_{table.upper()}_INVALID')
                WHERE ({new}) IS NULL OR ({new}) NOT IN {sql_list(s.allowed)};"""
        conn.execute(f"""CREATE TRIGGER IF NOT EXISTS track_{table}_{op} AFTER {op} ON {table}
             WHEN {condition}
             BEGIN
                {guard}
                INSERT INTO state_history({columns})
                VALUES({fields.replace('@.', row+'.')},{old},{new},'{op.lower()}');
             END""")


def install(conn):
    """Run under init_db's migration transaction. Never fabricate historical timestamps."""
    if not conn.in_transaction:
        raise RuntimeError("State tracking requires a migration transaction")
    seed = not conn.execute("SELECT 1 FROM sqlite_master WHERE name='state_history'").fetchone()
    sql = ""
    for line in Path(__file__).with_name("state_rules.sql").read_text().splitlines(True):
        sql += line
        if sqlite3.complete_statement(sql):
            conn.execute(sql)
            sql = ""
    if sql.strip():
        raise RuntimeError("Incomplete state rule")
    for spec in streams():
        install_stream(conn, spec, seed)
    # Reconcile only the latest official reply to an open discussion. Retain the original
    # choice and let the history trigger record the correction in this same transaction.
    conn.execute("""UPDATE feedback_entries SET submitted_decision=decision, decision='pow_wow'
        WHERE id IN (SELECT i.id FROM state_pow_wow_issues i JOIN reviews r ON r.id=i.review_id
            WHERE r.status='pow_wow' AND NOT EXISTS (SELECT 1 FROM feedback_entries newer
                WHERE newer.review_id=i.review_id AND newer.advisory=0 AND newer.id>i.id))""")


def audit(conn, project):
    """Report existing contradictions on demand, without changing user decisions or checkouts."""
    import production
    found = []
    for spec in streams():
        if not spec.allowed:
            continue
        sql = f"""SELECT {spec.key}, {spec.wo} FROM {spec.table} AS src WHERE {spec.game}=?
            AND (({spec.value}) IS NULL OR ({spec.value}) NOT IN {sql_list(spec.allowed)})"""
        for entity, wo in conn.execute(sql.replace("@.", "src."), (project,)):
            found.append(dict(stream=spec.table, entity=str(entity), wo=wo,
                              code="STATE_"+spec.table.upper()+"_INVALID"))
    for wo, in conn.execute("SELECT wo FROM state_integration_issues WHERE project_slug=?", (project,)):
        found.append(dict(stream="production_orders", entity=wo, wo=wo, code="STATE_APPROVAL_REQUIRED"))
    import workflow
    for wo, code in workflow.order_scan(production.order_states(conn, project).values()):
        if code:
            found.append(dict(stream="production_orders", entity=wo, wo=wo, code=code))
    states = workflow.checkout_states(conn, project)
    for cid, wo in conn.execute("SELECT id,work_order FROM claims WHERE project_slug=?", (project,)):
        code = states.get(cid, {}).get("error_code")
        if code:
            found.append(dict(stream="claims", entity=str(cid), wo=wo, code=code))
    for target, milestone in conn.execute("""SELECT f.item_id,f.milestone_id FROM roadmap_current f
            WHERE f.project_slug=? AND f.kind='feature' AND f.state='confirmed' AND NOT EXISTS (
              SELECT 1 FROM roadmap_current m WHERE m.project_slug=f.project_slug AND m.item_id=f.milestone_id
              AND m.kind='milestone' AND m.state='confirmed')""", (project,)):
        found.append(dict(stream="roadmap_revisions", entity=f"{target} / {milestone}", wo=None,
                          code="STATE_PARENT_UNCONFIRMED"))
    for wo, in conn.execute("""SELECT wo FROM production_orders p WHERE project_slug=? AND
            (p.ops_version>p.version OR p.import_version>p.version OR p.version<1)""", (project,)):
        found.append(dict(stream="production_orders", entity=wo, wo=wo, code="STATE_ORDER_VERSION"))
    return found


def history(conn, project, stream, q, before, limit, baseline):
    names = [s.table for s in streams()]
    if stream and stream not in names:
        raise HTTPException(422, "Unknown state history category")
    clauses, params = ["h.project_slug=?"], [project]
    if not baseline:
        clauses.append("action<>'baseline'")
    if stream:
        clauses.append("stream=?")
        params.append(stream)
    if before:
        clauses.append("h.seq<?")
        params.append(before)
    if q.strip():
        clauses.append("""instr(lower(entity||' '||coalesce(wo,'')||' '||coalesce(previous,'')||' '||
            coalesce(value,'')||' '||coalesce(trace_id,'')),lower(?))>0""")
        params.append(q.strip()[:128])
    limit = max(1, min(limit, 150))
    rows = conn.execute("""SELECT h.*,o.trace_id,o.user_id,o.key_id FROM state_history h
        LEFT JOIN state_origin o USING(seq) WHERE """+" AND ".join(clauses)+" ORDER BY h.seq DESC LIMIT ?",
        [*params, limit+1]).fetchall()
    return dict(items=[dict(row) for row in rows[:limit]], streams=names, issues=audit(conn, project),
                next=rows[limit-1]["seq"] if len(rows)>limit else None)
