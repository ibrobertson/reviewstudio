"""Shared checks for work order delivery, the merge queue and human handoffs.

Readiness is derived from current records. Only the evidence used for a
published round is pinned. Reading this module never advances a WO.
"""
import json

from fastapi import HTTPException

import claims
import review_flow
import db
import producer_brief


def managed(conn, game, wo):
    if not wo:
        return False
    import production
    if conn.execute("SELECT 1 FROM native_work_orders WHERE project_slug=? AND wo=?", (game, wo)).fetchone():
        return True
    return production.status_owner(conn, game) == "reviewstudio" and bool(conn.execute(
        "SELECT 1 FROM production_orders WHERE project_slug=? AND wo=?", (game, wo)).fetchone())


def handoff(conn, claim_id):
    """The human confirms exactly the set of unfinished worker versions they saw."""
    if conn.execute("SELECT 1 FROM merge_locks WHERE claim_id=?", (claim_id,)).fetchone():
        return {"state": "locked", "workers": []}
    workers = [dict(row) for row in conn.execute("""SELECT w.id,w.version,w.role,w.last_progress_at
        FROM production_worker_runs w JOIN claims c ON c.id=w.claim_id AND c.project_slug=w.project_slug
        AND c.claimed_by_user_id=w.created_by_user_id AND c.claimed_by_key_id IS w.created_by_key_id
        AND c.assignment_version=w.assignment_version
        WHERE c.id=? AND w.state IN ('running','checkpointed') ORDER BY w.id""", (claim_id,))]
    return {"state": "confirm_stopped" if workers else "ready", "workers": workers}


def confirm_handoff(conn, actor, claim, stopped):
    import production
    info = handoff(conn, claim["id"])
    expected = {str(w["id"]): w["version"] for w in info["workers"]}
    if info["state"] == "locked":
        raise HTTPException(409, "Finish integration before transferring this checkout")
    if expected != stopped or (expected and actor.kind == "agent"):
        raise HTTPException(409, "Unfinished worker runs. Record an interruption or confirm they stopped in Checkouts.")
    for run_id, version in expected.items():
        conn.execute("""UPDATE production_worker_runs SET state='interrupted',version=version+1,
            interruption='Human confirmed worker stopped for handoff',updated_at=? WHERE id=? AND version=?""",
            (db.utc_now(), run_id, version))
    if expected:
        production.record_event(conn, claim["project_slug"], "workers_stopped_for_transfer", claim["work_order"],
                                {"claim_id": claim["id"], "workers": expected}, actor)


def _scope(targets, docs):
    # Changing priority, a lease or a review decision must not invalidate the reviewed content.
    return {"targets": sorted([[t["milestone_id"], t["feature_id"], t["revision"]] for t in targets]),
            "documents": producer_brief.edition_map(docs)}


