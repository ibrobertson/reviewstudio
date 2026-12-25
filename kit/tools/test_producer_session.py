"""Local recovery boundaries. All worktrees, processes and state are disposable."""
from pathlib import Path
import json
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import Mock, patch

from producer_session import Hold, Supervisor, stamp


class Recovery(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.state = self.root/"state"
        self.state.mkdir(mode=0o700)
        self.repo = self.root/"study"
        self.repo.mkdir()
        def git(*args):
            subprocess.run(["git", *args], cwd=self.repo, check=True, capture_output=True)
        git("init", "-b", "study")
        git("-c", "user.name=Producer", "-c", "user.email=test@example.invalid",
            "commit", "--allow-empty", "-m", "Start")
        self.plan = dict(project="bend",orders={"WO-401":dict(worktree=str(self.repo), remote="")})
        self.profile = dict(key_id=7, computer="host", url="http://localhost", key="fixture")
        self.runner = Supervisor(self.plan,self.state,self.profile,start=True)
        r = self.runner
        r.save(lease=dict(lease_id=4,fence=4,expires_at=stamp(time.time()+400)), grant=1, request=8)
        r.snapshot = Mock(return_value=dict(authorization=dict(session=dict(id=4,fence=4,holder_key_id=7,
                    recovery=dict(publications={}), client="codex",max_workers=1,scope=r.scope,grant_id=1,
                    occupied_workers=0, expires_at=r.state["lease"]["expires_at"])),
                    orders=[dict(wo="WO-401",version=1,claims=[],result_count=0,handoff=dict(checkpoint_id=1),
                                 review=dict(rounds=0,live=[]))]))
        r.report = Mock()
        r.save(task=dict(wo="WO-401",feedback=[],before=r.observe("WO-401")))

    def test_mid_edit_crash_preserves_local_work(self):
        child = subprocess.Popen([sys.executable, "-c", "import pathlib,time; pathlib.Path('local').write_text('keep'); time.sleep(5)"],
                                 cwd=self.repo, start_new_session=True)
        try:
            self.runner.save(pid=child.pid)
            for _ in range(100):
                if (self.repo/"local").exists():
                    break
                time.sleep(.02)
            with self.assertRaisesRegex(Hold, "process group"):
                self.runner.reconcile()
        finally:
            child.terminate()
            child.wait()
        self.runner.reconcile()
        saved = Supervisor(self.plan, self.state, self.profile)
        self.assertIsNone(saved.state["task"])
        self.assertIn("WO-401", saved.state["isolated"])
        self.assertIn("WO-401", saved.state["held"])
        self.assertNotIn("WO-401", saved.state["done"])
        self.assertEqual((self.repo/"local").read_text(), "keep")
        self.assertTrue(self.runner.state["locations"]["WO-401"]["dirty"])
        self.assertEqual(self.runner.state["attempt"],0)

    def test_retries_are_bounded_and_durable(self):
        r = self.runner
        for delay in (5,15,60):
            r.save(retry=None)
            r.reconcile()
            saved = Supervisor(self.plan,self.state,self.profile)
            self.assertAlmostEqual(saved.state["retry"]-time.time(), delay, delta=1)
        r.save(retry=None)
        with self.assertRaisesRegex(Hold,"three retries"):
            r.reconcile()
        with self.assertRaises(Hold):
            Supervisor(self.plan,self.state,dict(self.profile,key_id=8))

    def test_studio_hold_does_not_close_session(self):
        r = self.runner
        r.call = Mock(return_value={"requests":[dict(id=1,required=True)]})
        r.save(failure="hold")
        r.reconcile()
        r.call = Mock(return_value={"feedback":[]})
        r.orders["WO-376"] = r.plan["orders"]["WO-376"] = {}
        self.assertEqual(r.answers(), ("WO-376", []))
        self.assertIn("WO-401",r.state["held"])
        self.assertFalse(r.state.get("closed"))
        self.assertIsNone(r.state.get("retry"))

    def test_only_resolved_department_requirement_wakes_a_held_order(self):
        r = self.runner
        r.save(held={"WO-401":[1]})
        for state in ("open","cancelled","escalated","resolved"):
            r.call = Mock(return_value={"requests":[dict(id=1,required=True,state=state)]})
            r.check_departments()
            self.assertEqual("WO-401" in r.state["held"], state != "resolved")

    def test_missing_shutdown_or_new_remote_never_retries(self):
        r = self.runner
        r.save(pid=-1)
        with self.assertRaisesRegex(Hold, "process group"):
            r.reconcile()
        r.save(pid=None)
        with patch.object(r, "local",return_value=(r.local("WO-401")[0],"a"*40)):
            r.reconcile()
        self.assertIn("WO-401", r.state["isolated"])
        self.assertIsNone(r.state["retry"])
        self.assertIsNone(r.state["task"])

    def test_dirty_hold_cannot_be_reopened_by_new_question_or_feedback(self):
        r = self.runner
        (self.repo/"probe").write_text("preserve")
        r.save(failure="hold")
        r.reconcile()
        r.call = Mock(return_value={"feedback":[dict(work_order="WO-401", round_live=True,
                                                    next_action="revise", id=42)]})
        r.orders["WO-376"] = r.plan["orders"]["WO-376"] = {}
        brief = dict(needs=[dict(wo="WO-401", kind="creative_question", editor_result_id=12)])
        self.assertEqual(r.answers(brief), ("WO-376", []))
        self.assertEqual(r.state["seen"], [])
        self.assertEqual((self.repo/"probe").read_text(), "preserve")

    def test_published_review_with_edits_is_never_replayed(self):
        r = self.runner
        (self.repo/"probe").touch()
        r.snapshot.return_value["authorization"]["session"]["recovery"]["publications"]["WO-401"] = "review-1"
        r.save(failure="complete")
        r.reconcile()
        self.assertEqual(r.state["isolated"]["WO-401"]["observed"]["publication"], "review-1")
        self.assertIsNone(r.state["task"])
        self.assertIsNone(r.state["retry"])

    def test_dirty_checkout_cannot_mask_occupied_slot_or_access_failure(self):
        r = self.runner
        (self.repo/"probe").touch()
        lease = r.snapshot.return_value["authorization"]["session"]
        lease["occupied_workers"] = 1
        with self.assertRaisesRegex(Hold, "current worker"):
            r.reconcile()
        lease["occupied_workers"] = 0
        r.save(failure="repair")
        with self.assertRaisesRegex(Hold, "runner access"):
            r.reconcile()
        self.assertEqual(r.state["held"], {})
        self.assertEqual(r.state["task"]["wo"], "WO-401")

    def test_dirty_before_launch_or_retry_skips_only_that_order(self):
        r = self.runner
        r.beat, r.launch = Mock(), Mock()
        r.save(failure="failed", retry=time.time()-1)
        (self.repo/"probe").touch()
        r.turn("WO-401", [])
        self.assertIn("WO-401", r.state["isolated"])
        self.assertIsNone(r.state["retry"])
        r.launch.assert_not_called()

    def test_scope_and_work_needing_attention(self):
        r = self.runner
        r.call = Mock(return_value={"feedback":[]})
        brief = dict(needs=[dict(wo="WO-777",kind="ready"),dict(wo="WO-401",kind="creative_question",
                  editor_result_id=36)],startup=dict(handoff_flags=[]))
        r.save(held={"WO-401":[]})
        self.assertEqual(r.answers(brief), ("WO-401",[]))
        r.save(editor_attempted={"WO-401":36})
        self.assertEqual(r.answers(brief), (None,[]))
        r.save(held={})
        brief["startup"]["handoff_flags"] = [dict(wo="WO-401",code="WORKER_UNCONFIRMED")]
        self.assertEqual(r.answers(brief), (None,[]))
        with self.assertRaises(Hold):
            r.provision("WO-777")

    def test_unrecorded_turn_holds_one_order(self):
        r = self.runner
        r.call = Mock(return_value={"requests":[]})
        r.save(failure="complete")
        r.reconcile()
        self.assertIn("WO-401", r.state["held"])
        self.assertIn("No recorded result", r.state["hold_notes"]["WO-401"])
        self.assertIsNone(r.state["task"])

    def expire_child(self, *, check=False, alive=False, tail="", kill=False):
        r = self.runner
        r.deadline = 5000
        r.orders["WO-401"]["task"] = "Inspect the fixture"
        r.beat = Mock()
        r.observe = Mock(return_value=r.state["task"]["before"])
        child = Mock(pid=1234)
        child.poll.return_value = None
        child.wait.side_effect = [subprocess.TimeoutExpired("codex", 8)] + (
            [subprocess.TimeoutExpired("codex", 5), -9] if kill else [-15])

        def spawn(*args, **kwargs):
            kwargs["stdout"].write(tail.encode())
            return child

        def signal_group(pid, sig):
            self.assertEqual(pid, child.pid)
            journal = json.loads(r.file.read_text())
            self.assertEqual(journal["pid"], pid)
            if not check:
                self.assertEqual(journal["failure"], "timeout")
            self.signals.append(sig)

        self.signals = []
        with (patch("producer_session.subprocess.Popen", side_effect=spawn),
              patch("producer_session.os.killpg", side_effect=signal_group),
              patch("producer_session.live_group", return_value=alive, side_effect=None if isinstance(alive, bool) else alive),
              patch("producer_session.time.sleep"),
              patch("producer_session.time.monotonic", side_effect=[0, 0, 0, 3601])):
            if check:
                r.launch("WO-401", "check", check=True)
            else:
                r.turn("WO-401", [])

    def test_timeout_preserves_unconfirmed_turn_even_without_edits(self):
        r = self.runner
        r.state["task"]["feedback"] = [7]
        self.expire_child(kill=True)
        self.assertEqual(self.signals, [signal.SIGTERM, signal.SIGKILL])
        saved = Supervisor(self.plan, self.state, self.profile).state
        self.assertEqual(saved["isolated"]["WO-401"]["failure"], "timeout")
        self.assertEqual(saved["isolated"]["WO-401"]["task"]["feedback"], [7])
        self.assertFalse(saved["seen"] or saved["done"] or saved["task"] or saved["retry"])
        r.call = Mock(return_value={"feedback":[]})
        r.orders["WO-376"] = r.plan["orders"]["WO-376"] = {}
        self.assertEqual(r.answers(), ("WO-376", []))

    def test_timeout_allows_helpers_to_finish_stopping(self):
        self.expire_child(alive=[True, True, False, False])
        self.assertIn("WO-401", self.runner.state["isolated"])

    def test_timeout_requires_confirmed_shutdown_and_free_slot(self):
        r = self.runner
        with self.assertRaisesRegex(Hold, "process group"):
            self.expire_child(alive=True)
        self.assertEqual(r.state["pid"], 1234)
        self.assertEqual(r.state["failure"], "timeout")
        r.observe = Supervisor.observe.__get__(r)
        lease = r.snapshot.return_value["authorization"]["session"]
        lease["occupied_workers"] = 1
        with patch("producer_session.live_group", return_value=False):
            with self.assertRaisesRegex(Hold, "current worker"):
                r.reconcile()
            lease["occupied_workers"] = 0
            lease["fence"] += 1
            with self.assertRaisesRegex(Hold, "stopped or replaced"):
                r.reconcile()
        self.assertFalse(r.state["held"])
        self.assertEqual(r.state["task"]["wo"], "WO-401")

    def test_timeout_with_saved_review_does_not_republish(self):
        r = self.runner
        r.snapshot.return_value["authorization"]["session"]["recovery"]["publications"]["WO-401"] = "saved"
        r.save(failure="timeout")
        r.reconcile()
        self.assertEqual(r.state["done"], ["WO-401"])
        self.assertIsNone(r.state["retry"])
        self.assertIn("Review saved", r.state["last_result"])
        self.assertFalse(r.state["held"])

    def test_timeout_with_access_error_stops(self):
        with self.assertRaisesRegex(Hold, "access error"):
            self.expire_child(tail="interactive approval is unavailable")
        self.assertEqual(self.runner.state["failure"], "repair")
        self.assertFalse(self.runner.state["held"])

    def test_startup_timeout_stops(self):
        with self.assertRaisesRegex(Hold, "startup check timed out"):
            self.expire_child(check=True)
        self.assertEqual(self.signals, [signal.SIGTERM])
        self.assertFalse(self.runner.state.get("failure"))

    def test_repair_does_not_clear_unreconciled_timeout(self):
        r = self.runner
        r.save(failure="timeout")
        r.connect, r.preflight = Mock(), Mock()
        r.deadline = time.monotonic() + 15
        r.run(repair=True)
        r.preflight.assert_not_called()
        self.assertIn("WO-401", r.state["isolated"])
        self.assertFalse(r.state["retry"])

    def test_persistent_denial_and_expiry(self):
        r = self.runner
        r.save(failure="repair")
        with self.assertRaisesRegex(Hold,"repair"):
            r.reconcile()
        r.save(failure=None)
        r.state["lease"]["expires_at"]=stamp(time.time()+10)
        r.snapshot.return_value["authorization"]["session"]["expires_at"]=r.state["lease"]["expires_at"]
        with self.assertRaisesRegex(Hold,"Insufficient"):
            r.reconcile()


if __name__ == "__main__":
    unittest.main()
