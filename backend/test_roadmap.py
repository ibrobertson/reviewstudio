"""Run from backend with python -m unittest test_roadmap. Only temporary databases are used."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException
import db
import roadmap as rm
from auth import Actor, Grant


def command(model, version=0, **fields):
    return model(expected_version=version, idempotency_key=uuid4().hex, **fields)


class RoadmapTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        paths = patch.multiple(db, DATA_DIR=root, DB_PATH=root / "studio.db", UPLOADS_DIR=root / "uploads",
                               REDLINES_DIR=root / "redlines", TICKETS_DIR=root / "tickets")
        paths.start()
        self.addCleanup(paths.stop)
        # A populated pre-roadmap installation, including a real checkout with unknown agent metadata.
        with patch.object(rm, "init_schema"), patch("state_tracking.install"):
            db.init_db()
        self.owner = Actor("friend", user_id=1, owned_projects={"river", "lake"})
        self.agent = Actor("agent", user_id=1, api_key_id=9, scoped_project_slug="river",
                           owned_projects={"river", "lake"})
        self.lead = Actor("friend", user_id=2, grants=[Grant("project", "river", "river", "lead")])
        with db.get_conn() as c:
            for name in ("director", "lead"):
                c.execute("""INSERT INTO users(username,display_name,password_hash,created_at)
                             VALUES (?,?,'dummy',?)""", (name, name, db.utc_now()))
            for game in ("river", "lake"):
                c.execute("""INSERT INTO projects(slug,name,departments_json,owner_user_id,created_at,
                             roadmap_html,next_wo_number) VALUES (?,?,'[]',1,?,'<p>Original plan</p>',400)""",
                          (game, game, db.utc_now()))
                for wo in (["WO-338", "WO-341", "WO-377"] if game == "river" else ["WO-338", "WO-404"]):
                    c.execute("""INSERT INTO production_orders(project_slug,wo,title,stage,updated_at)
                                 VALUES (?,?,?,'done',?)""", (game, wo, wo, db.utc_now()))
            c.execute("""INSERT INTO claims(project_slug,target_type,target_id,work_order,claimed_by_user_id,
                         claimed_at,heartbeat_at,expires_at) VALUES ('river','wo','WO-377','WO-377',1,?,?,?)""",
                      (db.utc_now(), db.utc_now(), db.utc_now()))
        db.init_db()

    def write(self, cmd, actor=None, game="river"):
        with db.get_conn(immediate=True) as c:
            return rm.apply_change(c, game, actor or self.owner, cmd)

    def scalar(self, sql):
        with db.get_conn() as c:
            return c.execute(sql).fetchone()[0]

    def refused(self, status, cmd, actor=None, game="river"):
        with self.assertRaises(HTTPException) as error:
            self.write(cmd, actor, game)
        self.assertEqual(error.exception.status_code, status, error.exception.detail)

    def milestone(self, item_id="M1", game="river"):
        return self.write(command(rm.Item, kind="milestone", item_id=item_id, title="First playable",
                                  outcome_md="One river", criteria=["Play the loop"], state="confirmed"), game=game)

    def feature(self, **overrides):
        fields = dict(kind="feature", milestone_id="M1", title="Mend", outcome_md="Correct the drift",
                      criteria=["Keep the fly in the water"], state="confirmed")
        return command(rm.Item, **{**fields, **overrides})

    def accept(self, target_id="F-001", target="item", revision=1, **kwargs):
        if target == "item" and target_id.startswith("F-"):
            kwargs.setdefault("milestone_id", "M1")
        return command(rm.Decision, target=target, target_id=target_id, revision=revision,
                       decision="accepted", evidence_md="Playtest passed", **kwargs)

    def test_upgrade_restart_rollback_and_removal(self):
        self.assertEqual(self.scalar("SELECT count(*) FROM roadmap_items"), 0)
        self.milestone()
        self.write(self.feature())
        self.write(self.accept())
        self.write(command(rm.Priority, current_milestone="M1", priority_md="First bend"))
        self.write(command(rm.Document, document_id="brief", kind="brief", title="Brief",
                           body_md="# Original", item_ids=["F-001"], work_orders=["WO-338"]))
        self.write(self.accept("brief", "document"))
        self.write(command(rm.FeatureOrder, milestone_id="M1", feature_id="F-001", wo="WO-338", state="confirmed"))
        db.init_db()
        self.assertEqual(self.scalar("SELECT count(*) FROM roadmap_migrations"), len(rm._MIGRATIONS))
        self.assertEqual(self.scalar("SELECT roadmap_html FROM projects LIMIT 1"), "<p>Original plan</p>")
        self.assertEqual(self.scalar("SELECT next_wo_number FROM projects LIMIT 1"), 400)
        self.assertEqual(self.scalar("SELECT count(*) FROM production_orders"), 5)
        with db.get_conn() as c:
            self.assertFalse(c.execute("PRAGMA foreign_key_check").fetchall())
            with sqlite3.connect(":memory:") as copy:
                c.backup(copy)
                self.assertEqual(copy.execute("SELECT count(*) FROM studio_decisions").fetchone()[0], 2)
                self.assertEqual(copy.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            c.execute("DELETE FROM projects WHERE slug='river'")
            self.assertFalse(c.execute("PRAGMA foreign_key_check").fetchall())
            for table in (*rm._HISTORY, "roadmap_feature_orders", "production_events"):
                self.assertFalse(c.execute(f"SELECT 1 FROM {table}").fetchall(), table)
            self.assertEqual(c.execute("SELECT count(*) FROM production_orders").fetchone()[0], 2)

    def test_failed_install_is_atomic(self):
        with sqlite3.connect(":memory:") as c:
            c.execute("CREATE TABLE roadmap_dependencies(id TEXT)")
            with self.assertRaises(sqlite3.OperationalError), c:
                rm.init_schema(c)
            self.assertIsNone(c.execute("SELECT 1 FROM sqlite_master WHERE name='roadmap_items'").fetchone())
            self.assertIsNone(c.execute("SELECT 1 FROM sqlite_master WHERE name='roadmap_migrations'").fetchone())

    def test_supporting_work_does_not_change_acceptance_counts(self):
        self.milestone()
        self.write(self.feature(supporting=True))
        self.write(self.accept())
        self.assertEqual(self.scalar("SELECT supporting_features FROM roadmap_progress"), 1)
        self.assertEqual(self.scalar("SELECT feature_count FROM roadmap_progress"), 0)
        self.assertEqual(self.scalar("SELECT accepted_features FROM roadmap_progress"), 0)
        self.write(self.feature(item_id="F-001", version=1))
        self.assertEqual(self.scalar("SELECT supporting_features FROM roadmap_progress"), 1)
        self.write(self.feature(item_id="F-001", version=2, supporting=False))
        self.assertEqual(self.scalar("SELECT feature_count FROM roadmap_progress"), 1)
        self.assertEqual(self.scalar("SELECT accepted_features FROM roadmap_progress"), 0)

    def test_feature_and_milestone_decisions(self):
        self.milestone()
        self.milestone("M2")
        self.write(self.feature(state="proposed"))
        self.refused(409, self.accept())
        self.write(self.feature(item_id="F-001", version=1))
        self.write(command(rm.FeatureOrder, milestone_id="M1", wo="WO-338", feature_id="F-001", state="proposed"))
        self.assertEqual(self.scalar("SELECT count(*) FROM roadmap_confirmed_orders"), 0)
        self.write(command(rm.FeatureOrder, milestone_id="M1", version=1, wo="WO-338", feature_id="F-001", state="confirmed"))
        self.assertEqual(self.scalar("SELECT count(*) FROM roadmap_confirmed_orders"), 1)
        accepted = "SELECT accepted_features FROM roadmap_progress WHERE milestone_id='M1'"
        self.assertEqual(self.scalar(accepted), 0)  # linked WO is done
        choice = self.accept(revision=2, check_evidence={"1": "One uninterrupted drift"})
        self.refused(403, choice, self.agent)
        self.refused(403, choice, self.lead)
        self.refused(422, self.accept(revision=2, check_evidence={"2": "wrong check"}))
        self.write(choice)
        self.assertEqual(self.scalar(accepted), 1)
        self.refused(409, self.accept(revision=2))
        self.assertIsNone(self.scalar("SELECT milestone_decision FROM roadmap_progress WHERE milestone_id='M1'"))
        self.assertEqual(self.scalar("SELECT evidence_md FROM roadmap_checks WHERE item_id='F-001'"),
                         "One uninterrupted drift")
        self.refused(403, self.accept("M1"), self.lead)
        self.refused(403, self.accept("M1"), self.agent)
        self.write(self.accept("M1"))
        self.write(self.feature(item_id="F-001", milestone_id="M2", criteria=["Verify twice"]))
        self.assertEqual(self.scalar("SELECT count(*) FROM roadmap_items WHERE kind='feature'"), 1)
        self.assertEqual(self.scalar("SELECT sum(feature_count) FROM roadmap_progress"), 2)
        self.assertEqual(self.scalar("SELECT count(*) FROM roadmap_confirmed_orders"), 1)
        self.write(command(rm.FeatureOrder, milestone_id="M2", feature_id="F-001", wo="WO-338", state="confirmed"))
        self.assertEqual(self.scalar("SELECT count(*) FROM roadmap_confirmed_orders"), 2)
        self.assertEqual(self.scalar("SELECT count(DISTINCT wo) FROM roadmap_confirmed_orders"), 1)
        self.assertEqual(self.scalar("SELECT sum(accepted_features) FROM roadmap_progress"), 1)
        self.refused(422, self.accept(milestone_id=None))
        self.write(self.accept(milestone_id="M2"))
        self.assertEqual(self.scalar("SELECT sum(accepted_features) FROM roadmap_progress"), 2)
        self.write(self.feature(version=1, item_id="F-001", milestone_id="M2", criteria=["Check in wind"]))
        self.assertEqual(self.scalar("SELECT sum(accepted_features) FROM roadmap_progress"), 1)
        self.assertEqual(self.scalar(accepted), 1)
        self.assertEqual(self.scalar("SELECT count(*) FROM studio_decisions"), 3)
        self.refused(409, self.accept(milestone_id="M2"))
        self.assertEqual(self.scalar("SELECT milestone_decision FROM roadmap_progress WHERE milestone_id='M1'"), "accepted")
        self.assertEqual(self.scalar("SELECT milestone FROM production_orders WHERE wo='WO-338' LIMIT 1"), "")

    def test_priorities_and_explicit_reopening(self):
        self.milestone()
        self.write(self.feature())
        self.write(command(rm.Priority, current_milestone="M1", priority_md="Art"))
        self.write(command(rm.Priority, 1, current_milestone="M1", priority_md="Drift"))
        self.assertEqual(self.scalar("SELECT priority_md FROM roadmap_current_priority"), "Drift")
        self.refused(409, command(rm.Priority, 1, current_milestone="M1", priority_md="Stale"))
        self.refused(422, command(rm.Priority, 2, current_milestone="F-001", priority_md="Invalid"))
        self.write(self.accept())
        self.write(command(rm.Decision, 1, target="item", target_id="F-001", milestone_id="M1",
                           revision=1, decision="reopened", evidence_md="New test failed"))
        self.assertEqual(self.scalar("SELECT accepted_features FROM roadmap_progress"), 0)
        self.write(self.accept(version=2))
        self.assertEqual(self.scalar("SELECT accepted_features FROM roadmap_progress"), 1)
        self.assertEqual(self.scalar("SELECT count(*) FROM studio_decisions"), 3)

    def test_dependencies_and_shared_checkout(self):
        def edge(a, b, version=0, state="confirmed"):
            return command(rm.Dependency, version, waiting_wo="WO-"+a, prerequisite_wo="WO-"+b,
                           state=state, reason_md="Integration required")
        self.write(edge("338", "377"))
        self.write(edge("341", "377"))
        self.write(edge("338", "341"))
        self.refused(409, edge("338", "377"))
        self.refused(422, edge("377", "377"))
        self.refused(422, edge("377", "404"))
        self.refused(422, edge("377", "338"))
        self.write(edge("377", "338", state="proposed"))
        self.refused(422, edge("377", "338", 1))
        self.write(edge("338", "377", 1, "resolved"))
        self.refused(422, edge("377", "338", 1))  # indirect via WO-341
        self.write(edge("341", "377", 1, "resolved"))
        self.write(edge("377", "338", 1))
        self.assertEqual(self.scalar("SELECT count(*) FROM roadmap_active_blockers"), 2)
        self.assertEqual(self.scalar("SELECT count(*) FROM claims"), 1)
        self.assertEqual(self.scalar("SELECT agent_name FROM claims"), "")
        self.assertEqual(self.scalar("SELECT count(*) FROM production_events"), 7)

    def test_markdown_and_history(self):
        self.milestone()
        def edit(version, body, wo="WO-338"):
            return command(rm.Document, version, document_id="design/drift", kind="design",
                           title="Drift", body_md=body, item_ids=["M1"], work_orders=[wo])
        first = "# Drift\n\n**Keep slack** · 水\n"
        self.write(edit(0, first), self.agent)
        self.refused(403, self.accept("design/drift", "document"), self.agent)
        self.write(self.accept("design/drift", "document"))
        self.write(edit(1, "Draft", "WO-341"))
        self.assertEqual(self.scalar("SELECT body_md FROM studio_document_revisions WHERE revision=1"), first)
        self.assertEqual(self.scalar("SELECT approval_status FROM studio_current_documents"), "pending_approval")
        self.assertEqual(self.scalar("SELECT body_md FROM studio_current_documents"), "Draft")
        self.assertEqual(self.scalar("SELECT author_key_id FROM studio_document_revisions WHERE revision=1"), 9)
        self.refused(409, edit(1, "Stale"))
        self.refused(409, self.accept("design/drift", "document"))
        self.write(self.accept("design/drift", "document", 2))
        self.assertEqual(self.scalar("SELECT approval_status FROM studio_current_documents"), "accepted")
        with db.get_conn(immediate=True) as c:
            with self.assertRaises(HTTPException):
                rm.apply_change(c, "river", self.owner, edit(2, "Bad link", "WO-404"))
            for table in ("studio_document_revisions", "studio_document_links", "studio_decisions"):
                with self.assertRaises(sqlite3.IntegrityError):
                    c.execute(f"DELETE FROM {table}")
            with self.assertRaises(sqlite3.IntegrityError):
                c.execute("UPDATE studio_document_revisions SET body_md='Overwrite'")
        self.assertEqual(self.scalar("SELECT count(*) FROM studio_document_revisions"), 2)
        self.assertEqual(self.scalar("SELECT count(*) FROM studio_document_links"), 4)
        self.assertEqual(self.scalar("SELECT count(*) FROM production_events"), 5)

    def test_isolation_concurrency_and_retries(self):
        self.milestone()
        self.milestone(game="lake")
        self.refused(403, self.feature(), self.agent, "lake")
        self.refused(403, self.feature(), Actor("share", user_id=1, owned_projects={"river"}))
        self.write(self.feature(), game="lake")
        self.refused(422, command(rm.FeatureOrder, milestone_id="M1", wo="WO-338", feature_id="F-001", state="confirmed"))
        cmd = self.feature()
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(self.write, [cmd, cmd]))
            self.assertEqual(sum(bool(r.get("replayed")) for r in results), 1)
            self.assertEqual(results[0]["event_seq"], results[1]["event_seq"])
            self.refused(409, cmd.model_copy(update={"title": "Different"}))
            more = list(pool.map(self.write, [self.feature(), self.feature()]))
            self.assertEqual({r["item_id"] for r in more}, {"F-002", "F-003"})
            def change(title):
                try:
                    self.write(self.feature(version=1, item_id="F-001", outcome_md=title))
                    return 200
                except HTTPException as exc:
                    return exc.status_code
            self.assertEqual(sorted(pool.map(change, ["First", "Second"])), [200, 409])
        self.assertEqual(self.scalar("SELECT count(*) FROM roadmap_revisions WHERE project_slug='river'"), 5)


if __name__ == "__main__":
    unittest.main()