def review(conn, package):
    """Commit-backed delivery. A question or progress round never qualifies for integration."""
    order, claim = package["order"], package["checkout"]
    game = package["project"]
    if not order or not managed(conn, game, order["wo"]):
        return {"state": "unmanaged", "reasons": [], "result_ids": []}
    if claim["state"] == "in_review":
        return {"state": "submitted", "reasons": [], "result_ids": []}
    reasons = []
    if package["waits_for"]:
        reasons.append("Waiting for " + ", ".join(package["waits_for"]))
    if not claim["branch"] or not claim["paths"]:
        reasons.append("Reserve the delivery branch and changed paths.")
    if any(f["round_live"] for f in package["pending_feedback"]):
        reasons.append("Route current feedback before delivery.")
    waiting_study = next((r["id"] for r in package["reviews"]
                          if r.get("is_study") and r.get("round_live", True) and r["status"] in ("needs_review", "pow_wow")), None)
    if waiting_study:
        reasons.append("Resolve the open study before delivery.")
    if handoff(conn, claim["id"])["workers"]:
        reasons.append("Finish the active worker runs.")
    if order["stage"] in ("blocked", "done"):
        reasons.append("The work order is " + order["stage"] + ".")
    # Advice stays in the discussion history. Only mandatory reviews join the
    # delivery evidence, and a new pass retires results from the earlier pass.
    rows = conn.execute("""SELECT d.id,d.role,d.record_json,l.request_id FROM department_results d
        LEFT JOIN department_worker_links l ON l.worker_run_id=d.worker_run_id
        LEFT JOIN department_requests r ON r.id=l.request_id
        WHERE d.project_slug=? AND d.wo=? AND d.claim_id=?
        AND (d.assignment_revision=? OR json_extract(d.record_json,'$.evidence_revision')=?)
        AND d.producer_user_id=? AND d.producer_key_id=?
        AND (l.request_id IS NULL OR (r.kind='review' AND r.required=1 AND r.state!='cancelled'
            AND NOT EXISTS (SELECT 1 FROM department_messages m WHERE m.request_id=r.id
                AND m.version>l.request_version AND m.action IN ('reopen','return'))))
        ORDER BY d.id DESC""",
        (game, order["wo"], claim["id"], package["assignment_revision"], package.get("evidence_revision"),
         claim["claimed_by_user_id"], claim["claimed_by_key_id"]))
    latest = {}
    for row in rows:
        # Two questions to the same specialist have independent evidence and corrections.
        slot = row["role"] if not row["request_id"] else f"{row['role']} (request #{row['request_id']})"
        if slot not in latest:
            latest[slot] = dict(json.loads(row["record_json"]), id=row["id"])
    roles = [package["role"]] if package["role"] else package["department_roles"]
    eligible = [r for role, r in latest.items() if role in roles and role != "code-reviewer"]
    primary = next((r for r in eligible if r["changed_paths"]), eligible[0] if eligible else None)
    editor = latest.get("review-editor")
    commit = primary["revision"].lower() if primary else ""
    import department_exchange
    reasons.extend(department_exchange.holds(conn, game, order["wo"], commit))
    if not primary:
        reasons.append("Submit the department result for the current assignment.")
    elif not commit or not primary["changed_paths"]:
        reasons.append("Report the full commit and changed files.")
    for role, result in latest.items():
        if result["status"] != "done" or result["gaps"]:
            gaps = result["gaps"] or [result["status"]]
            reasons.append(f"{role} · {gaps[0]}" + (f" (+{len(gaps)-1})" if len(gaps) > 1 else ""))
        if result["remaining_risks"]:
            reasons.append(f"{role} · resolve outstanding risks.")
        if commit and result["revision"].lower() != commit:
            reasons.append(f"{role} · check the current commit.")
    reviewed_ids = sorted(r["id"] for role, r in latest.items() if role != "review-editor")
    before_editor = max(reviewed_ids, default=0)
    needs_editor = (not editor or editor["id"] < before_editor or editor.get("editor_decision") != "READY"
                    or not set(reviewed_ids).issubset(editor.get("reviewed_result_ids", [])))
    if needs_editor:
        reasons.append("Get review-editor clearance for the latest results.")
    state = "ready" if not reasons else "needs_editor" if needs_editor and len(reasons) == 1 else "blocked"
    # A director question has a different purpose from the Git delivery checked above.
    question = ({"state": "waiting", "review_id": waiting_study, "next_step": "Continue independent work."}
                if waiting_study else creative_question(conn, package, latest, needs_editor))
    return {"state": state, "reasons": reasons, "revision": commit, "creative_question": question,
            "reviewed_result_ids": reviewed_ids, "result_ids": sorted(r["id"] for r in latest.values())}


