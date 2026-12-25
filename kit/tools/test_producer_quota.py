"""No live accounts, models or Studio writes."""
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import producer_quota as q
import producer_watch
import review_listener


class Limits(unittest.TestCase):
    def test_group_and_rejection(self):
        gem = dict(name="Gemini Models", buckets=[dict(remaining_fraction=.0035, reset_time="2026-01-01T00:01:00Z")])
        other = dict(name="Other", buckets=[dict(remaining_fraction=1)])
        data = dict(command=dict(data=dict(groups=[gem, other])))
        now = 1767225600
        self.assertEqual(q.agy_until(data, now, "Gemini Models"), 0)
        self.assertEqual(q.agy_until(data, now, "Gemini Models", now+61), now+60)
        gem["buckets"][0]["remaining_fraction"] = 0
        self.assertEqual(q.agy_until(data, now), 0)
        self.assertEqual(q.agy_until(data, now, "Other"), 0)
        self.assertEqual(q.agy_until(data, now, "gemini models"), now+60)
        self.assertEqual(q.agy_until(data, now+60, "gemini models"), 0)

    def test_codex(self):
        data = dict(rateLimits=dict(primary=dict(usedPercent=100, resetsAt=500)))
        self.assertEqual(q.codex_until(data, 100), 0)
        data.update(ordinaryUsageAllowed=True)
        self.assertEqual(q.codex_until(data, 100), 0)
        data.update(ordinaryUsageAllowed=False)
        self.assertEqual(q.codex_until(data, 100), 500)
        self.assertEqual(q.codex_until(data, 600), 0)

    def test_no_poll_for_opencode_or_claude_and_cache(self):
        with patch.object(q, "probe", return_value=0) as p:
            for name in ("Claude","OpenCode","custom","notify"):
                self.assertFalse(q.Monitor(name).check(force=True))
            p.assert_not_called()
            m = q.Monitor("codex")
            for _ in range(20):
                m.check()
            self.assertEqual(p.call_count, 1)
            m.check(force=True)
            self.assertEqual(p.call_count, 2)

    def test_claude_event_and_stopped_writer(self):
        reset = int(time.time())+60
        event = dict(type="rate_limit_event",rate_limit_info=dict(status="rejected",resetsAt=reset))
        noise = ["HTTP 429", json.dumps(dict(type="assistant", message=event)),
                 json.dumps(dict(type="rate_limit_event",rate_limit_info=dict(status="allowed_warning",resetsAt=reset)))]
        self.assertFalse(q.claude_until(noise, time.time()))
        with tempfile.TemporaryDirectory() as tmp:
            cmd = [sys.executable, "-c", f"print({json.dumps(event)!r})"]
            with self.assertRaises(review_listener.QuotaBlocked) as ctx:
                review_listener.run_agent(cmd, Path(tmp), "fixture", lambda:None, monitor=q.Monitor("Claude"))
            self.assertEqual(ctx.exception.until, reset)
            self.assertTrue(ctx.exception.stopped)

    def test_paused_wake_does_not_consume_feedback(self):
        emitted = []
        steps = iter([True, True, False])
        def call(name, **kw):
            if name == "get_producer_brief":
                return dict(session=dict(state="mine", contact_lost=False, max_workers=1, occupied_workers=1,
                                         compute_paused=next(steps)), wake_revision=7,
                            startup=dict(pending_feedback=[],merge_queue=[]))
            if name == "get_inbox":
                return {"feedback":[{"id":3}]}
            return dict(changed=False)
        with self.assertRaises(StopIteration):
            producer_watch.watch(call, emitted.append, check=lambda b: not b["session"]["compute_paused"])
        self.assertEqual(len(emitted),1)


if __name__ == "__main__":
    unittest.main()
