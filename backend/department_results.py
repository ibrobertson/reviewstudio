"""Producer-submitted department returns. No review, queue, decision or claim writes."""
import hashlib
import json
import re
import shutil
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, ValidationError

import assignments
from auth import can_contribute, permission_for_dept
import claims
import db
import production
import storage
from work_queue import tool

router = APIRouter(prefix="/api/projects/{game}/production/results")
Label = Annotated[str, Field(min_length=1, max_length=2000)]
Identifier = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)


class Check(Strict):
    name: Label
    criterion_id: str = Field("", max_length=240, description="Copy from result_template. Omit for an extra check.")
    outcome: Literal["pass", "fail", "not_run"]
    evidence_ids: list[Identifier] = Field(default_factory=list, max_length=40)


class Evidence(Strict):
    id: Identifier
    kind: Literal["text", "screenshot", "video", "audio", "file"]
    description: Label
    filename: str = Field("", max_length=180, description="Media basename. Supply matching files through local MCP.")


class Report(Strict):
    wo: str = Field(pattern=r"^WO-[0-9]+$")
    assignment_revision: str = Field(pattern=r"^[0-9a-f]{64}$")
    role: str = Field(min_length=1, max_length=80)
    reviewed_result_ids: list[int] = Field(default_factory=list, max_length=50)
    editor_decision: Literal["READY", "ALREADY ANSWERED", "INTERNAL", "RETURN", "ESCALATE"] | None = None
    status: Literal["done", "partial", "blocked"]
    summary: str = Field(min_length=1, max_length=8000)
    revision: str = Field("", max_length=100, description="Full Git commit for changed files")
    changed_paths: list[Label] = Field(max_length=1000)
    checks_and_results: list[Check] = Field(max_length=500)
    evidence: list[Evidence] = Field(max_length=40)
    remaining_risks: list[Label] = Field(max_length=40)
    next_step: Label


class Submit(Strict):
    project: str = Field(min_length=1)
    claim_id: int = Field(gt=0)
    expected_key_id: int | None = Field(None, gt=0)
    worker_run_id: int | None = Field(None, gt=0, description="Include with its version to finish the department run.")
    worker_run_version: int | None = Field(None, gt=0)
    idempotency_key: str = Field(min_length=8, max_length=100)
    result: Report


class Receipt(Submit):
    file_hashes: dict[str, str]


class History(Strict):
    project: str = Field(min_length=1)
    wo: str = Field(pattern=r"^WO-[0-9]+$")
    before_id: int | None = Field(None, gt=0)
    limit: int = Field(10, ge=1, le=50)


def _check_media(kind, upload):
    """Reject mislabeled files. The bytes remain private downloads, never executable page content."""
    head = upload.file.read(16)
    upload.file.seek(0)
    try:
        if kind == "screenshot":
            with Image.open(upload.file, formats=["PNG", "JPEG", "WEBP"]) as image:
                image.verify()
        if kind == "video" and not (head[4:8] == b"ftyp" or head.startswith(b"\x1aE\xdf\xa3")):
            raise HTTPException(422, "Expected MP4, MOV or WebM video")
        if kind == "audio" and not (head.startswith((b"ID3", b"fLaC", b"OggS", b"\xff"))
                                     or head[8:12] == b"WAVE" or head[4:8] == b"ftyp"):
            raise HTTPException(422, "Expected a supported audio recording")
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise HTTPException(422, "Expected a valid PNG, JPEG or WebP screenshot") from exc
    finally:
        upload.file.seek(0)


def _validate_assignment(report, package):
    if not package["order"] or report.wo != package["order"]["wo"]:
        raise HTTPException(409, "A matching work order checkout is required")
    if report.assignment_revision != package["assignment_revision"]:
        raise HTTPException(409, "Assignment changed. Refresh get_assignment and reconcile the return.")
    if report.role not in package["result_roles"]:
        raise HTTPException(422, "Use a registered department role from get_assignment")


