import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import board
import queue_audit as audit


class QueueTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.inbox = self.root / "docs/studio/inbox"
        (self.inbox / "filed").mkdir(parents=True)
        self.o = dict(id="WO-008", title="Mending", status_n="in review",
                      reviewer="qa", revision="abc1234", reported=True, gate="verify motion",
                      file="WO-008.md", _text="Fixture", _age=1, review="reviews/round-2/")
        self.o["review started"] = "2026-12-19T12:00:00+00:00"
        self.now = audit.stamp("2026-12-20T12:00:00+00:00")

    def test_archived_records_do_not_feed_the_queue(self):
        import status_sync
        marker = self.root / status_sync.MARKER
        marker.write_text(status_sync.MARKER_TEXT)
        self.assertFalse(status_sync.archived(self.root))
        marker.write_text(status_sync.ARCHIVED + "\n")
        with patch.object(board, "read_orders", side_effect=AssertionError("read historical orders")):
            with patch("sys.argv", ["board.py", "--root", str(self.root), "--audit"]):
                self.assertEqual(board.main(), 0)
            for flag in ("--handoff", "--sync-status", "--write", "--next", "--html=frozen.html", "--parallel=2"):
                with patch("sys.argv", ["board.py", "--root", str(self.root), flag]), self.assertRaises(SystemExit) as err:
                    board.main()
                self.assertNotEqual(err.exception.code, 0)

    def issues(self, *others, backlog=()):
        return audit.issues(self.root, [self.o, *others], backlog, self.now)

    def test_valid_pending_then_merge_and_stale(self):
        self.assertFalse(self.issues())
        self.o.update(_merged=True, _stale=True)
        self.assertEqual(len(self.issues()), 2)
        self.assertEqual(self.o["status_n"], "in review")

    def test_unowned_and_late(self):
        self.o.update(reviewer="", revision="", gate="", _age=2)
        reasons = str(self.issues())
        for key in ("reviewer", "revision", "gate", "48 hours"):
            self.assertIn(key, reasons)
        self.assertEqual(audit.age(self.root, self.o, lambda *_: 0, self.now + 86400), 2)
        self.o["gate activity"] = "2026-12-20T12:00:00+00:00"
        self.assertEqual(audit.age(self.root, self.o, lambda *_: 99, self.now), 0)

    def test_reply_only_clears_its_round_and_never_approves(self):
        self.o["status_n"] = "waiting on user"
        f = self.inbox / "filed/answers_reply.md"
        f.write_text("answers: round-1\n## direction\nAnswer: Keep")
        self.assertEqual(board.attention(self.root, [self.o])[0]["kind"], "review")
        f.write_text("answers: round-2\n## direction\nAnswer: Revise")
        self.assertFalse(board.attention(self.root, [self.o]))
        self.assertIn("Answer received", str(self.issues()))
        self.o.update(status_n="blocked", status="blocked (QA-017)")
        data = board.studio_data(self.root, [self.o], [])
        self.assertFalse(data["resolved_reviews"])
        self.assertFalse(data["attention"])

    def test_shared_backlog(self):
        b = [{"id": "QA-017", "status": "in review"}]
        self.o["backlog"] = "QA-017"
        finished = dict(self.o, id="WO-007", status_n="done", revision="")
        self.assertFalse(self.issues(finished, backlog=b))
        self.o["status_n"] = "ready"
        self.assertIn("without a linked review", str(self.issues(finished, backlog=b)))

    def test_dependency_and_ready_package(self):
        self.o.update(status_n="blocked", status="blocked (WO-340)")
        self.assertIn("Recheck", str(self.issues(dict(self.o, id="WO-340", status_n="done", revision=""))))
        self.o.update(status_n="ready", editor="READY", review="")
        self.assertIn("publish", str(self.issues()))

    def test_priority_overlap_lane_dependency_and_capacity(self):
        def row(n, path, **kw):
            return dict(self.o, status_n="ready", id=f"WO-{n:03}", paths=path, **kw)
        orders = [row(1, "art/tree"), row(2, "art/tree/pine", priority="1", lane="gpu"),
                  row(3, "land"), row(4, "water", lane="gpu"), row(5, "test", depends="WO-003"),
                  row(6, "audio"), row(7, "code"), row(8, "ui"), row(9, "")]
        chosen, deferred = audit.dispatch(orders, [], 4)
        self.assertEqual([o["id"] for o in chosen], ["WO-002", "WO-003", "WO-006", "WO-007"])
        self.assertEqual(len(deferred), 5)

    def test_handoff_fails_but_publish_still_works(self):
        d = self.root / "docs/studio/work-orders"
        d.mkdir()
        (d / "WO-009.md").write_text("# WO-009 Rain\n| Status | in review |\n| Owner | qa |\n| Gate | run |\n## Report\nOK")
        for args, code in [(["--handoff"], 1), (["--html", str(self.root / "out.html")], 0)]:
            with patch("sys.argv", ["board", "--root", str(self.root), *args]):
                self.assertEqual(board.main(), code)
        self.assertTrue((self.root / "studio.js").exists())

    def test_failed_or_unpublished_cannot_close(self):
        self.o.update(status_n="done", suite="FAIL")
        self.o["verified main"] = "abc1234"
        with patch.object(audit, "revision_on", return_value=False):
            self.assertEqual(len(self.issues()), 3)
        self.o.update(suite="PASS")
        with patch.object(audit, "revision_on", return_value=True):
            self.assertFalse(self.issues())

    def test_hook_preserves_existing(self):
        import subprocess
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        hook = audit.install_merge_check(self.root)
        self.assertEqual(hook, audit.install_merge_check(self.root))
        hook.write_text("custom")
        with self.assertRaises(ValueError):
            audit.install_merge_check(self.root)
        self.assertEqual(hook.read_text(), "custom")

    def test_waiting_without_live_id_is_internal(self):
        self.o.update(status_n="waiting on user", review="")
        self.assertFalse(board.attention(self.root, [self.o]))
        self.assertTrue(self.issues())

    def test_older_decision_and_empty_answer_do_not_hide_new_question(self):
        self.o.update(status_n="waiting on user", _text="Question for the user: Pick? || A || B")
        (self.inbox / "decisions_old.md").write_text("## review WO-008: old\nAnswer: Yes")
        (self.inbox / "answers_new.md").write_text("answers: round-2\n## design\nAnswer:  \n")
        self.assertEqual([x["kind"] for x in board.attention(self.root, [self.o])], ["review"])

    def test_unmerged_revision_fails_even_with_old_green_main(self):
        self.o.update(status_n="done", suite="PASS")
        self.o["verified main"] = "1234abc"
        with patch.object(audit, "revision_on", side_effect=[False, True, True]):
            self.assertIn("reviewed revision", str(self.issues()))

    def test_alias_and_linked_dependency(self):
        a = dict(self.o, status_n="ready", paths="./art/tree")
        b = dict(a, id="WO-009", paths="art/tree/pine")
        c = dict(a, id="WO-010", paths="scripts", backlog="ENG-030")
        selected, held = audit.dispatch([a, b, c], [{"id":"ENG-030", "depends":"QA-006"}], 4)
        self.assertEqual(selected, [a])
        self.assertEqual(len(held), 2)

    def test_legacy_unmerged_never_done(self):
        self.o.update(status_n="done", _live=True)
        del self.o["revision"]
        self.assertIn("still unmerged", str(self.issues()))
