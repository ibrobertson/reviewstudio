"""Shared game configuration. Registration describes a key, never a live worker."""
import secrets
import time
from typing import Literal, get_args

from fastapi import APIRouter, Request, Response, HTTPException
from pydantic import BaseModel, ConfigDict, Field

import db
import producer_brief
import production
import session_limits
from auth import (build_user_actor, create_api_key, has_project_team_access, owns_project, sha256_hex,
                  active_agent_key, can_contribute, can_decide, default_agents,
                  permission_for_dept, permission_for_project, project_team_user_ids, require_browser_user)

router = APIRouter()
ROUTE = "/api/projects/{project}/game-setup"


Harness = Literal["Codex", "Claude", "Agy", "OpenCode"]


class Registration(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    harness: Harness
    computer: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,62}$")


WORKFLOW = {
    "Create work orders": "Project leads, owners and their producers can create work for a confirmed feature and milestone.",
    "Check out": "Contributors can reserve work within their departments. Only the assigned producer receives that checkout’s feedback.",
    "Review": "Leads and owners with decision rights on the review can approve it or request changes.",
    "Integrate": "A project lead’s producer takes the next approved commit. ReviewStudio verifies it on GitHub main before recording the merge.",
    "Accept": "Only the signed-in game owner can accept a feature for a milestone or accept the milestone itself.",
}


def configuration(conn, project, actor):
    game = conn.execute("""SELECT p.name,p.description,p.owner_user_id,p.departments_json,
            COALESCE(NULLIF(u.display_name,''),u.username) AS owner,
            g.repository,g.checked_at,g.main_head
            FROM projects p LEFT JOIN users u ON u.id=p.owner_user_id
            LEFT JOIN game_github g ON g.project_slug=p.slug WHERE p.slug=?""", (project,)).fetchone()
    configured = production._loads(game["departments_json"], []) or db.DEFAULT_DEPARTMENTS
    registry = producer_brief.departments({"departments": configured})
    standard = {d["id"]: d["agents"] for d in db.DEFAULT_DEPARTMENTS}
    rules = producer_brief.RULES
    departments, issues = [], []
    seen = set()
    for d in configured:
        if not isinstance(d, dict) or not isinstance(d.get("id"), str) or not d["id"]:
            issues.append("A saved department is missing its ID.")
            continue
        dept = d["id"]
        if dept in seen:
            issues.append(f"{dept} is configured twice. Assignments need a single department entry.")
            continue
        seen.add(dept)
        perm = permission_for_dept(actor, project, dept)
        if dept not in standard:
            issues.append(f"{dept} has no department in /kit.")
        elif (not isinstance(d.get("agents", []), list) or len(d.get("agents", [])) != len(standard[dept])
              or set(registry[dept]) != set(standard[dept])):
            issues.append(f"{dept} roles differ from /kit. Only matching roles can receive work.")
        departments.append(dict(id=dept, name=str(d.get("name") or dept), roles=registry[dept],
                                checks=rules["checks"].get(dept, []), guides=rules["guides"].get(dept, []),
                                can_checkout=can_contribute(perm), can_decide_review=can_decide(perm)))
    for dept in sorted(standard.keys() - registry.keys()):
        issues.append(f"{dept} is in /kit but missing from the game.")
    if not game["repository"]:
        issues.append("Connect GitHub to verify merges on main.")
    lead = can_decide(permission_for_project(actor, project))
    return dict(project=project, name=game["name"], description=game["description"], owner=game["owner"],
                status_owner=production.status_owner(conn, project),
                github=dict(repository=game["repository"], branch="main", checked_at=game["checked_at"],
                            main_head=game["main_head"]),
                departments=departments, skills=rules["skills"], common_checks=rules["common"],
                workflow=WORKFLOW, issues=list(dict.fromkeys(issues)),
                permissions=dict(create_work_order=lead, integrate=lead and actor.kind == "agent",
                                 accept=actor.kind != "agent" and actor.user_id == game["owner_user_id"]))


def for_producer(conn, project, actor):
    data = configuration(conn, project, actor)
    profile = db.producer_profile(conn, project, actor.api_key_id)
    if profile:
        conn.execute("UPDATE producer_profiles SET last_setup_at=? WHERE project_slug=? AND key_id=?",
                     (db.utc_now(), project, actor.api_key_id))
    else:
        data["issues"].append("Your key has no registered computer. Set it in Game Setup.")
    return dict(data, interactive=session_limits.interactive(conn, project, actor.api_key_id),
                agent=dict(key_id=actor.api_key_id, name=actor.api_key_name, profile=profile))


