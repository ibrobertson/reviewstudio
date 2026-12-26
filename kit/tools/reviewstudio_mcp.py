#!/usr/bin/env python3
"""Local stdio MCP server for ReviewStudio (stdlib-only, zero pip dependencies).

Gives any MCP-capable agent (Claude Code, Antigravity, OpenCode, Codex) native
tools to coordinate team checkouts, read/ack inbox items, mint WO numbers,
reply, file tickets, and upload reviews with local media files.

Connect in Game Setup → Producers. Optional legacy configuration:
    REVIEW_STUDIO_URL=https://your-studio.example.com
    REVIEW_STUDIO_API_KEY=rhk_...

MCP client config example:
    {
      "mcpServers": {
        "review-studio": {
          "command": "python3",
          "args": ["/path/to/reviewstudio/kit/tools/reviewstudio_mcp.py"]
        }
      }
    }
"""
from __future__ import annotations

import json
import mimetypes
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
import urllib.parse
import uuid
from pathlib import Path
from typing import Any

MCP_PROTOCOL_VERSION = "2025-03-26"


def _load_config(project="", harness="", discovery=False) -> tuple[str, str]:
    from producer_connection import credentials
    saved = credentials(project, harness, discovery)
    if saved:
        return saved
    url = (os.environ.get("REVIEW_STUDIO_URL") or os.environ.get("REVIEW_HUB_URL") or "").strip()
    key = (os.environ.get("REVIEW_STUDIO_API_KEY") or os.environ.get("REVIEW_HUB_API_KEY") or "").strip()
    if not url or not key:
        hosts = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "claude-gamedev-kit/hosts.env"
        if hosts.is_file():
            file_cfg: dict[str, str] = {}
            for raw in hosts.read_text(encoding="utf-8").splitlines():
                line = raw.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith("export "):
                    line = line[len("export "):].strip()
                k, sep, v = line.partition("=")
                if not sep:
                    continue
                k = k.strip()
                v = v.strip()
                if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
                    v = v[1:-1]
                else:
                    v = v.split("#", 1)[0].strip()
                if v:
                    file_cfg[k] = v
            if not url:
                url = file_cfg.get("REVIEW_STUDIO_URL") or file_cfg.get("REVIEW_HUB_URL") or ""
            if not key:
                key = file_cfg.get("REVIEW_STUDIO_API_KEY") or file_cfg.get("REVIEW_HUB_API_KEY") or ""
    return url.rstrip("/"), key


def _headers(api_key: str, extra: dict[str, str] | None = None) -> dict[str, str]:
    h = {"Accept": "application/json"}
    if api_key:
        h["X-API-Key"] = api_key
    if generation := os.getenv("REVIEW_STUDIO_SESSION"):
        h["X-ReviewStudio-Session"] = generation
    if extra:
        h.update(extra)
    return h


def _post_remote_mcp(hub: str, api_key: str, method: str, params: dict[str, Any] | None = None, req_id: Any = 1, *, headers=None, timeout=60) -> dict[str, Any]:
    body = json.dumps({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params or {}}).encode("utf-8")
    req = urllib.request.Request(
        f"{hub}/mcp",
        data=body,
        headers=_headers(api_key, {"Content-Type": "application/json", **(headers or {})}),
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _encode_multipart(fields: dict[str, str], files: list[tuple[str, str, bytes, str]]) -> tuple[bytes, str]:
    boundary = f"----rhMCP{uuid.uuid4().hex}"
    chunks: list[bytes] = []
    for name, val in fields.items():
        chunks.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{val}\r\n".encode("utf-8")
        )
    for field_name, fname, data, ctype in files:
        safe = fname.replace("\r", "").replace("\n", "").replace('"', "_")
        chunks.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{field_name}\"; filename=\"{safe}\"\r\n"
            f"Content-Type: {ctype}\r\n\r\n".encode("utf-8")
            + data
            + b"\r\n"
        )
    chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def _detect_branch_and_pr(cwd: Path | None = None) -> tuple[str, str]:
    branch, pr_url = "", ""
    run_cwd = str(cwd) if cwd else None
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True, text=True, check=True, timeout=5, cwd=run_cwd,
        ).stdout.strip()
        if out not in ("HEAD", "main", "master"):
            branch = out
    except Exception:
        pass
    if shutil.which("gh"):
        try:
            r = subprocess.run(
                ["gh", "pr", "view", "--json", "url", "-q", ".url"],
                capture_output=True, text=True, timeout=10, cwd=run_cwd,
            )
            if r.returncode == 0 and r.stdout.strip().startswith("http"):
                pr_url = r.stdout.strip()
        except Exception:
            pass
    return branch, pr_url


