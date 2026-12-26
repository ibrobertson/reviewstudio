"""Phase 1 storage. No routes, background tasks, imports from game files or checkout writes."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

import db
import production
from auth import Actor, can_contribute, can_decide, permission_for_project, project_owner_id

_MIGRATIONS = ("001_roadmap.sql", "002_native_orders.sql", "003_order_sources.sql", "004_supporting_work.sql",
               "005_document_publication.sql")
_HISTORY = ("roadmap_items", "roadmap_targets", "roadmap_revisions", "roadmap_priorities", "studio_documents",
            "studio_document_revisions", "studio_document_links", "studio_decisions")


def init_schema(conn: sqlite3.Connection) -> None:
    """Run after production.init_schema. The caller commits or rolls back the migration."""
    if not conn.in_transaction:
        conn.execute("BEGIN IMMEDIATE")
    conn.execute("""CREATE TABLE IF NOT EXISTS roadmap_migrations (
        version INTEGER PRIMARY KEY, installed_at TEXT NOT NULL)""")
    version = conn.execute("SELECT coalesce(max(version),0) FROM roadmap_migrations").fetchone()[0]
    if version > len(_MIGRATIONS):
        raise RuntimeError("Roadmap database is newer than this server")
    for index, name in enumerate(_MIGRATIONS, 1):
        if index <= version:
            continue
        # executescript would implicitly commit the surrounding migration.
        sql = ""
        for line in Path(__file__).with_name("migrations").joinpath(name).read_text("utf-8").splitlines(True):
            sql += line
            if sqlite3.complete_statement(sql):
                conn.execute(sql)
                sql = ""
        if sql.strip():
            raise RuntimeError(f"Incomplete statement in {name}")
        if index == 1:
            # History is immutable during a project's lifetime. Project deletion still cascades.
            for table in _HISTORY:
                for operation in ("UPDATE", "DELETE"):
                    conn.execute(f"""CREATE TRIGGER {table}_guard_{operation} BEFORE {operation} ON {table}
                        WHEN EXISTS (SELECT 1 FROM projects WHERE slug=OLD.project_slug)
                        BEGIN SELECT RAISE(ABORT,'Append a revision instead'); END""")
        conn.execute("INSERT INTO roadmap_migrations VALUES (?,?)", (index, db.utc_now()))


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    idempotency_key: str = Field(min_length=8, max_length=100)
    # Zero creates a record. A decision has its own version within a specific revision.
    expected_version: int = Field(ge=0)


class Item(Change):
    expected_decision_version: int | None = Field(None, ge=0, description="Guard edits against a new owner decision.")
    kind: Literal["milestone", "feature"]
    item_id: str | None = None  # generated when omitted, or supplied by a future import
    milestone_id: str | None = None
    title: str = Field(min_length=1, max_length=300)
    outcome_md: str
    criteria: list[str]
    position: int = 0
    supporting: bool | None = Field(None, description="Supporting features are excluded from milestone acceptance counts. Omit to preserve the previous classification.")
    state: Literal["proposed", "confirmed", "retired"] = "proposed"


class Priority(Change):
    current_milestone: str | None
    priority_md: str


class Document(Change):
    document_id: str = Field(min_length=1, max_length=200)
    kind: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=300)
    body_md: str
    # These are the complete references for this edition. An empty list is explicit.
    item_ids: list[str]
    work_orders: list[str]


class LibraryEdition(Document):
    expected_decision_version: int = Field(ge=0)
    source_commit: str | None = Field(None, pattern=r"^[a-f0-9]{40}$",
                                      description="Optional Git source for an initial import by a lead or owner.")


class FeatureOrder(Change):
    expected_revision: int | None = Field(None, gt=0, description="Feature revision seen when selecting this link.")
    feature_id: str
    milestone_id: str
    wo: str
    state: Literal["proposed", "confirmed", "removed"]


class Dependency(Change):
    waiting_wo: str
    prerequisite_wo: str
    state: Literal["proposed", "confirmed", "resolved", "removed"]
    reason_md: str


class Decision(Change):
    target: Literal["item", "document"]
    target_id: str
    milestone_id: str | None = None  # required for feature decisions
    revision: int = Field(gt=0)
    decision: Literal["accepted", "changes_requested", "reopened"]
    evidence_md: str = Field(min_length=1)
    # Keys are one-based criterion numbers within this exact revision.
    check_evidence: dict[str, str] = Field(default_factory=dict)


Command = Item | Priority | Document | FeatureOrder | Dependency | Decision


def _require_access(conn, project: str, actor: Actor, cmd: Command) -> None:
    if (actor.kind not in ("owner", "friend", "agent") or not actor.user_id
            or (actor.scoped_project_slug and actor.scoped_project_slug != project)):
        raise HTTPException(403, "Project access required")
    permission = permission_for_project(actor, project)
    if not can_contribute(permission):
        raise HTTPException(403, "Project contributor access required")
    if isinstance(cmd, Decision):
        production._require_director(conn, actor, project, "decide a roadmap item or document")
    elif isinstance(cmd, (Item, Priority, FeatureOrder, Dependency)):
        # Contributors may propose new items/links but cannot replace an existing record.
        proposing = not cmd.expected_version and getattr(cmd, "state", None) == "proposed"
        if not proposing and not can_decide(permission):
            raise HTTPException(403, "Lead or owner access required to change the plan")


def _expect(current: int, cmd: Command) -> int:
    if cmd.expected_version != current:
        raise HTTPException(409, f"Stale version. Expected {cmd.expected_version}, current {current}")
    return current + 1


def _item(conn, project: str, cmd: Item, author: tuple) -> dict:
    feature = cmd.kind == "feature"
    if feature != (cmd.milestone_id is not None):
        raise HTTPException(422, "Only features require a target milestone")
    if any(not check.strip() for check in cmd.criteria):
        raise HTTPException(422, "Criteria must be nonempty")
    if cmd.state == "confirmed" and (not cmd.criteria or not cmd.outcome_md.strip()):
        raise HTTPException(422, "Confirmed items need an outcome and acceptance criteria")
    if feature:
        parent = conn.execute("""SELECT state FROM roadmap_current WHERE project_slug=? AND item_id=?
                                 AND kind='milestone'""", (project, cmd.milestone_id)).fetchone()
        if not parent or (cmd.state == "confirmed" and parent["state"] != "confirmed"):
            raise HTTPException(422, "Check the target milestone and its confirmation")
    item_id = cmd.item_id
    if item_id is None:
        if cmd.expected_version:
            raise HTTPException(422, "Editing an item requires its ID")
        number = conn.execute("""SELECT coalesce(max(number)+1,?) FROM roadmap_items
                                 WHERE project_slug=? AND kind=?""",
                              (1 if feature else 0, project, cmd.kind)).fetchone()[0]
        item_id = f"F-{number:03d}" if feature else f"M{number}"
    else:
        prefix = "F-" if feature else "M"
        suffix = item_id.removeprefix(prefix)
        if not item_id.startswith(prefix) or not suffix.isdecimal() or len(suffix) > 12:
            raise HTTPException(422, "Invalid roadmap ID")
        number = int(suffix)
    milestone_id = cmd.milestone_id if feature else item_id
    key = (project, item_id, milestone_id)
    latest = conn.execute("""SELECT coalesce(max(revision),0) FROM roadmap_revisions
                             WHERE project_slug=? AND item_id=? AND milestone_id=?""", key).fetchone()[0]
    version = _expect(latest, cmd)
    if cmd.expected_decision_version is not None:
        decision = conn.execute("""SELECT decision_version FROM roadmap_current
                                   WHERE project_slug=? AND item_id=? AND milestone_id=?""", key).fetchone()
        if (decision[0] if decision else 0) != cmd.expected_decision_version:
            raise HTTPException(409, "The owner decision changed. Review it before saving a new revision.")
    identity = conn.execute("SELECT title FROM roadmap_items WHERE project_slug=? AND item_id=?",
                            (project, item_id)).fetchone()
    if not identity:
        conn.execute("INSERT INTO roadmap_items(project_slug,item_id,title,kind,number) VALUES (?,?,?,?,?)",
                     (project, item_id, cmd.title, cmd.kind, number))
    elif identity["title"] != cmd.title:
        raise HTTPException(409, "Use the existing title for this permanent ID")
    if not latest:
        conn.execute("INSERT INTO roadmap_targets VALUES (?,?,?)", key)
    if not feature and cmd.state != "confirmed":
        if conn.execute("""SELECT 1 FROM roadmap_current WHERE project_slug=? AND milestone_id=?
                           AND kind='feature' AND state='confirmed'""", (project, item_id)).fetchone():
            raise HTTPException(409, "Retire confirmed feature targets first")
        priority = conn.execute("""SELECT current_milestone FROM roadmap_priorities WHERE project_slug=?
                                   ORDER BY revision DESC LIMIT 1""", (project,)).fetchone()
        if priority and priority[0] == item_id:
            raise HTTPException(409, "Choose another current milestone first")
    supporting = cmd.supporting
    if supporting and not feature:
        raise HTTPException(422, "Only feature targets can be supporting work")
    if supporting is None and latest:
        supporting = conn.execute("""SELECT supporting FROM roadmap_revisions WHERE project_slug=?
            AND item_id=? AND milestone_id=? AND revision=?""", (*key, latest)).fetchone()[0]
    conn.execute("""INSERT INTO roadmap_revisions
        (project_slug,item_id,milestone_id,revision,outcome_md,criteria_json,state,position,
         author_user_id,author_key_id,created_at,supporting) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (*key, version, cmd.outcome_md, json.dumps(cmd.criteria), cmd.state, cmd.position, *author, int(bool(supporting))))
    return {"item_id": item_id, "revision": version, "milestone_id": milestone_id, "state": cmd.state}