def creative_question(conn, package, latest, needs_editor):
    """Allow a scoped study with current clearance while implementation remains blocked."""
    import department_exchange
    game, order, claim = package["project"], package["order"], package["checkout"]
    editor = latest.get("review-editor")
    if needs_editor or not editor:
        return {"state": "needs_editor", "next_step": "Obtain independent clearance for the question."}
    revision = editor["revision"].lower()
    reasons = department_exchange.holds(conn, game, order["wo"], revision)
    if not revision or not editor["reviewed_result_ids"]:
        reasons.append("Verify the study revision and its supporting results.")
    if claim["state"] != "active" or order["stage"] == "done" or package["edit_holds"]:
        reasons.append("Recheck assignment holds before publishing a question.")
    if any(f["round_live"] for f in package["pending_feedback"]) or any(
            r.get("round_live", True) and r["status"] == "needs_review" for r in package["reviews"]):
        reasons.append("Handle the existing round first.")
    if handoff(conn, claim["id"])["state"] != "ready":
        reasons.append("Finish the worker or integration first.")
    media = []
    for role, result in latest.items():
        ids = []
        if result["id"] in editor["reviewed_result_ids"] and result.get("storage_key"):
            folder = db.UPLOADS_DIR / game / ".department-results" / result["storage_key"]
            ids = [e["id"] for e in result["evidence"] if e["kind"] in ("screenshot", "video")
                   and e.get("sha256") and (folder / e["id"]).is_file()]
            if ids:
                media.append(dict(result_id=result["id"], evidence_ids=ids))
        # A visual-only return can precede gameplay checks. No changed files,
        # failed checks or incomplete specialist reviews qualify for this exception.
        visual_only = (ids and result["status"] == "partial" and not result["changed_paths"]
                       and not result.get("department_request_id") and result.get("study_only"))
        if result["revision"].lower() != revision or (
                not visual_only and (result["status"] != "done" or result["gaps"])):
            reasons.append(f"Recheck {role} against the study revision.")
        if result.get("department_request_id") and result["remaining_risks"]:
            reasons.append(f"Resolve the specialist concerns for {role}.")
    if not media:
        reasons.append("Provide editor-reviewed screenshots or video for this study.")
    if reasons:
        return {"state": "blocked", "reasons": reasons, "next_step": reasons[0]}
    return {"state": "ready", "editor_result_id": editor["id"], "revision": revision,
            "media": media, "limitations": editor["remaining_risks"],
            "next_step": "Use ask_creative_question with the cleared study media. Keep the current WO stage and delivery checks."}


def before_publish(conn, actor, game, wo, thread, title, dept, branch, commit):
    """Run before inserting or superseding a round, under BEGIN IMMEDIATE."""
    if not commit:
        return None
    import assignments
    wo = claims.normalize_wo(wo)
    holder = claims.active_claim_for_review(conn, dict(project_slug=game, work_order=wo, id="", thread_key=thread))
    held_wo = holder["work_order"] if holder else ""
    if not managed(conn, game, wo) and not managed(conn, game, held_wo):
        return None
    if not holder or held_wo != wo or holder["state"] != "active":
        raise HTTPException(409, "Use the active work order checkout to submit a delivery")
    if actor.kind != "agent" or not actor.api_key_id:
        raise HTTPException(403, "Publish the delivery using the checkout's producer key")
    package = assignments.build(conn, actor, game, holder["id"], False)
    gate = package["workflow"]["review"]
    if gate["state"] != "ready":
        raise HTTPException(409, {"error": "delivery_not_ready", **gate})
    if (package["order"]["title"] != title or package["dept"] != dept
            or holder["branch"] != branch or gate["revision"] != commit):
        raise HTTPException(409, "Use the exact WO title, department, checkout branch and cleared commit")
    return (holder["id"], package["assignment_revision"], json.dumps(gate["result_ids"]),
            json.dumps(package["checkout"]["paths"]), json.dumps(_scope(package["targets"], package["documents"])))


def pin(conn, game, review_id, binding, claim):
    if binding:
        if not claim or claim["id"] != binding[0]:
            raise HTTPException(409, "Checkout changed during publication")
        conn.execute("""INSERT INTO delivery_reviews(project_slug,review_id,claim_id,assignment_revision,
            result_ids_json,paths_json,scope_json) VALUES (?,?,?,?,?,?,?)""", (game, review_id, *binding))


