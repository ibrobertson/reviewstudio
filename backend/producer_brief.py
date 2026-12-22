"""Project-scoped dispatch context shared by MCP discovery and atomic queue selection."""
from collections import defaultdict
import json
from pathlib import Path

import claims
import db
from auth import can_contribute, permission_for_dept, permission_for_review


RULES = json.loads((Path(__file__).resolve().parents[1] / "kit" / "assignment.json").read_text())


class DispatchPlan:
    def __init__(self, conn, project):
        row = conn.execute("""SELECT current_milestone,priority_md,revision FROM roadmap_current_priority
                              WHERE project_slug=?""", (project,)).fetchone()
        self.priority = dict(row) if row else None
        self.current = row["current_milestone"] if row else None
        self.planned = bool(conn.execute("""SELECT 1 FROM roadmap_current
            WHERE project_slug=? AND kind='feature' AND state='confirmed' LIMIT 1""", (project,)).fetchone())
        self.documents = []
        self.targets = defaultdict(list)
        self.known = {r[0] for r in conn.execute(
            "SELECT DISTINCT wo FROM roadmap_feature_orders WHERE project_slug=?", (project,))}
        for t in conn.execute("""SELECT l.wo,l.milestone_id,l.feature_id,f.title,f.revision,f.supporting
                FROM roadmap_confirmed_orders l JOIN roadmap_current f
                ON f.project_slug=l.project_slug AND f.item_id=l.feature_id AND f.milestone_id=l.milestone_id
                JOIN roadmap_current m ON m.project_slug=l.project_slug AND m.item_id=l.milestone_id
                AND m.kind='milestone' AND m.state='confirmed'
                WHERE l.project_slug=? ORDER BY m.item_id IS ? DESC,m.position,m.item_id,f.position,f.item_id""",
                (project, self.current)):
            self.targets[t["wo"]].append(dict(milestone_id=t["milestone_id"], feature_id=t["feature_id"],
                title=t["title"], revision=t["revision"], supporting=bool(t["supporting"])))
        self.waits_for = defaultdict(list)
        self.blocks = defaultdict(list)
        for waiting, prerequisite in conn.execute("""SELECT waiting_wo,prerequisite_wo FROM roadmap_active_blockers
                WHERE project_slug=? ORDER BY waiting_wo,prerequisite_wo""", (project,)):
            self.waits_for[waiting].append(prerequisite)
            self.blocks[prerequisite].append(waiting)

    def documents_for(self, wo, dept=""):
        items = {t[k] for t in self.targets.get(wo, ()) for k in ("milestone_id", "feature_id")}
        guides = RULES["guides"].get(dept, ())
        return [d for d in self.documents if wo in d["work_orders"] or items.intersection(d["item_ids"])
                or d["kind"] == "game-brief" or d["document_id"] in guides]

    def milestones(self, wo, legacy):
        ids = list(dict.fromkeys(t["milestone_id"] for t in self.targets.get(wo, ())))
        if not ids and legacy and not self.planned and wo not in self.known:
            ids.append(legacy)
        return ids

    def selection(self, wo, legacy, requested):
        ids = self.milestones(wo, legacy)
        if requested:
            return next((m for m in ids if m.casefold() == requested.casefold()), None)
        return ids[0] if ids else ""

    def rank(self, wo):
        # Stable sort keeps published order within each group. Markdown is never a scheduling rule.
        return (bool(self.current and self.current not in self.milestones(wo, "")), wo not in self.blocks)

    def ready(self, wo):
        return not self.waits_for.get(wo) and (not self.planned or bool(self.targets.get(wo)))


def editions(conn, project, wo, dept):
    """Snapshot references only. A run retains the editions it started with across checkpoints."""
    import document_library
    plan = DispatchPlan(conn, project)
    plan.documents = document_library.catalog(conn, project)
    return edition_map(plan.documents_for(wo, dept))


def edition_map(docs):
    return {d["document_id"]: [d["revision"], d["decision_version"]] for d in docs}


def departments(snapshot):
    """Use project department IDs, with role names restricted to the kit's server registry."""
    roles = {d["id"]: set(d["agents"]) for d in db.DEFAULT_DEPARTMENTS}
    registry = {}
    for d in snapshot["departments"]:
        if not isinstance(d, dict) or not isinstance(d.get("id"), str):
            continue
        dept = d["id"]
        agents = d.get("agents")
        if not isinstance(agents, list) or dept in registry:
            registry[dept] = []  # Ambiguous or malformed. Never infer a dispatch role.
            continue
        registry[dept] = list(dict.fromkeys(a for a in agents if isinstance(a, str) and a in roles.get(dept, ())))
    return registry


def route(registry, dept, owner=""):
    agents = registry.get(dept, [])
    role = owner if owner in agents else None
    if len(agents) == 1 and not owner:
        role = agents[0]
    return {"dept": dept, "role": role, "department_roles": agents}


