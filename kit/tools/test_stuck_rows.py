"""Regression checks for review links on work orders that need attention."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import board


class StuckReviewLinks(unittest.TestCase):
    def test_stuck_causes_keep_review(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for status, age, report in [
                ("blocked", 0, ""),
                ("in review", board.STUCK_DAYS, ""),
                ("in progress", 0, "Gate FAIL\nGate FAIL"),
            ]:
                with self.subTest(status=status):
                    (root / "order.md").write_text(report, encoding="utf-8")
                    order = dict(id="WO-101", title="Pine", file="order.md",
                                 status_n=status, review="reviews/pine/")
                    with patch.object(board, "last_change", return_value=age):
                        rows = board.attention(root, [order])
                    self.assertEqual([(r["kind"], r["review"]) for r in rows],
                                     [("stuck", "reviews/pine/")])
