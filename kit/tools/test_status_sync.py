"""board.py --sync-status: ReviewStudio-owned status written into Git headers, once."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import board  # noqa: E402
import status_sync  # noqa: E402

ORDER = """# WO-{n} {title}

| Field | Value |
|---|---|
| Status | {status} |
| Owner | artist |
| Milestone | M1 |

## Goal

Something.
"""


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True).stdout


class SyncStatus(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.root = Path(self.tmp.name)
        git(root, "init", "-q", "-b", "main")
        git(root, "config", "user.email", "nobody")
        git(root, "config", "user.name", "Test")
        wo = root / "docs/studio/work-orders"
        wo.mkdir(parents=True)
        (wo / "WO-001-pines.md").write_text(ORDER.format(n="001", title="Pines", status="ready"))
        (wo / "WO-002-path.md").write_text(ORDER.format(n="002", title="Path", status="in review"))
        (wo / "WO-003-old.md").write_text(ORDER.format(n="003", title="Old", status="done"))
        (wo / "WO-004-note.md").write_text(ORDER.format(n="004", title="Note", status="ready (user picked A; next: merge)"))
        git(root, "add", "-A")
        git(root, "commit", "-qm", "orders")
        self.export = {"cursor": 7, "generated_at": "2026-12-20T20:00:00Z", "status_owner": "reviewstudio", "orders": [
            {"wo": "WO-001", "stage": "blocked", "status": "blocked (needs WO-002)", "blocked_by": "needs WO-002",
             "reviewer": "", "revision": "", "review": "", "review_started": "", "gate_activity": "2026-12-20T19:00:00Z"},
            {"wo": "WO-002", "stage": "awaiting_producer", "status": "in review (answered; producer acting)",
             "reviewer": "art-director", "revision": "abc1234", "review": "2026-12-20-1110-path",
             "review_started": "2026-12-20T18:10:00Z", "gate_activity": "2026-12-20T18:31:00Z", "blocked_by": ""},
            {"wo": "WO-003", "stage": "done", "status": "done", "reviewer": "x", "revision": "", "review": "",
             "review_started": "", "gate_activity": "2026-01-01T00:00:00Z", "blocked_by": ""},
            {"wo": "WO-004", "stage": "ready", "status": "ready", "reviewer": "", "revision": "", "review": "",
             "review_started": "", "gate_activity": "", "blocked_by": ""}]}

    def tearDown(self):
        self.tmp.cleanup()

    def sync(self):
        changed = status_sync.apply(self.root, self.export, board.read_orders(self.root))
        return changed, status_sync.commit(self.root, changed, self.export)

    def test_title_separators(self):
        wo = self.root / "docs/studio/work-orders"
        cases = [(f"{sep} Fight matrix", "Fight matrix") for sep in ("·", "—", "–", "•", ":", "-", "|")]
        cases += [("Fight: speed — balance", "Fight: speed — balance"), ("—", "")]
        for n, (heading, _) in enumerate(cases, start=5):
            (wo / f"WO-{n:03}-x.md").write_text(ORDER.format(n=f"{n:03}", title=heading, status="ready"))
        titles = {o["id"]: o["title"] for o in board.read_orders(self.root)}
        for n, (heading, expected) in enumerate(cases, start=5):
            with self.subTest(heading=heading):
                self.assertEqual(titles[f"WO-{n:03}"], expected)

    def test_writes_once_and_flags_branch_edits(self):
        changed, sha = self.sync()
        self.assertTrue(sha)
        self.assertNotIn("docs/studio/work-orders/WO-003-old.md", changed)   # settled history untouched
        one = (self.root / "docs/studio/work-orders/WO-001-pines.md").read_text()
        self.assertIn("| Status | blocked (needs WO-002) |", one)
        self.assertIn("| Blocked by | needs WO-002 |", one)
        self.assertIn("## Goal\n\nSomething.", one)
        note = (self.root / "docs/studio/work-orders/WO-004-note.md").read_text()
        self.assertIn("| Status | ready (user picked A; next: merge) |", note)
        two = {o["id"]: o for o in board.read_orders(self.root)}["WO-002"]
        self.assertEqual((two["status_n"], two["reviewer"], two["review"]),
                         ("in review", "art-director", "2026-12-20-1110-path"))
        self.assertEqual(self.sync(), ([], ""))   # a second sync changes nothing
        self.assertEqual(status_sync.hand_edits(self.root), [])

        # A worker branch edits Status; after the merge the audit names it, and unblocking clears Blocked by.
        git(self.root, "checkout", "-qb", "wo-001")
        f = self.root / "docs/studio/work-orders/WO-001-pines.md"
        f.write_text(f.read_text().replace("| Status | blocked (needs WO-002) |", "| Status | in review |"))
        git(self.root, "commit", "-qam", "Worker finished pines")
        git(self.root, "checkout", "-q", "main")
        git(self.root, "merge", "-q", "--no-ff", "-m", "Merge wo-001", "wo-001")
        edits = status_sync.hand_edits(self.root)
        self.assertEqual([w for w, _ in edits], ["WO-001"])
        self.assertIn("Status", edits[0][1])
        self.export["orders"][0].update(stage="ready", status="ready", blocked_by="")
        self.sync()
        text = f.read_text()
        self.assertIn("| Status | ready |", text)
        self.assertNotIn("Blocked by", text)
        self.assertEqual(status_sync.hand_edits(self.root), [])


if __name__ == "__main__":
    unittest.main()
