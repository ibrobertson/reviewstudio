"""Reviews CRUD, feedback, redlines, and media/redline serving routes."""
from __future__ import annotations

import activity_log
import collaboration
import producer_recovery

import asyncio
import json
import re
import mimetypes
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from auth import (
    Actor,
    can_comment,
    can_contribute,
    can_create_project,
    can_decide,
    can_manage_project,
    owns_project,
    permission_for_dept,
    permission_for_project,
    permission_for_review,
    project_owner_id,
    require_authenticated,
    resolve_actor,
)
import claims
import session_limits
import review_flow
import review_parents
import workflow
from auth import answer_author
import db
from db import ensure_project, get_conn, utc_now
from deps import check_project_slug_allowed, require_project_or_site_admin
from events import broadcast_event
from media_utils import classify_kind, composite_redline, inspect_media, save_data_url_image
import notifications
import replies
from schemas import FeedbackIn, RedlineIn, RedlineUpdateIn, ReviewUpdate
from security import safe_resolve_under, validate_http_url, validate_review_id
from serializers import (
    answer_fields,
    VALID_REVIEW_STATUSES,
    infer_thread_and_round,
    infer_work_order,
    safe_filename,
    serialize_feedback,
    serialize_media,
    serialize_redline,
    serialize_review_summaries,
    serialize_review_summary,
    serialize_ticket,
    slugify,
)
from storage import (
    FILE_SECURITY_HEADERS,
    SAFE_IMAGE_MIMES,
    check_data_url_quota,
    default_quota_for_actor,
    enforce_project_quota,
    write_upload_limited,
)

router = APIRouter()


def _order_labels(conn, actor, rows):
    """Only expose canonical order metadata to contributors in the order department."""
    if actor.kind == "share":
        return {}
    labels = {}
    orders = {}
    for row in rows:
        if claims.WO_NUM_RE.fullmatch(row["work_order"] or ""):
            orders.setdefault(row["project_slug"], set()).add(claims.normalize_wo(row["work_order"]))
    for game, numbers in orders.items():
        import production
        for wo, order in production.order_states(conn, game).items():
            if wo in numbers and can_contribute(permission_for_dept(actor, game, order["dept"])):
                labels[game, wo] = dict(work_order_title=order["card"]["title"], work_order_dept=order["dept"],
                                        work_order_stage=order["stage"], card=order["card"])
    return labels


@router.get("/api/reviews")
def list_reviews(
    request: Request,
    project: str = Query("all"),
    dept: str = Query(""),
    status: str = Query(""),
    agent: str = Query(""),
    q: str = Query(""),
    thread_key: str = Query(""),
) -> dict[str, Any]:
    with get_conn() as conn:
        actor = resolve_actor(request, conn)
        require_authenticated(actor)
        clauses = []
        params: list[Any] = []
        if project and project != "all":
            clauses.append("project_slug = ?")
            params.append(project)
        if dept:
            clauses.append("dept = ?")
            params.append(dept)
        if status:
            clauses.append("status = ?")
            params.append(status)
        if agent:
            clauses.append("agent = ?")
            params.append(agent)
        if thread_key:
            clauses.append("thread_key = ?")
            params.append(thread_key)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = conn.execute(
            f"SELECT * FROM reviews {where} ORDER BY created_at DESC, rowid DESC", params
        ).fetchall()
        rows = [r for r in rows if permission_for_review(actor, r) is not None]
        labels = _order_labels(conn, actor, rows)
        if q.strip():
            needle = q.strip().lower()
            rows = [
                r for r in rows
                if needle in labels.get((r["project_slug"], claims.normalize_wo(r["work_order"])), {}).get("work_order_title", "").lower()
                or needle in f"{r['title']} {r['id']} {r['work_order']} {r['dept']} {r['agent']} {r['note']} {r['thread_key']}".lower()
            ]
        items = serialize_review_summaries(conn, rows)
        requested = collaboration.requested_reviewers(conn, actor, rows)
        saved = set()
        if actor.kind in ("friend", "owner"):
            saved = {r[0] for r in conn.execute("SELECT review_id FROM review_bookmarks WHERE user_id=?", (actor.user_id,))}
        for item, row in zip(items, rows):
            item["bookmarked"] = row["id"] in saved
            item["waiting_on"] = requested.get(row["id"])
            item.update(labels.get((row["project_slug"], claims.normalize_wo(row["work_order"])), {}))
            item["can_contribute"] = actor.kind != "share" and can_contribute(permission_for_review(actor, row))
        return {"reviews": items, "total": len(items)}


def _notify_new_review(conn: sqlite3.Connection, actor: Actor, review: sqlite3.Row, proj_name: str) -> set[int]:
    """New round for people who gave feedback on an earlier round of the thread; new review for the rest.

    The game's owner hears about reviews their agents or teammates post, not ones they post themselves.
    """
    audience = notifications.review_audience(conn, review)
    owner_uid = project_owner_id(conn, review["project_slug"])
    by_agent = actor.kind == "agent"
    if not by_agent and owner_uid and actor.user_id == owner_uid:
        audience.discard(owner_uid)
    earlier: set[int] = set()
    if review["thread_key"]:
        rows = conn.execute(
            """SELECT author_user_id AS uid FROM feedback_entries WHERE review_id IN
                   (SELECT id FROM reviews WHERE project_slug = ? AND thread_key = ? AND id != ?)
               UNION SELECT author_user_id FROM redlines WHERE review_id IN
                   (SELECT id FROM reviews WHERE project_slug = ? AND thread_key = ? AND id != ?)
               UNION SELECT author_user_id FROM replies WHERE review_id IN
                   (SELECT id FROM reviews WHERE project_slug = ? AND thread_key = ? AND id != ?)""",
            (review["project_slug"], review["thread_key"], review["id"]) * 3,
        ).fetchall()
        earlier = {r["uid"] for r in rows if r["uid"]} & audience
    label = f"{review['title']}" + (f" ({review['round_label']})" if review["round_label"] else "")
    common = dict(
        actor_user_id=None if by_agent else actor.user_id,
        actor_name=review["agent"] or (actor.display_name or ""),
        project_slug=review["project_slug"],
        review_id=review["id"],
    )
    sent = notifications.notify(conn, earlier, "new_round", title=f"New round: {label}", body=proj_name, **common)
    sent |= notifications.notify(
        conn, audience - earlier, "new_review", title=f"New review: {label}", body=proj_name, **common
    )
    return sent


def check_submission(conn, actor, project, work_order, thread, department):
    """Use stored scope under the write lock, including non-native and text-only submissions."""
    from production import order_states
    wo = claims.normalize_wo(work_order)
    orders = order_states(conn, project) if wo else {}
    recorded = orders.get(wo, {}).get("dept", "")
    holder = claims.active_claim_for_review(conn, dict(project_slug=project, work_order=wo,
                                                        thread_key=thread, id=""))
    scope = claims.claim_departments(conn, holder, orders) if holder else ()
    # Older games may have review rounds without a board entry or a live checkout.
    # A numbered order can span threads, while unnumbered rounds share only their thread.
    if not recorded and not holder and (wo or thread) and not can_contribute(permission_for_project(actor, project)):
        rounds = conn.execute("""SELECT work_order, dept FROM reviews WHERE project_slug=?
            AND ((? != '' AND work_order != '') OR (? = '' AND thread_key=?))""",
            (project, wo, wo, thread))
        scope = {r["dept"] for r in rounds if claims.normalize_wo(r["work_order"]) == wo}
    required = claims.checkout_departments(department, recorded, *scope)
    claims.require_checkout_access(conn, actor, project, required, wo or "this review", action="submit")
    session_limits.authorize(conn, project, actor.api_key_id, wo,
                             bound=holder["production_lease_id"] if holder else None)
    if actor.kind == "agent" and wo:
        import producer_pool
        if holder:
            producer_pool.require_current(conn, project, holder["id"])
        elif producer_pool.recovery(conn, project, wo):
            raise HTTPException(409, "Resume the saved work order before publishing")
    expected = recorded or (holder["dept"] if holder else "")
    if expected and expected != "unsure" and department != expected and (actor.kind == "agent"
            or not can_decide(permission_for_project(actor, project))):
        raise HTTPException(409, "Use the department recorded on the work order or checkout.")


