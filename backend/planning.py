"""Project planning. Read the plan and optional Production dashboard at one SQLite snapshot."""
import json
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

import db
import document_library
import production
import roadmap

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
    scope = {(t["milestone_id"], t["item_id"]) for t in plan["items"]
             if t["state"] == "confirmed" and t["kind"] == "feature"}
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