REVIEW_FIELDS = {
    "title": {"type": "string", "description": "For a work order, copy its exact title without the WO number. Keep it across rounds."},
    "note": {"type": "string", "description": "What changed and what the reviewer should evaluate."},
    "round_label": {"type": "string", "default": "", "description": "Review iteration, e.g. Round 2 or Round 2 · Side view."},
}


WORKTREE_TOOLS = [
    {"name": name, "description": description, "inputSchema": {
        "type": "object", "required": ["project", "claim_id"] + list(extra),
        "properties": {"project": {"type": "string"}, "claim_id": {"type": "integer", "minimum": 1},
                       "remote": {"type": "string", "description": "Optional Git remote (e.g. origin) to sync work branches across machines. Defaults to REVIEW_STUDIO_REMOTE."},
                       **(REVIEW_FIELDS if name == "submit_worktree" else {})},
        "additionalProperties": False}}
    for name, description, extra in (
        ("prepare_worktree", "Create or resume an isolated Git worktree for your checkout in the configured game clone (fetches remote branch/base when remote is set).", ()),
        ("pause_worktree", "After all writers stop, check the local files and remote tip. Return only clean, synced work to the shared pool.", ()),
        ("submit_worktree", "Verify reserved paths, optionally push to the configured Git remote, and publish the committed worktree tip for human review.", ("title", "note")),
    )
]


def local_worktree(name, args):
    import team_git
    root = Path(os.environ.get("REVIEW_STUDIO_REPO") or Path.cwd()).resolve()
    cid = int(args["claim_id"])
    remote = str(args.get("remote") or os.environ.get("REVIEW_STUDIO_REMOTE") or "").strip()
    call = team_git.client()
    if name == "pause_worktree":
        return team_git.pause_worktree(call, root, args["project"], cid, remote)
    info = team_git.prepare(call, root, args["project"], cid, remote=remote)
    if name == "prepare_worktree":
        return info
    return team_git.submit(call, Path(info["worktree"]), args["project"], cid, args["title"], args["note"],
                           remote=remote, round_label=args.get("round_label", ""))


LOCAL_CREATE_REVIEW_TOOL: dict[str, Any] = {
    "name": "create_review",
    "description": "Upload a new review (or new round) to ReviewStudio with local media/attachment file paths, captions, questions, and git branch/PR metadata.",
    "inputSchema": {
        "type": "object",
        "required": ["project", "title", "dept"],
        "properties": {
            "project": {"type": "string", "description": "Game name or project slug."},
            **REVIEW_FIELDS,
            "dept": {"type": "string", "description": "Department id (design, engineering, art, audio, qa, etc.)."},
            "note": {**REVIEW_FIELDS["note"], "default": ""},
            "agent": {"type": "string", "default": ""},
            "work_order": {"type": "string", "default": ""},
            "thread_key": {"type": "string", "default": ""},
            "supersede_previous": {"type": "boolean", "default": False},
            "branch": {"type": "string", "default": ""},
            "pr_url": {"type": "string", "default": ""},
            "commit_sha": {"type": "string", "description": "Optional full commit ID for a media review on the checked-out branch."},
            "repo_dir": {"type": "string", "default": "", "description": "Optional local git repo path for auto-detecting branch/PR."},
            "files": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Local paths to primary media files (PNG, MP4, WAV, GLB, MD, TXT, etc.).",
            },
            "attachments": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Local paths to reference attachments.",
            },
            "captions": {"type": "object", "additionalProperties": {"type": "string"}},
            "subjects": {"type": "object", "additionalProperties": {"type": "string"}},
            "purpose": {"type": "string", "enum": ["direction", "delivery"],
                        "description": "Questions without a commit default to direction. Use delivery for a submitted revision."},
            "questions": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "q": {"type": "string"},
                        "options": {"type": "array", "items": {"type": "string"}},
                        "proposal": {"type": "integer"},
                    },
                },
            },
        },
    },
}