def _validate(report, package, attached, *, specialist=False):
    claim = package["checkout"]
    if report.editor_decision == "READY" and claim["state"] == "active":
        gate = package["workflow"]["review"]
        if gate["state"] != "unmanaged" and (not gate.get("reviewed_result_ids") or
                sorted(report.reviewed_result_ids) != gate["reviewed_result_ids"]):
            raise HTTPException(409, "Department results changed. Refresh the editor template and recheck evidence.")
    if (report.editor_decision or report.reviewed_result_ids) and report.role != "review-editor":
        raise HTTPException(422, "Only review-editor may record editorial clearance")
    if report.changed_paths and (specialist or report.role in ("code-reviewer", "review-editor")):
        raise HTTPException(422, "Read-only reviewers cannot claim changes")
    for path in report.changed_paths:
        if (claims.normalize_paths([path], validate=True) != [path] or any(ord(c) < 32 for c in path)
                or not any(path == p or path.startswith(p + "/") for p in claim["paths"])):
            raise HTTPException(422, f"Changed path outside the reservation or noncanonical: {path}")
    if len(set(report.changed_paths)) != len(report.changed_paths):
        raise HTTPException(422, "List each changed path once")
    if report.revision and not re.fullmatch(r"[0-9a-fA-F]{40}|[0-9a-fA-F]{64}", report.revision):
        raise HTTPException(422, "Use a full Git commit or leave revision empty for unfinished work")
    evidence = {e.id: e for e in report.evidence}
    if len(evidence) != len(report.evidence):
        raise HTTPException(422, "Evidence IDs must be unique")
    filenames = set()
    gaps = []
    for e in report.evidence:
        if e.kind == "text":
            if e.filename:
                raise HTTPException(422, "Text evidence has no filename")
            continue
        if (not e.filename or any(c in e.filename for c in '/\\:"') or e.filename in (".", "..")
                or any(ord(c) < 32 for c in e.filename) or e.filename in filenames):
            raise HTTPException(422, "Use a distinct basename for each file")
        filenames.add(e.filename)
        if e.filename not in attached:
            gaps.append(f"Missing attachment · {e.filename}")
        else:
            _check_media(e.kind, attached[e.filename])
    requested = package["presentation_evidence"].get(report.role, [])
    supplied = {e.kind for e in report.evidence if e.filename in attached}
    if any(e.kind == "file" and e.filename.lower().endswith(".glb") and e.filename in attached
           for e in report.evidence):
        supplied.add("glb")
    if requested and not supplied.intersection(requested):
        gaps.append("Missing presentation evidence · " + " or ".join(requested))
    if set(attached) - filenames:
        raise HTTPException(422, "Every uploaded file needs a matching evidence entry")
    expected = {c["criterion_id"]: c["name"] for c in package["result_template"]["checks_and_results"]}
    if specialist and not any(c.criterion_id for c in report.checks_and_results):
        # Visiting specialists assess the requested question, not unrelated gameplay criteria.
        expected.clear()
    if report.role == "review-editor":
        # The editor verifies the presentation, not the feature's implementation.
        if not any(c.criterion_id for c in report.checks_and_results):
            expected.clear()
        if report.editor_decision != "READY":
            gaps.append("Review editor has not cleared this package")
    for check in report.checks_and_results:
        if check.criterion_id and expected.pop(check.criterion_id, None) != check.name:
            raise HTTPException(422, "Unknown, repeated or altered criterion. Use result_template.")
        if not set(check.evidence_ids) <= evidence.keys():
            raise HTTPException(422, "Unknown evidence ID in check")
        if check.outcome != "pass":
            gaps.append(f"{'Failed' if check.outcome == 'fail' else 'Not run'} · {check.name}")
        if not check.evidence_ids and check.outcome != "not_run":
            gaps.append(f"Missing evidence · {check.name}")
    gaps.extend(f"Missing criterion · {name}" for name in expected.values())
    if not report.checks_and_results:
        gaps.append("No checks reported")
    if not evidence:
        gaps.append("No evidence supplied")
    if report.changed_paths and not report.revision:
        gaps.append("Missing commit for changed files")
    if report.status != "done":
        gaps.append("Department work is " + report.status)
    if package["waits_for"]:
        gaps.append("Waiting for " + ", ".join(package["waits_for"]))
    return gaps


def _draft(report, package, gaps):
    order = package["order"]
    labels = [r["round_label"] or "" for r in package["reviews"]]
    previous = [int(m[1]) for label in labels if (m := re.match(r"Round\s+(\d{1,6})\b", label, re.I))]
    next_round = max(previous, default=len(labels)) + 1
    focus = [c.name for c in report.checks_and_results if c.criterion_id]
    return {"work_order": order["wo"], "title": order["title"], "dept": package["dept"],
            "round_label": f"Round {next_round}",
            "note": report.summary + "\n\nWhat to evaluate\n" + ("\n".join(focus) or report.next_step),
            "commit_sha": report.revision, "branch": package["checkout"]["branch"],
            "files": [e.filename for e in report.evidence if e.filename],
            "captions": {e.filename: e.description for e in report.evidence if e.filename},
            "needs_follow_up": bool(gaps or report.remaining_risks)}


