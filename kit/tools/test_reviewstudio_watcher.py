"""One watcher, several pairings. Uses a local HTTP server. No live accounts, models or desktop."""
from collections import defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import producer_connection as pc
import reviewstudio_watcher as rw


class Studio(BaseHTTPRequestHandler):
    """Just enough of the server's MCP and dispatch endpoints."""
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def reply(self, value, code=200):
        body = json.dumps(value).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        s = self.server
        key = self.headers["X-API-Key"]
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if key in s.denied:
            return self.reply({}, 401)
        if self.path.endswith("/poll"):
            s.calls[key].append("poll")
            return self.reply(dict(mode="notify", job=s.jobs[key][0] if s.jobs[key] else None))
        if "/receipt/" in self.path:
            s.receipts[key].append(body)
            if s.lose_receipt:
                s.lose_receipt = False
                return self.reply({}, 503)
            s.jobs[key].pop(0)
            return self.reply(dict(state=body["state"]))
        name = body["params"]["name"]
        s.calls[key].append(name)
        if name == "get_producer_brief":
            result = dict(interactive=True, session=dict(state="none"), needs=[], wake_revision=1, ready_revision=1,
                          startup=dict(pending_feedback=[], merge_queue=[]), agent=dict(key_id=1),
                          supervised=s.supervised)
        elif name == "get_inbox":
            result = dict(replies=[{"id": i} for i in s.replies[key]])
        elif name == "wait_for_producer_change":
            time.sleep(.02)
            result = dict(changed=True)
        else:
            s.pauses.append((key, body["params"]["arguments"]))
            result = {}
        self.reply(dict(result=dict(isError=False, structuredContent=result)))