def _handle_local_create_review(hub: str, api_key: str, args: dict[str, Any]) -> dict[str, Any]:
    for req_field in ("project", "title", "dept"):
        if not str(args.get(req_field) or "").strip():
            raise ValueError(f"Missing required argument: {req_field}")
    upload_files: list[tuple[str, str, bytes, str]] = []
    for field_name, key in (("files", "files"), ("attachments", "attachments")):
        for raw_path in args.get(key) or []:
            p = Path(str(raw_path)).expanduser()
            if not p.is_file():
                raise FileNotFoundError(f"File not found: {p}")
            ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
            upload_files.append((field_name, p.name, p.read_bytes(), ctype))
    repo_dir = Path(str(args["repo_dir"])).expanduser() if args.get("repo_dir") else None
    auto_branch, auto_pr = _detect_branch_and_pr(repo_dir)
    meta = {
        "project": str(args["project"]).strip(),
        "title": str(args["title"]).strip(),
        "dept": str(args["dept"]).strip(),
        "note": args.get("note", ""),
        "agent": args.get("agent", ""),
        "work_order": args.get("work_order", ""),
        "thread_key": args.get("thread_key", ""),
        "round_label": args.get("round_label", ""),
        "supersede_previous": bool(args.get("supersede_previous", False)),
        "branch": args.get("branch") or auto_branch,
        "commit_sha": args.get("commit_sha", ""),
        "pr_url": args.get("pr_url") or auto_pr,
        "captions": args.get("captions") or {},
        "subjects": args.get("subjects") or {},
        "questions": args.get("questions") or [],
        "purpose": args.get("purpose"),
    }
    body, ctype_hdr = _encode_multipart({"metadata": json.dumps(meta)}, upload_files)
    req = urllib.request.Request(
        f"{hub}/api/reviews",
        data=body,
        headers=_headers(api_key, {"Content-Type": ctype_hdr}),
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _submit_result_files(hub, api_key, args):
    # Only explicit producer-supplied paths may be opened. Never follow paths in worker prose.
    meta = dict(args)
    paths = meta.pop("files")
    expected = {e.get("filename") for e in meta["result"]["evidence"] if e.get("filename")}
    if not isinstance(paths, list) or not 1 <= len(paths) <= 40:
        raise ValueError("Select up to 40 evidence files")
    files = []
    for path in paths:
        p = Path(path).expanduser()
        if p.name not in expected or not p.is_file():
            raise ValueError("Select a local file matching each declared evidence basename")
        expected.remove(p.name)
        files.append(("files", p.name, p.read_bytes(), "application/octet-stream"))
    body, content_type = _encode_multipart({"metadata": json.dumps(meta)}, files)
    project = urllib.parse.quote(meta["project"], safe="")
    req = urllib.request.Request(f"{hub}/api/projects/{project}/production/results", data=body,
                                  headers=_headers(api_key, {"Content-Type": content_type}), method="POST")
    with urllib.request.urlopen(req, timeout=120) as response:
        return json.load(response)


def _write_msg(msg: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(msg) + "\n")
    sys.stdout.flush()


def main() -> int:
    import argparse
    from producer_connection import HARNESSES, profile
    parser = argparse.ArgumentParser()
    parser.add_argument("--harness", choices=HARNESSES)
    parser.add_argument("--require-profile", action="store_true")
    options = parser.parse_args()
    if options.harness:
        os.environ["REVIEW_STUDIO_HARNESS"] = options.harness
    if options.require_profile:
        os.environ["REVIEW_STUDIO_REQUIRE_PROFILE"] = "1"
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            payload = json.loads(line)
        except Exception:
            _write_msg({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})
            continue
        if not isinstance(payload, dict):
            _write_msg({"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}})
            continue
        is_notification = "id" not in payload
        req_id = payload.get("id")
        method = str(payload.get("method") or "")
        params = payload.get("params") if isinstance(payload.get("params"), dict) else {}

        if is_notification or method.startswith("notifications/"):
            # JSON-RPC 2.0 notifications MUST NOT receive a response.
            continue
        if method == "initialize":
            _write_msg({
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "review-studio-local", "version": "1.19.0"},
                },
            })
            continue
        if method == "ping":
            _write_msg({"jsonrpc": "2.0", "id": req_id, "result": {}})
            continue
        arguments = params.get("arguments") or {}
        try:
            project = arguments.get("project") or ""
            if (os.getenv("REVIEW_STUDIO_SESSION") and project
                    and project != os.getenv("REVIEW_STUDIO_PROJECT")):
                raise ValueError("The managed session is limited to its paired game")
            saved = profile(project, discovery=method == "tools/list")
            if saved:
                hub, hub_key = saved["url"], saved["key"]
                if method == "tools/call" and params.get("name") in ("get_game_setup", "get_producer_brief"):
                    if arguments.setdefault("expected_key_id", saved["key_id"]) != saved["key_id"]:
                        raise ValueError("Expected key differs from the paired producer. Check Game Setup.")
            else:
                hub, hub_key = _load_config(project, discovery=method == "tools/list")
        except (OSError, ValueError, KeyError, AttributeError) as exc:
            _write_msg({"jsonrpc": "2.0", "id": req_id, "error": {"code": -32000, "message": str(exc)}})
            continue
        if not hub:
            _write_msg({
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32000, "message": "REVIEW_STUDIO_URL is not configured (set env or ~/.config/claude-gamedev-kit/hosts.env)"},
            })
            continue

        try:
            if method == "tools/list":
                remote = _post_remote_mcp(hub, hub_key, "tools/list", {}, req_id=req_id)
                if "error" in remote:
                    remote["id"] = req_id
                    _write_msg(remote)
                else:
                    tools = list((remote.get("result") or {}).get("tools") or [])
                    for entry in tools:
                        if entry["name"] == "submit_department_result":
                            entry["inputSchema"]["properties"]["files"] = {
                                "type": "array", "items": {"type": "string"}, "maxItems": 40,
                                "description": "Explicit local evidence paths with matching filenames. Omit for text only."}
                    tools.extend([LOCAL_CREATE_REVIEW_TOOL, *WORKTREE_TOOLS])
                    _write_msg({"jsonrpc": "2.0", "id": req_id, "result": {"tools": tools}})
            elif method == "tools/call":
                name = str(params.get("name") or "")
                args = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
                if name == "submit_department_result" and args.get("files") == []:
                    args.pop("files")
                upload = name == "submit_department_result" and "files" in args
                if upload or name in ("create_review", "prepare_worktree", "submit_worktree", "pause_worktree"):
                    if upload:
                        res = _submit_result_files(hub, hub_key, args)
                    elif name == "create_review":
                        res = _handle_local_create_review(hub, hub_key, args)
                    else:
                        res = local_worktree(name, args)
                    _write_msg({
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {
                            "content": [{"type": "text", "text": json.dumps(res, indent=2)}],
                            "structuredContent": res,
                            "isError": False,
                        },
                    })
                else:
                    if name in ("claim_work", "claim_next_work") and isinstance(params.get("arguments"), dict):
                        from send_review import checkout_agent
                        label = checkout_agent(args.get("agent_name") or "")
                        if label:
                            args["agent_name"] = label
                    remote = _post_remote_mcp(hub, hub_key, "tools/call", params, req_id=req_id)
                    remote["id"] = req_id
                    _write_msg(remote)
            else:
                _write_msg({"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}})
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", "replace")
            if method == "tools/call":
                _write_msg({
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": f"HTTP {exc.code}: {err_body}"}],
                        "isError": True,
                    },
                })
            else:
                _write_msg({
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32000, "message": f"HTTP {exc.code}: {err_body[:300]}"},
                })
        except Exception as exc:
            if method == "tools/call":
                _write_msg({
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": f"Error: {exc}"}],
                        "isError": True,
                    },
                })
            else:
                _write_msg({
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32000, "message": f"Error: {exc}"},
                })
    return 0


if __name__ == "__main__":
    sys.exit(main())
