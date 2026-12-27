"""Temporary storage tests operate only on disposable projects."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock

import development_storage as store


def snapshot(**changes):
    order = dict(wo="WO-349", claims=[], worker_state="none", stage="done")
    return dict(project="river", orders=[dict(order, **changes)], conflicts=[])


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux cleanup checks")
class DevelopmentStorage(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.home = Path(td.name).resolve()
        for ctx in (patch.object(Path, "home", return_value=self.home),
                    patch.object(store, "QUIET", 0), patch.object(store, "open_paths", return_value=set())):
            ctx.start()
            self.addCleanup(ctx.stop)
        self.order = store.order_dir("river", "WO-349")
        self.cache = self.order / "cache/shader_cache/test/a.cache"
        self.cache.parent.mkdir(parents=True)
        self.cache.write_bytes(b"generated")
        self.f = self.order / "frames/camera"
        self.f.mkdir(parents=True)
        self.frame = self.f / "t0001.rgb"
        self.frame.write_bytes(b"rgb")
        self.video = self.home / "final.mkv"
        self.video.write_bytes(b"finished")

    def sweep(self, snap=None):
        return store.sweep("river", lambda *a, **kw: snapshot() if snap is None else snap)

    def receipt(self):
        with patch.object(store, "verify_video") as check:
            store.seal(self.order, self.f, self.video, store.frames(self.f))
            check.assert_called_once()

    def test_retirement_requires_done_no_claim_no_live_worker_and_known_project(self):
        for state in [snapshot(stage="ready"), snapshot(stage="blocked"), snapshot(claims=[{}]),
                      snapshot(worker_state="live"), snapshot(integration_holds=[1]),
                      dict(snapshot(), conflicts=[{"wo":"WO-349"}]), dict(snapshot(), project="other"),
                      dict(snapshot(), orders=[]), {}, dict(snapshot(), orders=snapshot()["orders"] * 2)]:
            self.assertEqual(self.sweep(state)["freed_bytes"], 0)
        store.sweep("river", Mock(side_effect=TimeoutError()))
        self.assertTrue(self.cache.exists())
        self.assertEqual(self.sweep()["freed_bytes"], 9)
        self.assertTrue(self.frame.exists())
        self.assertTrue(self.video.exists())

    def test_unverified_evidence_and_recent_or_open_files_are_protected(self):
        self.receipt()
        with patch.object(store, "QUIET", 3600):
            self.assertEqual(self.sweep()["freed_bytes"], 0)
        with patch.object(store, "open_paths", return_value={self.frame}):
            self.assertEqual(self.sweep()["freed_bytes"], 0)
        self.video.write_bytes(b"changed")
        self.sweep()
        self.assertTrue(self.frame.exists())
        self.receipt()
        self.frame.write_bytes(b"changed")
        self.sweep()
        self.assertTrue(self.frame.exists())
        self.receipt()
        self.video.unlink()
        self.sweep()
        self.assertTrue(self.frame.exists())

    def test_cleanup_keeps_only_the_verified_output_and_non_frames(self):
        self.receipt()
        log = self.f / "capture.log"
        log.write_bytes(b"keep")
        self.assertEqual(self.sweep()["freed_bytes"], 12)
        self.assertFalse(self.frame.exists())
        self.assertTrue(self.video.is_file())
        self.assertTrue(log.is_file())
        self.assertEqual(self.sweep()["freed_bytes"], 0)

    def test_kernel_blocks_cleanup_of_unlisted_open_files(self):
        with self.cache.open("rb") as reader:
            self.assertEqual(self.sweep()["freed_bytes"], 0)
            self.assertTrue(self.cache.exists())
            self.assertEqual(reader.read(), b"generated")
        self.assertEqual(self.sweep()["freed_bytes"], 9)

    def test_no_links_or_traversal(self):
        with self.assertRaises(ValueError):
            store.order_dir("../river", "WO-349")
        with self.assertRaises(ValueError):
            store.order_dir("river", "../WO-349")
        (self.order / "frames/other").symlink_to(self.home)
        with self.assertRaises(ValueError):
            store.frames(self.order / "frames/other")
        self.cache.unlink()
        self.cache.symlink_to(self.video)
        self.sweep()
        self.assertTrue(self.video.exists())
        self.assertTrue(self.cache.is_symlink())
        self.cache.unlink()
        os.link(self.video, self.cache)
        self.sweep()
        self.assertTrue(self.cache.exists())

    def test_budget_counts_other_orders_not_other_projects(self):
        store.write(self.order.parent / "budget.json", {"limit_mb": 1})
        other = store.order_dir("river", "WO-020")
        (other / "hold").write_bytes(b"x" * store.MIB)
        self.assertFalse(store.capture_room(self.order, 10))
        self.assertTrue(store.capture_room(store.order_dir("sea", "WO-349"), 10))
        self.assertTrue(self.sweep()["over_budget"])
        self.assertTrue((other / "hold").is_file())

    def test_checkout_cache_only_ignored_products_in_same_linked_worktree(self):
        repo = self.home / "repo"
        repo.mkdir()
        def git(*args):
            subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True)
        git("init", "-b", "main")
        (repo / ".gitignore").write_text(".godot/\n")
        git("add", ".gitignore")
        git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-m", "base")
        tree = self.home / "linked"
        git("worktree", "add", "-b", "study", str(tree))
        env = store.environment("river", "WO-349", tree)
        self.assertEqual(env["REVIEW_STUDIO_SCRATCH"], str(self.order))
        imp = tree / ".godot/imported"
        imp.mkdir(parents=True)
        keep = imp / "original.glb"
        keep.write_bytes(b"keep")
        artifact = imp / ("grass.png-" + "a"*32 + ".ctex")
        artifact.write_bytes(b"generated")
        self.sweep()
        self.assertTrue(keep.exists())
        self.assertFalse(artifact.exists())
        artifact.write_bytes(b"generated")
        git("-C", str(tree), "switch", "-c", "other")
        self.sweep()
        self.assertTrue(artifact.exists())
        with self.assertRaises(ValueError):
            store.checkout(repo)

    def test_seal_requires_validation_and_a_separate_deliverable(self):
        with patch.object(store, "verify_video", side_effect=ValueError("decode failed")):
            with self.assertRaises(ValueError):
                store.seal(self.order, self.f, self.video, store.frames(self.f))
        self.assertFalse(list(self.order.glob(".verified*")))
        with self.assertRaises(ValueError):
            store.seal(self.order, self.f, self.f / "final.mp4", store.frames(self.f))

    def test_status_is_local_and_no_query_for_empty_game(self):
        store.monitor("sea", Mock(side_effect=AssertionError("unnecessary call")))
        status = json.loads((store.root("sea") / "status.json").read_text())
        self.assertEqual(status["cleanup"], "idle")
        self.assertEqual(status["limit_bytes"], 8192 * store.MIB)
        self.assertGreater(status["disk_free_bytes"], 0)