def _save(conn, actor, args, package, attached, folder):
    import department_exchange
    result = args.result
    _validate_assignment(result, package)
    request_id = None
    production._order_writer(conn, args.project, result.wo, actor, None, None)
    if (args.worker_run_id is None) != (args.worker_run_version is None):
        raise HTTPException(422, "Provide both worker_run_id and worker_run_version")
    if args.worker_run_id is not None:
        run = conn.execute("""SELECT * FROM production_worker_runs WHERE project_slug=? AND wo=? AND id=?""",
                           (args.project, result.wo, args.worker_run_id)).fetchone()
        if not run or not production._run_matches_claim(run, package["checkout"]) or (
                run["role"] and run["role"] != result.role):
            raise HTTPException(409, "Worker run does not match this checkout and role")
        request_id = department_exchange.worker_link(conn, run["id"])
    if result.role in package["specialist_roles"] and not request_id:
        raise HTTPException(422, "Include the specialist worker run and version")
    gaps = _validate(result, package, attached, specialist=bool(request_id))
    if args.worker_run_id is not None:
        # A worker returning is distinct from the producer advancing or accepting the WO.
        production.progress(conn, actor, production.Progress(
            project=args.project, wo=result.wo, claim_id=args.claim_id, worker_run_id=args.worker_run_id,
            expected_version=args.worker_run_version, role=result.role, client=run["client"],
            revision=result.revision, branch=package["checkout"]["branch"], gate=run["gate"],
            state="done" if result.status == "done" else "interrupted", next_step=result.next_step,
            incomplete_checks=gaps[:40], evidence=[e.description for e in result.evidence],
            note=result.summary[:4000], idempotency_key=args.idempotency_key))
    if attached:
        storage.enforce_project_quota(conn, args.project, sum(f.size for f in attached.values()))
        folder.mkdir(parents=True)
    record = result.model_dump()
    if request_id:
        record["department_request_id"] = request_id
    for e in record["evidence"]:
        up = attached.get(e["filename"])
        if up:
            with (folder / e["id"]).open("xb") as dest:
                shutil.copyfileobj(up.file, dest)
            e.update(size=up.size, sha256=args.file_hashes[e["filename"]])
    claim = package["checkout"]
    now = db.utc_now()
    record.update(format="reviewstudio.department-result", version=1, created_at=now, claim_id=args.claim_id,
                  worker_run_id=args.worker_run_id, producer=claim["claimed_by_name"],
                  agent=claim["agent_name"] or actor.api_key_name, dept=package["dept"],
                  order=package["order"], documents=package["documents"], targets=package["targets"],
                  brief_reference={k:v for k,v in (package["brief"] or {}).items() if k != "body_md"},
                  checks=package["checks"], reserved_paths=claim["paths"], branch=claim["branch"],
                  feedback_ids=[f["id"] for f in package["pending_feedback"]],
                  gaps=gaps, review_draft=_draft(result, package, gaps))
    # Only unrun implementation checks may remain on a visual-only partial.
    deferred = {"Department work is partial", *(f"Not run · {c.name}" for c in result.checks_and_results
                                                if c.outcome == "not_run")}
    saved = dict(record, storage_key=folder.name if attached else "", evidence_revision=package.get("evidence_revision"),
                 study_only=result.status == "partial" and set(gaps) <= deferred)
    cur = conn.execute("""INSERT INTO department_results(project_slug,wo,dept,claim_id,worker_run_id,
        assignment_revision,producer_user_id,producer_key_id,created_at,record_json)
        VALUES (?,?,?,?,?,?,?,?,?,?)""", (args.project, result.wo, package["dept"], args.claim_id,
        args.worker_run_id, result.assignment_revision, actor.user_id, actor.api_key_id, now, json.dumps(saved)))
    production.record_event(conn, args.project, "department_result", result.wo,
                            {"result_id": cur.lastrowid, "claim_id": args.claim_id}, actor)
    import workflow
    return {"result_id": cur.lastrowid, "wo": result.wo, "gaps": gaps, "review_draft": record["review_draft"],
            "workflow": workflow.status(conn, package),
            "published": False}


