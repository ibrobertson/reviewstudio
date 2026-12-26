"""Review currency is local to one game, work order and discussion."""
import claims
from db import utc_now


def scope(row):
    # An unnumbered discussion stays independent of numbered follow-up orders.
    return claims.normalize_wo(row["work_order"]), row["thread_key"] or row["id"]


def current_rounds(conn, game):
    """Map each round to its current sibling, or None if all are superseded.

    Resolve before filtering by viewer so a hidden newer review cannot promote an
    older one. Never expose a sibling ID without checking its visibility.
    """
    latest, groups = {}, {}
    for row in conn.execute("""SELECT id,work_order,thread_key,status FROM reviews WHERE project_slug=?
                               ORDER BY created_at DESC,rowid DESC""", (game,)):
        key = scope(row)
        groups[row["id"]] = key
        if row["status"] != "superseded":
            latest.setdefault(key, row["id"])
    # An explicit replacement retires this head without promoting an older round.
    for row in conn.execute("SELECT source_id FROM review_replacements WHERE project_slug=?", (game,)):
        key = groups.get(row[0])
        if key is not None and latest.get(key) == row[0]:
            del latest[key]
    return {rid: latest.get(key) for rid, key in groups.items()}


def supersede_previous(conn, game, wo, thread, now):
    rows = conn.execute("""SELECT id,work_order,thread_key FROM reviews
        WHERE project_slug=? AND thread_key=? AND status IN ('needs_review','changes_requested')""",
        (game, thread)).fetchall()
    key = claims.normalize_wo(wo), thread
    superseded = [row["id"] for row in rows if scope(row) == key]
    conn.executemany("UPDATE reviews SET status='superseded',updated_at=? WHERE project_slug=? AND id=?",
                     [(now, game, rid) for rid in superseded])
    conn.executemany("DELETE FROM review_requests WHERE review_id=?", [(rid,) for rid in superseded])


def next_action(review, decision, *, current, replaced, route, checked_out, entry, verified, blocked, queued):
    """Advice only. Never acknowledge feedback or grant checkout or merge authority."""
    if route == "unassigned":
        return "assign", "Choose an eligible producer for this feedback."
    if replaced:
        return "check_replacement", "Check the owner’s replacement link and record how this feedback was handled."
    if not current:
        return "check_history", "Compare with the current round before acting on this earlier feedback."
    if verified:
        return "record_outcome", "Merge verified on main. Record the feedback outcome."
    if decision == "pow_wow" or (review["status"] == "pow_wow" and decision != "advisory"):
        return "discuss", "Arrange the requested discussion before revising or integrating."
    if blocked:
        return "wait", "Resolve the outstanding work order dependencies first."
    if decision == "changes_requested":
        if not checked_out:
            return "checkout_revision", "Check out the work before assigning revisions."
        return "revise", "Route the requested changes to the department and submit a new round."
    if decision != "approved":
        return "review_feedback", "Review the feedback and record how it will be handled."
    if review["status"] != "approved":
        return "investigate", "Check the latest decision before acting on this approval."
    if not review["commit_sha"]:
        return "record_approval", "Record this approval. There is no reviewed commit to merge."
    if not checked_out:
        return "reconcile", "No active checkout. Check whether the approved commit is on GitHub main."
    if not entry or entry["item"]["review_id"] != review["id"]:
        return "check_submission", "Confirm the reviewed commit belongs to this checkout before integration."
    if entry["reasons"]:
        return "resolve_hold", entry["reasons"][0]
    if queued:
        return "merge_queue", "In Merge Queue. The integrating producer verifies the approved commit on main."
    return "investigate", "Check integration eligibility with the project lead."


def replacement_options(conn, review, *, current=None):
    """The owner may link only a newer, current round of a different WO in this discussion."""
    game, rid = review["project_slug"], review["id"]
    wo = claims.normalize_wo(review["work_order"])
    result = {"target": None, "choices": []}
    if not review["thread_key"] or not claims.WO_NUM_RE.fullmatch(wo):
        return result
    existing = conn.execute("SELECT target_id FROM review_replacements WHERE project_slug=? AND source_id=?",
                            (game, rid)).fetchone()
    if existing:
        result["target"] = existing[0]
        return result
    heads = current_rounds(conn, game) if current is None else current
    if heads.get(rid) != rid or claims.active_claim_for_review(conn, review, as_of=utc_now()):
        return result
    if conn.execute("""SELECT 1 FROM production_orders WHERE project_slug=? AND wo=? AND stage='done'
        UNION ALL SELECT 1 FROM claims WHERE project_slug=? AND submitted_review=? AND state='completed'
        UNION ALL SELECT 1 FROM review_replacements WHERE target_id=?""", (game, wo, game, rid, rid)).fetchone():
        return result
    for r in conn.execute("""SELECT id,work_order FROM reviews WHERE project_slug=? AND thread_key=?
            AND NOT EXISTS (SELECT 1 FROM production_orders p WHERE p.project_slug=reviews.project_slug
                AND p.wo=reviews.work_order AND p.review_origin='auto')
            AND (created_at,rowid)>(SELECT created_at,rowid FROM reviews WHERE id=?)""",
            (game, review["thread_key"], rid)):
        other = claims.normalize_wo(r["work_order"])
        if other != wo and claims.WO_NUM_RE.fullmatch(other) and heads.get(r["id"]) == r["id"]:
            result["choices"].append(r["id"])
    return result
