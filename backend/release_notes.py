"""Owner-curated release notes. A notes link never issues a review session."""
from datetime import date
from html import escape
import json
import secrets

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

import db
import activity_log
from review_activity import person
from security import safe_resolve_under

router = APIRouter()
HEADERS = {"Cache-Control": "private, no-store", "Referrer-Policy": "no-referrer",
           "X-Robots-Tag": "noindex, nofollow, noarchive", "X-Content-Type-Options": "nosniff",
           "Content-Security-Policy": "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; frame-ancestors 'none'"}


def _owner(conn, request, slug):
    actor = person(conn, request)
    game = conn.execute("SELECT name, owner_user_id FROM projects WHERE slug=?", (slug,)).fetchone()
    if not game or game["owner_user_id"] != actor.user_id:
        raise HTTPException(403, "Only the game owner can manage release notes.")
    return game


# Legacy approvals may predate answered_at. Prefer the official verdict over a later edit.
_APPROVED = """
SELECT r.id, r.title, coalesce(nullif(r.answered_at,''),
    (SELECT max(created_at) FROM feedback_entries f WHERE f.review_id=r.id
     AND f.decision='approved' AND f.advisory=0), r.updated_at) AS approved_at,
    (SELECT m.id FROM media_items m WHERE m.review_id=r.id AND m.thumb_path!=''
     AND m.kind IN ('image','video') AND m.is_attachment=0 ORDER BY m.sort_order, m.id LIMIT 1) AS thumb_id
FROM reviews r WHERE r.project_slug=? AND r.status='approved'
"""


@router.get("/api/projects/{slug}/release-notes")
def preview(slug: str, request: Request, response: Response, start: date | None = None, end: date | None = None):
    response.headers["Cache-Control"] = "private, no-store"
    with db.get_conn() as conn:
        game = _owner(conn, request, slug)
        if start and end and start > end:
            raise HTTPException(400, "Choose a start date on or before the end date.")
        items = conn.execute("SELECT * FROM (" + _APPROVED + """) WHERE substr(approved_at,1,10) BETWEEN ? AND ?
                              ORDER BY approved_at DESC,id DESC LIMIT 101""",
                             (slug, str(start or date.min), str(end or date.max))).fetchall()
        links = conn.execute("""SELECT token, created_at, expires_at, entries_json FROM release_notes
            WHERE project_slug=? AND owner_id=? AND expires_at>? ORDER BY created_at DESC""",
            (slug, game["owner_user_id"], db.utc_now()))
        return {"game": game["name"], "items": [dict(r) for r in items[:100]], "more": len(items) > 100,
                "links": [{"token": r["token"], "created_at": r["created_at"], "expires_at": r["expires_at"],
                           "title": json.loads(r["entries_json"])[0]["title"]} for r in links]}


class Selection(BaseModel):
    id: str
    title: str
    approved_at: str
    thumb_id: int | None = None


class Publish(BaseModel):
    items: list[Selection] = Field(min_length=1, max_length=100)


def _valid(conn, slug, entries):
    ids = [e["id"] for e in entries]
    rows = conn.execute(_APPROVED + " AND r.id IN (" + ",".join("?" for _ in ids) + ")", (slug, *ids))
    approved = {r["id"]: r for r in rows}
    return [e for e in entries if (r := approved.get(e["id"])) is not None and
            r["title"] == e["title"] and r["approved_at"] == e["approved_at"] and
            (e["thumb_id"] is None or e["thumb_id"] == r["thumb_id"])]