def _priority(conn, project: str, cmd: Priority, author: tuple) -> dict:
    if cmd.current_milestone is not None and not conn.execute(
            """SELECT 1 FROM roadmap_current WHERE project_slug=? AND item_id=?
               AND kind='milestone' AND state='confirmed'""", (project, cmd.current_milestone)).fetchone():
        raise HTTPException(422, "Current milestone must be confirmed")
    version = _expect(conn.execute("""SELECT coalesce(max(revision),0) FROM roadmap_priorities
                                     WHERE project_slug=?""", (project,)).fetchone()[0], cmd)
    conn.execute("INSERT INTO roadmap_priorities VALUES (?,?,?,?,?,?,?)",
                 (project, version, cmd.current_milestone, cmd.priority_md, *author))
    return {"current_milestone": cmd.current_milestone, "revision": version}


def _document(conn, project: str, cmd: Document, author: tuple, *, producer_label=None) -> dict:
    head = conn.execute("""SELECT kind,revision,decision_version FROM studio_current_documents
                           WHERE project_slug=? AND document_id=?""", (project, cmd.document_id)).fetchone()
    version = _expect(head["revision"] if head else 0, cmd)
    if isinstance(cmd, LibraryEdition):
        if (head["decision_version"] if head else 0) != cmd.expected_decision_version:
            raise HTTPException(409, "Owner decision changed. Read the latest edition before saving.")
        if head and cmd.source_commit:
            raise HTTPException(422, "Source commit is only valid on initial import")
        if any(not v.strip() or "\x00" in v for v in (cmd.body_md, cmd.title, cmd.kind, cmd.document_id)):
            raise HTTPException(422, "Document fields must contain text without null characters")
        if cmd.document_id.strip() != cmd.document_id or cmd.kind.strip() != cmd.kind:
            raise HTTPException(422, "Remove surrounding whitespace from document ID and kind")
    if head and head["kind"] != cmd.kind:
        raise HTTPException(409, "Document kind cannot change")
    if not head:
        conn.execute("INSERT INTO studio_documents VALUES (?,?,?)", (project, cmd.document_id, cmd.kind))
    key = (project, cmd.document_id, version)
    conn.execute("""INSERT INTO studio_document_revisions
        (project_slug,document_id,revision,title,body_md,author_user_id,author_key_id,created_at,producer_label)
        VALUES (?,?,?,?,?,?,?,?,?)""", (*key, cmd.title, cmd.body_md, *author, producer_label))
    conn.executemany("INSERT INTO studio_document_links VALUES (?,?,?,?,?)",
                     [(*key, item, None) for item in cmd.item_ids] +
                     [(*key, None, wo) for wo in cmd.work_orders])
    result = {"document_id": cmd.document_id, "revision": version}
    if isinstance(cmd, LibraryEdition) and cmd.source_commit:
        result["source_commit"] = cmd.source_commit
    return result


