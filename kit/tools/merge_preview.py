#!/usr/bin/env python3
"""merge_preview: what merging the open branches into main would do, before anyone merges.

    python merge_preview.py --repo <game repo> [--base main] [BRANCH ...]
    python merge_preview.py --repo . --together wo-101 wo-097     # in this order
    python merge_preview.py --repo . --test wo-101                # and run the tests on the result

Branches: the ones named, else every branch checked out in a worktree of the
repo (`git worktree list`), except the base. Branches with no commits the
base lacks are listed as "nothing to merge" and left out of the rest.
Nothing is merged, checked out or changed in any worktree: the merges are
done with `git merge-tree --write-tree` (git 2.38+), which only writes
objects.

For every branch it prints one line on merging it into the base (clean, or
the conflicted files), then one line for every pair of branches that conflict
with each other (`--no-pairs` to skip): two branches that each merge cleanly
can still collide once one of them is in. A pair is checked by merging the
first into the base and the second on top; files that conflict only because
either branch already conflicts with the base are left out (that is the
branch's own conflict, already listed).

`--together`: merges the branches one after another, in the order given (or
worktree order), and says where the first conflict is: the order the
producer will merge them in.

TODO markers: every `TODO(WO-NNN)` in the base's tree, and in a branch's
tree but not the base's, that names a work order whose branch is in this
preview (a branch named `wo-NNN` or `wo-NNN-...`) is listed: code waiting
for that branch to land, to resolve when it merges.

`--test`: builds the merge result (each clean branch on its own; with
`--together`, the whole stack once) as a commit nobody's branch points at,
checks it out in a temporary worktree under the system temp folder, runs
the test command there (default `<kit>/tools/remote_godot.sh test
res://test/run_tests.gd`, `--test-cmd` to change; GODOT_TEST_TIMEOUT is 900
unless set, since the whole suite outlasts the 300 s default), prints its
FAIL lines and last `TESTS:` verdict line (a run with no `TESTS:` line, or
`--test` with nothing clean to test, fails; on timeout the command's whole
process group is killed), and removes the worktree. The merge
commits it makes belong to no branch (git's gc drops them).

Lines start `MERGE-PREVIEW`. Verdict, last line: MERGE-PREVIEW: PASS (...) or
FAIL (conflicts or a failed test run). TODO markers are listed, not failed.
Exit 0 / 1, 2 on a git or argument error (MERGE-PREVIEW: UNVERIFIED).
Standard library only.
"""
from __future__ import annotations

import argparse
import itertools
import os
import re
import shlex
import signal
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

KIT_TOOLS = Path(__file__).resolve().parent
DEFAULT_TEST_CMD = f"{shlex.quote(str(KIT_TOOLS / 'remote_godot.sh'))} test res://test/run_tests.gd"
TODO_RE = re.compile(r"TODO\((WO-\d+)\)", re.IGNORECASE)
BRANCH_WO_RE = re.compile(r"^(?:.*/)?wo-?(\d+)(?:[-_].*)?$", re.IGNORECASE)
TESTS_RE = re.compile(r"^TESTS: [A-Z-]+\b")
# PASS-FILTERED (the runner's --only) counts: the command was chosen by the caller.
TESTS_PASS_RE = re.compile(r"^TESTS: PASS(-FILTERED)?\b")


class GitError(Exception):
    pass


def git(repo: Path, *args: str, ok: tuple[int, ...] = (0,)) -> subprocess.CompletedProcess:
    p = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if p.returncode not in ok:
        raise GitError(f"git {' '.join(args)}: {(p.stderr or p.stdout).strip()[:300]}")
    return p


@dataclass
class Merge:
    clean: bool
    tree: str
    conflicts: list[str] = field(default_factory=list)


def merge_tree(repo: Path, ours: str, theirs: str) -> Merge:
    """git merge-tree --write-tree --name-only: exit 0 clean, 1 conflicts."""
    p = git(repo, "merge-tree", "--write-tree", "--name-only", "--no-messages", ours, theirs, ok=(0, 1))
    lines = p.stdout.splitlines()
    if not lines:
        raise GitError(f"git merge-tree {ours} {theirs}: no output")
    tree = lines[0].strip()
    conflicts: list[str] = []
    for ln in lines[1:]:
        if not ln.strip():
            break
        if ln not in conflicts:
            conflicts.append(ln)
    return Merge(p.returncode == 0, tree, conflicts)


def worktree_branches(repo: Path) -> list[str]:
    out: list[str] = []
    for ln in git(repo, "worktree", "list", "--porcelain").stdout.splitlines():
        if ln.startswith("branch refs/heads/"):
            b = ln[len("branch refs/heads/"):]
            if b not in out:
                out.append(b)
    return out


def ahead(repo: Path, base: str, branch: str) -> int:
    return int(git(repo, "rev-list", "--count", f"{base}..{branch}").stdout.strip() or 0)


def files_changed(repo: Path, base: str, branch: str) -> int:
    out = git(repo, "diff", "--name-only", f"{base}...{branch}").stdout
    return len([x for x in out.splitlines() if x.strip()])


