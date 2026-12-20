#!/usr/bin/env python3
"""Safely update local ReviewStudio kit tools from the shared hub's /kit.tar.gz.

Never overwrites locally edited files unless --force is passed (and writes a
.bak copy first). Updates .kit-origin so review_listener.py reports the new
commit on its next poll.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import io
import os
from pathlib import Path, PurePosixPath
import shutil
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


def update_kit(kit_dir: Path, hub_url: str, *, all_safe: bool = False, check_only: bool = False, force: bool = False) -> dict:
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
        if all_safe or rel.startswith("tools/") or rel == "TEAM.md"
    )

    updated: list[str] = []
    unchanged: list[str] = []
    skipped_modified: list[str] = []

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
            if force and dest.is_file():
                shutil.copy2(dest, dest.with_name(dest.name + ".bak"))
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
        "server_version": str(remote_meta.get("version") or ""),
        "check_only": check_only,
        "updated": updated,
        "unchanged_count": len(unchanged),
        "skipped_modified": skipped_modified,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--url", default="", help="ReviewStudio base URL (defaults to REVIEW_STUDIO_URL or .kit-origin).")
    ap.add_argument("--kit-dir", type=Path, default=Path(__file__).resolve().parent.parent,
                    help="Local kit folder to update (defaults to parent of tools/).")
    ap.add_argument("--all-safe", action="store_true", help="Update all unmodified kit files, not just tools/ and TEAM.md.")
    ap.add_argument("--check", action="store_true", help="Dry run: show what would update without writing files.")
    ap.add_argument("--force", action="store_true", help="Overwrite locally modified files (writes .bak first).")
    args = ap.parse_args(argv)
    try:
        res = update_kit(args.kit_dir.resolve(), args.url, all_safe=args.all_safe,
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
    if not args.check and res["updated"]:
        print("Restart any running review_listener.py process to use the updated tools.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