def _publish_edition(conn, project, actor, cmd: LibraryEdition, author):
    # Resolve attribution from the authenticated connection. Neither a label
    # supplied by the caller nor possession of an owner's key is a decision.
    producer = None
    if not cmd.source_commit and actor.kind == "agent" and actor.scoped_project_slug == project:
        producer = db.producer_profile(conn, project, actor.api_key_id)
    label = producer["label"] if producer else None
    result = _document(conn, project, cmd, author, producer_label=label)
    if (not cmd.source_commit and actor.kind in ("owner", "friend")
            and actor.api_key_id is None and actor.user_id == project_owner_id(conn, project)):
        accepted = _decision(conn, project, Decision(
            target="document", target_id=cmd.document_id, revision=result["revision"],
            expected_version=0, idempotency_key=cmd.idempotency_key, decision="accepted",
            evidence_md="Saved by the game director."), author)
        result["decision_id"] = accepted["decision_id"]
    edition = conn.execute("""SELECT approval_status,decision_version,producer_label
        FROM studio_current_documents WHERE project_slug=? AND document_id=?""",
        (project, cmd.document_id)).fetchone()
    return dict(result, **edition)


def require_target(conn, project, feature_id, milestone_id):
    if not conn.execute("""SELECT 1 FROM roadmap_current f JOIN roadmap_current m
            ON f.project_slug=m.project_slug AND f.milestone_id=m.item_id AND m.kind='milestone'
            WHERE f.project_slug=? AND f.item_id=? AND f.milestone_id=? AND f.kind='feature'
            AND f.state='confirmed' AND m.state='confirmed'""", (project, feature_id, milestone_id)).fetchone():
        raise HTTPException(422, "Choose a confirmed feature in the selected milestone for this game")


