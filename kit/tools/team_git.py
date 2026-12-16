"""ReviewStudio Git operations. Run inside a game clone, with a separate key per agent."""
from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path


def git(root, *args, raw=False):
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True)
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout).decode(errors="replace").strip() or f"git {args[0]} failed")
    return result.stdout if raw else result.stdout.decode().strip()


def has(root, ref):
    return subprocess.run(["git", "-C", str(root), "show-ref", "--verify", "--quiet", ref]).returncode == 0


def validate_branch(root, branch, base):
    if not branch or branch in (base, "HEAD", "main", "master") or branch.startswith("-"):
        raise ValueError("Use an isolated work branch")
    git(root, "check-ref-format", "refs/heads/" + branch)


def my_claim(call, project, cid):
    offset = 0
    while True:
        page = call("get_my_work", project=project, offset=offset)
        for row in page["claims"]:
            if row["id"] == cid:
                return row
        offset += len(page["claims"])
        if not page["claims"] or offset >= page["total"]:
            raise ValueError("Checkout is closed or assigned to another agent")


def prepare(call, root, project, cid, base="main"):
    row = my_claim(call, project, cid)
    branch = row["branch"] or f"studio/claim-{cid}"
    validate_branch(root, branch, base)
    primary = Path(git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")).parent
    path = primary.with_name(f"{primary.name}-claim-{cid}")
    # A recovered lease has a new ID but may still have the original linked worktree.
    for entry in git(root, "worktree", "list", "--porcelain", "-z", raw=True).decode().split("\0\0"):
        lines = entry.split("\0")
        if f"branch refs/heads/{branch}" in lines:
            candidate = Path(lines[0].removeprefix("worktree "))
            if candidate.parent == primary.parent and candidate.name.startswith(primary.name + "-claim-"):
                path = candidate
            break
    if path.exists():
        if (path.is_symlink() or not (path / ".git").is_file()
                or git(path, "rev-parse", "--path-format=absolute", "--git-common-dir") !=
                   git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")
                or git(path, "branch", "--show-current") != branch):
            raise ValueError(f"Existing directory does not match this checkout: {path}")
    elif has(root, "refs/heads/" + branch):
        git(root, "worktree", "add", str(path), branch)
    else:
        origin = "refs/remotes/origin/" + branch
        start = origin if has(root, origin) else "refs/heads/" + base
        git(root, "worktree", "add", "-b", branch, str(path), start)
    call("heartbeat_claim", claim_id=cid, branch=branch)
    return {"worktree": str(path), "branch": branch, "claim_id": cid, "paths": row["paths"]}


def clean(root):
    if git(root, "status", "--porcelain"):
        raise ValueError("Commit or set aside local changes first")


def check_paths(root, base, sha, paths):
    names = git(root, "diff", "--no-renames", "--name-only", "-z", base + "..." + sha, raw=True)
    outside = [name for name in names.decode().split("\0") if name and
               not any(name == p or name.startswith(p + "/") for p in paths)]
    if outside:
        raise ValueError("Unreserved changes: " + ", ".join(outside[:10]))


def submit(call, root, project, cid, title, note, base="main", dept=""):
    row = my_claim(call, project, cid)
    validate_branch(root, row["branch"], base)
    if git(root, "branch", "--show-current") != row["branch"]:
        raise ValueError("Submit from the assigned branch")
    clean(root)
    sha = git(root, "rev-parse", "HEAD")
    check_paths(root, "refs/heads/" + base, sha, row["paths"])
    return call("submit_for_review", project=project, claim_id=cid, title=title, note=note,
                commit_sha=sha, dept=dept)


def merge_next(call, root, project, base="main"):
    if git(root, "branch", "--show-current") != base:
        raise ValueError(f"Run integration from the {base} worktree")
    clean(root)
    reservation = call("begin_merge", project=project)
    item = reservation["item"]
    if not item:
        return {"merged": False, "reason": "empty queue"}
    merged = False
    try:
        branch, sha = item["branch"], item["commit_sha"]
        validate_branch(root, branch, base)
        # Already integrated after a lost acknowledgement or producer crash.
        if git(root, "merge-base", "HEAD", sha) != sha:
            ref = "refs/heads/" + branch
            if not has(root, ref):
                ref = "refs/remotes/origin/" + branch
            if git(root, "rev-parse", "--verify", ref) != sha:
                raise ValueError("Branch tip changed since approval. Submit a new round.")
            check_paths(root, "HEAD", sha, json.loads(item["paths_json"]))
            git(root, "merge-tree", "--write-tree", "HEAD", sha)
            git(root, "merge", "--no-ff", "--no-edit", "-m", f"Integrate ReviewStudio checkout #{item['claim_id']}", sha)
        merged = True
    finally:
        result = call("finish_merge", project=project, attempt=reservation["attempt"], merged=merged)
    return {**result, "head": git(root, "rev-parse", "HEAD")}


def client():
    from review_hub_mcp import _load_config, _post_remote_mcp
    hub, key = _load_config()
    if not hub or not key:
        raise ValueError("Configure REVIEW_HUB_URL and REVIEW_HUB_API_KEY")

    def call(name, **args):
        response = _post_remote_mcp(hub, key, "tools/call", {"name": name, "arguments": args})
        if "error" in response:
            raise RuntimeError(response["error"]["message"])
        result = response["result"]
        if result["isError"]:
            raise RuntimeError(result["content"][0]["text"])
        return result["structuredContent"]
    return call


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True)
    parser.add_argument("--base", default="main")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("prepare").add_argument("claim", type=int)
    review = sub.add_parser("submit")
    review.add_argument("claim", type=int)
    review.add_argument("--title", required=True)
    review.add_argument("--note", required=True)
    review.add_argument("--dept", default="")
    sub.add_parser("merge-next")
    args = parser.parse_args()
    try:
        common = (client(), Path.cwd(), args.project)
        if args.action == "prepare":
            output = prepare(*common, args.claim, args.base)
        elif args.action == "submit":
            output = submit(*common, args.claim, args.title, args.note, args.base, args.dept)
        else:
            output = merge_next(*common, args.base)
        print(json.dumps(output, indent=2))
    except (ValueError, RuntimeError, OSError) as exc:
        parser.exit(1, str(exc) + "\n")