def wo_of_branch(branch: str) -> str | None:
    m = BRANCH_WO_RE.match(branch)
    return f"WO-{int(m.group(1)):03d}" if m else None


def todo_markers(repo: Path, rev: str) -> list[tuple[str, int, str, str]]:
    """(path, line, WO-NNN, text) for every TODO(WO-NNN) in rev's tree."""
    p = git(repo, "grep", "-n", "-I", "-i", "-E", r"TODO\(WO-[0-9]+\)", rev, "--", ".", ok=(0, 1))
    out = []
    prefix = f"{rev}:"
    for ln in p.stdout.splitlines():
        if ln.startswith(prefix):
            ln = ln[len(prefix):]
        parts = ln.split(":", 2)
        if len(parts) < 3:
            continue
        path, lineno, text = parts
        for m in TODO_RE.finditer(text):
            wo = "WO-%03d" % int(m.group(1)[3:])
            out.append((path, int(lineno), wo, text.strip()[:160]))
    return out


def commit_tree(repo: Path, tree: str, parents: list[str], msg: str) -> str:
    args = ["commit-tree", tree, "-m", msg]
    for p in parents:
        args += ["-p", p]
    return git(repo, *args).stdout.strip()


def run_test(repo: Path, commit: str, cmd: str, label: str, timeout: float) -> tuple[bool, str]:
    """Check commit out in a temp worktree, run cmd there, return (passed, verdict line)."""
    tmp = Path(tempfile.mkdtemp(prefix="merge-preview-"))
    # The folder name is the lane label remote_godot.sh shows (`lanes.py status`).
    wt = tmp / ("merge-" + re.sub(r"[^A-Za-z0-9_.-]+", "-", label))
    env = dict(os.environ)
    env.setdefault("GODOT_TEST_TIMEOUT", "900")  # a whole suite outlasts remote_godot's 300 s default
    try:
        git(repo, "worktree", "add", "--detach", str(wt), commit)
        print(f"MERGE-PREVIEW test {label}: running `{cmd}` in {wt}", flush=True)
        # Own process group, so a timeout kills the whole tree (shell, remote_godot, ssh, Godot).
        p = subprocess.Popen(cmd, shell=True, cwd=wt, env=env, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                             start_new_session=(os.name != "nt"))
        try:
            out, err = p.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            _kill_group(p)
            return False, f"timed out after {timeout:.0f}s; killed its process group"
        lines = (out + "\n" + err).splitlines()
        # Only the test runner's own verdict counts: a GODOT-RUN line, or exit 0
        # with no TESTS line, is not a test pass.
        verdicts = [ln.strip() for ln in lines if TESTS_RE.match(ln.strip())]
        for ln in lines:
            if ln.startswith(("FAIL ", "KNOWN-BUG-INCOMPLETE ")):
                print(f"MERGE-PREVIEW test {label}:   {ln.strip()[:200]}")
        if not verdicts:
            last = next((ln.strip() for ln in reversed(lines) if ln.strip()), "(no output)")
            return False, f"no TESTS: verdict line (exit {p.returncode}; last line: {last[:160]})"
        verdict = verdicts[-1]
        passed = p.returncode == 0 and TESTS_PASS_RE.match(verdict) is not None
        return passed, f"{verdict} (exit {p.returncode})"
    finally:
        try:
            git(repo, "worktree", "remove", "--force", str(wt), ok=(0, 128))
        except GitError as e:
            print(f"MERGE-PREVIEW test {label}: could not remove the temp worktree: {e}")
        shutil.rmtree(tmp, ignore_errors=True)
        try:
            git(repo, "worktree", "prune", ok=(0, 128))
        except GitError:
            pass


def _kill_group(p: subprocess.Popen) -> None:
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
        else:
            os.killpg(p.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        pass
    try:
        p.communicate(timeout=10)
    except subprocess.TimeoutExpired:
        p.kill()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="merge_preview", description=__doc__.splitlines()[0])
    ap.add_argument("branches", nargs="*", help="branches to preview (default: every branch in a worktree)")
    ap.add_argument("--repo", default=".", help="the game repo (any of its worktrees)")
    ap.add_argument("--base", default="main")
    ap.add_argument("--no-pairs", action="store_true", help="skip branch-against-branch checks")
    ap.add_argument("--together", action="store_true", help="merge the branches one after another, in order")
    ap.add_argument("--test", action="store_true", help="run the test command on each clean merge result")
    ap.add_argument("--test-cmd", default=DEFAULT_TEST_CMD)
    ap.add_argument("--test-timeout", type=float, default=1800.0, help="seconds per test run")
    a = ap.parse_args(argv)
    repo = Path(a.repo).resolve()
    try:
        return _run(repo, a)
    except GitError as e:
        print(f"MERGE-PREVIEW: UNVERIFIED ({e})")
        return 2