def _link(conn, project: str, cmd: FeatureOrder | Dependency) -> dict:
    if isinstance(cmd, FeatureOrder):
        if cmd.state == "confirmed":
            require_target(conn, project, cmd.feature_id, cmd.milestone_id)
        if cmd.expected_revision is not None:
            target = conn.execute("""SELECT revision FROM roadmap_current WHERE project_slug=?
                                     AND item_id=? AND milestone_id=? AND kind='feature'""",
                                  (project, cmd.feature_id, cmd.milestone_id)).fetchone()
            if not target or target[0] != cmd.expected_revision:
                raise HTTPException(409, "Feature scope changed. Review the latest revision before assigning work.")
        key = (project, cmd.feature_id, cmd.milestone_id, cmd.wo)
        current = conn.execute("""SELECT version FROM roadmap_feature_orders WHERE project_slug=?
                                  AND feature_id=? AND milestone_id=? AND wo=?""", key).fetchone()
        version = _expect(current[0] if current else 0, cmd)
        conn.execute("""INSERT INTO roadmap_feature_orders VALUES (?,?,?,?,?,?)
                        ON CONFLICT(project_slug,feature_id,milestone_id,wo) DO UPDATE SET
                        state=excluded.state,version=excluded.version""", (*key, cmd.state, version))
        return {"feature_id": cmd.feature_id, "milestone_id": cmd.milestone_id,
                "wo": cmd.wo, "version": version, "state": cmd.state}
    key = (project, cmd.waiting_wo, cmd.prerequisite_wo)
    current = conn.execute("""SELECT version FROM roadmap_dependencies WHERE project_slug=?
                              AND waiting_wo=? AND prerequisite_wo=?""", key).fetchone()
    version = _expect(current[0] if current else 0, cmd)
    conn.execute("""INSERT INTO roadmap_dependencies VALUES (?,?,?,?,?,?)
                    ON CONFLICT(project_slug,waiting_wo,prerequisite_wo) DO UPDATE SET
                    state=excluded.state,reason_md=excluded.reason_md,version=excluded.version""",
                 (*key, cmd.state, cmd.reason_md, version))
    return {"waiting_wo": cmd.waiting_wo, "prerequisite_wo": cmd.prerequisite_wo,
            "version": version, "state": cmd.state}


