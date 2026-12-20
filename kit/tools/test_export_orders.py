"""board.py --export-orders: every order, done included, with its source commit."""
import subprocess
import tempfile
import unittest
from pathlib import Path

import board

ORDER = """# {wo}: {title}

| Field | Value |
|---|---|
| Status | {status} |
| Owner | gameplay-engineer |
| Milestone | M1 |
| Review | {review} |
"""


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True).stdout.strip()


class ExportOrders(unittest.TestCase):
    def test_export(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            orders = root / "docs/studio/work-orders"
            orders.mkdir(parents=True)
            (root / "docs/studio/backlog").mkdir()
            for wo, title, status, review in [("WO-001", "Cast", "done", ""),
                                              ("WO-002", "Line", "waiting on user", "reviews/line-r2/")]:
                (orders / f"{wo}-x.md").write_text(ORDER.format(wo=wo, title=title, status=status, review=review),
                                                   encoding="utf-8")
            git(root, "init", "-q", "-b", "main")
            git(root, "-c", "user.name=T", "-c", "user.email=nobody", "add", ".")
            git(root, "-c", "user.name=T", "-c", "user.email=nobody", "commit", "-q", "-m", "orders")
            data = board.export_orders(root, board.read_orders(root), board.read_backlog(root))
            self.assertEqual((data["format"], data["version"]), ("reviewstudio.work-orders", 1))
            self.assertEqual(data["source"]["commit"], git(root, "rev-parse", "HEAD"))
            self.assertFalse(data["source"]["dirty"])
            by_id = {o["id"]: o for o in data["orders"]}
            self.assertEqual(by_id["WO-001"]["status"], "done")          # completed orders are included
            self.assertEqual(by_id["WO-002"]["review"], "reviews/line-r2/")
            self.assertEqual(by_id["WO-002"]["dept"], "engineering")
            again = board.export_orders(root, board.read_orders(root), board.read_backlog(root))
            self.assertEqual(again["idempotency_key"], data["idempotency_key"])
            (orders / "WO-002-x.md").write_text(ORDER.format(wo="WO-002", title="Line", status="ready", review=""),
                                                encoding="utf-8")
            dirty = board.export_orders(root, board.read_orders(root), board.read_backlog(root))
            self.assertTrue(dirty["source"]["dirty"])                     # uncommitted edits are newer than HEAD
            self.assertGreaterEqual(dirty["source"]["committed_at"][:19], data["source"]["committed_at"][:19])
            self.assertNotEqual(dirty["idempotency_key"], data["idempotency_key"])


if __name__ == "__main__":
    unittest.main()
