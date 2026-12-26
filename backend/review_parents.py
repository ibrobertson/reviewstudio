"""Keep review rounds on real project orders, including older upload clients."""
import re

from fastapi import HTTPException

import claims
import db


def intent(title):
    cleaned = re.sub(r"(?i)\bround[ _-]*\d+[a-z]?\b", "", title)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ,:—-()")
    return (cleaned or title.strip() or "Review creative direction")[:200]


def create(conn, project, title, dept, wo=None, *, source="review"):
    """Reserve an identity without assigning work, approving it or queuing a new run."""
    origin = "numbered" if wo else "auto"
    if not wo:
        wo, _ = claims.mint_next_wo(conn, project)
    conn.execute("""INSERT INTO production_orders
        (project_slug,wo,title,dept,stage,review_origin,next_actor,next_step,updated_at,updated_by)
        VALUES (?,?,?,?,'proposed',?,'none','See the linked review history.',?,?)""",
        (project, wo, title, dept, origin, db.utc_now(), source))
    return wo


def require(conn, project, value):
    wo = claims.normalize_wo(value)
    if not claims.WO_NUM_RE.fullmatch(value.strip()) or not conn.execute(
            "SELECT 1 FROM production_orders WHERE project_slug=? AND wo=?", (project, wo)).fetchone():
        raise HTTPException(422, "Choose an existing work order in this game. A review cannot be detached.")
    return wo


def discussion_parent(conn, project, thread, *, historical=False):
    """Resolve under the upload lock. Only legacy imports isolate old unnumbered rounds."""
    if not thread:
        return ""
    parents = conn.execute("""SELECT DISTINCT p.wo FROM reviews r JOIN production_orders p
        ON p.project_slug=r.project_slug AND p.wo=r.work_order
        WHERE r.project_slug=? AND (r.thread_key=? OR
            (r.study_json IS NOT NULL AND r.thread_key='direction/' || r.work_order || '/' || ?))
        AND (?=0 OR p.review_origin='auto') LIMIT 2""", (project, thread, thread, historical)).fetchall()
    if len(parents) > 1:
        raise HTTPException(409, "Several orders use this discussion. Supply the work order number.")
    return parents[0][0] if parents else ""


def ensure_order(conn, project, value, title, dept):
    if claims.WO_NUM_RE.fullmatch(value.strip()):
        wo = claims.normalize_wo(value)
        if conn.execute("SELECT 1 FROM production_orders WHERE project_slug=? AND wo=?", (project, wo)).fetchone():
            return wo
        # Older clients can reserve a number or publish a Git board before importing its orders.
        import json
        import production
        board = conn.execute("SELECT board_json FROM projects WHERE slug=?", (project,)).fetchone()
        row = production._board_orders(json.loads(board[0] or "{}")).get(wo, {})
        return create(conn, project, row.get("title") or intent(title), row.get("dept") or dept, wo)
    return create(conn, project, intent(title), dept)


def missing(conn):
    return conn.execute("""SELECT r.project_slug,r.id,r.work_order,r.thread_key,r.title,r.dept
        FROM reviews r LEFT JOIN production_orders p
        ON p.project_slug=r.project_slug AND p.wo=r.work_order
        WHERE p.wo IS NULL OR r.work_order='' ORDER BY r.project_slug,r.created_at,r.id""").fetchall()


def link(conn, row, wo):
    if conn.execute("""UPDATE reviews SET work_order=? WHERE project_slug=? AND id=? AND work_order=?""",
                    (wo, row["project_slug"], row["id"], row["work_order"])).rowcount != 1:
        raise RuntimeError("Review changed during the migration")


def install(conn):
    db._ensure_column(conn, "production_orders", "review_origin", "TEXT NOT NULL DEFAULT ''")
    # Use execute, not executescript, to keep the backfill and constraints atomic.
    rows = missing(conn)
    # Only the migration may give a referenced orphan its first parent. The
    # normal move guard is restored before commit, or by SQLite on rollback.
    if rows:
        if not conn.in_transaction:
            raise RuntimeError("Parent migration requires a write transaction")
        guard = conn.execute("SELECT sql FROM sqlite_master WHERE type='trigger' AND name='state_review_move'").fetchone()
        if guard:
            conn.execute("DROP TRIGGER state_review_move")
    for row in rows:
        refs = conn.execute("""SELECT id,work_order FROM claims WHERE project_slug=?
            AND (state IN ('active','in_review') OR verified_main!='') AND
            (submitted_review=? OR (target_type='review' AND target_id=?) OR
            (target_type='ticket' AND target_id IN (SELECT id FROM tickets WHERE project_slug=? AND review_id=?)))""",
            (row["project_slug"], row["id"], row["id"], row["project_slug"], row["id"])).fetchall()
        ids = {claims.normalize_wo(r["work_order"]) for r in [row, *refs]
               if claims.WO_NUM_RE.fullmatch(r["work_order"].strip())}
        if len(ids) > 1:
            raise RuntimeError(f"Conflicting work orders for review {row['id']}: {sorted(ids)}")
        value = next(iter(ids), row["work_order"])
        if not claims.WO_NUM_RE.fullmatch(value.strip()):
            value = discussion_parent(conn, row["project_slug"], row["thread_key"], historical=True)
        parent = ensure_order(conn, row["project_slug"], value, row["title"], row["dept"])
        link(conn, row, parent)
        for ref in refs:
            if ref["work_order"] != parent:
                conn.execute("UPDATE claims SET work_order=? WHERE id=?", (parent, ref["id"]))
    if rows and guard:
        conn.execute(guard[0])
    for event, name in (("INSERT", "insert"), ("UPDATE OF project_slug,work_order", "move")):
        conn.execute(f"""CREATE TRIGGER IF NOT EXISTS review_parent_{name} AFTER {event} ON reviews
            WHEN trim(NEW.work_order)='' OR NOT EXISTS (SELECT 1 FROM production_orders
                WHERE project_slug=NEW.project_slug AND wo=NEW.work_order)
            BEGIN SELECT RAISE(ABORT,'STATE_REVIEW_PARENT_REQUIRED'); END""")
    for event, name, changed in (("DELETE", "delete", "1"),
            ("UPDATE OF project_slug,wo", "rename", "(NEW.project_slug<>OLD.project_slug OR NEW.wo<>OLD.wo)")):
        conn.execute(f"""CREATE TRIGGER IF NOT EXISTS review_parent_{name} BEFORE {event} ON production_orders
            WHEN {changed} AND EXISTS(SELECT 1 FROM projects WHERE slug=OLD.project_slug)
            AND EXISTS(SELECT 1 FROM reviews WHERE project_slug=OLD.project_slug AND work_order=OLD.wo)
            BEGIN SELECT RAISE(ABORT,'STATE_ORDER_HAS_REVIEWS'); END""")
