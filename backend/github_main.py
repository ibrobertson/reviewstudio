"""Read the selected game's GitHub main independently of the producer's clone."""
from __future__ import annotations

import os
from pathlib import Path
import re
import secrets
import shlex
import subprocess
from tempfile import TemporaryDirectory

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

import db
from auth import resolve_actor, require_browser_user

router = APIRouter()
ROUTE = "/api/projects/{project}/game-setup"
REPO = r"^[a-zA-Z0-9][a-zA-Z0-9-]{0,38}/[a-zA-Z0-9_.-]{1,100}$"
KNOWN_HOSTS = Path(__file__).with_name("github_known_hosts")


class Repository(BaseModel):
    repository: str = Field(pattern=REPO)


def _owner(conn, project, req):
    actor = resolve_actor(req, conn)
    require_browser_user(actor)
    row = conn.execute("SELECT owner_user_id FROM projects WHERE slug=?", (project,)).fetchone()
    if not row or not actor.user_id or row[0] != actor.user_id:
        raise HTTPException(403, "Only the game owner can manage GitHub verification")


def _key(key_id):
    directory = Path(db.env_str("REVIEW_STUDIO_GIT_KEYS", str(db.DATA_DIR / ".github-keys")))
    return directory / key_id


def _settings(conn, project):
    row = conn.execute("SELECT * FROM game_github WHERE project_slug=?", (project,)).fetchone()
    return dict(row) if row else {}


def _public(settings):
    return {k: settings.get(k, "") for k in ("repository", "public_key", "checked_at", "main_head")}


@router.get(ROUTE)
def setup(project: str, request: Request):
    with db.get_conn() as conn:
        _owner(conn, project, request)
        return _public(_settings(conn, project))


@router.post(ROUTE + "/key")
def create_key(project: str, request: Request):
    with db.get_conn(immediate=True) as conn:
        _owner(conn, project, request)
        existing = _settings(conn, project)
        if existing:
            return _public(existing)
        key = _key(secrets.token_hex(24))
        try:
            key.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "ReviewStudio",
                            "-f", str(key)], capture_output=True, check=True, timeout=5)
            public = key.with_suffix(".pub").read_text().strip()
        except (OSError, subprocess.SubprocessError):
            raise HTTPException(503, "Could not create the deploy key. Check server key storage.") from None
        conn.execute("INSERT INTO game_github(project_slug,key_id,public_key) VALUES (?,?,?)",
                     (project, key.name, public))
        return _public(_settings(conn, project))


def configured(conn, project):
    settings = _settings(conn, project)
    if not settings.get("repository"):
        raise HTTPException(409, "The game owner must connect GitHub in Game Setup before merging")
    return settings


def verify(settings, approved=""):
    """Only the commit graph is needed. Never use a worktree, caller URL, local tracking ref or stale cache."""
    repo = settings["repository"]
    if not re.fullmatch(REPO, repo) or repo.split("/")[1] in (".", ".."):
        raise HTTPException(422, "Enter a GitHub repository as owner/name")
    if approved and not re.fullmatch("[0-9a-f]{40}", approved):
        raise HTTPException(409, "The review needs a full GitHub commit ID")
    key = _key(settings["key_id"])
    if not key.is_file():
        raise HTTPException(503, "The game's deploy key is missing on the server")
    ssh = shlex.join(["ssh", "-F", "/dev/null", "-i", str(key), "-o", "IdentitiesOnly=yes",
                      "-o", "IdentityAgent=none", "-o", "BatchMode=yes", "-o", "ConnectTimeout=6",
                      "-o", "StrictHostKeyChecking=yes", "-o", f"UserKnownHostsFile={KNOWN_HOSTS}",
                      "-o", "GlobalKnownHostsFile=/dev/null"])
    env = dict(PATH=os.environ["PATH"], GIT_SSH_COMMAND=ssh, GIT_SSH_VARIANT="ssh",
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0",
               GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1")
    try:
        with TemporaryDirectory(prefix="reviewstudio-main-") as tmp:
            def git(*args):
                return subprocess.run(["git", *args], cwd=tmp, env=env, check=True, timeout=25,
                                      capture_output=True, text=True).stdout.strip()
            git("init", "-q", "--bare")
            git("fetch", "--quiet", "--no-tags", "--filter=tree:0", "--no-recurse-submodules",
                f"git@github.com:{repo}.git", "refs/heads/main:refs/heads/main")
            head = git("rev-parse", "--verify", "refs/heads/main^{commit}")
            if approved:
                # The fresh repository contains only commits reachable from main.
                try:
                    git("merge-base", "--is-ancestor", approved, head)
                except subprocess.CalledProcessError:
                    raise HTTPException(409, f"GitHub main {head[:10]} does not confirm the approved commit "
                                             f"{approved[:10]}. The checkout stays queued.") from None
            return head
    except (OSError, subprocess.SubprocessError):
        raise HTTPException(503, "Could not read GitHub main. Check the repository and deploy key in Game Setup, then retry.") from None


@router.put(ROUTE)
def connect(project: str, body: Repository, request: Request):
    with db.get_conn() as conn:
        _owner(conn, project, request)
        settings = _settings(conn, project)
    if not settings:
        raise HTTPException(409, "Create a deploy key first")
    head = verify({**settings, "repository": body.repository})
    with db.get_conn(immediate=True) as conn:
        _owner(conn, project, request)
        if _settings(conn, project) != settings or conn.execute(
                "SELECT 1 FROM merge_locks WHERE project_slug=?", (project,)).fetchone():
            raise HTTPException(409, "Setup changed or a merge is active. Refresh and retry.")
        conn.execute("UPDATE game_github SET repository=?,main_head=?,checked_at=? WHERE project_slug=?",
                     (body.repository, head, db.utc_now(), project))
        return _public(_settings(conn, project))
