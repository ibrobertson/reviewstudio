"""Work-order discussions. A conversation never grants a checkout, a worker slot or review access."""
import json
import re
from typing import Literal

from fastapi import APIRouter, HTTPException, Query as QueryParam, Request
from pydantic import BaseModel, ConfigDict, Field

import auth
import claims
import db
import events
import notifications
import producer_brief
import production
import session_limits
import workflow

router = APIRouter(prefix="/api/projects/{game}/production/requests-to-departments")


def init_schema(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS department_requests (
        id INTEGER PRIMARY KEY, project_slug TEXT NOT NULL REFERENCES projects(slug) ON DELETE CASCADE,
        wo TEXT NOT NULL, source_dept TEXT NOT NULL, target_dept TEXT NOT NULL, role TEXT NOT NULL,
        kind TEXT NOT NULL CHECK(kind IN ('consultation','collaboration','review','escalation')),
        required INTEGER NOT NULL CHECK(required IN (0,1)), state TEXT NOT NULL
            CHECK(state IN ('open','escalated','resolved','cancelled')),
        subject TEXT NOT NULL, revision TEXT NOT NULL DEFAULT '', version INTEGER NOT NULL DEFAULT 1,
        requester_id INTEGER NOT NULL, requester_key INTEGER, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")
    conn.execute("""CREATE INDEX IF NOT EXISTS idx_department_queue
        ON department_requests(project_slug,wo,state,required)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS department_worker_links (
        worker_run_id INTEGER PRIMARY KEY REFERENCES production_worker_runs(id) ON DELETE CASCADE,
        request_id INTEGER NOT NULL REFERENCES department_requests(id) ON DELETE CASCADE,
        request_version INTEGER NOT NULL)""")
    conn.execute("""CREATE INDEX IF NOT EXISTS idx_department_workers
        ON department_worker_links(request_id,worker_run_id)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS department_messages (
        request_id INTEGER NOT NULL REFERENCES department_requests(id) ON DELETE CASCADE,
        version INTEGER NOT NULL, action TEXT NOT NULL, author TEXT NOT NULL, user_id INTEGER NOT NULL,
        key_id INTEGER, message TEXT NOT NULL, related_wo TEXT NOT NULL, revision TEXT NOT NULL,
        result_id INTEGER, created_at TEXT NOT NULL, PRIMARY KEY(request_id,version))""")


class Query(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    project: str = Field(min_length=1)
    wo: str = Field("", max_length=40)
    request_id: int | None = Field(None, gt=0)
    department: str = Field("", max_length=80)
    include_closed: bool = False


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    project: str = Field(min_length=1)
    action: Literal["open", "reply", "resolve", "escalate", "decide", "return", "reopen", "cancel"]
    message: str = Field(min_length=1, max_length=4000)
    idempotency_key: str = Field(min_length=8, max_length=100)
    request_id: int | None = Field(None, gt=0)
    expected_version: int | None = Field(None, gt=0)
    wo: str = Field("", max_length=40)
    kind: Literal["consultation", "collaboration", "review", "escalation"] | None = None
    target_dept: str = Field("", max_length=80)
    role: str = Field("", max_length=80)
    required: bool = False
    related_wo: str = Field("", max_length=40)
    revision: str = Field("", max_length=64)
    result_id: int | None = Field(None, gt=0)


def _member(actor, project, dept):
    return bool(dept and auth.can_contribute(auth.permission_for_dept(actor, project, dept)))


def _lead(actor, project):
    return auth.can_decide(auth.permission_for_project(actor, project))


def _can_read(actor, r):
    return (_member(actor, r["project_slug"], r["source_dept"]) or
            _member(actor, r["project_slug"], r["target_dept"]) or _lead(actor, r["project_slug"]))


def _registry(conn, game):
    row = conn.execute("SELECT departments_json FROM projects WHERE slug=?", (game,)).fetchone()
    return producer_brief.departments({"departments": json.loads(row[0] or "[]") or db.DEFAULT_DEPARTMENTS})


def _director(conn, game, actor):
    return actor.kind in ("owner", "friend") and actor.user_id == auth.project_owner_id(conn, game)


def _requester(actor, r):
    return (r["requester_id"], r["requester_key"]) == (actor.user_id, actor.api_key_id)


def _actions(actor, r, director):
    game = r["project_slug"]
    lead = _lead(actor, game)
    if r["state"] in ("resolved", "cancelled"):
        return ["reopen"] if lead or _member(actor, game, r["source_dept"]) else []
    choices = ["reply"]
    if r["state"] == "escalated":
        if director:
            choices += ["return"] if r["kind"] == "review" else ["decide"]
            if r["kind"] != "escalation" and "return" not in choices:
                choices.append("return")
            choices.append("cancel")
        return choices
    if ((_member(actor, game, r["target_dept"]) and not _requester(actor, r))
            or (actor.api_key_id and r["role"] and _member(actor, game, r["source_dept"]))):
        choices.append("resolve")
    if r["required"] or lead or _member(actor, game, r["source_dept"]):
        choices.append("escalate")
    if director or (not r["required"] and (lead or _requester(actor, r))):
        choices.append("cancel")
    return choices


def _summary(actor, r, director):
    result = {k: r[k] for k in ("id","wo","source_dept","target_dept","role","kind","state","subject",
                                 "revision","version","created_at","updated_at")}
    result.update(required=bool(r["required"]), actions=_actions(actor, r, director),
                  needs_result=bool(actor.api_key_id and _requester(actor, r)))
    return result


def queue(conn, game, actor, *, wo="", department="", request_id=None, include_closed=False):
    director = _director(conn, game, actor)
    sql = "SELECT * FROM department_requests WHERE project_slug=?"
    values = [game]
    for col, value in (("wo", wo), ("id", request_id), ("target_dept", department)):
        if value:
            sql += f" AND {col}=?"
            values.append(value)
    if not include_closed and not request_id:
        sql += " AND state IN ('open','escalated')"
    rows = conn.execute(sql + " ORDER BY state='escalated' DESC,required DESC,updated_at DESC,id DESC", values)
    return [_summary(actor, r, director) for r in rows if _can_read(actor, r)]


def invited(conn, game, wo, dept, registry):
    """Only an explicit request can add a visiting specialist to this assignment."""
    return sorted({r["role"] for r in conn.execute("""SELECT role,target_dept FROM department_requests
        WHERE project_slug=? AND wo=? AND source_dept=? AND state='open' AND role<>''""", (game, wo, dept))
        if r["role"] != "producer" and r["role"] in registry.get(r["target_dept"], ())})


def bind_worker(conn, body, claim, worker_id):
    """Bind the specialist to one question and one review pass under the reservation lock."""
    if not body.department_request_id:
        return
    if not claim or body.state != "running" or body.paths or not body.role:
        raise HTTPException(422, "Reserve a named specialist on this checkout without edit paths")
    r = conn.execute("""SELECT d.id,d.version FROM department_requests d
        JOIN production_orders o ON o.project_slug=d.project_slug AND o.wo=d.wo AND o.dept=d.source_dept
        WHERE d.id=? AND d.project_slug=? AND d.wo=? AND d.role=? AND d.state='open'""",
        (body.department_request_id, body.project, claim["work_order"], body.role)).fetchone()
    if not r:
        raise HTTPException(409, "Choose an open request on this checkout for the named specialist")
    conn.execute("INSERT INTO department_worker_links VALUES(?,?,?)", (worker_id, r["id"], r["version"]))


def worker_link(conn, run_id, *, active=True):
    link = conn.execute("""SELECT l.request_id,d.state,EXISTS(SELECT 1 FROM department_messages m
        WHERE m.request_id=l.request_id AND m.version>l.request_version AND m.action IN ('reopen','return')) stale
        FROM department_worker_links l JOIN department_requests d ON d.id=l.request_id
        WHERE l.worker_run_id=?""", (run_id,)).fetchone()
    if link and active and (link["state"] != "open" or link["stale"]):
        raise HTTPException(409, "This specialist pass ended. Check the discussion and reserve a fresh worker.")
    return link["request_id"] if link else None


def holds(conn, game, wo, revision):
    reasons = []
    for r in conn.execute("""SELECT * FROM department_requests WHERE project_slug=? AND wo=?
            AND (required=1 OR state='escalated') AND state!='cancelled' ORDER BY id""", (game, wo)):
        prefix = f"Department request #{r['id']} · "
        if r["state"] == "escalated":
            reasons.append(prefix + "waiting for a director decision.")
        elif r["state"] == "open":
            reasons.append(prefix + "waiting for " + (r["role"] or r["target_dept"]) + ".")
        elif r["kind"] == "review" and r["revision"] != (revision or "").lower():
            reasons.append(prefix + "reopen and review the current commit.")
    return reasons


def read(args, request):
    actor = production._authorize_read(request, args.project)
    with production.read_only_conn() as conn:
        conn.execute("BEGIN")
        items = queue(conn, args.project, actor, wo=claims.normalize_wo(args.wo),
                      department=args.department, request_id=args.request_id, include_closed=args.include_closed)
        if args.request_id:
            if not items:
                raise HTTPException(404, "Department request not found")
            items[0]["messages"] = [dict(m) for m in conn.execute("""SELECT version,action,author,message,
                related_wo,revision,result_id,created_at FROM department_messages WHERE request_id=? ORDER BY version""",
                (args.request_id,))]
        game = args.project
        row = conn.execute("SELECT departments_json FROM projects WHERE slug=?", (game,)).fetchone()
        departments = json.loads(row[0] or "[]") or db.DEFAULT_DEPARTMENTS
        result = {"requests": items, "departments": _registry(conn, game),
                  "names": {d["id"]: d.get("name", d["id"]) for d in departments if isinstance(d, dict) and "id" in d}}
        if args.wo and not args.request_id:
            wo = claims.normalize_wo(args.wo)
            order = _order(conn, game, wo)
            result["can_open"] = order["stage"] != "done" and _member(actor, game, order["dept"])
            claim = conn.execute("""SELECT * FROM claims WHERE project_slug=? AND work_order=?
                AND (state='in_review' OR (state='active' AND (pool_managed=1 OR expires_at>? OR id IN (SELECT claim_id FROM checkout_expiry_holds))))""", (game, wo, db.utc_now())).fetchone()
            result["can_require"] = bool(result["can_open"] and workflow.managed(conn, game, wo)
                and (_lead(actor, game) or (claim and claims.can_act_on_claim(conn, actor, claim)[0])))
        return result


def _order(conn, game, wo):
    row = conn.execute("SELECT wo,dept,stage FROM production_orders WHERE project_slug=? AND wo=?",
                       (game, wo)).fetchone()
    if not row:
        raise HTTPException(404, "Unknown work order in this game")
    return row


def _check_work(conn, actor, game, wo, order, blocking):
    if order["stage"] == "done" or conn.execute("""SELECT 1 FROM merge_locks m JOIN claims c ON c.id=m.claim_id
            WHERE m.project_slug=? AND c.work_order=?""", (game, wo)).fetchone():
        raise HTTPException(409, "This work order is already complete or being integrated")
    if blocking and not workflow.managed(conn, game, wo):
        raise HTTPException(409, "Required requests need a ReviewStudio-managed work order")
    if blocking and not _lead(actor, game):
        production._order_writer(conn, game, wo, actor, None, None)


def _open(conn, actor, body, now):
    game, wo = body.project, claims.normalize_wo(body.wo)
    if not body.kind or not claims.WO_NUM_RE.fullmatch(wo) or body.request_id or body.expected_version:
        raise HTTPException(422, "Choose a work order and a request type")
    order = _order(conn, game, wo)
    if not _member(actor, game, order["dept"]):
        raise HTTPException(403, "Source department contributor access required")
    escalation = body.kind == "escalation"
    required = body.required or escalation
    _check_work(conn, actor, game, wo, order, required)
    roles = _registry(conn, game)
    if escalation:
        if body.role or body.target_dept:
            raise HTTPException(422, "A Pow Wow goes to the game owner")
    elif body.target_dept not in roles or body.target_dept == order["dept"]:
        raise HTTPException(422, "Select a different department registered for this game")
    elif body.role and (body.role == "producer" or body.role not in roles[body.target_dept]):
        raise HTTPException(422, "Choose a registered specialist in the receiving department")
    state = "escalated" if escalation else "open"
    cur = conn.execute("""INSERT INTO department_requests(project_slug,wo,source_dept,target_dept,role,
        kind,required,state,subject,requester_id,requester_key,created_at,updated_at)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""", (game, wo, order["dept"], body.target_dept, body.role,
        body.kind, int(required), state, notifications.preview(body.message, 160), actor.user_id,
        actor.api_key_id, now, now))
    return cur.lastrowid, state, 1


def _result(conn, actor, r, body):
    if not body.result_id:
        if _requester(actor, r) or not _member(actor, body.project, r["target_dept"]):
            raise HTTPException(403, "Use an independent responder or a tracked specialist result")
        return
    if not r["role"] or not actor.api_key_id:
        raise HTTPException(422, "A linked worker result requires a named specialist and its producer")
    # Only the latest return for this question can speak for its specialist.
    record = conn.execute("""SELECT d.*,w.state AS worker_state FROM department_worker_links l
        JOIN department_results d ON d.worker_run_id=l.worker_run_id
        JOIN production_worker_runs w ON w.id=d.worker_run_id
        JOIN claims c ON c.id=d.claim_id AND c.assignment_version=w.assignment_version
        WHERE l.request_id=? AND d.project_slug=? AND d.wo=? AND d.role=? AND d.producer_key_id=?
        AND d.producer_user_id=? ORDER BY d.id DESC LIMIT 1""",
        (r["id"], body.project, r["wo"], r["role"], actor.api_key_id, actor.user_id)).fetchone()
    if (not record or record["id"] != body.result_id or record["worker_state"] != "done"
            or worker_link(conn, record["worker_run_id"]) != r["id"]):
        raise HTTPException(409, "Use a completed worker result from this request and specialist")
    import assignments
    package = assignments.build(conn, actor, body.project, record["claim_id"], False)
    report = json.loads(record["record_json"])
    if (record["assignment_revision"] != package["assignment_revision"] or report["status"] != "done"
            or report["gaps"] or report["remaining_risks"] or report["changed_paths"]
            or (r["kind"] == "review" and report["revision"].lower() != body.revision.lower())):
        raise HTTPException(409, "Resolve with the current passing read-only result for this assignment and commit")


def _update(conn, actor, body, now):
    game, action = body.project, body.action
    if not body.request_id or not body.expected_version:
        raise HTTPException(422, "Supply request_id and expected_version from the current thread")
    if body.wo or body.target_dept or body.role or body.kind or body.required:
        raise HTTPException(422, "The work order, recipient and requirement are fixed when opening a request")
    r = conn.execute("SELECT * FROM department_requests WHERE project_slug=? AND id=?",
                     (game, body.request_id)).fetchone()
    if not r or not _can_read(actor, r):
        raise HTTPException(404, "Department request not found")
    if r["version"] != body.expected_version:
        raise HTTPException(409, "The discussion changed. Read the latest message before responding.")
    if action not in _actions(actor, r, _director(conn, game, actor)):
        raise HTTPException(403, "This action is unavailable for this participant or discussion state")
    order = _order(conn, game, r["wo"])
    if action in ("escalate", "reopen"):
        # Escalating an existing hold changes its recipient, not the checkout or its gate.
        _check_work(conn, actor, game, r["wo"], order,
                    bool(r["required"]) if action == "reopen" else not r["required"])
    if action == "resolve":
        if r["kind"] == "review":
            if not re.fullmatch(r"[0-9a-fA-F]{40}|[0-9a-fA-F]{64}", body.revision):
                raise HTTPException(422, "Sign off the exact full Git commit")
        elif body.revision:
            raise HTTPException(422, "Only reviews sign off a commit")
        _result(conn, actor, r, body)
    if action in ("decide", "return") or (action == "cancel" and (r["required"] or r["state"] == "escalated")):
        production._require_director(conn, actor, game, "decide this department request")
    state = {"reopen": "escalated" if r["kind"] == "escalation" else "open", "resolve": "resolved",
             "escalate": "escalated", "decide": "resolved", "return": "open",
             "cancel": "cancelled"}.get(action, r["state"])
    conn.execute("""UPDATE department_requests SET state=?,version=version+1,revision=?,updated_at=?
        WHERE id=? AND version=?""", (state, body.revision.lower(), now, r["id"], r["version"]))
    return r["id"], state, r["version"] + 1


def change(body, request):
    game = body.project
    with db.get_conn(immediate=True) as conn:
        actor = production._write_context(conn, request, game)
        op = "update_department_request"
        receipt = production.replay(conn, game, actor, op, body)
        if receipt is not None:
            return receipt
        if body.action != "resolve" and (body.revision or body.result_id):
            raise HTTPException(422, "Only a resolution can attach a result or sign off a commit")
        related = claims.normalize_wo(body.related_wo)
        if related and not _member(actor, game, _order(conn, game, related)["dept"]):
            raise HTTPException(403, "Contributor access required to link that work order")
        now = db.utc_now()
        rid, state, version = (_open(conn, actor, body, now) if body.action == "open"
                               else _update(conn, actor, body, now))
        r = conn.execute("SELECT * FROM department_requests WHERE id=?", (rid,)).fetchone()
        if r["wo"] == related:
            raise HTTPException(422, "Link a different work order")
        binding = conn.execute("""SELECT production_lease_id FROM claims WHERE project_slug=? AND work_order=?
            AND claimed_by_key_id=? AND (state='in_review' OR (state='active' AND (pool_managed=1 OR expires_at>? OR id IN (SELECT claim_id FROM checkout_expiry_holds))))""",
            (game, r["wo"], actor.api_key_id, now)).fetchone()
        lease = session_limits.authorize(conn, game, actor.api_key_id, r["wo"], bound=binding[0] if binding else None)
        conn.execute("""INSERT INTO department_messages(request_id,version,action,author,user_id,key_id,message,
            related_wo,revision,result_id,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (rid, version, body.action, production._actor_name(actor), actor.user_id, actor.api_key_id,
             body.message, related, body.revision.lower(), body.result_id, now))
        result = dict(request_id=rid, wo=r["wo"], version=version, state=state)
        production.record_event(conn, game, "department_request", r["wo"], result, actor, lease["id"] if lease else None)
        production.remember(conn, game, actor, op, body, result)
        owner = auth.project_owner_id(conn, game)
        # Only send routing information. Opening the thread rechecks live membership.
        if state == "escalated":
            audience = {owner}
        elif body.action in ("open", "reopen", "return"):
            audience = auth.project_team_user_ids(conn, game, r["target_dept"])
        else:
            audience = {r["requester_id"], owner}
            audience.update(m[0] for m in conn.execute(
                "SELECT DISTINCT user_id FROM department_messages WHERE request_id=?", (rid,)))
            allowed = auth.project_team_user_ids(conn, game, r["source_dept"])
            if r["target_dept"]:
                allowed.update(auth.project_team_user_ids(conn, game, r["target_dept"]))
            audience &= allowed
        label = "Pow Wow" if state == "escalated" else "Department request"
        sent = notifications.notify(conn, audience, "department_request",
            title=f"{label} #{rid} · {r['wo']}", body=f"{game} · {body.action} · {state}",
            actor_name=production._actor_name(actor), actor_user_id=None if actor.api_key_id else actor.user_id,
            project_slug=game, target_type="department_request", target_id=str(rid))
    notifications.push(sent)
    events.broadcast_event("production_updated", {"project_slug": game}, owner_user_id=owner)
    return result


@router.get("")
def get_requests(game: str, request: Request, wo: str = QueryParam("", max_length=40),
                 request_id: int | None = QueryParam(None, gt=0),
                 department: str = QueryParam("", max_length=80), include_closed: bool = False):
    return read(Query(project=game, wo=wo, request_id=request_id, department=department,
                      include_closed=include_closed), request)


@router.post("")
def post_request(game: str, body: Change, request: Request):
    if game != body.project:
        raise HTTPException(422, "Project must match the route")
    return change(body, request)


TOOLS = [
    {"name": "list_department_requests", "description": "Read the shared departmental queue. Filter by wo or "
     "department. Use request_id for messages and allowed actions. Include closed requests for decisions.",
     "inputSchema": Query.model_json_schema()},
    {"name": "update_department_request", "description": "Open a consultation, collaboration, review or escalation. "
     "Reply with request_id and expected_version. Resolve a review with its full Git revision. A producer "
     "relaying its own request needs an independent worker result_id. A request grants no editing permission.",
     "inputSchema": Change.model_json_schema()},
]
HANDLERS = {"list_department_requests": lambda a, req: read(Query(**a), req),
            "update_department_request": lambda a, req: change(Change(**a), req)}
