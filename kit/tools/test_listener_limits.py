"""Local listener deadline and notification tests. No accounts, network or model calls."""
from io import BytesIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import review_listener as listener


class ListenerLimits(unittest.TestCase):
    def test_offline_deadline(self):
        # A real child would write the second marker if left running after the grant.
        with TemporaryDirectory() as td:
            folder = Path(td)
            cmd = [sys.executable, "-c", "import time,pathlib; pathlib.Path('started').touch(); "
                   "time.sleep(1); pathlib.Path('late').touch()"]
            begin = time.monotonic()
            with self.assertRaisesRegex(listener.AgentRunError, "deadline"):
                listener.run_agent(cmd, folder, "test", lambda: self.fail("unexpected renewal"),
                                   session_deadline=begin + 0.5)
            self.assertTrue((folder / "started").exists())
            time.sleep(0.7)
            self.assertFalse((folder / "late").exists())
            with self.assertRaisesRegex(listener.AgentRunError, "before launch"):
                listener.run_agent(cmd, folder, "test", None, session_deadline=begin)

    def test_notification_is_local_too(self):
        for client, mode in (("notify", "automatic"), ("custom", "notify")):
            args = SimpleNamespace(project="river", key_id=1, client=client, once=True)
            job = dict(id=4, token="fixture", review_id="round", execute=True)
            messages = [BytesIO(json.dumps(dict(mode=mode, job=job)).encode()), BytesIO(b'{}')]
            with patch.object(listener, "listener_config", return_value=("http://localhost", "fixture")), \
                    patch.object(listener, "urlopen", side_effect=messages) as post, \
                    patch.object(listener, "execute") as run:
                listener.tick(args)
                run.assert_not_called()
                self.assertEqual(json.loads(post.call_args.args[0].data)["state"], "notified")


if __name__ == "__main__":
    unittest.main()
