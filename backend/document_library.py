"""Game documentation. The work-order editor owns both native and archived briefs."""
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

import db
import producer_brief
import production
import roadmap

router = APIRouter(prefix="/api/projects/{game}/documents")


class Query(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project: str = Field(min_length=1)


class Search(Query):
    search: str = Field("", max_length=300)
    kind: str = ""
    item_id: str = ""
    wo: str = ""
    approval_status: str = ""
    offset: int = Field(0, ge=0)
    limit: int = Field(50, ge=1, le=200)


class Read(Query):
    document_id: str
    revision: int | None = Field(None, ge=1)
    offset: int = Field(0, ge=0)
    length: int | None = Field(None, ge=1)


class Write(roadmap.LibraryEdition):
    project: str


class Decision(roadmap.Decision):
    target: Literal["document"]


_VISIBLE = """d.document_id NOT LIKE 'work-order/%' AND d.document_id NOT LIKE 'work-order-archive/%'
              AND lower(d.kind) NOT IN ('work-order','work-order-archive')"""


def catalog(conn, game, search=""):
    # Also used by Production, Roadmap and producer dispatch. Don't load Markdown into those snapshots.
    match = """AND (instr(lower(d.title),lower(?)) OR instr(lower(d.document_id),lower(?))
                OR instr(lower(d.body_md),lower(?)))""" if search else ""
    docs = {}
    for row in conn.execute(f"""SELECT d.document_id,d.title,d.kind,d.revision,d.created_at,
            d.approval_status,d.decision_version,l.item_id,l.wo
            FROM studio_current_documents d LEFT JOIN studio_document_links l
            USING(project_slug,document_id,revision)
            WHERE d.project_slug=? AND {_VISIBLE} {match}
            ORDER BY d.title COLLATE NOCASE,d.document_id,l.item_id,l.wo""",
            (game, search, search, search) if search else (game,)):
        key = row["document_id"]
        if key not in docs:
            entry = dict(row)
            del entry["item_id"], entry["wo"]
            docs[key] = dict(entry, item_ids=[], work_orders=[])
        if row["item_id"]:
            docs[key]["item_ids"].append(row["item_id"])
        if row["wo"]:
            docs[key]["work_orders"].append(row["wo"])
    return list(docs.values())


@router.get("")
def list_documents(game: str, request: Request, search: str = "", kind: str = "", item_id: str = "",
                   wo: str = "", approval_status: str = "", offset: int = 0, limit: int = 50):
    production._authorize_read(request, game)
    if not 1 <= limit <= 200 or offset < 0 or len(search) > 300:
        raise HTTPException(422, "Invalid document search or page")
    with production.read_only_conn() as conn:
        conn.execute("BEGIN")
        entries = catalog(conn, game, search.strip())
        if wo:
            plan = producer_brief.DispatchPlan(conn, game)
            plan.documents = entries
            order = conn.execute("SELECT dept FROM production_orders WHERE project_slug=? AND wo=?",
                                 (game, wo)).fetchone()
            entries = plan.documents_for(wo, order["dept"] if order else "")
        docs = [d for d in entries
                if (not kind or d["kind"] == kind) and (not approval_status or d["approval_status"] == approval_status)
                and (not item_id or item_id in d["item_ids"])]
    return {"documents": docs[offset:offset+limit], "total": len(docs)}


@router.get("/detail")
def get_document(game: str, request: Request, document_id: str, revision: int | None = None,
                 offset: int = 0, length: int | None = None):
    production._authorize_read(request, game)
    if offset < 0 or (length is not None and length < 1):
        raise HTTPException(422, "Invalid text range")
    key = (game, document_id)
    with production.read_only_conn() as conn:
        conn.execute("BEGIN")
        history = [dict(r) for r in conn.execute(f"""SELECT d.kind,r.revision,r.title,r.created_at,
            u.display_name AS author,r.author_key_id IS NOT NULL AS via_agent,
            coalesce(a.decision,'pending_approval') AS approval_status,coalesce(a.version,0) AS decision_version
            FROM studio_documents d JOIN studio_document_revisions r USING(project_slug,document_id)
            LEFT JOIN users u ON u.id=r.author_user_id
            LEFT JOIN studio_decisions a ON a.decision_id=(SELECT decision_id FROM studio_decisions
                WHERE project_slug=r.project_slug AND document_id=r.document_id AND revision=r.revision
                ORDER BY version DESC LIMIT 1)
            WHERE d.project_slug=? AND d.document_id=? AND {_VISIBLE} ORDER BY r.revision DESC""", key)]
        current = next((h for h in history if revision is None or h["revision"] == revision), None)
        if current is None:
            raise HTTPException(404, "Document or edition not found")
        edition = (*key, current["revision"])
        body = conn.execute("""SELECT body_md FROM studio_document_revisions
            WHERE project_slug=? AND document_id=? AND revision=?""", edition).fetchone()[0]
        links = conn.execute("""SELECT item_id,wo FROM studio_document_links WHERE project_slug=?
            AND document_id=? AND revision=? ORDER BY item_id,wo""", edition).fetchall()
        decisions = [dict(r) for r in conn.execute("""SELECT d.version,d.decision,d.decided_at,d.evidence_md,
            u.display_name AS author FROM studio_decisions d LEFT JOIN users u ON u.id=d.actor_user_id
            WHERE d.project_slug=? AND d.document_id=? AND d.revision=? ORDER BY d.version DESC""", edition)]
        source = conn.execute("""SELECT json_extract(payload_json,'$.source_commit') FROM production_events
            WHERE project_slug=? AND kind='roadmap.libraryedition' AND subject=?
            AND json_extract(payload_json,'$.revision')=1 LIMIT 1""", key).fetchone()
        end = offset + length if length else len(body)
        return dict(current, document_id=document_id, history=history, latest_revision=history[0]["revision"],
                    body_md=body[offset:end], characters=len(body), next_offset=end if end < len(body) else None,
                    item_ids=[r[0] for r in links if r[0]], work_orders=[r[1] for r in links if r[1]],
                    decisions=decisions, original_commit=source[0] if source else None)


@router.post("")
def save_document(game: str, request: Request, body: roadmap.LibraryEdition):
    with db.get_conn(immediate=True) as conn:
        actor = production._write_context(conn, request, game, "lead" if body.source_commit else "contributor")
        return roadmap.apply_change(conn, game, actor, body)


@router.post("/decisions")
def decide(game: str, request: Request, body: Decision):
    with db.get_conn(immediate=True) as conn:
        actor = production._write_context(conn, request, game)
        return roadmap.apply_change(conn, game, actor, roadmap.Decision(**body.model_dump()))


def _handler(model, route):
    def handle(args, request):
        fields = model(**args).model_dump()
        game = fields.pop("project")
        if model is Write:
            return route(game, request, roadmap.LibraryEdition(**fields))
        return route(game, request, **fields)
    return handle


TOOLS = [
    {"name": "list_documents", "inputSchema": Search.model_json_schema(),
     "description": "Find current game documents by text, kind, approval_status, item_id or WO (wo). "
                    "WO includes confirmed target links, game briefs and department guides. Returns metadata only."},
    {"name": "get_document", "inputSchema": Read.model_json_schema(),
     "description": "Read the latest Markdown, links, decisions and edition history. For long documents use "
                    "length and next_offset in characters, pinning revision for subsequent reads."},
    {"name": "save_document", "inputSchema": Write.model_json_schema(),
     "description": "Publish a complete new Markdown edition pending owner approval. Supply all item_ids and "
                    "work_orders. Use current revision as expected_version and current decision_version as "
                    "expected_decision_version (both zero on create). Reuse idempotency_key on retry."},
]
HANDLERS = {"list_documents": _handler(Search, list_documents), "get_document": _handler(Read, get_document),
            "save_document": _handler(Write, save_document)}