def until(check, seconds=5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(.01)
    return False


class Watching(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = dict(XDG_CONFIG_HOME=tmp.name + "/config", XDG_STATE_HOME=tmp.name + "/state",
                   REVIEW_STUDIO_SCRATCH_ROOT=tmp.name + "/scratch")
        for p in (patch.dict(os.environ, env), patch.object(rw, "POLL", .02), patch.object(rw, "RETRY_MAX", .05),
                  patch.object(rw.review_listener.development_storage, "idle"),
                  patch.object(rw.producer_quota, "probe", return_value=0)):
            p.start()
            self.addCleanup(p.stop)
        self.popups = []
        p = patch.object(rw, "show", side_effect=lambda title, body: self.popups.append((title, body)) or "desktop")
        p.start()
        self.addCleanup(p.stop)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Studio)
        self.server.daemon_threads = True
        for name in ("calls", "jobs", "receipts", "replies"):
            setattr(self.server, name, defaultdict(list))
        self.server.denied, self.server.pauses = set(), []
        self.server.supervised = self.server.lose_receipt = False
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        pc.directory().mkdir(parents=True)
        self.watchers = []
        self.addCleanup(self.halt)

    def halt(self):
        for watcher in self.watchers:
            for _, pairing in watcher.pairings.values():
                pairing.stop.set()
        time.sleep(.1)
        self.watchers.clear()

    def pair(self, project, harness, key, kid=1):
        path = pc.profile_path(project, harness)
        path.write_text(json.dumps(dict(url=f"http://127.0.0.1:{self.server.server_port}", key=key, key_id=kid,
                                        project=project, harness=harness, computer=pc.computer())))
        return path

    def watcher(self):
        watcher = rw.Watcher()
        self.watchers.append(watcher)
        watcher.scan()
        return watcher

    def state(self, watcher, title, check):
        return watcher.snapshot()["pairings"][title][check]["state"]

    def test_all_clis_with_separate_keys_and_one_failure(self):
        for i, harness in enumerate(pc.HARNESSES, 1):
            self.pair("river", harness, f"key-{harness}", i)
        self.server.denied.add("key-Codex")
        self.server.replies["key-Claude"] = [1, 2]
        w = self.watcher()
        self.assertTrue(until(lambda: self.popups))
        self.assertTrue(until(lambda: self.state(w, "river · Codex", "inbox") == "retrying"))
        for harness in ("Claude", "Agy", "OpenCode"):
            for check in ("inbox", "deliveries"):
                self.assertTrue(until(lambda: self.state(w, f"river · {harness}", check) == "ok"), (harness, check))
        self.assertEqual(self.popups, [("river · Claude", "2 replies")])
        self.assertEqual(self.state(w, "river · Claude", "quota"), "unavailable")
        self.assertNotIn("key-", json.dumps(w.snapshot()))
        # A repaired key recovers without a restart.
        self.server.denied.clear()
        self.assertTrue(until(lambda: self.state(w, "river · Codex", "inbox") == "ok"))

    def test_restart_and_reconnect_do_not_repeat_and_new_items_do(self):
        self.pair("river", "Claude", "k")
        self.server.replies["k"] = [1]
        self.watcher()
        self.assertTrue(until(lambda: len(self.popups) == 1))
        self.server.denied.add("k")
        time.sleep(.15)
        self.server.denied.clear()
        time.sleep(.15)
        self.halt()
        self.watcher()
        time.sleep(.2)
        self.assertEqual(len(self.popups), 1)
        self.server.replies["k"] = [1, 2]
        self.assertTrue(until(lambda: len(self.popups) == 2))
        self.assertEqual(self.popups[1][1], "1 reply")

    def test_add_remove_and_broken_pairings(self):
        w = self.watcher()
        self.assertFalse(w.pairings)
        path = self.pair("river", "Agy", "a")
        other = self.pair("lake", "Agy", "b")
        bad = pc.profile_path("sea", "Agy")
        bad.write_text("{")
        w.scan()
        self.assertEqual(len(w.pairings), 2)
        self.assertEqual(w.snapshot()["pairings"][bad.name]["pairing"]["state"], "error")
        self.assertTrue(until(lambda: "poll" in self.server.calls["a"] and "poll" in self.server.calls["b"]))
        path.unlink()
        w.scan()
        time.sleep(.1)
        count = len(self.server.calls["a"])
        time.sleep(.1)
        self.assertEqual(len(self.server.calls["a"]), count)
        self.assertEqual(list(w.pairings), [other.name])

    def test_skip_a_game_with_its_own_listener(self):
        self.pair("river", "Codex", "a")
        self.pair("river-two", "Codex", "b")
        with patch.dict(os.environ, REVIEW_STUDIO_WATCHER_SKIP="river, other"):
            w = self.watcher()
        self.assertTrue(until(lambda: "poll" in self.server.calls["b"]))
        self.assertFalse(self.server.calls["a"])
        self.assertEqual(self.state(w, "river · Codex", "pairing"), "skipped")

    def test_receipt_says_where_it_was_shown_and_is_not_repeated(self):
        self.pair("river", "Claude", "k")
        self.server.jobs["k"] = [dict(id=9, claim_id=1, review_id=44, feedback_id=0, token="t" * 20, execute=False)]
        self.server.lose_receipt = True
        self.watcher()
        self.assertTrue(until(lambda: len(self.server.receipts["k"]) == 2))
        self.assertEqual(self.popups, [("river · Claude", "Review 44 has an update")])
        self.assertEqual({r["channel"] for r in self.server.receipts["k"]}, {"desktop"})

    def test_quota_reported_once_and_probed_once_for_all_games(self):
        reset = int(time.time()) + 600
        self.pair("river", "Agy", "a")
        self.pair("lake", "Agy", "b")
        rw.producer_quota.probe.return_value = reset
        with patch.object(rw.review_listener, "agy_quota_until", return_value=0):
            self.watcher()
            self.assertTrue(until(lambda: len(self.server.pauses) == 2))
            time.sleep(.1)
        self.assertEqual({(k, a["client"], a["reset_at"]) for k, a in self.server.pauses},
                         {("a", "agy", reset), ("b", "agy", reset)})
        self.assertEqual(len(self.server.pauses), 2)
        self.assertEqual(rw.producer_quota.probe.call_count, 1)

    @unittest.skipUnless(Path("/proc/locks").exists(), "Linux only")
    def test_skip_running_supervisor_and_listener(self):
        path = self.pair("river", "Codex", "k")
        self.server.replies["k"] = [1]
        self.assertFalse(pc.held("river", "Codex", ".watch"))
        with pc.hold(path.with_suffix(".watch")), pc.hold(path.with_suffix(".listen")):
            w = self.watcher()
            for check in ("inbox", "quota", "deliveries"):
                self.assertTrue(until(lambda: self.state(w, "river · Codex", check) == "skipped"), check)
            self.assertFalse(self.popups)
            self.assertNotIn("poll", self.server.calls["k"])
        # Items held back by the supervisor are announced after it exits.
        self.assertTrue(until(lambda: self.popups and "poll" in self.server.calls["k"]))

    def test_server_side_supervisor(self):
        self.pair("river", "Claude", "k")
        self.server.supervised, self.server.replies["k"] = True, [1]
        w = self.watcher()
        self.assertTrue(until(lambda: self.state(w, "river · Claude", "inbox") == "skipped"))
        self.assertFalse(self.popups)

    def test_read_only_calls(self):
        self.pair("river", "Codex", "k")
        self.watcher()
        self.assertTrue(until(lambda: len(self.server.calls["k"]) > 10))
        self.assertLessEqual(set(self.server.calls["k"]),
                             {"poll", "get_producer_brief", "get_inbox", "wait_for_producer_change"})


class Showing(unittest.TestCase):
    def test_channel_and_counts(self):
        with patch.object(rw.shutil, "which", return_value=None):
            self.assertEqual(rw.show("a", "b"), "log")
        with patch.object(rw.shutil, "which", return_value="x"), patch.object(rw.subprocess, "run") as run:
            self.assertEqual(rw.show("a", "b"), "desktop")
            run.side_effect = subprocess.CalledProcessError(1, "notify-send")
            self.assertEqual(rw.show("a", "b"), "log")
        self.assertEqual(rw.describe([("feedback", 1), ("feedback", 2), ("merge", 1, "x"), ("ready", 1)]),
                         "2 answers, 1 merge")
        self.assertEqual(rw.describe([("ready", 1), ("pool", 2, "x")]), "")
        self.assertEqual(rw.as_key(json.loads(json.dumps(("ready", None, 1, (("WO-1", 2),))))),
                         ("ready", None, 1, (("WO-1", 2),)))


if __name__ == "__main__":
    unittest.main()