@router.post("/api/reviews")
async def create_review(
    request: Request,
    metadata: str = Form(...),
    files: list[UploadFile] = File(default=[]),
    attachments: list[UploadFile] = File(default=[]),
) -> dict[str, Any]:
    """Create a review request (multipart: JSON metadata + primary files + extra attachments)."""
    return await publish_review(request, metadata, files, attachments)


async def publish_review(
    request: Request, metadata: str, files: list[UploadFile], attachments: list[UploadFile],
    *, expected_claim: int | None = None, study=None,
) -> dict[str, Any]:
    try:
        meta = json.loads(metadata)
    except ValueError as exc:
        raise HTTPException(400, f"Invalid metadata JSON: {exc}") from exc
    if not isinstance(meta, dict):
        raise HTTPException(400, "metadata must be a JSON object")

    proj_name = str(meta.get("project") or meta.get("game") or "").strip()
    proj_slug = slugify(str(meta.get("project_slug") or proj_name or "default"))
    request.state.game = proj_slug
    check_project_slug_allowed(proj_slug)
    title = str(meta.get("title") or meta.get("topic") or "").strip()
    if not title:
        raise HTTPException(400, "metadata.title (or topic) is required")

    dept = str(meta.get("dept") or "general").strip().lower()
    agent = str(meta.get("agent") or "").strip()
    note = str(meta.get("note") or "").strip()
    declared_wo = str(meta.get("work_order") or "").strip()
    declared_thread = str(meta.get("thread_key") or "").strip()
    work_order = declared_wo
    if not work_order and expected_claim is None:
        work_order = infer_work_order(title, note)
    request.state.wo = work_order
    thread_key, round_label = infer_thread_and_round(
        title, work_order, declared_thread, str(meta.get("round_label") or "")
    )
    commit_sha = str(meta.get("commit_sha") or "").strip().lower()
    if commit_sha and not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", commit_sha):
        raise HTTPException(422, "Provide a full Git commit ID")
    diff_stat = str(meta.get("diff_stat") or "")[:4096].strip()
    diff_text = str(meta.get("diff_text") or "")[:65536].rstrip()
    status = str(meta.get("status") or "needs_review").strip()
    if status not in VALID_REVIEW_STATUSES:
        raise HTTPException(400, f"Invalid review status '{status}'")
    questions = meta.get("questions") or []
    if not isinstance(questions, list):
        raise HTTPException(400, "metadata.questions must be a list")
    purpose = meta.get("purpose") or ("direction" if questions and not commit_sha else "delivery")
    if purpose not in ("direction", "delivery") or (purpose == "direction" and commit_sha):
        raise HTTPException(422, "Use direction for questions without a commit, delivery for submissions.")
    captions = meta.get("captions") or {}
    if not isinstance(captions, dict):
        raise HTTPException(400, "metadata.captions must be an object")
    subjects = meta.get("subjects") or {}
    if not isinstance(subjects, dict):
        raise HTTPException(400, "metadata.subjects must be an object of filename -> subject")
    supersede_previous = bool(meta.get("supersede_previous", False))
    created_at = str(meta.get("created_at") or utc_now())
    branch_name = str(meta.get("branch") or "").strip()[:160]
    pr_url = validate_http_url(str(meta.get("pr_url") or ""), max_len=400, field="PR URL")

    raw_id = str(meta.get("id") or "").strip()
    if raw_id:
        base_review_id = validate_review_id(raw_id)
    else:
        stamp = datetime.now().strftime("%Y-%m-%d-%H%M")
        base_review_id = validate_review_id(f"{stamp}-{slugify(title)[:64]}")

    # Phase 1: authenticate, authorize, check quota & reserve unique review_id BEFORE file I/O
    def _preflight() -> tuple[Actor, int | None, int, int | None, str, str]:
        with get_conn() as conn:
            actor = resolve_actor(request, conn)
            require_authenticated(actor)
            if actor.kind == "share":
                raise HTTPException(403, "Share links cannot upload reviews")
            existing_proj = conn.execute("SELECT * FROM projects WHERE slug = ?", (proj_slug,)).fetchone()
            if existing_proj:
                claims.require_checkout_access(conn, actor, proj_slug, claims.checkout_departments(dept),
                                               work_order or "this review", action="submit")
                can_update_proj = owns_project(actor, proj_slug) or can_manage_project(permission_for_project(actor, proj_slug))
                prow = ensure_project(conn, proj_slug, proj_name, meta.get("departments"), allow_update=can_update_proj)
            else:
                if not can_create_project(actor, proj_slug):
                    raise HTTPException(
                        403,
                        f"You do not have permission to create game '{proj_slug}'. Ask the server admin to enable creator access.",
                    )
                prow = ensure_project(
                    conn,
                    proj_slug,
                    proj_name,
                    meta.get("departments"),
                    owner_user_id=actor.user_id,
                    storage_quota_mb=default_quota_for_actor(actor),
                )
            p_owner_uid = prow["owner_user_id"]
            q_mb = int(prow["storage_quota_mb"]) if prow["storage_quota_mb"] is not None else db.DEFAULT_QUOTA_MB
            rem_q = enforce_project_quota(conn, proj_slug, 0)
            rid = base_review_id
            n = 2
            while conn.execute("SELECT 1 FROM reviews WHERE id = ?", (rid,)).fetchone() or (db.UPLOADS_DIR / proj_slug / rid).exists():
                rid = f"{base_review_id}-{n}"
                n += 1
            return actor, p_owner_uid, q_mb, rem_q, rid, prow["name"]

    actor, proj_owner_uid, quota_mb, remaining_quota, review_id, project_label = await asyncio.to_thread(_preflight)

    proj_uploads_root = (db.UPLOADS_DIR / proj_slug).resolve()
    proj_uploads_root.mkdir(parents=True, exist_ok=True)
    review_dir = safe_resolve_under(proj_uploads_root, review_id)
    if review_dir is None:
        raise HTTPException(400, "Invalid review id")

    # Phase 2: stream uploads to disk & inspect media/thumbnails WITHOUT holding SQLite write locks
    staged_media: list[dict[str, Any]] = []
    try:
        review_dir.mkdir(parents=True, exist_ok=True)
        thumbs_dir = review_dir / "_thumbs"

        sort_idx = 0
        for is_att, upload_list in ((0, files), (1, attachments)):
            sub = "files" if is_att else ""
            for up in upload_list:
                orig_name = up.filename or f"file_{sort_idx}"
                fname = safe_filename(orig_name)
                dest_dir = (review_dir / sub) if sub else review_dir
                dest_dir.mkdir(parents=True, exist_ok=True)
                dest = dest_dir / fname
                k = 2
                while dest.exists():
                    dest = dest_dir / f"{Path(fname).stem}_{k}{Path(fname).suffix}"
                    k += 1
                file_bytes = await write_upload_limited(
                    up, dest, db.MAX_FILE_BYTES, remaining_quota, quota_mb, proj_slug
                )
                if remaining_quota is not None:
                    remaining_quota = max(0, remaining_quota - file_bytes)

                rel_path = str(dest.relative_to(db.DATA_DIR.resolve())) if dest.is_absolute() else str(dest.relative_to(db.DATA_DIR))
                kind = classify_kind(dest.name)
                # Prefix with sort_idx so shot.png and shot.mp4 never collide on thumbnail filename
                thumb_candidate = thumbs_dir / f"{sort_idx:03d}_{dest.stem}.jpg"
                w, h, tpath = await asyncio.to_thread(
                    inspect_media, dest, kind, thumb_candidate if kind in ("image", "video") else None
                )
                thumb_rel = ""
                if tpath:
                    tp = Path(tpath)
                    thumb_rel = str(tp.relative_to(db.DATA_DIR.resolve())) if tp.is_absolute() else str(tp.relative_to(db.DATA_DIR))
                    if remaining_quota is not None:
                        try:
                            thumb_sz = tp.stat().st_size
                            if thumb_sz > remaining_quota:
                                raise HTTPException(413, f"Storage quota exceeded for '{proj_slug}' ({quota_mb} MB limit).")
                            remaining_quota = max(0, remaining_quota - thumb_sz)
                        except OSError:
                            pass

                cap = str(captions.get(orig_name) or captions.get(dest.name) or ("Attached file" if is_att else dest.name))
                subj = "" if is_att else str(subjects.get(orig_name) or subjects.get(dest.name) or "").strip()[:200]
                staged_media.append({
                    "filename": dest.name,
                    "rel_path": rel_path,
                    "kind": kind,
                    "caption": cap,
                    "sort_order": sort_idx,
                    "width": w,
                    "height": h,
                    "thumb_path": thumb_rel,
                    "is_attachment": is_att,
                    "size_bytes": file_bytes,
                    "subject": subj,
                })
                sort_idx += 1

        # Phase 3: short atomic SQLite commit
        def _commit() -> tuple[dict[str, Any], dict[str, Any] | None, set[int]]:
            with get_conn(immediate=True) as conn:
                # Permissions and assignments can change during media processing.
                actor = resolve_actor(request, conn)
                require_authenticated(actor)
                if actor.kind == "share" or not can_contribute(permission_for_dept(actor, proj_slug, dept)):
                    raise HTTPException(403, "You no longer have contributor access to this department.")
                # A WO mentioned in a note is weaker evidence than the discussion itself.
                inherited = ""
                if not claims.WO_NUM_RE.fullmatch(declared_wo) and declared_thread:
                    inherited = review_parents.discussion_parent(conn, proj_slug, declared_thread)
                commit_wo = inherited or work_order
                check_submission(conn, actor, proj_slug, commit_wo, thread_key, dept)
                bound_claim = expected_claim
                if "X-ReviewStudio-Delivery" in request.headers:
                    import dispatch
                    bound_claim = dispatch.publication_claim(conn, actor, proj_slug,
                                                             request.headers["X-ReviewStudio-Delivery"])
                    if expected_claim is not None and expected_claim != bound_claim:
                        raise HTTPException(409, "Listener checkout changed")
                commit_thread = thread_key
                if bound_claim is not None:
                    claims.expire_stale_claims(conn, proj_slug)
                    held = conn.execute(
                        "SELECT * FROM claims WHERE id=? AND project_slug=? AND state IN ('active','in_review')",
                        (bound_claim, proj_slug),
                    ).fetchone()
                    if (not held or not claims.can_act_on_claim(conn, actor, held)[0]
                            or held["work_order"] != commit_wo):
                        raise HTTPException(409, "Checkout changed before submission. Refresh your assignments.")
                    # Standalone tickets and unthreaded reviews need a durable link to their new round.
                    if not commit_wo and not thread_key:
                        commit_wo, _ = claims.mint_next_wo(conn, proj_slug)
                        commit_thread = commit_wo
                        conn.execute("UPDATE claims SET work_order=? WHERE id=?", (commit_wo, bound_claim))
                        if held["target_type"] == "review":
                            conn.execute(
                                "UPDATE reviews SET thread_key=? WHERE project_slug=? AND id=? AND thread_key=''",
                                (commit_thread, proj_slug, held["target_id"]),
                            )
                parent = review_parents.ensure_order(conn, proj_slug, commit_wo, title, dept)
                if parent != commit_wo:
                    check_submission(conn, actor, proj_slug, parent, commit_thread, dept)
                commit_wo = parent
                request.state.wo = parent
                native = conn.execute("""SELECT h.*,p.title,p.dept,p.stage FROM native_order_heads h
                    JOIN production_orders p USING(project_slug,wo) WHERE h.project_slug=? AND h.wo=?""",
                    (proj_slug, claims.normalize_wo(commit_wo))).fetchone()
                if native:
                    if native["stage"] == "done":
                        raise HTTPException(409, "This work order is already integrated")
                    if not declared_wo and not inherited and bound_claim is None:
                        raise HTTPException(422, "Specify the native work order explicitly")
                    if title != native["title"] or dept != native["dept"]:
                        raise HTTPException(409, "Use the work order title and department. Describe changes in the review note.")
                    commit_wo = commit_thread = native["wo"]
                study_json = None
                if study is not None:
                    import department_results
                    commit_thread = "studio-study/" + claims.normalize_wo(commit_wo)
                    study_json = json.dumps(dict(editor_result_id=study.editor_result_id,
                            media_result_id=study.media_result_id, evidence_ids=list(study.captions)))
                    # Recheck the assignment, required requests and editor after media processing.
                    department_results.cleared_study(conn, actor, study)
                elif commit_thread.startswith("studio-study/"):
                    raise HTTPException(409, "Use ask_creative_question for the study discussion")
                elif purpose == "direction":
                    # Keep each choice independent unless the author explicitly
                    # identifies the discussion being revised.
                    prefix = "direction/" + commit_wo + "/"
                    commit_thread = prefix + (declared_thread.removeprefix(prefix) or review_id)
                    study_json = json.dumps({"purpose": "direction"})
                elif commit_thread.startswith("direction/"):
                    raise HTTPException(409, "A direction thread cannot be used for a delivery")
                binding = workflow.before_publish(conn, actor, proj_slug, commit_wo, commit_thread,
                                                  title, dept, branch_name, commit_sha)
                if supersede_previous and commit_thread:
                    review_flow.supersede_previous(conn, proj_slug, commit_wo, commit_thread, utc_now())
                conn.execute(
                    """INSERT INTO reviews
                       (id, project_slug, thread_key, round_label, title, dept, agent, work_order, note, status,
                        questions_json, created_by_user_id, created_by_key_id, branch, pr_url, created_at, updated_at, study_json)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        review_id,
                        proj_slug,
                        commit_thread,
                        round_label,
                        title,
                        dept,
                        agent,
                        commit_wo,
                        note,
                        status,
                        json.dumps(questions),
                        actor.user_id,
                        actor.api_key_id,
                        branch_name,
                        pr_url,
                        created_at,
                        created_at,
                        study_json,
                    ),
                )
                if commit_sha or diff_stat or diff_text:
                    conn.execute(
                        "UPDATE reviews SET commit_sha=?, diff_stat=?, diff_text=? WHERE id=?",
                        (commit_sha, diff_stat, diff_text, review_id),
                    )
                for m in staged_media:
                    conn.execute(
                        """INSERT INTO media_items
                           (review_id, filename, rel_path, kind, caption, sort_order, width, height, thumb_path, is_attachment, size_bytes, subject)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (
                            review_id, m["filename"], m["rel_path"], m["kind"], m["caption"], m["sort_order"],
                            m["width"], m["height"], m["thumb_path"], m["is_attachment"], m["size_bytes"], m["subject"],
                        ),
                    )
                row = conn.execute("SELECT * FROM reviews WHERE id = ?", (review_id,)).fetchone()
                u_claim = claims.on_review_uploaded(conn, row, actor, branch_name, pr_url)
                if bound_claim is not None and (not u_claim or u_claim["id"] != bound_claim):
                    raise HTTPException(409, "Review no longer matches your checkout")
                if native:
                    if not u_claim or u_claim["work_order"] != commit_wo:
                        raise HTTPException(409, "Check out this work order before submitting a review")
                    conn.execute("""INSERT INTO native_review_briefs(review_id,project_slug,wo,document_id,revision)
                                    VALUES (?,?,?,?,?)""", (review_id, proj_slug, commit_wo, native["document_id"],
                                                           native["brief_revision"]))
                workflow.pin(conn, proj_slug, review_id, binding, u_claim)
                producer_recovery.record_publication(conn, request, proj_slug, commit_wo, review_id)
                summ = serialize_review_summary(conn, row)
                if native:
                    summ["brief_revision"] = native["brief_revision"]
                if study is not None:
                    import production
                    production.remember(conn, proj_slug, actor, "ask_creative_question", study, {
                        "review": summ, "url": f"/?project={proj_slug}&review={review_id}", "claim": u_claim})
                notifs = _notify_new_review(conn, actor, row, project_label)
                return summ, u_claim, notifs

        summary, updated_claim, notified = await asyncio.to_thread(_commit)
    except BaseException:
        if review_dir and review_dir.exists():
            shutil.rmtree(review_dir, ignore_errors=True)
        raise

    broadcast_event(
        "review_created",
        {"project_slug": proj_slug, "review_id": review_id, "title": title},
        owner_user_id=proj_owner_uid,
    )
    if updated_claim:
        broadcast_event(
            "claim_updated",
            {"project_slug": proj_slug, "claim": updated_claim},
            owner_user_id=proj_owner_uid,
        )
    notifications.push(notified)
    return {"review": summary, "url": f"/?project={proj_slug}&review={review_id}", "claim": updated_claim}