def integration_checks(conn, game, current=None):
    """One eligibility calculation shared by the dashboard, begin_merge and post-GitHub verification."""
    import document_library
    import department_exchange
    current = review_flow.current_rounds(conn, game) if current is None else current
    plan = None
    result = {}
    for row in conn.execute("""SELECT c.id AS claim_id,c.branch,c.work_order,c.dept,c.claimed_by_name,c.paths_json,
            r.id AS review_id,r.work_order AS review_wo,r.title,r.commit_sha,r.answered_at,r.answered_by_name,b.revision AS brief_revision,
            c.state,r.status,r.answered_by_user_id,r.answered_by_key_id,r.branch AS review_branch,
            r.dept AS review_dept,h.brief_revision AS current_brief,d.claim_id AS pinned_claim,
            d.paths_json AS reserved,d.scope_json,d.result_ids_json
        FROM claims c JOIN reviews r ON r.id=c.submitted_review AND r.project_slug=c.project_slug
        LEFT JOIN native_review_briefs b ON b.review_id=r.id AND b.project_slug=c.project_slug AND b.wo=c.work_order
        LEFT JOIN native_order_heads h ON h.project_slug=c.project_slug AND h.wo=c.work_order
        LEFT JOIN delivery_reviews d ON d.project_slug=c.project_slug AND d.review_id=r.id
        WHERE c.project_slug=? AND c.state='in_review' ORDER BY r.answered_at,c.id""", (game,)):
        reasons = []
        if row["status"] != "approved" or row["answered_by_user_id"] is None or row["answered_by_key_id"] is not None:
            reasons.append("Waiting for human approval.")
        if row["review_wo"] and claims.normalize_wo(row["review_wo"]) != claims.normalize_wo(row["work_order"]):
            reasons.append("The submitted review belongs to another work order.")
        if current.get(row["review_id"]) is None:
            reasons.append("The review is no longer current.")
        elif current[row["review_id"]] != row["review_id"]:
            reasons.append("A newer review round exists.")
        if not row["commit_sha"]:
            reasons.append("This round has no integration commit.")
        elif not row["branch"] or row["branch"] != row["review_branch"]:
            reasons.append("The branch differs from the reviewed branch.")
        if row["current_brief"] is not None and row["current_brief"] != row["brief_revision"]:
            reasons.append("The brief has changed.")
        wo = row["work_order"]
        reasons.extend(department_exchange.holds(conn, game, wo, row["commit_sha"]))
        if not reasons or row["pinned_claim"]:
            if plan is None:
                plan = producer_brief.DispatchPlan(conn, game)
                plan.documents = document_library.catalog(conn, game)
            if plan.waits_for.get(wo):
                reasons.append("Waiting for " + ", ".join(plan.waits_for[wo]))
            if row["pinned_claim"]:
                if row["claim_id"] != row["pinned_claim"] or json.loads(row["reserved"]) != json.loads(row["paths_json"]):
                    reasons.append("The checkout reservation has changed.")
                scope = _scope(plan.targets.get(wo, []), plan.documents_for(wo, row["review_dept"]))
                if scope != json.loads(row["scope_json"]):
                    reasons.append("Documents or roadmap criteria changed. Recheck and resubmit.")
        item = {k: row[k] for k in ("claim_id","branch","work_order","dept","claimed_by_name","paths_json",
                "review_id","title","commit_sha","answered_at","answered_by_name","brief_revision")}
        item["result_ids"] = json.loads(row["result_ids_json"] or "[]")
        result[row["claim_id"]] = {"item": item, "reasons": reasons}
    return result


def queue(conn, game):
    return [entry["item"] for entry in integration_checks(conn, game).values() if not entry["reasons"]]


def status(conn, package, *, checks=None):
    claim_id = package["checkout"]["id"]
    checks = integration_checks(conn, package["project"]) if checks is None else checks
    ids = [cid for cid, entry in checks.items() if not entry["reasons"]]
    entry = checks.get(claim_id)
    reasons = entry["reasons"] if entry else ["Submit a revision for human review."]
    position = ids.index(claim_id)+1 if claim_id in ids else None
    locked = conn.execute("SELECT claim_id FROM merge_locks WHERE project_slug=?", (package["project"],)).fetchone()
    connected = bool(conn.execute("SELECT 1 FROM game_github WHERE project_slug=? AND repository!=''",
                                  (package["project"],)).fetchone())
    delivery = review(conn, package)
    question = delivery.pop("creative_question", None)
    return {"review": delivery, "creative_question": question, "integration": {
        "state": "blocked" if reasons else "merging" if locked and locked[0] == claim_id else "queued",
        "reasons": reasons, "position": position, "next_in_queue": position == 1 and not locked,
        "github_connected": connected, "can_begin": position == 1 and connected and not locked,
        "result_ids": entry["item"]["result_ids"] if entry else []}, "handoff": handoff(conn, claim_id)}


