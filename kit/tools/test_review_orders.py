"""Recipe boundaries, routing and idle behavior without a model or server."""
from io import BytesIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

import review_listener as listener
import review_orders as orders


class ReviewOrders(unittest.TestCase):
    def test_exact_scope(self):
        with TemporaryDirectory() as td:
            folder = Path(td)
            repo = folder / "game"
            repo.mkdir()
            path = folder / "recipe"
            spec = dict(kind="code", paths=["game.py"], check=[sys.executable])
            data = dict(project="bend", orders={"WO-001": spec})
            path.write_text(json.dumps(data))
            self.assertEqual(orders.load(path, "bend", repo), data["orders"])
            with self.assertRaises(ValueError):
                orders.load(path, "river", repo)
            for bad in (["."], ["../other"], ["*"], [".git/config"], ["/tmp/file"], []):
                spec["paths"] = bad
                path.write_text(json.dumps(data))
                with self.assertRaises(ValueError):
                    orders.load(path, "bend", repo)

    def test_output(self):
        with TemporaryDirectory() as td:
            folder = Path(td)
            (folder/"note.md").write_text("Checked")
            self.assertEqual(orders.checked(folder, "code"), ("Checked", []))
            with self.assertRaises(FileNotFoundError):
                orders.checked(folder, "image")
            preview = folder / "preview.webm"
            preview.symlink_to(folder/"note.md")
            with self.assertRaises(ValueError):
                orders.checked(folder, "video")
            (folder/"preview.png").write_bytes(b"not a PNG")
            with self.assertRaises(ValueError):
                orders.checked(folder, "image")

    def test_only_current_assigned_director_changes(self):
        args = SimpleNamespace(project="bend", orders={"WO-001": {}})
        good = dict(work_order="WO-001", project_slug="bend", review_id="abc", author_role="owner",
                    decision="changes_requested", round_live=True, answers=[dict(answer="left")])
        excluded = [dict(good, **change) for change in (
            dict(author_role="friend"), dict(advisory=True), dict(decision="approved"),
            dict(decision="pow_wow"), dict(round_live=False), dict(requires_disposition=True),
            dict(review_id="annotated"), dict(project_slug="other"), dict(work_order="WO-002"))]
        def call(name, **kw):
            self.assertEqual((name, kw), ("get_inbox", dict(project="bend", mine=True)))
            return dict(feedback=[good, *excluded], redlines=[dict(review_id="annotated")])
        self.assertEqual(orders.pending(args, call), [good])

    def test_quota_or_busy_prevents_new_checkout(self):
        args = SimpleNamespace(project="bend", key_id=2, client="custom", once=True, orders={"WO-001": {}},
                               connection=("http://localhost", "test"))
        reply = BytesIO(b'{"mode":"automatic","job":null,"can_check_out":false}')
        with patch.object(listener, "urlopen", return_value=reply), patch.object(orders, "available") as claim:
            listener.tick(args)
            claim.assert_not_called()

    def test_event_denied_stops_reconnect(self):
        events = orders.Events("http://localhost", "test", "bend")
        error = HTTPError("http://localhost", 403, "denied", None, None)
        with patch.object(orders, "urlopen", side_effect=error) as connect:
            events.listen()
        self.assertEqual(connect.call_count, 1)
        self.assertTrue(events.denied and events.ready.is_set())


if __name__ == "__main__":
    unittest.main()
