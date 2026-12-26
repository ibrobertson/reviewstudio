"""ReviewStudio-authored orders. One WO identity, a versioned brief, and the existing checkout."""
from __future__ import annotations

import json
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

import claims
import db
import production
import roadmap
from auth import can_contribute, can_decide, permission_for_dept, permission_for_project
from work_queue import tool

router = APIRouter(prefix="/api/projects/{project}/work-orders")


class Brief(BaseModel):
    model_config = ConfigDict(extra="forbid")
    brief_md: str = Field(min_length=1, max_length=100000, description="Markdown goal, scope and acceptance criteria.")
    idempotency_key: str = Field(min_length=8, max_length=100)

    @field_validator("brief_md")
    @classmethod
    def nonempty(cls, value):
        if not value.strip():
            raise ValueError("Provide a work order brief")
        return value


class NewOrder(Brief):
    milestone_id: str = Field(min_length=1, description="Milestone of the confirmed feature target from get_roadmap.")
    feature_id: str = Field(min_length=1, description="Confirmed feature within that milestone, e.g. F-001.")
    title: str = Field(min_length=1, max_length=200, description="Stable title without a WO number or round.")
    dept: str = Field(min_length=1, max_length=80)

    @field_validator("title")
    @classmethod
    def clean_title(cls, value):
        if not value.strip() or "\n" in value or "\r" in value:
            raise ValueError("Provide a single-line title")
        return value.strip()


class Revision(Brief):
    expected_revision: int = Field(ge=1)


class CreateArgs(NewOrder):
    project: str


class EditArgs(Revision):
    project: str
    wo: str


class ReadArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project: str
    wo: str
    revision: int | None = Field(None, ge=1)
    include_source: bool = False


def _head(conn, project, wo):
    row = conn.execute("""SELECT n.*,p.title,p.stage,p.dept FROM native_order_heads n
                          JOIN production_orders p USING(project_slug,wo)
                          WHERE n.project_slug=? AND n.wo=?""", (project, wo)).fetchone()
    if not row:
        raise HTTPException(404, "No ReviewStudio-authored order with that number")
    return row


def _locked(conn, project, wo, stage, actor):
    if stage == "done":
        return "This work order is complete."
    claim = conn.execute("""SELECT * FROM claims WHERE project_slug=? AND work_order=?
                            AND (state='in_review' OR (state='active' AND (pool_managed=1 OR expires_at>? OR id IN (SELECT claim_id FROM checkout_expiry_holds))))""",
                         (project, wo, db.utc_now())).fetchone()
    if claim and not claims.can_act_on_claim(conn, actor, claim)[0]:
        return "Another producer holds this checkout."
    latest = conn.execute("""SELECT r.status FROM native_review_briefs b JOIN reviews r ON r.id=b.review_id
                             WHERE b.project_slug=? AND b.wo=? ORDER BY b.rowid DESC LIMIT 1""",
                          (project, wo)).fetchone()
    if latest and latest["status"] in ("needs_review", "approved"):
        return "The brief is locked during review and integration."
    return ""


def _save(conn, project, wo, title, actor, body, previous):
    doc_id = "work-order/" + wo
    change = roadmap.Document(document_id=doc_id, kind="work-order", title=title, body_md=body.brief_md,
                              item_ids=[], work_orders=[wo], expected_version=previous,
                              idempotency_key=body.idempotency_key)
    roadmap._document(conn, project, change, (actor.user_id, actor.api_key_id, db.utc_now()))
    if not previous:
        conn.execute("INSERT INTO native_work_orders VALUES (?,?,?)", (project, wo, doc_id))
    result = {"wo": wo, "title": title, "brief_revision": previous + 1}
    if not previous:
        result.update(milestone_id=body.milestone_id, feature_id=body.feature_id)
    op = "edit_work_order" if previous else "create_work_order"
    result["event_seq"] = production.record_event(conn, project, op, wo, result, actor)
    return production.remember(conn, project, actor, op, body, result)


@tool(CreateArgs)
def create_work_order(args, req):
    """Create a ready WO for a confirmed milestone and feature from get_roadmap. Requires lead access. Does not check it out."""
    with db.get_conn(immediate=True) as conn:
        actor = production._write_context(conn, req, args.project, "lead")
        replay = production.replay(conn, args.project, actor, "create_work_order", args)
        if replay:
            return replay
        game = conn.execute("SELECT departments_json FROM projects WHERE slug=?", (args.project,)).fetchone()
        departments = json.loads(game["departments_json"]) or db.DEFAULT_DEPARTMENTS
        if args.dept not in {d.get("id") for d in departments}:
            raise HTTPException(422, "Choose a registered game department")
        roadmap.require_target(conn, args.project, args.feature_id, args.milestone_id)
        wo, _ = claims.mint_next_wo(conn, args.project)
        conn.execute("""INSERT INTO production_orders(project_slug,wo,title,dept,stage,next_actor,next_step,
                        version,ops_version,updated_at,updated_by)
                        VALUES (?,?,?,?,'ready','producer','Ready for assignment',1,1,?,?)""",
                     (args.project, wo, args.title, args.dept, db.utc_now(), production._actor_name(actor)))
        # The initial link and brief share the creation event, transaction and retry receipt.
        conn.execute("""INSERT INTO roadmap_feature_orders
                        (project_slug,feature_id,milestone_id,wo,state,version)
                        VALUES (?,?,?,?,'confirmed',1)""", (args.project, args.feature_id, args.milestone_id, wo))
        return _save(conn, args.project, wo, args.title, actor, args, 0)


