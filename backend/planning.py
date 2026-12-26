"""Project planning. Read the plan and optional Production dashboard at one SQLite snapshot."""
import json
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

import claims
import db
import document_library
import production
import roadmap
import work_queue
from auth import can_contribute, permission_for_dept

router = APIRouter(prefix="/api/projects/{game}/roadmap")
PlanEdit = roadmap.Item | roadmap.Priority | roadmap.FeatureOrder | roadmap.Dependency


class PlanBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    changes: list[PlanEdit] = Field(min_length=1, max_length=500)


class ItemDecision(roadmap.Decision):
    target: Literal["item"]


def coverage(plan, orders):
    """Use live WO stages. Count a shared order once per target, milestone and game."""
    active = {o["wo"]: o["stage"] for o in orders if o["stage"] != "untracked"}
    confirmed = {t["item_id"] for t in plan["items"] if t["kind"] == "milestone" and t["state"] == "confirmed"}
    scope = {(t["milestone_id"], t["item_id"]) for t in plan["items"]
             if t["state"] == "confirmed" and t["kind"] == "feature" and t["milestone_id"] in confirmed}
    grouped = {k: set() for k in scope}
    milestones = {t["item_id"]: set() for t in plan["items"] if t["kind"] == "milestone"}
    assigned = set()
    for link in plan["links"]:
        key = link["milestone_id"], link["feature_id"]
        wo = link["wo"]
        if link["state"] == "confirmed" and key in scope and wo in active:
            grouped[key].add(wo)
            milestones[key[0]].add(wo)
            assigned.add(wo)

    def counts(ids):
        done = sum(active[wo] == "done" for wo in ids)
        return {"total": len(ids), "done": done, "open": len(ids) - done}

    for item in plan["items"]:
        key = item["milestone_id"], item["item_id"]
        ids = milestones[key[0]] if item["kind"] == "milestone" else grouped.get(key, set())
        item["work_orders"] = counts(ids)
    return {"all": counts(active), "assigned": counts(assigned),
            "unassigned": sorted(active.keys() - assigned)}


def read_plan(conn, game):
    def rows(sql):
        return [dict(r) for r in conn.execute(sql, (game,))]

    priority = rows("""SELECT revision, current_milestone, priority_md
                       FROM roadmap_current_priority WHERE project_slug=?""")
    items = rows("""SELECT r.item_id,r.milestone_id,r.kind,r.title,r.outcome_md,r.criteria_json,
                    r.state,r.position,r.supporting,r.revision,r.decision,r.decision_version,r.decided_at,
                    d.evidence_md,d.check_evidence_json
                    FROM roadmap_current r LEFT JOIN studio_decisions d
                    ON d.project_slug=r.project_slug AND d.item_id=r.item_id AND d.milestone_id=r.milestone_id
                    AND d.revision=r.revision AND d.version=r.decision_version
                    WHERE r.project_slug=? ORDER BY r.position,r.item_id,r.milestone_id""")
    for item in items:
        item["supporting"] = bool(item["supporting"])
        item["criteria"] = json.loads(item.pop("criteria_json"))
        item["check_evidence"] = json.loads(item.pop("check_evidence_json") or "{}")
    return {
        "project": game, "priority": priority[0] if priority else None, "items": items,
        "links": rows("""SELECT feature_id,milestone_id,wo,state,version FROM roadmap_feature_orders
                         WHERE project_slug=? ORDER BY milestone_id,feature_id,wo"""),
        "dependencies": rows("""SELECT waiting_wo,prerequisite_wo,state,reason_md,version
                                FROM roadmap_dependencies WHERE project_slug=? ORDER BY waiting_wo,prerequisite_wo"""),
    }