class BookmarkIn(BaseModel):
    saved: bool


@router.put("/api/reviews/{review_id}/bookmark")
def bookmark_review(review_id: str, body: BookmarkIn, request: Request):
    with get_conn(immediate=True) as conn:
        actor = resolve_actor(request, conn)
        require_authenticated(actor)
        if actor.kind not in ("owner", "friend"):
            raise HTTPException(403, "Sign in to bookmark reviews.")
        row = conn.execute("SELECT * FROM reviews WHERE id=?", (review_id,)).fetchone()
        if not row or permission_for_review(actor, row) is None:
            raise HTTPException(404, "Review not found")
        sql = ("INSERT OR IGNORE INTO review_bookmarks(user_id, review_id) VALUES (?, ?)" if body.saved
               else "DELETE FROM review_bookmarks WHERE user_id=? AND review_id=?")
        conn.execute(sql, (actor.user_id, review_id))
    return {"bookmarked": body.saved}


@router.get("/api/reviews/{review_id}")
def get_review(review_id: str, request: Request) -> dict[str, Any]:
    with get_conn() as conn:
        actor = resolve_actor(request, conn)
        require_authenticated(actor)
        row = conn.execute("SELECT * FROM reviews WHERE id = ?", (review_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Review not found")
        perm = permission_for_review(actor, row)
        if perm is None:
            raise HTTPException(403, "You do not have access to this review")

        media_rows = conn.execute(
            "SELECT * FROM media_items WHERE review_id = ? ORDER BY is_attachment ASC, sort_order ASC, id ASC",
            (review_id,),
        ).fetchall()
        feedback_rows = conn.execute(
            "SELECT * FROM feedback_entries WHERE review_id = ? ORDER BY created_at DESC, id DESC",
            (review_id,),
        ).fetchall()
        redline_rows = conn.execute(
            "SELECT * FROM redlines WHERE review_id = ? ORDER BY created_at DESC, id DESC",
            (review_id,),
        ).fetchall()
        if can_contribute(perm):
            ticket_rows = conn.execute(
                "SELECT * FROM tickets WHERE review_id = ? ORDER BY created_at DESC", (review_id,)
            ).fetchall()
        elif actor.user_id is not None:
            ticket_rows = conn.execute(
                "SELECT * FROM tickets WHERE review_id = ? AND author_user_id = ? ORDER BY created_at DESC",
                (review_id, actor.user_id),
            ).fetchall()
        else:
            ticket_rows = []

        # Preserve discussion links for sharing. Previous/next rounds for a WO
        # follow its explicit order number, even across multiple discussions.
        siblings, order_rounds = [], []
        wo = row["work_order"] if claims.WO_NUM_RE.fullmatch(row["work_order"] or "") else ""
        if wo or row["thread_key"]:
            for other in conn.execute("""SELECT * FROM reviews WHERE project_slug=?
                    AND ((? != '' AND thread_key=?) OR (? != '' AND work_order=?))
                    ORDER BY created_at DESC, rowid DESC""",
                    (row["project_slug"], row["thread_key"], row["thread_key"], wo, wo)):
                if permission_for_review(actor, other) is None:
                    continue
                info = {k: other[k] for k in ("id", "title", "work_order", "round_label", "status", "created_at")}
                if row["thread_key"] and other["thread_key"] == row["thread_key"]:
                    siblings.append(info)
                if wo and other["work_order"] == wo:
                    order_rounds.append(info)

        # Older / Newer within same department (filtered by actor permissions!)
        dept_rows = conn.execute(
            "SELECT * FROM reviews WHERE project_slug = ? AND dept = ? ORDER BY created_at DESC, rowid DESC",
            (row["project_slug"], row["dept"]),
        ).fetchall()
        dept_ids = [r["id"] for r in dept_rows if permission_for_review(actor, r) is not None]
        idx = dept_ids.index(review_id) if review_id in dept_ids else -1
        newer_id = dept_ids[idx - 1] if idx > 0 else None
        older_id = dept_ids[idx + 1] if 0 <= idx < len(dept_ids) - 1 else None

        media_list = [serialize_media(m) for m in media_rows]
        fb_replies = replies.replies_for(conn, "feedback", [f["id"] for f in feedback_rows])
        rl_replies = replies.replies_for(conn, "redline", [r["id"] for r in redline_rows])
        tk_replies = replies.replies_for(conn, "ticket", [t["id"] for t in ticket_rows])
        feedback = [{**serialize_feedback(f), "replies": fb_replies.get(str(f["id"]), [])} for f in feedback_rows]
        collaboration.annotate_discussion(conn, actor, feedback, fb_replies, rl_replies, tk_replies)
        can_reply = can_comment(perm)
        d_row = dict(row)
        act_claim_row = claims.active_claim_for_review(conn, row)
        act_claim = claims.serialize_claim(act_claim_row) if act_claim_row else None
        if act_claim:
            act_claim["can_complete"] = (not row["study_json"] and row["status"] == "approved"
                and claims.manual_completion(conn, act_claim_row))
            claims.annotate_status(conn, [act_claim])
        path_warnings = (
            claims.find_path_warnings(conn, row["project_slug"], act_claim["paths"], exclude_claim_id=act_claim["id"])
            if act_claim and act_claim["paths"]
            else []
        )
        current = review_flow.current_rounds(conn, row["project_slug"])
        manages_links = (actor.kind in ("owner", "friend") and actor.user_id is not None
                         and actor.user_id == project_owner_id(conn, row["project_slug"]))
        if manages_links:
            replacement = review_flow.replacement_options(conn, row, current=current)
        else:
            # Related rounds can belong to departments the reader cannot see.
            link = conn.execute("SELECT target_id FROM review_replacements WHERE source_id=?", (review_id,)).fetchone()
            replacement = ({"target": link[0], "choices": []}
                           if link and any(r["id"] == link[0] for r in siblings) else None)
        return {
            "round_live": current.get(review_id) == review_id,
            # Only link to a round already visible in this viewer's discussion.
            "current_round_id": next((r["id"] for r in siblings if r["id"] == current.get(review_id)), None),
            "replacement": replacement,
            "can_manage_replacements": manages_links,
            "my_permission": perm,
            "can_decide": can_decide(perm),
            "can_contribute": can_contribute(perm),
            "active_claim": act_claim,
            "path_warnings": path_warnings,
            "review": {
                **answer_fields(row),
                "is_study": bool(row["study_json"]),
                "bookmarked": actor.kind in ("owner", "friend") and bool(conn.execute(
                    "SELECT 1 FROM review_bookmarks WHERE user_id=? AND review_id=?", (actor.user_id, review_id)
                ).fetchone()),
                **_order_labels(conn, actor, [row]).get((row["project_slug"], claims.normalize_wo(row["work_order"])), {}),
                "commit_sha": row["commit_sha"],
                "brief_revision": conn.execute("SELECT (SELECT revision FROM native_review_briefs WHERE review_id=?)",
                                               (review_id,)).fetchone()[0],
                "diff_stat": d_row.get("diff_stat") or "",
                "diff_text": d_row.get("diff_text") or "",
                "id": row["id"],
                "project_slug": row["project_slug"],
                "thread_key": row["thread_key"],
                "round_label": row["round_label"],
                "title": row["title"],
                "dept": row["dept"],
                "agent": row["agent"],
                "work_order": row["work_order"],
                "note": row["note"],
                "status": row["status"],
                "created_by_user_id": d_row.get("created_by_user_id"),
                "branch": d_row.get("branch") or (act_claim["branch"] if act_claim else ""),
                "pr_url": d_row.get("pr_url") or (act_claim["pr_url"] if act_claim else ""),
                "questions": json.loads(row["questions_json"] or "[]"),
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            },
            "media": [m for m in media_list if not m["is_attachment"]],
            "attachments": [m for m in media_list if m["is_attachment"]],
            "feedback_history": feedback,
            "redlines": [
                {**serialize_redline(rl), "replies": rl_replies.get(str(rl["id"]), [])} for rl in redline_rows
            ],
            # Ideas are only listed to their author and the team, who can both reply.
            "tickets": [{**serialize_ticket(t), **claims.ticket_assignment(conn, actor, t), "replies": tk_replies.get(str(t["id"]), [])} for t in ticket_rows],
            "can_reply": can_reply,
            "thread_rounds": siblings,
            "order_rounds": order_rounds,
            "nav": {
                "older_id": older_id,
                "newer_id": newer_id,
                "position": len(dept_ids) - idx if idx >= 0 else 1,
                "total_in_dept": len(dept_ids),
            },
        }


@router.patch("/api/reviews/{review_id}")
def update_review(review_id: str, body: ReviewUpdate, request: Request) -> dict[str, Any]:
    with get_conn(immediate=True) as conn:
        claims.ensure_idle(conn, review_id=review_id)
        actor = resolve_actor(request, conn)
        require_authenticated(actor)
        row = conn.execute("SELECT * FROM reviews WHERE id = ?", (review_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Review not found")
        perm = permission_for_review(actor, row)
        updates = body.model_dump(exclude_none=True)
        if "status" in updates and updates["status"] not in VALID_REVIEW_STATUSES:
            raise HTTPException(400, f"Invalid review status '{updates['status']}'")
        if "branch" in updates:
            updates["branch"] = str(updates["branch"]).strip()[:160]
        if "pr_url" in updates:
            updates["pr_url"] = validate_http_url(str(updates["pr_url"]), max_len=400, field="PR URL")
        only_branch_meta = bool(updates) and set(updates.keys()).issubset({"branch", "pr_url"})
        if only_branch_meta:
            if not can_contribute(perm):
                raise HTTPException(403, "Contributor or higher permission required to link a branch/PR")
        elif not can_decide(perm):
            raise HTTPException(403, "Lead or owner permission required to update this review")
        if row["study_json"] and any(k in updates and updates[k] != row[k] for k in ("dept", "work_order", "thread_key")):
            raise HTTPException(409, "Keep a study with its original assignment and discussion")
        if not row["study_json"] and updates.get("thread_key", "").startswith(("studio-study/", "direction/")):
            raise HTTPException(409, "Use ask_creative_question for the study discussion")
        if updates and (actor.kind == "agent" or {"dept", "work_order", "thread_key"}.intersection(updates)):
            if actor.kind == "agent" and any(k in updates and updates[k] != row[k]
                                              for k in ("dept", "work_order", "thread_key")):
                raise HTTPException(403, "A producer cannot change a submitted review’s department or assignment.")
            if "work_order" in updates:
                updates["work_order"] = review_parents.require(conn, row["project_slug"], updates["work_order"])
            check_submission(conn, actor, row["project_slug"], updates.get("work_order", row["work_order"]),
                             updates.get("thread_key", row["thread_key"]), updates.get("dept", row["dept"]))
        if updates:
            updates["updated_at"] = utc_now()
            if updates.get("status") in ("approved", "answered", "changes_requested", "pow_wow") and updates["status"] != row["status"]:
                conn.execute("DELETE FROM review_requests WHERE review_id=?", (review_id,))
                activity_log.record(conn, actor, row["project_slug"], "reviews",
                                    activity_log.review_action(updates["status"]), review_id)
                updates.update(answered_by_name=answer_author(actor), answered_by_user_id=actor.user_id,
                               answered_by_key_id=actor.api_key_id, answered_at=updates["updated_at"])
            cols = ", ".join(f"{k} = ?" for k in updates)
            conn.execute(f"UPDATE reviews SET {cols} WHERE id = ?", (*updates.values(), review_id))
        updated = conn.execute("SELECT * FROM reviews WHERE id = ?", (review_id,)).fetchone()
        summary = serialize_review_summary(conn, updated)
        owner_uid = project_owner_id(conn, row["project_slug"])
    broadcast_event("review_updated", {"project_slug": row["project_slug"], "review_id": review_id}, owner_user_id=owner_uid)
    return {"review": summary}


@router.delete("/api/reviews/{review_id}")
def delete_review(review_id: str, request: Request) -> dict[str, Any]:
    with get_conn(immediate=True) as conn:
        claims.ensure_idle(conn, review_id=review_id)
        actor = resolve_actor(request, conn)
        require_authenticated(actor)
        row = conn.execute("SELECT * FROM reviews WHERE id = ?", (review_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Review not found")
        require_project_or_site_admin(actor, row["project_slug"])
        proj_slug = row["project_slug"]
        if conn.execute("SELECT 1 FROM review_replacements WHERE source_id=? OR target_id=?",
                        (review_id, review_id)).fetchone():
            raise HTTPException(409, "Remove the replacement link before deleting this review.")
        conn.execute("DELETE FROM replies WHERE review_id = ? AND target_type != 'ticket'", (review_id,))
        conn.execute("DELETE FROM reviews WHERE id = ?", (review_id,))
    # Remove disk directories only AFTER SQLite transaction commits, using safe containment checks
    for base in (db.UPLOADS_DIR, db.REDLINES_DIR):
        d = safe_resolve_under(base / proj_slug, review_id)
        if d and d.exists():
            shutil.rmtree(d, ignore_errors=True)
    return {"deleted": review_id}


@router.post("/api/reviews/{review_id}/feedback")
def submit_feedback(review_id: str, body: FeedbackIn, request: Request) -> dict[str, Any]:
    with get_conn(immediate=True) as conn:
        claims.ensure_idle(conn, review_id=review_id)
        actor = resolve_actor(request, conn)
        require_authenticated(actor)
        row = conn.execute("SELECT * FROM reviews WHERE id = ?", (review_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Review not found")
        perm = permission_for_review(actor, row)
        if not can_comment(perm):
            raise HTTPException(403, "Commenter permission required to submit feedback")

        now = utc_now()
        answers_dicts = [a.model_dump() for a in body.answers]
        is_advisory = not can_decide(perm)
        owner_uid = project_owner_id(conn, row["project_slug"])

        if is_advisory:
            author_name = (
                f"{actor.display_name} (@{actor.username})"
                if actor.kind in ("friend", "owner") and actor.username
                else (body.author_name.strip() or actor.share_label or "Guest")
            )
            author_role = "friend" if actor.kind in ("friend", "owner") else "guest"
            if actor.kind == "agent":
                author_name, author_role = answer_author(actor), "agent"
            decision = "advisory"
            cur = conn.execute(
                """INSERT INTO feedback_entries
                   (review_id, answers_json, general_comment, decision, author_name, author_user_id, author_key_id, author_role, advisory, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?)""",
                (review_id, json.dumps(answers_dicts), body.general_comment.strip(), decision, author_name, actor.user_id, actor.api_key_id, author_role, now),
            )
            fb_id = cur.lastrowid
            if perm in ("trusted", "contributor"):
                # Trusted commenters and team contributors go straight to agents without an extra forward click
                conn.execute("UPDATE feedback_entries SET forwarded_at = ? WHERE id = ?", (now, fb_id))
                activity_log.record(conn, actor, row["project_slug"], "agents", "Automatically sent feedback to agents", f"{review_id} · #{fb_id}")
            fb_row = conn.execute("SELECT * FROM feedback_entries WHERE id = ?", (fb_id,)).fetchone()
            if actor.kind in ("owner", "friend"):
                finished = conn.execute("DELETE FROM review_requests WHERE review_id=? AND user_id=?",
                                        (review_id, actor.user_id))
                if finished.rowcount:
                    activity_log.record(conn, actor, row["project_slug"], "reviews", "Responded to request", review_id)
            new_status = row["status"]
            act_claim = claims.active_claim_for_review(conn, row)
            notify_uids = [owner_uid]
            if act_claim and act_claim["claimed_by_user_id"]:
                notify_uids.append(act_claim["claimed_by_user_id"])
            notified = notifications.notify(
                conn,
                notify_uids,
                "friend_activity",
                title=f"{author_name} left feedback on “{row['title']}”",
                body=notifications.preview(body.general_comment or "; ".join(a.get("comment") or a.get("answer") or "" for a in answers_dicts)),
                actor_user_id=actor.user_id,
                actor_name=author_name,
                project_slug=row["project_slug"],
                review_id=review_id,
                target_type="feedback",
                target_id=str(fb_id),
            )
        else:
            notified = set()
            if body.decision not in ("approved", "changes_requested", "answered", "pow_wow"):
                raise HTTPException(422, "Choose an official review decision")
            # Store one actionable outcome for the inbox, review, notifications and history.
            decision = "pow_wow" if any(a["pow_wow"] for a in answers_dicts) else body.decision
            submitted = body.decision if body.decision != decision else None

            # Supersede any prior uncollected official feedback for this review so /api/inbox never delivers duplicates
            conn.execute(
                """UPDATE feedback_entries SET collected_at = ?, collected_by = 'superseded'
                   WHERE review_id = ? AND collected_at IS NULL AND COALESCE(advisory, 0) = 0""",
                (now, review_id),
            )
            cur = conn.execute(
                """INSERT INTO feedback_entries
                   (review_id, answers_json, general_comment, decision, submitted_decision, author_name, author_user_id, author_key_id, author_role, advisory, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)""",
                (review_id, json.dumps(answers_dicts), body.general_comment.strip(), decision, submitted, answer_author(actor), actor.user_id,
                 actor.api_key_id, "agent" if actor.kind == "agent" else perm, now),
            )
            fb_id = cur.lastrowid

            new_status = decision
            if row["study_json"] and review_flow.current_rounds(conn, row["project_slug"]).get(review_id) == review_id:
                # Resume the idle clock before expiring claims. Human response
                # time must not consume a producer's reservation.
                conn.execute("""UPDATE claims SET heartbeat_at=?,expires_at=?
                    WHERE project_slug=? AND work_order=? AND state='active'
                    AND (pool_managed=1 OR expires_at>? OR id IN (SELECT claim_id FROM checkout_expiry_holds))""",
                    (now, claims.lease_expiry(), row["project_slug"], row["work_order"], now))
            conn.execute("DELETE FROM review_requests WHERE review_id=?", (review_id,))
            activity_log.record(conn, actor, row["project_slug"], "reviews",
                                activity_log.review_action(decision), review_id)

            conn.execute(
                """UPDATE reviews SET status=?, updated_at=?, answered_by_name=?, answered_by_user_id=?,
                   answered_by_key_id=?, answered_at=? WHERE id=?""",
                (new_status, now, answer_author(actor), actor.user_id, actor.api_key_id, now, review_id),
            )
            # Keep board placeholders in sync on corrections. Preserve independent human answers.
            conn.execute(
                """UPDATE decisions SET status = ?, updated_at = ?, answered_by_name=?, answered_by_user_id=?, answered_by_key_id=?, answered_at=?
                   WHERE project_slug = ? AND review_id = ? AND kind = 'review'
                     AND status IN ('pending','answered','pow_wow') AND answer='' AND comment=''""",
                ("pow_wow" if new_status == "pow_wow" else "answered", now, answer_author(actor), actor.user_id, actor.api_key_id, now, row["project_slug"], review_id),
            )
            fb_row = conn.execute("SELECT * FROM feedback_entries WHERE id = ?", (fb_id,)).fetchone()
            act_claim = claims.active_claim_for_review(conn, row)
            if act_claim and new_status == "approved" and act_claim["submitted_review"] == review_id:
                conn.execute("UPDATE claims SET state='in_review' WHERE id=?", (act_claim["id"],))
            if act_claim and new_status == "changes_requested" and act_claim["submitted_review"] == review_id:
                conn.execute("UPDATE claims SET state='active',expires_at=?, heartbeat_at=CASE WHEN pool_managed THEN strftime('%Y-%m-%dT%H:%M:%SZ','now') ELSE heartbeat_at END WHERE id=?",
                             (claims.lease_expiry(), act_claim["id"]))
            target_uids = []
            if act_claim and act_claim["claimed_by_user_id"]:
                target_uids.append(act_claim["claimed_by_user_id"])
            if dict(row).get("created_by_user_id"):
                target_uids.append(dict(row)["created_by_user_id"])
            if target_uids:
                notified = notifications.notify(
                    conn,
                    target_uids,
                    "reply",
                    title=f"{actor.display_name or 'Reviewer'} marked “{row['title']}” as {new_status.replace('_', ' ')}",
                    body=notifications.preview(body.general_comment),
                    actor_user_id=actor.user_id,
                    actor_name=actor.display_name or "",
                    project_slug=row["project_slug"],
                    review_id=review_id,
                    target_type="feedback",
                    target_id=str(fb_id),
                )

    broadcast_event(
        "feedback_submitted",
        {"project_slug": row["project_slug"], "review_id": review_id, "decision": fb_row["decision"], "advisory": is_advisory},
        owner_user_id=owner_uid,
    )
    notifications.push(notified)
    return {"feedback": serialize_feedback(fb_row), "review_status": new_status}


@router.post("/api/reviews/{review_id}/feedback/{feedback_id}/forward")
def forward_feedback_to_agent(review_id: str, feedback_id: int, request: Request) -> dict[str, Any]:
    """Project owner approves forwarding a friend's advisory feedback into /api/inbox for AI agents."""
    with get_conn() as conn:
        actor = resolve_actor(request, conn)
        require_authenticated(actor)
        rev = conn.execute("SELECT * FROM reviews WHERE id = ?", (review_id,)).fetchone()
        fb = conn.execute(
            "SELECT * FROM feedback_entries WHERE id = ? AND review_id = ?", (feedback_id, review_id)
        ).fetchone()
        if not rev or not fb:
            raise HTTPException(404, "Feedback entry not found")
        if not can_decide(permission_for_review(actor, rev)):
            raise HTTPException(403, f"Lead or owner permission required for '{rev['project_slug']}'")
        if not dict(fb).get("advisory"):
            raise HTTPException(400, "Official feedback is already routed to agents")
        now = utc_now()
        conn.execute(
            "UPDATE feedback_entries SET forwarded_at = ?, collected_at = NULL, collected_by = '' WHERE id = ?",
            (now, feedback_id),
        )
        updated = conn.execute("SELECT * FROM feedback_entries WHERE id = ?", (feedback_id,)).fetchone()
        activity_log.record(conn, actor, rev["project_slug"], "agents", "Sent feedback to agents",
                            f"{review_id} · #{feedback_id}")
        owner_uid = project_owner_id(conn, rev["project_slug"])
        notified = notifications.notify(
            conn,
            [fb["author_user_id"]],
            "sent_to_agent",
            title="Your feedback was sent to the creator's agents",
            body=notifications.preview(fb["general_comment"]),
            actor_user_id=actor.user_id,
            actor_name=actor.display_name or "",
            project_slug=rev["project_slug"],
            review_id=review_id,
            target_type="feedback",
            target_id=str(feedback_id),
        )
    broadcast_event(
        "feedback_submitted",
        {"project_slug": rev["project_slug"], "review_id": review_id, "decision": updated["decision"]},
        owner_user_id=owner_uid,
    )
    notifications.push(notified)
    return {"feedback": serialize_feedback(updated)}


@router.post("/api/reviews/{review_id}/redlines")
def create_redline(review_id: str, body: RedlineIn, request: Request) -> dict[str, Any]:
    with get_conn() as conn:
        actor = resolve_actor(request, conn)
        require_authenticated(actor)
        row = conn.execute("SELECT * FROM reviews WHERE id = ?", (review_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Review not found")
        perm = permission_for_review(actor, row)
        if not can_comment(perm):
            raise HTTPException(403, "Commenter permission required to create redlines")

        if body.kind in ("image_redline", "video_frame_redline", "model3d_redline"):
            check_data_url_quota(conn, row["project_slug"], body.frame_data_url)
            enforce_project_quota(conn, row["project_slug"], 512 * 1024)

        media_row = None
        if body.media_id is not None:
            media_row = conn.execute(
                "SELECT * FROM media_items WHERE id = ? AND review_id = ?",
                (body.media_id, review_id),
            ).fetchone()
        media_filename = body.media_filename or (media_row["filename"] if media_row else "image")
        base_path = (db.DATA_DIR / media_row["rel_path"]) if media_row else None

        is_advisory = not can_decide(perm)
        author_name = (
            (actor.display_name or "Owner")
            if not is_advisory
            else (
                f"{actor.display_name} (@{actor.username})"
                if actor.kind in ("friend", "owner") and actor.username
                else (body.author_name.strip() or actor.share_label or "Guest")
            )
        )
        author_role = "owner" if not is_advisory else ("friend" if actor.kind in ("friend", "owner") else "guest")

        now = utc_now()
        cur = conn.execute(
            """INSERT INTO redlines
               (review_id, media_id, media_filename, kind, timestamp_sec, annotations_json, overall_comment, rendered_path,
                author_name, author_user_id, author_role, advisory, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, '', ?, ?, ?, ?, ?)""",
            (
                review_id,
                media_row["id"] if media_row else None,
                media_filename,
                body.kind,
                body.timestamp_sec,
                json.dumps(body.annotations),
                body.overall_comment.strip(),
                author_name,
                actor.user_id,
                author_role,
                1 if is_advisory else 0,
                now,
            ),
        )
        rl_id = cur.lastrowid
        if is_advisory and perm in ("trusted", "contributor"):
            conn.execute("UPDATE redlines SET forwarded_at = ? WHERE id = ?", (now, rl_id))
            activity_log.record(conn, actor, row["project_slug"], "agents", "Automatically sent redline to agents", f"{review_id} · #{rl_id}")

        rendered_rel = ""
        base_frame_rel = ""
        created_files: list[Path] = []
        if body.kind in ("image_redline", "video_frame_redline", "model3d_redline"):
            out_dir = db.REDLINES_DIR / row["project_slug"] / review_id
            stem = safe_filename(Path(media_filename).stem)
            out_path = out_dir / f"redline_{rl_id}_{stem}.png"
            try:
                # Never let image_redline substitute an arbitrary frame_data_url over the real media image
                effective_frame = None if body.kind == "image_redline" else body.frame_data_url
                if effective_frame and body.kind in ("video_frame_redline", "model3d_redline"):
                    frame_path = out_dir / f"frame_{rl_id}_{stem}.png"
                    save_data_url_image(effective_frame, frame_path)
                    created_files.append(frame_path)
                    base_frame_rel = str(frame_path.relative_to(db.DATA_DIR))
                footer_comment = body.overall_comment.strip()
                if is_advisory and author_name:
                    footer_comment = f"[{author_name}] {footer_comment}" if footer_comment else f"Redline by {author_name}"
                composite_redline(
                    base_image_path=base_path if body.kind == "image_redline" else None,
                    frame_data_url=effective_frame,
                    annotations=body.annotations,
                    overall_comment=footer_comment,
                    out_path=out_path,
                    timestamp_sec=body.timestamp_sec,
                )
                created_files.append(out_path)
            except HTTPException:
                for p in created_files:
                    p.unlink(missing_ok=True)
                raise
            except Exception as exc:
                for p in created_files:
                    p.unlink(missing_ok=True)
                raise HTTPException(400, f"Invalid redline image data: {exc}") from exc
            rendered_rel = str(out_path.relative_to(db.DATA_DIR))
            conn.execute(
                "UPDATE redlines SET rendered_path = ?, base_frame_path = ? WHERE id = ?",
                (rendered_rel, base_frame_rel, rl_id),
            )

        rl_row = conn.execute("SELECT * FROM redlines WHERE id = ?", (rl_id,)).fetchone()
        owner_uid = project_owner_id(conn, row["project_slug"])
        notified = (
            notifications.notify(
                conn,
                [owner_uid],
                "friend_activity",
                title=f"{author_name} drew a redline on “{row['title']}”",
                body=notifications.preview(body.overall_comment or media_filename),
                actor_user_id=actor.user_id,
                actor_name=author_name,
                project_slug=row["project_slug"],
                review_id=review_id,
                target_type="redline",
                target_id=str(rl_id),
            )
            if is_advisory
            else set()
        )

    broadcast_event(
        "redline_created",
        {"project_slug": row["project_slug"], "review_id": review_id, "redline_id": rl_id, "advisory": is_advisory},
        owner_user_id=owner_uid,
    )
    notifications.push(notified)
    return {"redline": serialize_redline(rl_row)}


@router.post("/api/reviews/{review_id}/redlines/{redline_id}/forward")
def forward_redline_to_agent(review_id: str, redline_id: int, request: Request) -> dict[str, Any]:
    """Project owner approves forwarding a friend's advisory redline into /api/inbox for AI agents."""
    with get_conn() as conn:
        actor = resolve_actor(request, conn)
        require_authenticated(actor)
        rev = conn.execute("SELECT * FROM reviews WHERE id = ?", (review_id,)).fetchone()
        rl = conn.execute(
            "SELECT * FROM redlines WHERE id = ? AND review_id = ?", (redline_id, review_id)
        ).fetchone()
        if not rev or not rl:
            raise HTTPException(404, "Redline not found")
        if not can_decide(permission_for_review(actor, rev)):
            raise HTTPException(403, f"Lead or owner permission required for '{rev['project_slug']}'")
        if not dict(rl).get("advisory"):
            raise HTTPException(400, "Official redlines are already routed to agents")
        now = utc_now()
        conn.execute(
            "UPDATE redlines SET forwarded_at = ?, collected_at = NULL, collected_by = '' WHERE id = ?",
            (now, redline_id),
        )
        updated = conn.execute("SELECT * FROM redlines WHERE id = ?", (redline_id,)).fetchone()
        activity_log.record(conn, actor, rev["project_slug"], "agents", "Sent redline to agents",
                            f"{review_id} · #{redline_id}")
        owner_uid = project_owner_id(conn, rev["project_slug"])
        notified = notifications.notify(
            conn,
            [rl["author_user_id"]],
            "sent_to_agent",
            title="Your redline was sent to the creator's agents",
            body=notifications.preview(rl["overall_comment"] or rl["media_filename"]),
            actor_user_id=actor.user_id,
            actor_name=actor.display_name or "",
            project_slug=rev["project_slug"],
            review_id=review_id,
            target_type="redline",
            target_id=str(redline_id),
        )
    broadcast_event(
        "redline_updated",
        {"project_slug": rev["project_slug"], "review_id": review_id, "redline_id": redline_id},
        owner_user_id=owner_uid,
    )
    notifications.push(notified)
    return {"redline": serialize_redline(updated)}


@router.put("/api/reviews/{review_id}/redlines/{redline_id}")
def update_redline(review_id: str, redline_id: int, body: RedlineUpdateIn, request: Request) -> dict[str, Any]:
    with get_conn() as conn:
        actor = resolve_actor(request, conn)
        require_authenticated(actor)
        rev = conn.execute("SELECT * FROM reviews WHERE id = ?", (review_id,)).fetchone()
        if not rev:
            raise HTTPException(404, "Review not found")
        rl = conn.execute(
            "SELECT * FROM redlines WHERE id = ? AND review_id = ?", (redline_id, review_id)
        ).fetchone()
        if not rl:
            raise HTTPException(404, "Redline not found")
        d_rl = dict(rl)
        rev_perm = permission_for_review(actor, rev)
        if not can_decide(rev_perm):
            if (
                rev_perm is None
                or actor.user_id is None
                or d_rl.get("author_user_id") != actor.user_id
                or not d_rl.get("advisory")
            ):
                raise HTTPException(403, "You can only edit your own advisory redlines")

        if rl["kind"] in ("image_redline", "video_frame_redline", "model3d_redline"):
            effective_frame = None if rl["kind"] == "image_redline" else body.frame_data_url
            check_data_url_quota(conn, rev["project_slug"], effective_frame)
            enforce_project_quota(conn, rev["project_slug"], 512 * 1024)
        else:
            effective_frame = None

        media_row = None
        if rl["media_id"] is not None:
            media_row = conn.execute("SELECT * FROM media_items WHERE id = ?", (rl["media_id"],)).fetchone()

        ts = body.timestamp_sec if body.timestamp_sec is not None else rl["timestamp_sec"]
        cleaned_comment = body.overall_comment.strip()
        conn.execute(
            """UPDATE redlines
               SET annotations_json = ?, overall_comment = ?, timestamp_sec = ?,
                   collected_at = NULL, collected_by = ''
               WHERE id = ?""",
            (json.dumps(body.annotations), cleaned_comment, ts, redline_id),
        )

        if rl["kind"] in ("image_redline", "video_frame_redline", "model3d_redline"):
            out_dir = db.REDLINES_DIR / rev["project_slug"] / review_id
            stem = safe_filename(Path(rl["media_filename"] or "image").stem)
            out_path = db.DATA_DIR / rl["rendered_path"] if rl["rendered_path"] else (out_dir / f"redline_{redline_id}_{stem}.png")
            base_frame_rel = d_rl.get("base_frame_path") or ""
            try:
                if effective_frame and rl["kind"] in ("video_frame_redline", "model3d_redline"):
                    frame_path = db.DATA_DIR / base_frame_rel if base_frame_rel else (out_dir / f"frame_{redline_id}_{stem}.png")
                    save_data_url_image(effective_frame, frame_path)
                    base_frame_rel = str(frame_path.relative_to(db.DATA_DIR))
                base_frame_path = (db.DATA_DIR / base_frame_rel) if base_frame_rel else None
                base_media_path = (db.DATA_DIR / media_row["rel_path"]) if media_row else None
                chosen_base = base_media_path if rl["kind"] == "image_redline" else base_frame_path
                footer_comment = cleaned_comment
                if d_rl.get("advisory") and d_rl.get("author_name"):
                    aname = d_rl["author_name"]
                    footer_comment = f"[{aname}] {footer_comment}" if footer_comment else f"Redline by {aname}"
                composite_redline(
                    base_image_path=chosen_base,
                    frame_data_url=effective_frame,
                    annotations=body.annotations,
                    overall_comment=footer_comment,
                    out_path=out_path,
                    timestamp_sec=ts,
                )
            except HTTPException:
                raise
            except Exception as exc:
                raise HTTPException(400, f"Invalid redline image data: {exc}") from exc
            rendered_rel = str(out_path.relative_to(db.DATA_DIR))
            conn.execute(
                "UPDATE redlines SET rendered_path = ?, base_frame_path = ? WHERE id = ?",
                (rendered_rel, base_frame_rel, redline_id),
            )

        updated = conn.execute("SELECT * FROM redlines WHERE id = ?", (redline_id,)).fetchone()
        owner_uid = project_owner_id(conn, rev["project_slug"])
    broadcast_event(
        "redline_updated",
        {"project_slug": rev["project_slug"], "review_id": review_id, "redline_id": redline_id},
        owner_user_id=owner_uid,
    )
    return {"redline": serialize_redline(updated)}


@router.delete("/api/reviews/{review_id}/redlines/{redline_id}")
def delete_redline(review_id: str, redline_id: int, request: Request) -> dict[str, Any]:
    files_to_unlink: list[str] = []
    with get_conn() as conn:
        actor = resolve_actor(request, conn)
        require_authenticated(actor)
        rev = conn.execute("SELECT * FROM reviews WHERE id = ?", (review_id,)).fetchone()
        row = conn.execute(
            "SELECT * FROM redlines WHERE id = ? AND review_id = ?", (redline_id, review_id)
        ).fetchone()
        if not row:
            raise HTTPException(404, "Redline not found")
        d_row = dict(row)
        rev_perm = permission_for_review(actor, rev) if rev else None
        if not rev or not can_decide(rev_perm):
            if (
                rev_perm is None
                or actor.user_id is None
                or d_row.get("author_user_id") != actor.user_id
                or not d_row.get("advisory")
            ):
                raise HTTPException(403, "You can only delete your own advisory redlines")
        if row["rendered_path"]:
            files_to_unlink.append(row["rendered_path"])
        if d_row.get("base_frame_path"):
            files_to_unlink.append(d_row["base_frame_path"])
        conn.execute("DELETE FROM replies WHERE target_type = 'redline' AND target_id = ?", (str(redline_id),))
        conn.execute("DELETE FROM redlines WHERE id = ?", (redline_id,))
        owner_uid = project_owner_id(conn, rev["project_slug"]) if rev else None
    for rel in files_to_unlink:
        p = safe_resolve_under(db.DATA_DIR, rel)
        if p:
            p.unlink(missing_ok=True)
    if rev:
        broadcast_event(
            "redline_deleted",
            {"project_slug": rev["project_slug"], "review_id": review_id, "redline_id": redline_id},
            owner_user_id=owner_uid,
        )
    return {"deleted": redline_id}


def _check_review_access_for_id(conn: sqlite3.Connection, actor: Actor, review_id: str) -> None:
    require_authenticated(actor)
    rev = conn.execute("SELECT * FROM reviews WHERE id = ?", (review_id,)).fetchone()
    if not rev or permission_for_review(actor, rev) is None:
        raise HTTPException(403, "Access denied")


@router.get("/api/media/{media_id}/content")
def serve_media(media_id: int, request: Request) -> FileResponse:
    with get_conn() as conn:
        actor = resolve_actor(request, conn)
        require_authenticated(actor)
        row = conn.execute("SELECT * FROM media_items WHERE id = ?", (media_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Media not found")
        _check_review_access_for_id(conn, actor, row["review_id"])
        path = safe_resolve_under(db.DATA_DIR, row["rel_path"])
        if not path or not path.is_file():
            raise HTTPException(404, "Media file missing on disk")
        if row["kind"] in ("markdown", "code"):
            mime = "text/plain; charset=utf-8"
        else:
            mime, _ = mimetypes.guess_type(str(path))
        return FileResponse(
            path,
            media_type=mime or "application/octet-stream",
            filename=row["filename"],
            headers=FILE_SECURITY_HEADERS,
        )


@router.get("/api/media/{media_id}/thumb")
def serve_media_thumb(media_id: int, request: Request) -> FileResponse:
    with get_conn() as conn:
        actor = resolve_actor(request, conn)
        require_authenticated(actor)
        row = conn.execute("SELECT * FROM media_items WHERE id = ?", (media_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Media not found")
        _check_review_access_for_id(conn, actor, row["review_id"])
        # Never fall back to serving arbitrary non-raster uploads (e.g. .html/.svg) inline via /thumb
        rel = row["thumb_path"] or (row["rel_path"] if row["kind"] == "image" else "")
        if not rel:
            raise HTTPException(404, "Thumbnail missing")
        path = safe_resolve_under(db.DATA_DIR, rel)
        if not path or not path.is_file():
            raise HTTPException(404, "Thumbnail missing")
        mime, _ = mimetypes.guess_type(str(path))
        if mime not in SAFE_IMAGE_MIMES:
            raise HTTPException(404, "Thumbnail missing")
        return FileResponse(path, media_type=mime, headers=FILE_SECURITY_HEADERS)


@router.get("/api/media/{media_id}/text")
def serve_media_text(media_id: int, request: Request) -> dict[str, Any]:
    with get_conn() as conn:
        actor = resolve_actor(request, conn)
        require_authenticated(actor)
        row = conn.execute("SELECT * FROM media_items WHERE id = ?", (media_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Media not found")
        _check_review_access_for_id(conn, actor, row["review_id"])
        path = safe_resolve_under(db.DATA_DIR, row["rel_path"])
        if not path or not path.is_file():
            raise HTTPException(404, "File missing")
        raw = path.read_bytes()
        truncated = len(raw) > 200_000
        text = raw[:200_000].decode("utf-8", errors="replace")
        return {"filename": row["filename"], "kind": row["kind"], "text": text, "truncated": truncated}


@router.get("/api/redlines/{redline_id}/image")
def serve_redline_image(redline_id: int, request: Request) -> FileResponse:
    with get_conn() as conn:
        actor = resolve_actor(request, conn)
        require_authenticated(actor)
        row = conn.execute("SELECT * FROM redlines WHERE id = ?", (redline_id,)).fetchone()
        if not row or not row["rendered_path"]:
            raise HTTPException(404, "Redline image not found")
        _check_review_access_for_id(conn, actor, row["review_id"])
        path = safe_resolve_under(db.DATA_DIR, row["rendered_path"])
        if not path or not path.is_file():
            raise HTTPException(404, "Redline PNG missing")
        return FileResponse(
            path,
            media_type="image/png",
            headers={"Cache-Control": "no-cache", "Content-Security-Policy": "default-src 'none'; sandbox"},
        )


@router.get("/api/redlines/{redline_id}/frame")
def serve_redline_frame(redline_id: int, request: Request) -> FileResponse:
    with get_conn() as conn:
        actor = resolve_actor(request, conn)
        require_authenticated(actor)
        row = conn.execute("SELECT * FROM redlines WHERE id = ?", (redline_id,)).fetchone()
        d = dict(row) if row else {}
        if not row or not d.get("base_frame_path"):
            raise HTTPException(404, "Base frame not found")
        _check_review_access_for_id(conn, actor, row["review_id"])
        path = safe_resolve_under(db.DATA_DIR, d["base_frame_path"])
        if not path or not path.is_file():
            raise HTTPException(404, "Base frame PNG missing")
        return FileResponse(path, media_type="image/png", headers=FILE_SECURITY_HEADERS)


