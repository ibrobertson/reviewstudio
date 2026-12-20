#!/usr/bin/env python3
"""Tests for tools/merge_preview.py: a throwaway git repo with worktree branches that merge clean, conflict, and conflict only with each other."""
from __future__ import annotations

import contextlib
import io
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import merge_preview as mp


def sh(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout


def write(root: Path, rel: str, text: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def commit(root: Path, msg: str) -> None:
    sh(root, "add", "-A")
    sh(root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", msg)


class MergePreviewTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="mp-test-"))
        self.repo = self.tmp / "game"
        self.repo.mkdir()
        sh(self.repo, "init", "-q", "-b", "main")
        write(self.repo, "a.gd", "line1\nline2\nline3\n")
        write(self.repo, "b.gd", "b1\n")
        write(self.repo, "c.gd", "c1\n")
        commit(self.repo, "base")

        def branch(name: str, edits: dict[str, str]) -> Path:
            wt = self.tmp / name
            sh(self.repo, "worktree", "add", "-q", "-b", name, str(wt), "main")
            for rel, text in edits.items():
                write(wt, rel, text)
            commit(wt, name)
            return wt

        # wo-101: clean on its own; edits a.gd line1 and leaves a TODO for wo-097.
        branch("wo-101", {"a.gd": "LINE1\nline2\nline3\n", "x.gd": "# TODO(WO-097): use the new grip once it lands\n"})
        # wo-097: clean on its own but changes a.gd line1 too: conflicts with wo-101 only.
        branch("wo-097-grip", {"a.gd": "line-one\nline2\nline3\n"})
        # wo-200: conflicts with main (main changes b.gd after it branched).
        branch("wo-200", {"b.gd": "b-two-hundred\n"})
        # wo-300: no commits of its own.
        sh(self.repo, "worktree", "add", "-q", "-b", "wo-300", str(self.tmp / "wo-300"), "main")
        write(self.repo, "b.gd", "b-main\n")
        commit(self.repo, "main moves on")
        # wo-300 now has nothing main lacks.

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_tool(self, *args: str) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = mp.main(["--repo", str(self.repo), *args])
        return code, buf.getvalue()

    def test_worktree_branches_conflicts_pairs_and_todos(self) -> None:
        before = sh(self.repo, "for-each-ref", "--format=%(refname) %(objectname)")
        status = {w: sh(self.tmp / w, "status", "--porcelain") for w in ("wo-101", "wo-097-grip", "wo-200")}
        code, out = self.run_tool()
        self.assertEqual(code, 1, out)
        self.assertIn("MERGE-PREVIEW nothing to merge (no commits main lacks): wo-300", out)
        self.assertIn("MERGE-PREVIEW wo-101: clean into main (1 commit(s), 2 file(s))", out)
        self.assertIn("MERGE-PREVIEW wo-097-grip: clean into main", out)
        self.assertIn("MERGE-PREVIEW wo-200: CONFLICT into main (1 commit(s), 1 file(s)): b.gd", out)
        self.assertIn("MERGE-PREVIEW pair wo-097-grip + wo-101: CONFLICT between them: a.gd", out)
        # wo-200's b.gd conflict is its own (against main), not the pair's.
        self.assertNotIn("+ wo-200", out)
        self.assertEqual(out.count("MERGE-PREVIEW TODO"), 1, out)
        self.assertIn("MERGE-PREVIEW TODO wo-101:x.gd:1 names WO-097 (branch wo-097-grip, being merged)", out)
        self.assertTrue(out.strip().splitlines()[-1].startswith("MERGE-PREVIEW: FAIL (3 branch(es) to merge; 1 conflict(s) into main; 1 pair conflict(s)"), out)
        # Nothing changed: same refs, worktrees untouched.
        self.assertEqual(before, sh(self.repo, "for-each-ref", "--format=%(refname) %(objectname)"))
        for w, st in status.items():
            self.assertEqual(st, sh(self.tmp / w, "status", "--porcelain"))

    def test_named_clean_branch_passes(self) -> None:
        code, out = self.run_tool("wo-101")
        self.assertEqual(code, 0, out)
        self.assertIn("MERGE-PREVIEW: PASS (1 branch(es) to merge; 0 conflict(s) into main; 0 pair conflict(s); 0 TODO marker(s))", out)

    def test_together_reports_first_conflict_in_order(self) -> None:
        code, out = self.run_tool("--together", "wo-101", "wo-097-grip")
        self.assertEqual(code, 1, out)
        self.assertIn("MERGE-PREVIEW together: wo-097-grip CONFLICTS after main + wo-101: a.gd", out)
        self.assertNotIn("pair", out)

    def test_test_runs_on_merge_result_and_cleans_up(self) -> None:
        # The fake test command sees the merged tree: wo-101's x.gd and main's later b.gd.
        cmd = f"{shlex_quote(sys.executable)} -c \"import pathlib,sys; ok=pathlib.Path('x.gd').exists() and pathlib.Path('b.gd').read_text().strip()=='b-main'; print('TESTS: PASS (1 passed)' if ok else 'TESTS: FAIL'); sys.exit(0 if ok else 1)\""
        code, out = self.run_tool("--test", "--test-cmd", cmd, "wo-101")
        self.assertEqual(code, 0, out)
        self.assertIn("MERGE-PREVIEW test wo-101: PASS: TESTS: PASS (1 passed) (exit 0)", out)
        self.assertNotIn("merge-preview-", sh(self.repo, "worktree", "list"))
        # A failing command fails the preview.
        code, out = self.run_tool("--test", "--test-cmd", f"{shlex_quote(sys.executable)} -c \"print('TESTS: FAIL (0 passed, 1 failed)'); raise SystemExit(1)\"", "wo-101")
        self.assertEqual(code, 1, out)
        self.assertIn("MERGE-PREVIEW test wo-101: FAIL: TESTS: FAIL (0 passed, 1 failed) (exit 1)", out)
        self.assertIn("1 test run(s), 1 failed", out)

    def test_test_needs_a_tests_verdict(self) -> None:
        for cmd in ("echo GODOT-RUN: PASS", "true"):
            code, out = self.run_tool("--test", "--test-cmd", cmd, "wo-101")
            self.assertEqual(code, 1, out)
            self.assertIn("MERGE-PREVIEW test wo-101: FAIL: no TESTS: verdict line", out)

    def test_test_with_nothing_clean_fails(self) -> None:
        code, out = self.run_tool("--test", "--test-cmd", "echo 'TESTS: PASS (1 passed)'", "wo-200")
        self.assertEqual(code, 1, out)
        self.assertIn("nothing was tested", out)

    def test_test_timeout_kills_process_group(self) -> None:
        pidfile = self.tmp / "child.pid"
        cmd = f"sleep 60 & echo $! > {pidfile}; wait"
        code, out = self.run_tool("--test", "--test-timeout", "1", "--test-cmd", cmd, "wo-101")
        self.assertEqual(code, 1, out)
        self.assertIn("timed out after 1s; killed its process group", out)
        pid = int(pidfile.read_text().strip())
        import os, time
        for _ in range(50):
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                break
            time.sleep(0.05)
        else:
            self.fail(f"background child {pid} still alive")
        self.assertNotIn("merge-preview-", sh(self.repo, "worktree", "list"))

    def test_together_test_runs_stack_once(self) -> None:
        cmd = f"{shlex_quote(sys.executable)} -c \"import pathlib; print('TESTS: PASS' if pathlib.Path('a.gd').read_text().startswith('LINE1') and pathlib.Path('x.gd').exists() else 'TESTS: FAIL')\""
        code, out = self.run_tool("--together", "--test", "--test-cmd", cmd, "wo-101", "wo-300")
        self.assertEqual(code, 0, out)
        self.assertIn("MERGE-PREVIEW test together: PASS: TESTS: PASS (exit 0)", out)

    def test_unknown_branch_is_unverified(self) -> None:
        code, out = self.run_tool("no-such-branch")
        self.assertEqual(code, 2, out)
        self.assertIn("MERGE-PREVIEW: UNVERIFIED (no branch or commit 'no-such-branch')", out)

    def test_wo_of_branch(self) -> None:
        self.assertEqual(mp.wo_of_branch("wo-97"), "WO-097")
        self.assertEqual(mp.wo_of_branch("wo-113-tools"), "WO-113")
        self.assertEqual(mp.wo_of_branch("feature/wo-101"), "WO-101")
        self.assertIsNone(mp.wo_of_branch("subject-galleries"))


def shlex_quote(s: str) -> str:
    import shlex
    return shlex.quote(s)


if __name__ == "__main__":
    unittest.main()