@router.get("")
def get_plan(game: str, request: Request, include_production: bool = False):
    actor = production._authorize_read(request, game)
    with production.read_only_conn() as conn:
        conn.execute("BEGIN")
        result = read_plan(conn, game)
        snapshot = production.build_snapshot(conn, game, actor, include_done=True)
        result["coverage"] = coverage(result, snapshot["orders"])
        result["plan_documents"] = [dict(r) for r in conn.execute("""SELECT document_id,revision,title,approval_status
            FROM studio_current_documents WHERE project_slug=? AND kind='production-plan' ORDER BY document_id""", (game,))]
        if include_production:
            result["production"] = snapshot
            result["documents"] = document_library.catalog(conn, game)
        return result


@router.get("/summary")
def game_summary(game: str, request: Request):
    """Use the same snapshot and permissions as Roadmap, without sending every order."""
    actor = production._authorize_read(request, game)
    with production.read_only_conn() as conn:
        conn.execute("BEGIN")
        plan = read_plan(conn, game)
        snapshot = production.build_snapshot(conn, game, actor, include_done=True)
        orders = snapshot["orders"]
        totals = coverage(plan, orders)["all"]
        tracked = {o["wo"]: o for o in orders if o["stage"] != "untracked"}
        unfinished = {wo for wo, o in tracked.items() if o["stage"] != "done"}
        # Dispatch uses this same view. A completed prerequisite still blocks until the edge is resolved.
        waiting = {row[0] for row in conn.execute(
            "SELECT DISTINCT waiting_wo FROM roadmap_active_blockers WHERE project_slug=?", (game,))
            if row[0] in unfinished}

        current = (plan["priority"] or {}).get("current_milestone")
        scope = [t for t in plan["items"] if t["milestone_id"] == current and t["state"] == "confirmed"]
        target = next((t for t in scope if t["kind"] == "milestone"), None)
        milestone = None
        if target:
            required = [f for f in scope if f["kind"] == "feature" and not f["supporting"]]
            milestone = {k: target[k] for k in ("item_id", "title", "outcome_md", "work_orders")}
            milestone.update(required=len(required), accepted=sum(f["decision"] == "accepted" for f in required))

        # Include ticket and review checkouts too. Never expire a lease as a side effect of reading.
        active = {c["id"] for c in conn.execute("""SELECT * FROM claims WHERE project_slug=?
                  AND (state='in_review' OR (state='active' AND (pool_managed=1 OR expires_at>? OR id IN (SELECT claim_id FROM checkout_expiry_holds))))""",
                  (game, snapshot["generated_at"])) if work_queue.visible(actor, c)}

        def title(wo, fallback):
            order = tracked.get(wo)
            if order and can_contribute(permission_for_dept(actor, game, order["dept"])):
                return order["title"].removeprefix("· ").strip()
            return fallback

        def card(wo):
            order = tracked.get(wo)
            return order["card"] if order and can_contribute(permission_for_dept(actor, game, order["dept"])) else None

        queue = [q for q in production.merge_queue(conn, game) if q["claim_id"] in active]
        first = None
        if queue:
            wo = queue[0]["work_order"]
            first = {"wo": wo, "title": title(wo, queue[0]["title"]), "card": card(wo)}

        # One answer can be referenced by multiple orders. Link it to its original review once.
        feedback = {f["id"]: f for f in snapshot["unlinked_pending_replies"]}
        for order in orders:
            feedback.update((f["id"], f) for f in order["pending_replies"])
        replies = []
        for f in feedback.values():
            review = conn.execute("SELECT work_order,title,round_label FROM reviews WHERE project_slug=? AND id=?",
                                  (game, f["review_id"])).fetchone()
            wo = claims.normalize_wo(review["work_order"])
            replies.append(dict(id=f["id"], review_id=f["review_id"], wo=wo,
                                card=card(wo), title=title(wo, review["title"]), round_label=review["round_label"],
                                recipient=f["assigned_agent"], routing=f["routing"], round_live=f["round_live"],
                                next_action=f["next_action"], next_step=f["next_step"],
                                decision=f["decision"], collected=bool(f["collected_at"])))

        workers = [dict(wo=o["wo"], card=card(o["wo"]), state=o["worker_state"], note=o["worker_note"],
                        checked_out=any(c["id"] in active for c in o["claims"]),
                        title=title(o["wo"], o["wo"]))
                   for o in orders if o["worker_state"] != "none"
                   and can_contribute(permission_for_dept(actor, game, o["dept"]))]
        session = snapshot["authorization"]["session"]
        return dict(milestone=milestone, orders=totals, waiting=len(waiting), checkouts=len(active),
                    session_active=bool(session and not session["expired"]),
                    workers=workers,
                    feedback=replies, queued=len(queue), first=first)