def result_roles(registry, dept):
    """Use one role list for assignments, worker checkpoints and department results."""
    return sorted((set(registry.get(dept, [])) - {"producer"})
                  | (set(registry.get("qa", [])) & {"qa", "code-reviewer"}) | {"review-editor"})


def describe(plan, registry, order):
    wo = order["wo"]
    docs = [{k: d[k] for k in ("document_id", "revision", "approval_status")}
            for d in plan.documents_for(wo, order["dept"])]
    return {
        "documents": docs,
        "wo": wo, "title": order["title"], "version": order["version"], "source": order["source"],
        "brief_revision": order["brief_revision"], "stage": order["stage"],
        "worker_state": order["worker_state"], "next_actor": order["next_actor"],
        "targets": plan.targets.get(wo, []), "waits_for": plan.waits_for.get(wo, []),
        "blocks": plan.blocks.get(wo, []), **route(registry, order["dept"], order["owner"]),
    }


def personal(conn, actor, snapshot, live, plan, registry):
    """Never return a teammate's feedback text or run details in a personal brief."""
    mine = []
    for row in conn.execute("""SELECT id,target_type,target_id,work_order,dept,state,paths_json,branch
            FROM claims WHERE project_slug=? AND claimed_by_user_id=? AND claimed_by_key_id=?
            AND (state='in_review' OR (state='active' AND expires_at>?)) ORDER BY id""",
            (snapshot["project"], actor.user_id, actor.api_key_id, snapshot["generated_at"])):
        wo = claims.normalize_wo(row["work_order"])
        order = live.get(wo)
        item = {"claim_id": row["id"], "target_type": row["target_type"], "target_id": row["target_id"],
                "wo": wo, "state": row["state"], "branch": row["branch"],
                "paths_reserved": bool(json.loads(row["paths_json"] or "[]")), **route(registry, row["dept"])}
        if order and can_contribute(permission_for_dept(actor, snapshot["project"], order["dept"])):
            item.update(describe(plan, registry, order))
        mine.append(item)

    # The snapshot already applies corrections, dispositions and checkout > poster > default routing.
    # A stale Git review link may repeat an answer under a different WO. Use the actual review.
    answers = {}
    for group in [snapshot["unlinked_pending_replies"], *(o["pending_replies"] for o in live.values())]:
        for f in group:
            if f["assigned_key_id"] != actor.api_key_id or f["id"] in answers:
                continue
            review = conn.execute("""SELECT id,project_slug,thread_key,dept,work_order,status,title,round_label
                    FROM reviews WHERE project_slug=? AND id=?""", (snapshot["project"], f["review_id"])).fetchone()
            if not review or not can_contribute(permission_for_review(actor, review)):
                continue
            wo = claims.normalize_wo(review["work_order"])
            order = live.get(wo)
            details = {"wo": wo, "title": review["title"], **route(registry, review["dept"])}
            if order and can_contribute(permission_for_dept(actor, snapshot["project"], order["dept"])):
                details = describe(plan, registry, order)
            # A review or ticket checkout can own the thread without a numbered order.
            claim = claims.active_claim_for_review(conn, review, as_of=snapshot["generated_at"])
            current = f.get("round_live") if order else None
            if review["status"] == "superseded":
                current = False
            answers[f["id"]] = {**details, "feedback_id": f["id"], "review_id": review["id"],
                "round_label": review["round_label"], "round_live": current, "decision": f["decision"],
                "collected": bool(f["collected_at"]), "claim_id": claim["id"] if claim else None}
    return mine, sorted(answers.values(), key=lambda f: (f["round_live"] is not True, f["feedback_id"]))


def handoff(conn, snapshot, mine, feedback, available):
    """Generate from the same authorized snapshot, never from a previous producer's text."""
    game = snapshot["project"]
    next_up = [{"wo": o["wo"], "title": o["title"]} for o in available[:3]]
    lines = []
    for item in mine:
        resume = item.get("resume")
        if not resume:
            continue
        checkpoint = resume["checkpoint"] or {}
        workflow = item["workflow"]
        integration = workflow["integration"]
        step = resume["next_step"] or checkpoint.get("next_step") or item["stage"]
        if integration["can_begin"]:
            step = "First in the merge queue. Verify the reviewed revision before integration."
        lines.append(f'{item["wo"]} · {item["title"]} · {step}')
    return {
        "generated_at": snapshot["generated_at"], "cursor": snapshot["cursor"],
        "summary": "\n".join(lines), "next_available": next_up,
        "pending_feedback_ids": [f["feedback_id"] for f in feedback],
        "remaining_git_briefs": snapshot["sources"]["imported_orders"],
        "backlog_items": conn.execute("SELECT count(*) FROM current_backlog WHERE project_slug=?", (game,)).fetchone()[0],
        "has_history": bool(conn.execute("SELECT 1 FROM studio_archive WHERE project_slug=? LIMIT 1", (game,)).fetchone()),
    }