def browser_data(conn, project, actor):
    require_browser_user(actor, "producer settings")
    data = configuration(conn, project, actor)
    owner = data["permissions"]["accept"]
    members = project_team_user_ids(conn, project) if owner else {actor.user_id}
    default = default_agents(conn, actor.user_id).get(project)
    keys, producers = [], []
    for row in conn.execute("""SELECT k.id,k.name,k.created_by,k.project_slug,p.harness,p.computer,p.last_setup_at,p.connection_id,p.interactive,p.policy_explicit,
                COALESCE(NULLIF(u.display_name,''),u.username) AS person
            FROM api_keys k JOIN users u ON u.id=k.created_by AND u.active=1
            LEFT JOIN producer_profiles p ON p.key_id=k.id AND p.project_slug=?
            WHERE k.revoked=0 AND (k.project_slug=? OR COALESCE(k.project_slug,'')='')
            AND (COALESCE(k.expires_at,'')='' OR k.expires_at>?)
            AND (k.created_by=? OR (? AND p.key_id IS NOT NULL))
            ORDER BY person,k.id""", (project, project, db.utc_now(), actor.user_id, owner)):
        if row["created_by"] not in members:
            continue
        if row["created_by"] == actor.user_id:
            keys.append(dict(id=row["id"], name=row["name"], default=default == row["id"],
                             harness=row["harness"], computer=row["computer"]))
        if row["harness"]:
            producers.append(dict(own_id=row["id"] if row["created_by"] == actor.user_id else None,
                                  connection_id=row["connection_id"] if row["created_by"] == actor.user_id else None,
                                  policy_key=row["id"] if owner and row["project_slug"] == project else None,
                                  interactive=session_limits.interactive(conn, project, row["id"]),
                                  direct_override=bool(row["interactive"]) if row["policy_explicit"] else None,
                                  scoped=row["project_slug"] == project, user=row["person"], harness=row["harness"], computer=row["computer"],
                                  last_setup_at=row["last_setup_at"]))
    return dict(data, keys=keys, producers=producers, harnesses=get_args(Harness))


@router.get(ROUTE + "/overview")
def overview(project: str, request: Request):
    with db.get_conn() as conn:
        actor = production._write_context(conn, request, project)
        return browser_data(conn, project, actor)


@router.put(ROUTE + "/producers/{key_id}")
def register(project: str, key_id: int, body: Registration, request: Request):
    with db.get_conn(immediate=True) as conn:
        actor = production._write_context(conn, request, project)
        require_browser_user(actor, "registering your producer")
        active_agent_key(conn, actor.user_id, project, key_id)
        conn.execute("""INSERT INTO producer_profiles(project_slug,key_id,harness,computer,updated_at)
            VALUES(?,?,?,?,?) ON CONFLICT(project_slug,key_id) DO UPDATE SET harness=excluded.harness,
            computer=excluded.computer,updated_at=excluded.updated_at,last_setup_at=NULL,connection_id=NULL,
            policy_explicit=policy_explicit AND NOT interactive,interactive=0
            WHERE harness<>excluded.harness OR computer<>excluded.computer""",
            (project, key_id, body.harness, body.computer, db.utc_now()))
        return browser_data(conn, project, actor)


class InteractivePolicy(Registration):
    enabled: bool | None  # null restores the default for this delivery mode


@router.put(ROUTE + "/producers/{key_id}/interactive")
def set_interactive(project: str, key_id: int, body: InteractivePolicy, request: Request):
    with db.get_conn(immediate=True) as conn:
        actor = production._write_context(conn, request, project)
        require_browser_user(actor, "changing direct requests")
        current = browser_data(conn, project, actor)
        if not current["permissions"]["accept"]:
            raise HTTPException(403, "Only the game owner can set producer policy")
        if not any(p["policy_key"] == key_id for p in current["producers"]):
            raise HTTPException(404, "Register a game-specific producer first")
        if not conn.execute("""UPDATE producer_profiles SET interactive=?,policy_explicit=?
            WHERE project_slug=? AND key_id=? AND harness=? AND computer=?""",
            (bool(body.enabled), body.enabled is not None, project, key_id, body.harness, body.computer)).rowcount:
            raise HTTPException(409, "Registration changed. Refresh Game Setup.")
        production.record_event(conn, project, "interactive_policy", str(key_id), {"enabled": body.enabled}, actor)
        return browser_data(conn, project, actor)


