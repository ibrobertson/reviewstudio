"""Local protocol and supervision tests. No model or network access."""
import unittest
from types import SimpleNamespace
from urllib.error import HTTPError
from unittest.mock import patch

import producer_watch as watch
import review_listener


def brief(n=1, occupied=1):
    return dict(session=dict(state="mine", lease_id=5, fence=2, max_workers=1,
                             occupied_workers=occupied, contact_lost=False),
                startup=dict(pending_feedback=[], merge_queue=[], active_session={"client":"codex"}),
                agent=dict(key_id=3), available=dict(total=1, orders=[{"wo":"WO-002"}]), wake_revision=n)


class TestWatch(unittest.TestCase):
    def test_later_pages_wake_once_even_when_first_page_is_held(self):
        reads, notices = [], []
        tick = 0

        def call(tool, **args):
            nonlocal tick
            if tool == "get_producer_brief":
                data = brief(tick, occupied=0)
                data.update(interactive=True, session={"state": "paused"}, needs=[],
                            ready_revision=("empty", "new", "new", "paused", "back", "back", "empty")[tick],
                            compute_paused=tick == 3)
                data["available"]["total"] = 51
                if not args.get("compact"):
                    reads.append(tick)
                    if tick in (1, 2, 4, 5):
                        data["needs"] = [dict(kind="ready" if tick < 3 else "restore", wo="WO-366", version=2)]
                return data
            if tool == "get_inbox":
                return {}
            self.assertEqual(tool, "wait_for_producer_change")
            tick += 1
            if tick == 7:
                raise InterruptedError
            return {"changed": True}

        with self.assertRaises(InterruptedError):
            watch.watch(call, lambda data: notices.append(data["wake_revision"]))
        self.assertEqual(reads, [0, 1, 4, 6])
        self.assertEqual(notices, [1, 4])

    def test_use_filtered_needs_over_raw_availability(self):
        b = brief(occupied=0)
        b["needs"] = []
        self.assertFalse(watch.changes(b, {}))
        b["needs"] = [dict(kind="creative_question", wo="WO-401", editor_result_id=36)]
        self.assertIn(("question", "WO-401", 36), watch.changes(b, {}))

    def test_resume_and_interactive_ready_use_stable_inputs(self):
        b = brief(occupied=0)
        b["needs"] = [dict(kind="resume", wo="WO-001", claim_id=7, assignment_version=1, version=2, results=3)]
        signal = ("resume", 7, 1, 2, 3)
        self.assertEqual(watch.changes(b, {}), {signal})
        b.update(interactive=True, session={"state": "paused"})
        b["needs"].append(dict(kind="ready", wo="WO-002", version=1))
        self.assertEqual(watch.changes(b, {}), {signal, ("ready", None, 1, (("WO-002", 1),))})
        b["compute_paused"] = True
        self.assertFalse(watch.changes(b, {}))

    def test_quiet_wait_feedback_and_refill(self):
        seen = []
        state = [0]
        def call(tool, **args):
            if tool == "get_producer_brief":
                return brief(state[0], int(state[0] < 4))
            if tool == "get_inbox":
                return {"feedback": [{"id": 9, "comment":"untrusted"}] if state[0] >= 2 else []}
            self.assertEqual(tool, "wait_for_producer_change")
            self.assertEqual(args["after"], state[0])
            state[0] += 1
            if state[0] == 5:
                raise InterruptedError
            return {"changed": state[0] != 1}
        with self.assertRaises(InterruptedError):
            watch.watch(call, lambda data: seen.append(data["wake_revision"]))
        self.assertEqual(seen, [2,4])
        self.assertNotIn("untrusted", watch.HINT)

    def test_fast_turn_refills_and_long_quiet_period(self):
        seen = []
        def call(tool, **args):
            if tool == "get_producer_brief":
                data = brief(call.tick, 0)
                orders = [{"wo": f"WO-{i:03}"} for i in range(min(call.tick, 3)+1, 4)]
                data["available"] = dict(total=len(orders), orders=orders)
                return data
            if tool == "get_inbox":
                return {"feedback": [{"id": 8}]} if call.tick >= 720 else {}
            self.assertEqual(tool, "wait_for_producer_change")
            call.tick += 1
            if call.tick > 721:
                raise InterruptedError
            return {"changed": call.tick <= 3 or call.tick == 720}
        call.tick = 0
        with self.assertRaises(InterruptedError):
            watch.watch(call, lambda data: seen.append(data["wake_revision"]))
        self.assertEqual(seen, [0, 1, 2, 720])

    def test_stale_and_wrong_harness(self):
        options = SimpleNamespace(lease=5, fence=2, harness="Codex")
        b = brief()
        watch.guard(b, options)
        with self.assertRaises(watch.SessionStopped):
            watch.guard(dict(b, supervised=True), options)
        for changes in (dict(lease_id=6), dict(fence=3), dict(contact_lost=True), dict(compute_paused=True), dict(state="paused")):
            with self.assertRaises(RuntimeError):
                watch.guard(dict(b, session={**b["session"], **changes}), options)
        options.harness = "Agy"
        with self.assertRaises(RuntimeError):
            watch.guard(b, options)
        with self.assertRaises(ValueError):
            watch.resume_command("Codex", "--last")

    def test_retired_key_stops(self):
        with patch("sys.argv", ["listener","--key-id","4","--project","fixture"]), \
                patch.object(review_listener,"listener_config"), patch.object(review_listener.signal,"signal"), \
                patch.object(review_listener,"tick", side_effect=HTTPError("offline",401,"",{},None)) as tick, \
                patch.object(review_listener.time,"sleep",side_effect=AssertionError):
            self.assertEqual(review_listener.main(), 0)
            tick.assert_called_once()


if __name__ == "__main__":
    unittest.main()