def _decision(conn, project: str, cmd: Decision, author: tuple) -> dict:
    is_item = cmd.target == "item"
    milestone = cmd.milestone_id
    if is_item and cmd.target_id.startswith("M"):
        if milestone is not None and milestone != cmd.target_id:
            raise HTTPException(422, "A milestone decision applies only to that milestone")
        milestone = cmd.target_id
    if (milestone is not None) != is_item:
        raise HTTPException(422, "Specify the milestone for a feature decision only")
    if is_item:
        current = conn.execute("""SELECT * FROM roadmap_current WHERE project_slug=? AND item_id=?
                                  AND milestone_id=? AND state='confirmed'""",
                               (project, cmd.target_id, milestone)).fetchone()
    else:
        current = conn.execute("""SELECT * FROM studio_current_documents WHERE project_slug=?
                                  AND document_id=?""", (project, cmd.target_id)).fetchone()
    if not current or current["revision"] != cmd.revision:
        raise HTTPException(409, "Decision requires the current confirmed revision")
    version = _expect(current["decision_version"], cmd)
    status = current["decision" if is_item else "approval_status"]
    if cmd.decision == "reopened" and status != "accepted":
        raise HTTPException(409, "Only an accepted revision can be reopened")
    criteria = json.loads(current["criteria_json"]) if is_item else []
    known_checks = {str(i) for i in range(1, len(criteria) + 1)}
    if not known_checks.issuperset(cmd.check_evidence) or any(not v.strip() for v in cmd.check_evidence.values()):
        raise HTTPException(422, "Check evidence must refer to this revision's criteria")
    result = conn.execute("""INSERT INTO studio_decisions
        (project_slug,item_id,milestone_id,document_id,revision,version,decision,evidence_md,check_evidence_json,
         actor_user_id,decided_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (project, cmd.target_id if is_item else None, milestone, None if is_item else cmd.target_id,
         cmd.revision, version, cmd.decision, cmd.evidence_md, json.dumps(cmd.check_evidence),
         author[0], author[2]))
    return {"target": cmd.target, "target_id": cmd.target_id, "milestone_id": milestone, "revision": cmd.revision,
            "version": version, "decision": cmd.decision, "decision_id": result.lastrowid}


def apply_change(conn: sqlite3.Connection, project: str, actor: Actor, cmd: Command) -> dict:
    """Use a fresh authenticated Actor and db.get_conn(immediate=True). Caller commits the transaction."""
    if not conn.in_transaction:
        conn.execute("BEGIN IMMEDIATE")
    _require_access(conn, project, actor, cmd)
    reserved = ("work-order", "work-order-archive")
    if ((isinstance(cmd, Document) and (cmd.document_id.lower().split("/")[0] in reserved
                                      or cmd.kind.lower() in reserved))
            or (isinstance(cmd, Decision) and cmd.target == "document"
                and cmd.target_id.lower().split("/")[0] in reserved)):
        raise HTTPException(409, "Use the work order editor to change a native brief")
    op = "roadmap." + type(cmd).__name__.lower()
    previous = production.replay(conn, project, actor, op, cmd)
    if previous is not None:
        return previous
    author = actor.user_id, actor.api_key_id, db.utc_now()
    conn.execute("SAVEPOINT roadmap_change")
    try:
        if isinstance(cmd, Item):
            result = _item(conn, project, cmd, author)
        elif isinstance(cmd, Priority):
            result = _priority(conn, project, cmd, author)
        elif isinstance(cmd, LibraryEdition):
            result = _publish_edition(conn, project, actor, cmd, author)
        elif isinstance(cmd, Document):
            result = _document(conn, project, cmd, author)
        elif isinstance(cmd, Decision):
            result = _decision(conn, project, cmd, author)
        else:
            result = _link(conn, project, cmd)
        subject = next((result[k] for k in ("item_id", "document_id", "target_id", "feature_id",
                                             "waiting_wo") if k in result), project)
        seq = production.record_event(conn, project, op, subject, result, actor)
        result["event_seq"] = seq
        production.remember(conn, project, actor, op, cmd, result)
    except Exception as exc:
        conn.execute("ROLLBACK TO roadmap_change")
        if isinstance(exc, sqlite3.IntegrityError) and str(exc).startswith("STATE_"):
            from state_tracking import StateConflict
            raise StateConflict(str(exc)) from exc
        if isinstance(exc, sqlite3.IntegrityError):
            message = "Dependency cycle" if "Dependency cycle" in str(exc) else "Invalid or duplicate project reference or value"
            raise HTTPException(422, message) from exc
        raise
    finally:
        conn.execute("RELEASE roadmap_change")
    return result
