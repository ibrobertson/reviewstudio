"""Append events in the same transaction as the action. Never store tokens or message bodies."""
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request, Response

import auth
import db

router = APIRouter()
Category = Literal["access", "sharing", "reviews", "agents"]


def review_action(status):
    return {"approved": "Review approved", "answered": "Review answered",
            "pow_wow": "Requested a Pow Wow", "changes_requested": "Requested changes"}[status]


def record(conn, actor, project: str, category: Category, action: str, subject: str):
    name = ("Agent " if actor.kind == "agent" else "") + ("@" + actor.username if actor.username else actor.kind)
    conn.execute("""INSERT INTO activity_log(created_at, project_slug, owner_id, actor, category, action, subject)
                    VALUES (?,?,?,?,?,?,?)""",
                 (db.utc_now(), project, auth.project_owner_id(conn, project), name, category, action, subject[:300]))


@router.get("/api/activity-log")
def activity_log(request: Request, response: Response, project: str = "", category: Category | None = None,
                 before: int = Query(0, ge=0)):
    response.headers["Cache-Control"] = "private, no-store"
    with db.get_conn() as conn:
        actor = auth.resolve_actor(request, conn)
        auth.require_browser_user(actor, "viewing the activity log")
        if not actor.user_id:
            raise HTTPException(403, "Sign in to view the activity log.")
        clauses, params = [], []
        if not actor.is_site_admin:
            if not actor.owned_projects or (project and not auth.owns_project(actor, project)):
                raise HTTPException(403, "Only game owners can view their activity log.")
            # A change in ownership must not expose the former owner's history.
            clauses.append("owner_id=? AND project_slug IN (SELECT slug FROM projects WHERE owner_user_id=?)")
            params.extend([actor.user_id, actor.user_id])
        if project:
            clauses.append("project_slug=?")
            params.append(project)
        if category:
            clauses.append("category=?")
            params.append(category)
        if before:
            clauses.append("id<?")
            params.append(before)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        items = [dict(r) for r in conn.execute(
            "SELECT id,created_at,project_slug,actor,category,action,subject FROM activity_log" +
            where + " ORDER BY id DESC LIMIT 51", params)]
        return {"items": items[:50], "next": items[49]["id"] if len(items) > 50 else None}