def _run(repo: Path, a: argparse.Namespace) -> int:
    git(repo, "rev-parse", "--verify", "--quiet", f"{a.base}^{{commit}}")
    base_sha = git(repo, "rev-parse", a.base).stdout.strip()
    branches = list(dict.fromkeys(a.branches)) or [b for b in worktree_branches(repo) if b != a.base]
    for b in branches:
        if git(repo, "rev-parse", "--verify", "--quiet", f"{b}^{{commit}}", ok=(0, 1)).returncode:
            raise GitError(f"no branch or commit {b!r}")
    print(f"MERGE-PREVIEW base {a.base} {base_sha[:9]}; {len(branches)} branch(es): {' '.join(branches) or '-'}")

    live = [b for b in branches if ahead(repo, a.base, b) > 0]
    idle = [b for b in branches if b not in live]
    if idle:
        print(f"MERGE-PREVIEW nothing to merge (no commits {a.base} lacks): {' '.join(idle)}")

    conflicts = 0
    results: dict[str, Merge] = {}
    for b in live:
        m = merge_tree(repo, a.base, b)
        results[b] = m
        info = f"{ahead(repo, a.base, b)} commit(s), {files_changed(repo, a.base, b)} file(s)"
        if m.clean:
            print(f"MERGE-PREVIEW {b}: clean into {a.base} ({info})")
        else:
            conflicts += 1
            print(f"MERGE-PREVIEW {b}: CONFLICT into {a.base} ({info}): {', '.join(m.conflicts) or '(no file named)'}")

    pair_conflicts = 0
    if not a.no_pairs and not a.together:
        for x, y in itertools.combinations(live, 2):
            # Merge x into the base (conflict markers and all), then y on top;
            # files that conflict only because x or y already conflicts with
            # the base are that branch's own conflict, not the pair's.
            first = commit_tree(repo, results[x].tree, [base_sha, x], f"merge-preview: {x}")
            m = merge_tree(repo, first, y)
            own = set(results[x].conflicts) | set(results[y].conflicts)
            files = [f for f in m.conflicts if f not in own]
            if files:
                pair_conflicts += 1
                print(f"MERGE-PREVIEW pair {x} + {y}: CONFLICT between them: {', '.join(files)}")
        if len(live) > 1 and pair_conflicts == 0:
            print(f"MERGE-PREVIEW pairs: {len(live) * (len(live) - 1) // 2} pair(s), no conflicts between branches")

    stack_commit = None
    stack_failed = False
    if a.together and live:
        head = base_sha
        merged: list[str] = []
        for b in live:
            m = merge_tree(repo, head, b)
            if not m.clean:
                stack_failed = True
                print(f"MERGE-PREVIEW together: {b} CONFLICTS after {a.base}"
                      f"{' + ' + ' + '.join(merged) if merged else ''}: {', '.join(m.conflicts)}")
                break
            head = commit_tree(repo, m.tree, [head, b], f"merge-preview: {b}")
            merged.append(b)
        if not stack_failed:
            stack_commit = head
            print(f"MERGE-PREVIEW together: {a.base} + {' + '.join(merged)} merges clean (in that order)")

    # TODO(WO-NNN) markers naming a branch in this preview.
    wo_branch = {wo_of_branch(b): b for b in live if wo_of_branch(b)}
    todos = 0
    if wo_branch:
        in_base: set[tuple[str, str]] = set()
        for rev in [a.base, *live]:
            for path, line, wo, text in todo_markers(repo, rev):
                if rev == a.base:
                    in_base.add((path, text))
                elif (path, text) in in_base:
                    continue  # the base's own marker, already listed
                target = wo_branch.get(wo)
                if not target or target == rev:
                    continue
                todos += 1
                print(f"MERGE-PREVIEW TODO {rev}:{path}:{line} names {wo} (branch {target}, being merged): {text}")

    test_fail = 0
    tested = 0
    if a.test:
        jobs: list[tuple[str, str]] = []
        if a.together:
            if stack_commit:
                jobs.append(("together", stack_commit))
        else:
            for b in live:
                if results[b].clean:
                    jobs.append((b, commit_tree(repo, results[b].tree, [base_sha, b], f"merge-preview: {b}")))
        for label, commit in jobs:
            ok, verdict = run_test(repo, commit, a.test_cmd, label, a.test_timeout)
            tested += 1
            test_fail += 0 if ok else 1
            print(f"MERGE-PREVIEW test {label}: {'PASS' if ok else 'FAIL'}: {verdict}")

    untested = 1 if a.test and tested == 0 else 0
    if untested:
        print("MERGE-PREVIEW test: nothing was tested (no clean merge result); --test is not a pass")
    bad = conflicts + pair_conflicts + (1 if stack_failed else 0) + test_fail + untested
    parts = [f"{len(live)} branch(es) to merge"]
    parts.append(f"{conflicts} conflict(s) into {a.base}")
    if not a.no_pairs and not a.together:
        parts.append(f"{pair_conflicts} pair conflict(s)")
    if a.together:
        parts.append("together: " + ("conflict" if stack_failed else "clean"))
    if a.test:
        parts.append(f"{tested} test run(s), {test_fail} failed")
    parts.append(f"{todos} TODO marker(s)")
    print(f"MERGE-PREVIEW: {'FAIL' if bad else 'PASS'} ({'; '.join(parts)})")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