def checkout_status(state, review_id, status, current, queued):
    """Shared by Checkouts and producer startup. A reservation alone says nothing about review."""
    if queued:
        return "merge_queue", None
    if not review_id:
        if state == "active":
            return "checked_out", None
        return "stuck", "CHECKOUT_NO_REVIEW"
    if not status:
        return "stuck", "CHECKOUT_REVIEW_MISSING"
    if current.get(review_id) != review_id:
        return "stuck", "CHECKOUT_REVIEW_STALE"
    if status == "needs_review":
        return "awaiting_review", None
    if status in ("approved", "changes_requested", "answered", "pow_wow"):
        return status, None
    return "stuck", "CHECKOUT_STATUS_UNKNOWN"


def checkout_states(conn, game, *, current=None, checks=None):
    """One classification for each open reservation. Never expose the linked review or its content here."""
    current = review_flow.current_rounds(conn, game) if current is None else current
    checks = integration_checks(conn, game, current) if checks is None else checks
    states = {}
    for row in conn.execute("""SELECT c.id,c.state,r.status,i.code,
            coalesce(nullif(c.submitted_review,''),CASE WHEN c.target_type='review' THEN c.target_id END) AS rid
          FROM claims c LEFT JOIN reviews r ON r.project_slug=c.project_slug AND
            r.id=coalesce(nullif(c.submitted_review,''),CASE WHEN c.target_type='review' THEN c.target_id END)
          LEFT JOIN state_checkout_issues i ON i.id=c.id
          WHERE c.project_slug=? AND c.state IN ('active','in_review')""", (game,)):
        cid = row["id"]
        if row["code"]:
            status, code = "stuck", row["code"]
        else:
            status, code = checkout_status(row["state"], row["rid"], row["status"], current,
                                           cid in checks and not checks[cid]["reasons"])
        states[cid] = dict(checkout_status=status, error_code=code)
    return states


def released_approvals(conn, game):
    """Human approval of a commit after the submitting checkout closed without integration."""
    return {(row[0], row[1]) for row in conn.execute("""
        SELECT c.work_order, r.id FROM claims c
        JOIN reviews r ON r.id=c.submitted_review AND r.project_slug=c.project_slug
        WHERE c.project_slug=? AND c.state IN ('released','expired')
          AND c.closed_at IS NOT NULL AND r.answered_at>=c.closed_at
          AND r.status='approved' AND r.answered_by_user_id IS NOT NULL
          AND r.answered_by_key_id IS NULL AND r.commit_sha<>''
          AND NOT EXISTS (SELECT 1 FROM claims v WHERE v.project_slug=c.project_slug
              AND v.work_order=c.work_order AND v.state='completed'
              AND v.verified_main<>'' AND v.merged_commit=r.commit_sha)""", (game,))}


def display_status(stage, worker_state, reservations, blocked=False):
    """One progress badge per order. Stage remains the internal transition and scheduling input."""
    states = {r["checkout_status"] for r in reservations}
    from production import STAGES
    if "stuck" in states or (stage not in STAGES and stage != "untracked"):
        return "stuck"
    for status in ("merge_queue", "awaiting_review", "pow_wow", "changes_requested", "answered", "approved", "checked_out"):
        if status in states:
            return status
    if stage == "awaiting_director":
        return "awaiting_review"
    if stage in ("done", "blocked"):
        return stage
    if blocked:
        return "blocked"
    if stage == "running":
        return "running" if worker_state == "live" else "run_unconfirmed"
    return stage


def order_scan(orders):
    """Keep checkout incidents keyed by claim and order incidents keyed by WO."""
    result = []
    for order in orders:
        code = order["card"]["error_code"]
        result.append((order["wo"], code if code and code.startswith("STATE_") else None))
    return result


def order_card(order, departments, error_code):
    """Project the same public operational fields for each authorized work order view."""
    claim = next(iter(order["claims"]), None)
    return dict(id=order["wo"], title=order["title"].removeprefix("· ").strip() or order["wo"],
                status=order["display_status"], department=departments.get(order["dept"]) or order["dept"] or "Unassigned",
                holder=claim["claimed_by_name"] if claim else "",
                agent=claim["agent_name"] or claim["agent_key_name"] if claim else "",
                error_code=error_code)