@router.delete(ROUTE + "/producers/{key_id}")
def unregister(project: str, key_id: int, request: Request):
    with db.get_conn(immediate=True) as conn:
        actor = production._write_context(conn, request, project)
        require_browser_user(actor, "removing your producer registration")
        active_agent_key(conn, actor.user_id, project, key_id)
        conn.execute("DELETE FROM producer_profiles WHERE project_slug=? AND key_id=?", (project, key_id))
        return browser_data(conn, project, actor)


class Pairing(Registration):
    repair_id: int | None = Field(default=None, gt=0)


class Redemption(Registration):
    token: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")


def check_pairing(conn, project, actor, body):
    if not (owns_project(actor, project) or has_project_team_access(actor, project, "contributor")):
        raise HTTPException(403, "Only contributors can connect producers.")
    rows = conn.execute("""SELECT k.id,k.project_slug FROM producer_profiles p
        JOIN api_keys k ON k.id=p.key_id WHERE p.project_slug=? AND k.created_by=?
        AND p.harness=? AND p.computer=? COLLATE NOCASE AND k.revoked=0
        AND (COALESCE(k.expires_at,'')='' OR k.expires_at>?)""",
        (project, actor.user_id, body.harness, body.computer, db.utc_now())).fetchall()
    if body.repair_id:
        if not any(r["id"] == body.repair_id and r["project_slug"] == project for r in rows):
            raise HTTPException(409, "Repair requires your active game-specific producer.")
    elif rows:
        raise HTTPException(409, "This producer already exists. Choose Repair or manage it in Advanced.")


@router.post(ROUTE + "/pairings")
def pair(project: str, body: Pairing, request: Request, response: Response):
    with db.get_conn(immediate=True) as conn:
        actor = production._write_context(conn, request, project)
        require_browser_user(actor, "connecting a producer")
        check_pairing(conn, project, actor, body)
        token = secrets.token_urlsafe(32)
        now = int(time.time())
        conn.execute("DELETE FROM producer_pairings WHERE expires<=?", (now,))
        conn.execute("""INSERT OR REPLACE INTO producer_pairings
            (token_hash,project_slug,user_id,harness,computer,repair_id,expires)
            VALUES(?,?,?,?,?,?,?)""", (sha256_hex(token), project, actor.user_id, body.harness,
                                      body.computer, body.repair_id, now + 300))
        response.headers["Cache-Control"] = "no-store"
        return dict(token=token, connection_id=sha256_hex(token), expires=now + 300)


@router.post(ROUTE + "/pairings/redeem")
def redeem(project: str, body: Redemption, response: Response):
    with db.get_conn(immediate=True) as conn:
        digest = sha256_hex(body.token)
        ticket = conn.execute("""SELECT * FROM producer_pairings WHERE token_hash=? AND project_slug=?
            AND harness=? AND computer=? AND expires>?""",
            (digest, project, body.harness, body.computer, int(time.time()))).fetchone()
        if not ticket:
            raise HTTPException(400, "Invalid or expired setup command.")
        user = conn.execute("SELECT * FROM users WHERE id=? AND active=1", (ticket["user_id"],)).fetchone()
        if not user:
            raise HTTPException(403, "Account unavailable.")
        repair = ticket["repair_id"]
        check_pairing(conn, project, build_user_actor(conn, user),
                      Pairing(harness=body.harness, computer=body.computer, repair_id=repair))
        conn.execute("DELETE FROM producer_pairings WHERE token_hash=?", (digest,))
        if repair:
            # Preserve ownership of checkouts, routing, and the original expiry.
            raw = "rhk_" + secrets.token_urlsafe(28)
            key_id = repair
            conn.execute("UPDATE api_keys SET key_hash=?,key_prefix=?,last_used_at='' WHERE id=?",
                         (sha256_hex(raw), raw[:12], key_id))
            conn.execute("UPDATE producer_profiles SET last_setup_at=NULL,updated_at=? WHERE key_id=? AND project_slug=?",
                         (db.utc_now(), key_id, project))
        else:
            raw, key = create_api_key(conn, f"{body.harness} on {body.computer}", user["id"], project)
            key_id = key["id"]
            conn.execute("""INSERT INTO producer_profiles(project_slug,key_id,harness,computer,updated_at)
                          VALUES(?,?,?,?,?)""", (project, key_id, body.harness, body.computer, db.utc_now()))
        response.headers["Cache-Control"] = "no-store"
        conn.execute("UPDATE producer_profiles SET connection_id=? WHERE key_id=? AND project_slug=?",
                     (digest, key_id, project))
        return dict(key=raw, key_id=key_id)
