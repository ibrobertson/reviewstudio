#!/usr/bin/env python3
"""Safely update a local ReviewStudio kit from the shared hub's /kit.tar.gz.

Updates every kit file you haven't edited (skills, agents, rules and tools),
then relinks skills and agents with tools/install.sh (install.ps1 on Windows)
so new ones appear. Files you edited are skipped and listed; --force
overwrites them after writing a .bak copy. Updates .kit-origin so
review_listener.py reports the new commit on its next poll. The listener runs
this too when you press Update kit on the review site.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import io
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tarfile
from urllib.request import Request, urlopen

KIT_PREFIX = "claude-gamedev-kit"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def parse_origin(text: str) -> dict:
    meta: dict[str, object] = {"source": "", "version": "", "commit": "", "copied": "", "files": {}}
    in_files = False
    files: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if in_files:
            parts = line.split("  ", 1)
            if len(parts) == 2 and len(parts[0]) == 64:
                files[parts[1].strip()] = parts[0].strip()
            continue
        if line == "files:":
            in_files = True
            continue
        if ":" in line:
            k, v = line.split(":", 1)
            k = k.strip()
            if k in ("source", "version", "commit", "copied"):
                meta[k] = v.strip()
    meta["files"] = files
    return meta


def format_origin(meta: dict) -> str:
    files: dict[str, str] = meta["files"]
    lines = [
        "# Written by ReviewStudio's /kit.tar.gz. Keep it: `init.sh --diff` uses it to tell",
        "# upstream changes from your own. Your copy is yours; nothing upstream overwrites it.",
        f"source: {meta['source']}",
        f"version: {meta['version']}",
        f"commit: {meta['commit']}",
        f"copied: {meta['copied']}",
        "files:",
    ]
    for rel in sorted(files):
        lines.append(f"{files[rel]}  {rel}")
    return "\n".join(lines) + "\n"


def resolve_hub_url(explicit: str, local_meta: dict) -> str:
    if explicit.strip():
        return explicit.strip().rstrip("/")
    env_url = (os.environ.get("REVIEW_STUDIO_URL") or os.environ.get("REVIEW_HUB_URL") or "").strip()
    if env_url:
        return env_url.rstrip("/")
    source = str(local_meta.get("source") or "")
    for suffix in ("/api/kit.tar.gz", "/kit.tar.gz"):
        if source.endswith(suffix):
            return source[: -len(suffix)].rstrip("/")
    hosts = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "claude-gamedev-kit/hosts.env"
    if hosts.is_file():
        file_urls: dict[str, str] = {}
        for raw in hosts.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if line.startswith("export "):
                line = line[7:].strip()
            for k in ("REVIEW_STUDIO_URL", "REVIEW_HUB_URL"):
                if line.startswith(f"{k}="):
                    val = line.split("=", 1)[1].strip().strip("'\"")
                    if val:
                        file_urls[k] = val.rstrip("/")
        if file_urls.get("REVIEW_STUDIO_URL"):
            return file_urls["REVIEW_STUDIO_URL"]
        if file_urls.get("REVIEW_HUB_URL"):
            return file_urls["REVIEW_HUB_URL"]
    return ""


def fetch_kit_archive(hub_url: str) -> tuple[dict, dict[str, tuple[bytes, int]]]:
    url = hub_url if hub_url.endswith("/kit.tar.gz") else f"{hub_url}/kit.tar.gz"
    req = Request(url, headers={"Accept": "application/gzip"})
    with urlopen(req, timeout=30) as resp:
        raw = resp.read()
    entries: dict[str, tuple[bytes, int]] = {}
    origin_meta: dict | None = None
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as tar:
        for member in tar.getmembers():
            if not member.isfile():
                continue
            p = PurePosixPath(member.name)
            if p.is_absolute() or ".." in p.parts or not p.parts or p.parts[0] != KIT_PREFIX:
                raise ValueError(f"Unsafe path in kit archive: {member.name}")
            rel = PurePosixPath(*p.parts[1:]).as_posix()
            if not rel:
                continue
            fobj = tar.extractfile(member)
            if fobj is None:
                continue
            data = fobj.read()
            if rel == ".kit-origin":
                origin_meta = parse_origin(data.decode("utf-8", errors="replace"))
            else:
                entries[rel] = (data, member.mode & 0o777)
    if origin_meta is None:
        raise ValueError("Downloaded kit archive is missing .kit-origin")
    return origin_meta, entries


def update_kit(kit_dir: Path, hub_url: str, *, tools_only: bool = False, check_only: bool = False,
               force: bool = False, all_safe: bool = True) -> dict:
    """Update the kit in kit_dir. all_safe is kept for old callers; tools_only=True restores the
    old behaviour of touching only tools/ and TEAM.md."""
    origin_path = kit_dir / ".kit-origin"
    local_meta = parse_origin(origin_path.read_text(encoding="utf-8")) if origin_path.is_file() else {
        "source": "", "version": "", "commit": "", "copied": "", "files": {}
    }
    url = resolve_hub_url(hub_url, local_meta)
    if not url:
        raise ValueError("Set REVIEW_STUDIO_URL or pass --url https://your-studio")

    remote_meta, remote_entries = fetch_kit_archive(url)
    local_hashes: dict[str, str] = dict(local_meta.get("files") or {})
    target_rels = sorted(
        rel for rel in remote_entries
        if not tools_only or rel.startswith("tools/") or rel == "TEAM.md"
    )

    updated: list[str] = []
    unchanged: list[str] = []
    skipped_modified: list[str] = []
    backed_up: list[str] = []

    for rel in target_rels:
        remote_bytes, mode = remote_entries[rel]
        remote_hash = sha256_bytes(remote_bytes)
        dest = kit_dir / rel
        if dest.is_file():
            cur_hash = sha256_bytes(dest.read_bytes())
            if cur_hash == remote_hash:
                unchanged.append(rel)
                local_hashes[rel] = remote_hash
                continue
            recorded = local_hashes.get(rel, "")
            # Modified locally if we had a recorded upstream hash and disk no longer matches it.
            if recorded and cur_hash != recorded and not force:
                skipped_modified.append(rel)
                continue
        if not check_only:
            dest.parent.mkdir(parents=True, exist_ok=True)
            # Keep a copy of anything we can't prove came from upstream unchanged.
            if dest.is_file() and (force or not local_hashes.get(rel)):
                shutil.copy2(dest, dest.with_name(dest.name + ".bak"))
                backed_up.append(rel)
            dest.write_bytes(remote_bytes)
            if os.name == "posix" and (mode & 0o111):
                dest.chmod(mode | 0o755)
            local_hashes[rel] = remote_hash
        updated.append(rel)

    if not check_only:
        new_meta = {
            "source": remote_meta.get("source") or f"{url}/kit.tar.gz",
            "version": remote_meta.get("version") or local_meta.get("version") or "",
            "commit": remote_meta.get("commit") or local_meta.get("commit") or "",
            "copied": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "files": local_hashes,
        }
        origin_path.write_text(format_origin(new_meta), encoding="utf-8")

    return {
        "local_commit": str(local_meta.get("commit") or "")[:12],
        "server_commit": str(remote_meta.get("commit") or "")[:12],
        "server_commit_full": str(remote_meta.get("commit") or ""),
        "server_version": str(remote_meta.get("version") or ""),
        "check_only": check_only,
        "updated": updated,
        "unchanged_count": len(unchanged),
        "skipped_modified": skipped_modified,
        "backed_up": backed_up,
    }


def needs_install(result: dict) -> bool:
    return any(rel.startswith(("skills/", "agents/")) for rel in result.get("updated", []))


def run_install(kit_dir: Path, timeout: int = 120) -> tuple[bool, str]:
    """Relink skills and agents. Returns (ok, last lines of output)."""
    if os.name == "nt":
        script = kit_dir / "tools" / "install.ps1"
        cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)]
    else:
        script = kit_dir / "tools" / "install.sh"
        cmd = ["bash", str(script)]
    if not script.is_file():
        return False, f"{script.name} not found"
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"{type(exc).__name__}: {exc}"
    tail = "\n".join((proc.stdout + proc.stderr).strip().splitlines()[-15:])
    return proc.returncode == 0, tail


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--url", default="", help="ReviewStudio base URL (defaults to REVIEW_STUDIO_URL or .kit-origin).")
    ap.add_argument("--kit-dir", type=Path, default=Path(__file__).resolve().parent.parent,
                    help="Local kit folder to update (defaults to parent of tools/).")
    ap.add_argument("--tools-only", action="store_true", help="Update only tools/ and TEAM.md (the old default).")
    ap.add_argument("--all-safe", action="store_true", help=argparse.SUPPRESS)  # now the default; kept for old commands
    ap.add_argument("--no-install", action="store_true", help="Don't relink skills and agents afterwards.")
    ap.add_argument("--check", action="store_true", help="Dry run: show what would update without writing files.")
    ap.add_argument("--force", action="store_true", help="Overwrite locally modified files (writes .bak first).")
    args = ap.parse_args(argv)
    try:
        res = update_kit(args.kit_dir.resolve(), args.url, tools_only=args.tools_only,
                         check_only=args.check, force=args.force)
    except Exception as exc:
        print(f"Update failed: {exc}", file=sys.stderr)
        return 1

    action = "Would update" if args.check else "Updated"
    print(f"Kit commit: {res['local_commit'] or 'unknown'} -> {res['server_commit'] or 'unknown'} ({res['server_version']})")
    if res["updated"]:
        print(f"{action} {len(res['updated'])} file(s):")
        for rel in res["updated"]:
            print(f"  - {rel}")
    else:
        print("All checked kit files are already up to date.")
    if res["skipped_modified"]:
        print(f"Skipped {len(res['skipped_modified'])} locally modified file(s) (pass --force to overwrite with .bak):")
        for rel in res["skipped_modified"]:
            print(f"  ! {rel}")
    if res.get("backed_up"):
        print(f"Kept a .bak copy of {len(res['backed_up'])} file(s) that weren't recorded as upstream copies.")
    if not args.check and needs_install(res) and not args.no_install:
        ok, tail = run_install(args.kit_dir.resolve())
        print("Relinked skills and agents." if ok else "Relinking skills and agents failed; run tools/install.sh (or install.ps1) by hand:")
        if not ok and tail:
            print(tail)
    if not args.check and res["updated"]:
        print("Restart any running review_listener.py process to use the updated tools "
              "(the Update kit button on the review site does both for you).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