@router.get("/history")
def history(game: str, item_id: str, milestone_id: str, request: Request):
    """Load the exact checks and decisions for a single target only when requested."""
    production._authorize_read(request, game)
    key = game, item_id, milestone_id
    with production.read_only_conn() as conn:
        conn.execute("BEGIN")
        revisions = {}
        for r in conn.execute("""SELECT r.revision,r.created_at,r.outcome_md,r.criteria_json,r.supporting,r.state,
                                u.display_name AS author, r.author_key_id IS NOT NULL AS via_agent
                                FROM roadmap_revisions r LEFT JOIN users u ON u.id=r.author_user_id
                                WHERE r.project_slug=? AND r.item_id=? AND r.milestone_id=?
                                ORDER BY r.revision DESC""", key):
            item = dict(r)
            item["criteria"] = json.loads(item.pop("criteria_json"))
            item["supporting"] = bool(item["supporting"])
            item["via_agent"] = bool(item["via_agent"])
            item["decisions"] = []
            revisions[r["revision"]] = item
        if not revisions:
            raise HTTPException(404, "Roadmap target not found")
        for r in conn.execute("""SELECT d.revision,d.version,d.decision,d.decided_at,d.evidence_md,
                                d.check_evidence_json,u.display_name AS author
                                FROM studio_decisions d LEFT JOIN users u ON u.id=d.actor_user_id
                                WHERE d.project_slug=? AND d.item_id=? AND d.milestone_id=?
                                ORDER BY d.revision DESC,d.version DESC""", key):
            decision = dict(r)
            decision["check_evidence"] = json.loads(decision.pop("check_evidence_json"))
            revisions[r["revision"]]["decisions"].append(decision)
        return {"revisions": list(revisions.values())}


@router.post("")
def edit_plan(game: str, request: Request, body: PlanBatch):
    with db.get_conn(immediate=True) as conn:
        actor = production._write_context(conn, request, game)
        return {"results": [roadmap.apply_change(conn, game, actor, change) for change in body.changes]}


@router.post("/decisions")
def decide(game: str, request: Request, body: ItemDecision):
    with db.get_conn(immediate=True) as conn:
        actor = production._write_context(conn, request, game)
        # Keep the same command identity for retry receipts as other decision writers.
        return roadmap.apply_change(conn, game, actor, roadmap.Decision(**body.model_dump()))


class PlanQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project: str = Field(min_length=1)


class EditArgs(PlanQuery, PlanBatch):
    pass


def _read(args, request):
    return get_plan(PlanQuery(**args).project, request)


def _edit(args, request):
    body = EditArgs(**args)
    return edit_plan(body.project, request, PlanBatch(changes=body.changes))


TOOLS = [
    {"name": "get_roadmap", "inputSchema": PlanQuery.model_json_schema(),
     "description": "Read milestones, feature targets, decisions, links, dependencies and plan_documents for get_document. Only confirmed "
                    "records count. Join by WO to get_production_snapshot with include_done for checkout and stage."},
    {"name": "update_roadmap", "inputSchema": EditArgs.model_json_schema(),
     "description": "Apply plan edits atomically. Contributors can propose new items and links. Leads and "
                    "owners can change the plan. Use expected_version 0 for new records, otherwise revision "
                    "or link version. Reuse each idempotency_key on retry. Owner decisions require the browser."},
]
HANDLERS = {"get_roadmap": _read, "update_roadmap": _edit}
