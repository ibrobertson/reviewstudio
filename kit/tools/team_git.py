"""ReviewStudio Git operations. Run inside a game clone, with a separate key per agent."""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
from pathlib import Path


def git(root, *args, raw=False):
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True)
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout).decode(errors="replace").strip() or f"git {args[0]} failed")
    return result.stdout if raw else result.stdout.decode().strip()


def has(root, ref):
    return subprocess.run(["git", "-C", str(root), "show-ref", "--verify", "--quiet", ref]).returncode == 0


def has_commit(root, sha):
    return subprocess.run(["git", "-C", str(root), "cat-file", "-e", sha + "^{commit}"],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def is_ancestor(root, anc, desc):
    return subprocess.run(["git", "-C", str(root), "merge-base", "--is-ancestor", anc, desc],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def validate_remote(root, remote):
    remote = (remote or "").strip()
    if not remote:
        return ""
    if remote.startswith("-") or any(c.isspace() for c in remote):
        raise ValueError(f"Invalid Git remote name: {remote}")
    try:
        git(root, "remote", "get-url", "--", remote)
    except RuntimeError as exc:
        raise ValueError(f"Git remote {remote!r} is not configured in {root}") from exc
    return remote


def fetch_ref(root, remote, branch, required=True):
    refspec = f"refs/heads/{branch}:refs/remotes/{remote}/{branch}"
    if required:
        git(root, "fetch", "--", remote, refspec)
        return True
    probe = subprocess.run(
        ["git", "-C", str(root), "ls-remote", "--exit-code", "--heads", "--", remote, f"refs/heads/{branch}"],
        capture_output=True,
    )
    if probe.returncode == 2:
        return False
    if probe.returncode != 0:
        raise RuntimeError((probe.stderr or probe.stdout).decode(errors="replace").strip() or f"git ls-remote {remote} failed")
    git(root, "fetch", "--", remote, refspec)
    return True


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


def prepare(call, root, project, cid, base="main", remote=""):
    remote = validate_remote(root, remote)
    row = my_claim(call, project, cid)
    branch = row["branch"] or f"studio/claim-{cid}"
    validate_branch(root, branch, base)
    expected = row.get("restore_revision")
    if expected and not remote:
        raise ValueError("A returned worktree requires a configured Git remote")
    if row.get("pool_managed") and not row["branch"]:
        call("heartbeat_claim", claim_id=cid, branch=branch)
    remote_branch_ref = f"refs/remotes/{remote}/{branch}" if remote else "refs/remotes/origin/" + branch
    remote_base_ref = f"refs/remotes/{remote}/{base}" if remote else ""
    if remote:
        fetch_ref(root, remote, base, required=True)
        fetch_ref(root, remote, branch, required=bool(expected))
    if expected and git(root, "rev-parse", remote_branch_ref) != expected:
        raise ValueError("Remote revision changed. Preserve the checkout for recovery.")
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
        if remote and has(root, remote_branch_ref):
            local_sha = git(path, "rev-parse", "HEAD")
            remote_sha = git(path, "rev-parse", remote_branch_ref)
            if local_sha != remote_sha:
                if is_ancestor(path, local_sha, remote_sha):
                    clean(path)
                    git(path, "merge", "--ff-only", remote_branch_ref)
                elif not is_ancestor(path, remote_sha, local_sha):
                    raise ValueError(f"Branch {branch} diverged from {remote}/{branch}. Reconcile before resuming.")
    elif has(root, "refs/heads/" + branch):
        if remote and has(root, remote_branch_ref):
            local_sha = git(root, "rev-parse", "refs/heads/" + branch)
            remote_sha = git(root, "rev-parse", remote_branch_ref)
            if local_sha != remote_sha:
                if is_ancestor(root, local_sha, remote_sha):
                    git(root, "branch", "-f", branch, remote_branch_ref)
                elif not is_ancestor(root, remote_sha, local_sha):
                    raise ValueError(f"Branch {branch} diverged from {remote}/{branch}. Reconcile before resuming.")
        git(root, "worktree", "add", str(path), branch)
    else:
        if has(root, remote_branch_ref):
            start = remote_branch_ref
        elif remote and has(root, remote_base_ref):
            start = remote_base_ref
        else:
            start = "refs/heads/" + base
        git(root, "worktree", "add", "-b", branch, str(path), start)
    if expected:
        clean(path)
        if git(path, "rev-parse", "HEAD") != expected:
            raise ValueError("Local revision differs from the return checkpoint")
    call("heartbeat_claim", claim_id=cid, branch=branch)
    if row.get("pool_managed"):
        report_location(call, project, row, path, branch, remote)
    out = {"worktree": str(path), "branch": branch, "claim_id": cid, "paths": row["paths"]}
    if remote:
        out["remote"] = remote
    return out


def report_location(call, project, row, path, branch, remote, stopped=False, *, recovery=None):
    from producer_connection import computer
    if git(path, "branch", "--show-current") != branch:
        raise ValueError("Checkout branch changed")
    head = git(path, "rev-parse", "HEAD")
    verified = False
    if remote:
        match = subprocess.run(["git", "-C", str(path), "ls-remote", "--heads", "--", remote,
                                "refs/heads/" + branch], capture_output=True, text=True, timeout=15)
        verified = match.returncode == 0 and match.stdout.strip() == head + "\trefs/heads/" + branch
    dirty = bool(git(path, "status", "--porcelain", "--untracked-files=all"))
    if git(path, "rev-parse", "HEAD") != head or git(path, "branch", "--show-current") != branch:
        raise ValueError("Worktree changed during inspection")
    return call("record_checkout_location", project=project, claim_id=row["id"],
                assignment_version=row["assignment_version"], machine=computer(), worktree=str(path.resolve()),
                branch=branch, revision=head, dirty=dirty, remote_verified=verified, stopped=stopped,
                **(dict(recover_run_id=recovery[0], recover_version=recovery[1]) if recovery else {}))


def pause_worktree(call, root, project, cid, remote):
    row = my_claim(call, project, cid)
    branch = row["branch"]
    validate_branch(root, branch, "main")
    for entry in git(root, "worktree", "list", "--porcelain", "-z", raw=True).decode().split("\0\0"):
        lines = entry.split("\0")
        if f"branch refs/heads/{branch}" in lines:
            path = Path(lines[0].removeprefix("worktree "))
            return report_location(call, project, row, path, branch, validate_remote(root, remote), stopped=True)
    raise ValueError("Original worktree unavailable. Keep the reservation for recovery.")


def clean(root):
    if git(root, "status", "--porcelain"):
        raise ValueError("Commit or set aside local changes first")


def check_paths(root, base, sha, paths):
    names = git(root, "diff", "--no-renames", "--name-only", "-z", base + "..." + sha, raw=True)
    outside = [name for name in names.decode().split("\0") if name and
               not any(name == p or name.startswith(p + "/") for p in paths)]
    if outside:
        raise ValueError("Unreserved changes: " + ", ".join(outside[:10]))


def build_diff(root, base_ref, sha, max_chars=60000):
    stat_raw = git(root, "diff", "--stat", "--no-color", base_ref + "..." + sha, raw=True)
    diff_stat = stat_raw.decode("utf-8", errors="replace").strip()[:4000]
    patch_raw = git(root, "diff", "--no-color", "--unified=3", base_ref + "..." + sha, raw=True)
    diff_text = patch_raw.decode("utf-8", errors="replace").rstrip()
    if len(diff_text) > max_chars:
        diff_text = diff_text[:max_chars].rstrip() + "\n... [diff truncated — view full commit in Git]"
    return diff_stat, diff_text


def submit(call, root, project, cid, title, note, base="main", dept="", remote="", round_label="", *, guard=None, upload=None):
    remote = validate_remote(root, remote)
    row = my_claim(call, project, cid)
    validate_branch(root, row["branch"], base)
    if git(root, "branch", "--show-current") != row["branch"]:
        raise ValueError("Submit from the assigned branch")
    clean(root)
    sha = git(root, "rev-parse", "HEAD")
    if remote:
        fetch_ref(root, remote, base, required=True)
        base_ref = f"refs/remotes/{remote}/{base}"
    else:
        base_ref = "refs/heads/" + base
    check_paths(root, base_ref, sha, row["paths"])
    if row.get("work_order"):
        package = call("get_assignment", project=project, claim_id=cid)
        gate = package.get("workflow", {}).get("review", {})
        if gate and gate["state"] != "unmanaged":
            if gate["state"] != "ready":
                raise ValueError("Delivery is not ready. " + " ".join(gate["reasons"]))
            if gate["revision"] != sha or title != package["order"]["title"]:
                raise ValueError("Use the cleared commit and the exact work order title before pushing")
    diff_stat, diff_text = build_diff(root, base_ref, sha)
    if guard:
        guard()
    if remote:
        git(root, "push", "--", remote, f"refs/heads/{row['branch']}:refs/heads/{row['branch']}")
    fields = dict(project=project, claim_id=cid, title=title, note=note, commit_sha=sha,
                  dept=dept, diff_stat=diff_stat, diff_text=diff_text)
    if round_label:
        fields["round_label"] = round_label
    if guard:
        guard()
    if upload:
        return upload(branch=row["branch"], **fields)
    return call("submit_for_review", **fields)


def merge_next(call, root, project, base="main", remote="", prune=False):
    remote = validate_remote(root, remote)
    if git(root, "branch", "--show-current") != base:
        raise ValueError(f"Run integration from the {base} worktree")
    clean(root)
    if remote:
        fetch_ref(root, remote, base, required=True)
        remote_base_ref = f"refs/remotes/{remote}/{base}"
        local_head = git(root, "rev-parse", "HEAD")
        remote_head = git(root, "rev-parse", remote_base_ref)
        if local_head != remote_head:
            if is_ancestor(root, local_head, remote_head):
                git(root, "merge", "--ff-only", remote_base_ref)
            elif not is_ancestor(root, remote_head, local_head):
                raise ValueError(f"Local {base} diverged from {remote}/{base}. Sync before merging.")
    reservation = call("begin_merge", project=project)
    item = reservation["item"]
    if not item:
        return {"merged": False, "reason": "empty queue"}
    merged = False
    branch = item["branch"]
    orig_head = git(root, "rev-parse", "HEAD")
    try:
        sha = item["commit_sha"]
        validate_branch(root, branch, base)
        if remote:
            fetch_ref(root, remote, branch, required=False)
        # Already integrated after a lost acknowledgement or producer crash.
        if has_commit(root, sha) and is_ancestor(root, sha, "HEAD"):
            if remote:
                git(root, "push", "--", remote, f"refs/heads/{base}:refs/heads/{base}")
        else:
            if remote:
                ref = f"refs/remotes/{remote}/{branch}"
                if not has(root, ref):
                    ref = "refs/heads/" + branch
            else:
                ref = "refs/heads/" + branch
                if not has(root, ref):
                    ref = "refs/remotes/origin/" + branch
            if not has(root, ref):
                where = f" locally or on {remote}" if remote else " locally"
                raise ValueError(f"Branch {branch} was not found{where}. Push or fetch it first.")
            if git(root, "rev-parse", "--verify", ref) != sha:
                raise ValueError("Branch tip changed since approval. Submit a new round.")
            check_paths(root, "HEAD", sha, json.loads(item["paths_json"]))
            git(root, "merge-tree", "--write-tree", "HEAD", sha)
            git(root, "merge", "--no-ff", "--no-edit", "-m", f"Integrate ReviewStudio checkout #{item['claim_id']}", sha)
            if remote:
                try:
                    git(root, "push", "--", remote, f"refs/heads/{base}:refs/heads/{base}")
                except Exception:
                    git(root, "reset", "--hard", orig_head)
                    raise
        merged = True
    finally:
        result = call("finish_merge", project=project, attempt=reservation["attempt"], merged=merged)
    out = {**result, "head": git(root, "rev-parse", "HEAD")}
    if merged:
        from queue_audit import after_event
        after_event(root)
    if merged and prune and remote and branch.startswith("studio/claim-"):
        pruned = subprocess.run(
            ["git", "-C", str(root), "push", "--", remote, f":refs/heads/{branch}"],
            capture_output=True,
        )
        out["pruned_remote"] = pruned.returncode == 0
    return out


def _claim_states(call, project):
    states = {}
    offset = 0
    while True:
        page = call("get_team_activity", project=project, limit=200, offset=offset)
        rows = page.get("claims") or []
        for row in rows:
            states[int(row["id"])] = row["state"]
        offset += len(rows)
        if not rows or offset >= page.get("total", 0):
            break
    return states


def cleanup(call, root, project, base="main", dry_run=False, force=False):
    states = _claim_states(call, project)
    primary = Path(git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")).parent
    wt_re = re.compile(r"^" + re.escape(primary.name) + r"-claim-(\d+)$")
    br_re = re.compile(r"^studio/claim-(\d+)$")
    closed_states = {"completed", "released", "expired"}

    base_ref = "refs/heads/" + base
    remote_base = "refs/remotes/origin/" + base
    compare_refs = [ref for ref in (base_ref, remote_base) if has(root, ref)]

    removed_worktrees = []
    removed_branches = []
    skipped = []
    checked_out_branches = set()

    for entry in git(root, "worktree", "list", "--porcelain", "-z", raw=True).decode().split("\0\0"):
        lines = [line for line in entry.split("\0") if line]
        if not lines or not lines[0].startswith("worktree "):
            continue
        wt_path = Path(lines[0].removeprefix("worktree "))
        wt_branch = ""
        for line in lines[1:]:
            if line.startswith("branch refs/heads/"):
                wt_branch = line.removeprefix("branch refs/heads/")
                break
        if wt_path == primary:
            if wt_branch:
                checked_out_branches.add(wt_branch)
            continue
        match = wt_re.match(wt_path.name) if wt_path.parent == primary.parent else None
        if not match:
            if wt_branch:
                checked_out_branches.add(wt_branch)
            continue
        cid = int(match.group(1))
        state = states.get(cid)
        if state not in closed_states:
            if wt_branch:
                checked_out_branches.add(wt_branch)
            continue
        if wt_path.is_dir() and git(wt_path, "status", "--porcelain"):
            skipped.append({"path": str(wt_path), "claim_id": cid, "reason": "dirty worktree"})
            if wt_branch:
                checked_out_branches.add(wt_branch)
            continue
        is_merged = bool(wt_branch and has(root, "refs/heads/" + wt_branch)
                         and any(is_ancestor(root, "refs/heads/" + wt_branch, ref) for ref in compare_refs))
        if state != "completed" and not is_merged and not force:
            skipped.append({"path": str(wt_path), "claim_id": cid, "reason": "unmerged commits (pass --force to remove)"})
            if wt_branch:
                checked_out_branches.add(wt_branch)
            continue
        if not dry_run:
            git(root, "worktree", "remove", str(wt_path))
        removed_worktrees.append(str(wt_path))

    for branch in git(root, "for-each-ref", "--format=%(refname:short)", "refs/heads/studio/claim-*").splitlines():
        m = br_re.match(branch)
        if not m or branch in checked_out_branches:
            continue
        cid = int(m.group(1))
        state = states.get(cid)
        if state not in closed_states:
            continue
        is_merged = any(is_ancestor(root, "refs/heads/" + branch, ref) for ref in compare_refs)
        if not is_merged and not force:
            skipped.append({"branch": branch, "claim_id": cid, "reason": "unmerged branch (pass --force to delete)"})
            continue
        if not dry_run:
            git(root, "branch", "-d" if is_merged else "-D", branch)
        removed_branches.append(branch)

    return {
        "removed_worktrees": removed_worktrees,
        "removed_branches": removed_branches,
        "skipped": skipped,
        "dry_run": dry_run,
    }


def client(connection=None):
    from reviewstudio_mcp import _load_config, _post_remote_mcp
    def call(name, **args):
        hub, key = connection or _load_config(args.get("project", ""))
        if not hub or not key:
            raise ValueError("Configure REVIEW_STUDIO_URL and REVIEW_STUDIO_API_KEY")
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
    parser.add_argument("--remote", default=os.environ.get("REVIEW_STUDIO_REMOTE", ""),
                        help="Optional Git remote (e.g. origin) to fetch before prepare/merge and push on submit/merge.")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("prepare").add_argument("claim", type=int)
    review = sub.add_parser("submit")
    review.add_argument("claim", type=int)
    review.add_argument("--title", required=True, help="Exact work order title without the WO number for every round")
    review.add_argument("--round", dest="round_label", default="", help="Review iteration, e.g. Round 2")
    review.add_argument("--note", required=True, help="What changed and what to evaluate")
    review.add_argument("--dept", default="")
    merge = sub.add_parser("merge-next")
    merge.add_argument("--prune", action="store_true",
                       help="When --remote is set, delete the merged remote studio/claim-* branch after pushing base.")
    clean_cmd = sub.add_parser("cleanup")
    clean_cmd.add_argument("--dry-run", action="store_true", help="List closed worktrees and branches without deleting.")
    clean_cmd.add_argument("--force", action="store_true", help="Also remove clean worktrees/branches with unmerged commits.")
    args = parser.parse_args()
    try:
        common = (client(), Path.cwd(), args.project)
        if args.action == "prepare":
            output = prepare(*common, args.claim, args.base, args.remote)
        elif args.action == "submit":
            output = submit(*common, args.claim, args.title, args.note, args.base, args.dept, args.remote,
                            round_label=args.round_label)
        elif args.action == "merge-next":
            output = merge_next(*common, args.base, args.remote, prune=args.prune)
        else:
            output = cleanup(*common, args.base, dry_run=args.dry_run, force=args.force)
        print(json.dumps(output, indent=2))
    except (ValueError, RuntimeError, OSError) as exc:
        parser.exit(1, str(exc) + "\n")
