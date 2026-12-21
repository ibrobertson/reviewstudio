import subprocess
import tempfile
import unittest
from pathlib import Path

from order_evidence import clear_cache, evidence


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.f = self.root / "WO-345-scenario.md"
        self.reports = self.root / "reports"
        self.reports.mkdir()
        self.order = "# WO-345 Scenario\n| Status | in review |\n| Worktree | sibling (branch wo-345) |\n"

    def scan(self, report=""):
        clear_cache()
        return evidence(self.root, self.f, self.order + report)

    def test_inline(self):
        for body in ["", "<!-- placeholder -->", "\n## Other\nnotes"]:
            self.assertFalse(self.scan("## Report (producer)\n" + body)["reported"])
        for body in ["Accepted", "\n## Method\nMatched controls"]:
            self.assertTrue(self.scan("## Report\n" + body)["reported"])

    def test_links(self):
        for name in ("WO-345-r1.md", "DES-039-designer.md"):
            (self.reports / name).write_text("Verified")
            order = "| Backlog | DES-039 |\n## Reports\n- [Round](reports/" + name + ")"
            self.assertTrue(self.scan(order)["reported"])
        (self.reports / "WO-345-empty.md").touch()
        (self.reports / "WO-346-r1.md").write_text("Other")
        for name in ("WO-345-empty.md", "WO-345-missing.md", "WO-346-r1.md", "../WO-345-secret.md"):
            result = self.scan("## Reports\n- [Round](reports/" + name + ")")
            self.assertFalse(result["reported"])
            self.assertTrue(result["report_errors"])

    def git(self, *args):
        subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.org",
                        "-c", "commit.gpgsign=false", *args], cwd=self.root, check=True,
                       capture_output=True)

    def test_branch_lifecycle(self):
        self.git("init", "-b", "main")
        self.f.write_text(self.order)
        self.git("add", ".")
        self.git("commit", "-m", "Start")
        self.git("checkout", "-b", "wo-345")
        self.f.write_text(self.order + "## Reports\n- [Report](reports/WO-345-r1.md)")
        (self.reports / "WO-345-r1.md").write_text("Verified")
        self.git("add", ".")
        self.git("commit", "-m", "Review")
        self.git("checkout", "main")
        self.assertTrue(self.scan()["reported"])
        self.assertFalse(self.scan()["merged"])
        self.git("merge", "--no-ff", "wo-345", "-m", "Merge wo-345 (review)")
        self.order = self.order.replace("in review", "done")
        result = self.scan()
        self.assertTrue(result["merged"] and result["stale"])
        self.assertEqual(result["text"], self.order)
        reviewed = subprocess.check_output(["git", "rev-parse", "wo-345"], cwd=self.root, text=True).strip()
        self.git("branch", "-d", "wo-345")
        self.assertFalse(self.scan()["merged"])  # A subject mentioning wo-345 proves nothing.
        self.order += f"| Revision | {reviewed} |\n"
        self.assertTrue(self.scan()["merged"])