def _submit(args, req, uploads=()):
    attached = {u.filename: u for u in uploads}
    if len(attached) != len(uploads) or len(uploads) > 40:
        raise HTTPException(422, "Upload up to 40 distinct files")
    hashes = {}
    for name, up in attached.items():
        if not up.size or up.size > db.MAX_FILE_BYTES:
            raise HTTPException(413, "Empty or oversized evidence file")
        hashes[name] = hashlib.file_digest(up.file, "sha256").hexdigest()
        up.file.seek(0)
    args = Receipt(**args.model_dump(), file_hashes=hashes)
    if args.project in (".", "..") or "/" in args.project or "\\" in args.project:
        raise HTTPException(422, "Invalid game")
    folder = db.UPLOADS_DIR / args.project / ".department-results" / uuid4().hex
    try:
        with db.get_conn(immediate=True) as conn:
            actor = production._write_context(conn, req, args.project)
            if actor.kind != "agent" or not actor.api_key_id:
                raise HTTPException(403, "Submit through the holding producer key")
            if args.expected_key_id is not None and actor.api_key_id != args.expected_key_id:
                raise HTTPException(409, "Producer key changed")
            package = assignments.build(conn, actor, args.project, args.claim_id, False)
            replay = production.replay(conn, args.project, actor, "submit_department_result", args)
            if replay:
                # A receipt is immutable, but the holder may have corrected the evidence since.
                return dict(replay, workflow=package["workflow"])
            import producer_pool
            producer_pool.require_current(conn, args.project, args.claim_id)
            if package["checkout"]["state"] != "active":
                raise HTTPException(409, "Only an active checkout can submit new results")
            receipt = _save(conn, actor, args, package, attached, folder)
            return production.remember(conn, args.project, actor, "submit_department_result", args, receipt)
    except Exception:
        if attached and folder.is_dir():
            shutil.rmtree(folder)
        raise


@tool(Submit)
def submit_department_result(args, req):
    """Append a worker's filled get_assignment result_template. Flag gaps and draft a review without publishing.
    Use the current active checkout and a stable retry key. Use local MCP for file uploads."""
    return _submit(args, req)


@router.post("")
def upload(game: str, request: Request, metadata: str = Form(...), files: list[UploadFile] = File(...)):
    try:
        args = Submit.model_validate_json(metadata)
    except ValidationError as exc:
        raise HTTPException(422, "Invalid department result") from exc
    if args.project != game:
        raise HTTPException(409, "Game mismatch")
    return _submit(args, request, files)


def _authorize(conn, actor, game, wo, dept):
    order = conn.execute("SELECT dept FROM production_orders WHERE project_slug=? AND wo=?", (game, wo)).fetchone()
    if not all(can_contribute(permission_for_dept(actor, game, d)) for d in {dept, order["dept"] if order else dept}):
        raise HTTPException(403, "Work order contributor access required")


def _record(row):
    data = json.loads(row["record_json"])
    data.pop("storage_key")
    for evidence in data["evidence"]:
        if evidence.get("sha256"):
            evidence["download"] = (f"/api/projects/{row['project_slug']}/production/results/"
                                    f"{row['wo']}/{row['id']}/{evidence['id']}")
    return dict(data, result_id=row["id"])


@tool(History)
def get_department_results(args, req):
    """Read a WO's department returns, evidence, unresolved checks and unpublished review drafts, newest first."""
    actor = production._authorize_read(req, args.project)
    with production.read_only_conn() as conn:
        conn.execute("BEGIN")
        results = []
        for row in conn.execute("""SELECT * FROM department_results WHERE project_slug=? AND wo=?
                AND (? IS NULL OR id<?) ORDER BY id DESC LIMIT ?""",
                (args.project, args.wo, args.before_id, args.before_id, args.limit + 1)):
            _authorize(conn, actor, args.project, args.wo, row["dept"])
            results.append(_record(row))
        return {"results": results[:args.limit],
                "next_before_id": results[args.limit-1]["result_id"] if len(results) > args.limit else None}


@router.get("/{wo}")
def history(game: str, wo: str, request: Request, before_id: int | None = None):
    if not claims.WO_NUM_RE.fullmatch(wo) or (before_id is not None and before_id < 1):
        raise HTTPException(422, "Invalid work order or cursor")
    return get_department_results(History(project=game, wo=wo, before_id=before_id), request)


@router.get("/{wo}/{result_id}/{evidence_id}")
def download(game: str, wo: str, result_id: int, evidence_id: str, request: Request):
    actor = production._authorize_read(request, game)
    with production.read_only_conn() as conn:
        row = conn.execute("SELECT * FROM department_results WHERE project_slug=? AND wo=? AND id=?",
                           (game, wo, result_id)).fetchone()
        if row:
            _authorize(conn, actor, game, wo, row["dept"])
            record = json.loads(row["record_json"])
            for item in record["evidence"]:
                if item["id"] == evidence_id and item.get("sha256"):
                    path = db.UPLOADS_DIR / game / ".department-results" / record["storage_key"] / item["id"]
                    if path.is_file():
                        return FileResponse(path, filename=item["filename"], media_type="application/octet-stream",
                                            headers={**storage.FILE_SECURITY_HEADERS, "Cache-Control": "private, no-store"})
    raise HTTPException(404, "Evidence not found")