@tool(EditArgs)
def edit_work_order(args, req):
    """Replace the Markdown brief at expected_revision. The WO number, department and title stay fixed."""
    with db.get_conn(immediate=True) as conn:
        actor = production._write_context(conn, req, args.project, "lead")
        replay = production.replay(conn, args.project, actor, "edit_work_order", args)
        if replay:
            return replay
        head = _head(conn, args.project, args.wo)
        reason = _locked(conn, args.project, args.wo, head["stage"], actor)
        if reason:
            raise HTTPException(409, reason)
        if head["brief_revision"] != args.expected_revision:
            raise HTTPException(409, "The brief changed. Reopen the current revision before editing.")
        conn.execute("""UPDATE production_orders SET version=version+1,ops_version=version+1,
                        updated_at=?,updated_by=? WHERE project_slug=? AND wo=?""",
                     (db.utc_now(), production._actor_name(actor), args.project, args.wo))
        return _save(conn, args.project, args.wo, head["title"], actor, args, args.expected_revision)


@tool(ReadArgs)
def get_work_order(args, req):
    """Read a native work order's latest Markdown brief or a numbered revision, including linked review IDs. Set include_source to see the archived Git originals."""
    with db.get_conn() as conn:
        conn.execute("BEGIN")
        actor = production._write_context(conn, req, args.project)
        head = _head(conn, args.project, args.wo)
        if not can_contribute(permission_for_dept(actor, args.project, head["dept"])):
            raise HTTPException(403, "Contributor access required for this department")
        rev = args.revision if args.revision is not None else head["brief_revision"]
        brief = conn.execute("""SELECT body_md,revision,created_at,author_user_id,author_key_id
                                FROM studio_document_revisions WHERE project_slug=? AND document_id=? AND revision=?""",
                             (args.project, head["document_id"], rev)).fetchone()
        if not brief:
            raise HTTPException(404, "Brief revision not found")
        reviews = conn.execute("""SELECT review_id FROM native_review_briefs
                                  WHERE project_slug=? AND wo=? AND revision=? ORDER BY rowid""",
                               (args.project, args.wo, rev))
        lead = can_decide(permission_for_project(actor, args.project))
        lock = _locked(conn, args.project, args.wo, head["stage"], actor) if lead else ""
        targets = [dict(row) for row in conn.execute("""SELECT milestone_id,feature_id FROM roadmap_confirmed_orders
                   WHERE project_slug=? AND wo=? ORDER BY milestone_id,feature_id""", (args.project, args.wo))]
        sources = {}
        if args.include_source:
            sources["archived_sources"] = [dict(r) for r in conn.execute("""SELECT s.source_path,s.source_commit,
                s.sha256,r.body_md FROM work_order_sources s JOIN studio_document_revisions r
                USING(project_slug,document_id,revision) WHERE s.project_slug=? AND s.wo=?
                AND s.document_id='work-order-archive/' || s.wo ORDER BY s.revision""", (args.project, args.wo))]
        return dict(**sources, wo=args.wo, targets=targets, title=head["title"], dept=head["dept"], latest_revision=head["brief_revision"],
                    brief_md=brief["body_md"], revision=rev, created_at=brief["created_at"],
                    author_user_id=brief["author_user_id"], author_key_id=brief["author_key_id"],
                    review_ids=[r[0] for r in reviews], locked_reason=lock,
                    can_edit=lead and not lock and rev == head["brief_revision"])


@router.post("")
def create(project: str, body: NewOrder, request: Request):
    return create_work_order(CreateArgs(project=project, **body.model_dump()), request)


@router.patch("/{wo}")
def edit(project: str, wo: str, body: Revision, request: Request):
    return edit_work_order(EditArgs(project=project, wo=wo, **body.model_dump()), request)


@router.get("/{wo}")
def read(project: str, wo: str, request: Request, revision: Annotated[int | None, Query(ge=1)] = None):
    return get_work_order(ReadArgs(project=project, wo=wo, revision=revision), request)