@router.post("/api/projects/{slug}/release-notes")
def publish(slug: str, body: Publish, request: Request, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    with db.get_conn(immediate=True) as conn:
        game = _owner(conn, request, slug)
        entries = [item.model_dump() for item in body.items]
        if len({e["id"] for e in entries}) != len(entries) or len(_valid(conn, slug, entries)) != len(entries):
            raise HTTPException(409, "The selection has changed. Refresh the preview and try again.")
        token = secrets.token_urlsafe(32)
        now, expires = db.utc_now(), db.utc_offset(days=30)
        conn.execute("DELETE FROM release_notes WHERE expires_at<=?", (now,))
        conn.execute("""INSERT INTO release_notes(token, project_slug, owner_id, game, entries_json, created_at, expires_at)
                        VALUES (?,?,?,?,?,?,?)""", (token, slug, game["owner_user_id"], game["name"],
                                                   json.dumps(entries), now, expires))
        activity_log.record(conn, person(conn, request), slug, "sharing", "Created release notes link",
                            f"{len(entries)} approved reviews")
        return {"token": token, "created_at": now, "expires_at": expires, "title": entries[0]["title"]}


@router.delete("/api/projects/{slug}/release-notes/{token}")
def revoke(slug: str, token: str, request: Request):
    with db.get_conn(immediate=True) as conn:
        _owner(conn, request, slug)
        if conn.execute("DELETE FROM release_notes WHERE token=? AND project_slug=?", (token, slug)).rowcount:
            activity_log.record(conn, person(conn, request), slug, "sharing", "Revoked release notes link", slug)
    return {"ok": True}


def _published(conn, token):
    link = conn.execute("""SELECT n.* FROM release_notes n JOIN projects p ON p.slug=n.project_slug
                           JOIN users u ON u.id=n.owner_id
                           WHERE n.token=? AND n.expires_at>? AND n.owner_id=p.owner_user_id AND u.active""",
                        (token, db.utc_now())).fetchone()
    if link:
        entries = _valid(conn, link["project_slug"], json.loads(link["entries_json"]))
        if entries:
            return escape(link["game"]), entries
    raise HTTPException(404, "Release notes unavailable", headers=HEADERS)


@router.get("/release-notes/{token}")
def read_notes(token: str):
    with db.get_conn() as conn:
        game, entries = _published(conn, token)
    rows = []
    for entry in entries:
        image = (f'<img alt="" loading="lazy" src="/release-notes/{escape(token)}/thumb/{entry["thumb_id"]}">'
                 if entry["thumb_id"] else "")
        rows.append(f'<article>{image}<div><time>{escape(entry["approved_at"][:10])}</time>'
                    f'<h2>{escape(entry["title"])}</h2></div></article>')
    return HTMLResponse(f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{game} · Release notes</title>
<style>body{{background:#131516;color:#f3f4f5;font:16px/1.5 system-ui;margin:0}}
main{{margin:6vh auto;padding:0 5vw;max-width:740px;overflow-wrap:anywhere}}
small{{color:#ff8959;letter-spacing:.12em;font-weight:700}}h1{{font-size:2rem;margin:.25em 0 1em}}
article{{display:flex;align-items:center;gap:1em;padding:1em 0;border-top:1px solid #383d41}}
img{{width:30%;max-height:140px;border-radius:8px;object-fit:contain}}time{{color:#b8c3cd;font-size:.85em}}
h2{{margin:0;font-size:1.1rem;font-weight:550}}</style>
<main><small>RELEASE NOTES</small><h1>{game}</h1>{''.join(rows)}</main></html>""", headers=HEADERS)


@router.get("/release-notes/{token}/thumb/{media_id}")
def note_thumbnail(token: str, media_id: int):
    with db.get_conn() as conn:
        _, entries = _published(conn, token)
        if any(e["thumb_id"] == media_id for e in entries):
            row = conn.execute("SELECT thumb_path FROM media_items WHERE id=?", (media_id,)).fetchone()
            path = safe_resolve_under(db.DATA_DIR, row[0]) if row and row[0] else None
            if path and path.is_file() and path.suffix.lower() == ".jpg":
                return FileResponse(path, media_type="image/jpeg", headers=HEADERS)
    raise HTTPException(404, "Thumbnail unavailable", headers=HEADERS)