class CreativeQuestion(Strict):
    project: str = Field(min_length=1)
    claim_id: int = Field(gt=0)
    editor_result_id: int = Field(gt=0)
    media_result_id: int = Field(gt=0)
    captions: dict[Identifier, Label] = Field(min_length=1, max_length=12,
        description="Evidence IDs from the media result mapped to director-facing captions, in display order.")
    question: Label
    options: list[Label] = Field(default_factory=list, max_length=12)
    note: Label
    idempotency_key: str = Field(min_length=8, max_length=100)


def cleared_study(conn, actor, args):
    package = assignments.build(conn, actor, args.project, args.claim_id, False)
    gate = package["workflow"]["creative_question"] or {}
    if gate.get("state") != "ready" or gate["editor_result_id"] != args.editor_result_id:
        raise HTTPException(409, {"error": "creative_question_not_ready", "current": gate})
    eligible = next((r for r in gate["media"] if r["result_id"] == args.media_result_id), None)
    if not eligible:
        raise HTTPException(409, "Use the media result listed in workflow.creative_question.media")
    if not args.captions.keys() <= set(eligible["evidence_ids"]):
        raise HTTPException(422, "Choose the listed screenshot or video evidence IDs")
    return package, gate


@tool(CreativeQuestion)
async def ask_creative_question(args, req):
    """Publish a cleared creative question directly from saved visual evidence. Use workflow.creative_question
    and get_department_results. No stage change, Git delivery, new upload or approval of implementation."""
    import asyncio
    from contextlib import ExitStack
    from routers import reviews

    def prepare():
        with db.get_conn(immediate=True) as conn:
            actor = production._write_context(conn, req, args.project)
            if actor.kind != "agent" or not actor.api_key_id:
                raise HTTPException(403, "Use the holding producer key")
            prior = production.replay(conn, args.project, actor, "ask_creative_question", args)
            if prior:
                return prior, None
            package, gate = cleared_study(conn, actor, args)
            order = package["order"]
            row = conn.execute("""SELECT dept,record_json FROM department_results WHERE id=? AND project_slug=?
                AND wo=? AND claim_id=? AND producer_user_id=? AND producer_key_id=? AND id<?""",
                (args.media_result_id, args.project, order["wo"], args.claim_id, actor.user_id,
                 actor.api_key_id, args.editor_result_id)).fetchone()
            if not row:
                raise HTTPException(409, "Use evidence from this checkout reviewed before editorial clearance")
            _authorize(conn, actor, args.project, order["wo"], row["dept"])
            record = json.loads(row["record_json"])
            if record["revision"].lower() != gate["revision"]:
                raise HTTPException(409, "Use the cleared study revision")
            evidence = {e["id"]: e for e in record["evidence"] if e.get("sha256")
                        and e["kind"] in ("video", "screenshot")}
            if not args.captions.keys() <= evidence.keys():
                raise HTTPException(422, "Choose existing video or screenshot evidence IDs")
            folder = db.UPLOADS_DIR / args.project / ".department-results" / record["storage_key"]
            media = [(folder / eid, evidence[eid]) for eid in args.captions]
            metadata = dict(project=args.project, title=order["title"], dept=package["dept"], work_order=order["wo"],
                            round_label=f"Creative question · {len(package['reviews'])+1}",
                            note="Creative direction only. Implementation checks remain separate.\n\n" + args.note,
                            questions=[dict(q=args.question, options=args.options)],
                            captions={e["filename"]: args.captions[e["id"]] for _, e in media})
            return json.dumps(metadata), media

    def open_files(stack, media):
        uploads = []
        for path, item in media:
            if not path.is_file():
                raise HTTPException(409, "Saved evidence is missing")
            f = stack.enter_context(path.open("rb"))
            if hashlib.file_digest(f, "sha256").hexdigest() != item["sha256"]:
                raise HTTPException(409, "Saved evidence changed. Recheck the study.")
            f.seek(0)
            uploads.append(UploadFile(f, filename=item["filename"], size=item["size"]))
        return uploads

    metadata, media = await asyncio.to_thread(prepare)
    if media is None:
        return metadata
    with ExitStack() as stack:
        files = await asyncio.to_thread(open_files, stack, media)
        return await reviews.publish_review(req, metadata, files, [], expected_claim=args.claim_id, study=args)
