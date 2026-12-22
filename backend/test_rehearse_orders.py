"""Rehearse a pinned import without touching the source database or dirty game files."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import db
import production
import order_pilot
import migrate_knowledge as migration
from auth import Actor
import rehearse_orders as trial


class RehearsalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.repo = root / "game"
        self.path = self.repo / trial.ROOT
        self.path.mkdir(parents=True)
        paths = patch.multiple(db, DATA_DIR=root, DB_PATH=root / "copy.db", UPLOADS_DIR=root / "uploads",
                               REDLINES_DIR=root / "redlines", TICKETS_DIR=root / "tickets")
        paths.start()
        self.addCleanup(paths.stop)
        db.init_db()
        self.git("init", "-q")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test" + "@example.invalid")
        self.files = {}
        for i in range(5):
            wo = f"WO-{i:03}"
            path = self.path / (wo + ("-template.md" if not i else "-example.md"))
            self.files[wo] = path
            body = "## Goal\nTest the flow.\n" if i != 4 else ""
            path.write_text(f"# {wo} · Flow\n\n| | |\n|---|---|\n| Status | ready |\n\n{body}")
        commit = self.commit()
        with db.get_conn() as c:
            c.execute("INSERT INTO users(id,username,display_name,password_hash,created_at) VALUES (1,'a','A','!','')")
            c.execute("""INSERT INTO projects(slug,name,departments_json,owner_user_id,created_at)
                         VALUES ('river','River','[]',1,'')""")
            for wo, path in self.files.items():
                if wo == "WO-000":
                    continue
                git = json.dumps(dict(file=path.relative_to(self.repo).as_posix(), merged=wo == "WO-002"))
                c.execute("""INSERT INTO production_orders(project_slug,wo,title,dept,stage,source_commit,
                             git_json,updated_at,ops_version) VALUES ('river',?,'Flow','art',?,?,?,'',1)""",
                          (wo, "done" if wo == "WO-002" else "ready", commit, git))
            c.execute("""INSERT INTO reviews(id,project_slug,title,work_order,status,created_at,updated_at,
                         branch,commit_sha,answered_by_user_id) VALUES ('round','river','Flow','WO-003',
                         'approved','','','branch',?,1)""", (commit,))
            c.execute("""INSERT INTO claims(project_slug,target_type,target_id,work_order,claimed_by_user_id,
                         state,claimed_at,heartbeat_at,expires_at,submitted_review,branch) VALUES
                         ('river','wo','WO-003','WO-003',1,'in_review','','','','round','branch')""")

    def git(self, *args):
        return subprocess.check_output(["git", "-C", self.repo, *args]).decode().strip()

    def commit(self):
        self.git("add", ".")
        self.git("commit", "-qm", "Example")
        return self.git("rev-parse", "HEAD")

    def test_import(self):
        p = self.files["WO-002"]
        p.write_text(p.read_text().replace("| Status | ready |", "| Status | done |\n| Blocked by | WO-001 |"))
        rev = self.commit()
        p.write_text("uncommitted change")
        result = trial.rehearse(db.DB_PATH, "river", self.repo, rev)
        self.assertEqual(result["matched"], 4)
        self.assertEqual(result["documents"], 8)
        self.assertEqual(result["dependencies"], {"WO-002": "WO-001"})
        self.assertEqual(result["empty"], ["WO-004"])
        self.assertEqual(result["bulk_changes"]["merge_queue"], ["WO-003"])
        self.assertNotIn("merged", result["bulk_changes"])
        self.assertFalse(result["guarded_changes"])
        self.assertFalse(result["batch_changes"])
        self.assertEqual(result["first_batch"], ["WO-001"])
        self.assertEqual(p.read_text(), "uncommitted change")
        self.assertEqual(production.norm_review("`reviews/round/` (previous review)"), "round")
        with db.get_conn() as c:
            for table in ("studio_documents", "native_work_orders", "roadmap_dependencies", "production_events"):
                self.assertEqual(c.execute("SELECT count(*) FROM " + table).fetchone()[0], 0)

    def test_activate_and_retry(self):
        commit = self.git("rev-parse", "HEAD")
        with db.get_conn() as c:
            c.execute("INSERT INTO production_settings VALUES ('river','reviewstudio','','test')")
            batch = order_pilot.prepare(c, "river", self.repo, commit, ["WO-001"])
            bad = order_pilot.prepare(c, "river", self.repo, commit, ["WO-001", "WO-003"])
        with self.assertRaises(ValueError), db.get_conn(immediate=True) as c:
            order_pilot.apply(c, bad)
        with db.get_conn(immediate=True) as c:
            self.assertFalse(c.execute("SELECT 1 FROM native_work_orders").fetchone())
            result = order_pilot.apply(c, batch)
            self.assertEqual(result["orders"], ["WO-001"])
        with db.get_conn(immediate=True) as c:
            self.assertTrue(order_pilot.apply(c, batch)["replayed"])
            self.assertEqual(c.execute("SELECT count(*) FROM work_order_sources").fetchone()[0], 2)
            stale = production.OrdersImport(format="reviewstudio.work-orders", version=1, idempotency_key="old-publish",
                orders=[dict(id="WO-001", file=batch["items"]["WO-001"]["path"], title="Stale", status="done")])
            result = production.import_orders(c, "river", Actor("owner", user_id=1), stale)
            self.assertEqual(result["skipped_native"], ["WO-001"])
            self.assertEqual(result["conflicts"], [])
            row = production.order_states(c, "river")["WO-001"]
            self.assertEqual((row["title"], row["stage"], row["brief_revision"]), ("Flow", "ready", 1))
            self.assertEqual([r["work_order"] for r in trial.team.queue(c, "river")], ["WO-003"])

    def test_complete_migration(self):
        # Preserve a completed order, a queued round and a header-only WO with an exact backlog reference.
        file = self.files["WO-004"]
        file.write_text(file.read_text().rstrip() + "\n| Backlog | ART-001 |\n")
        root = self.path.parent
        (root / "backlog").mkdir()
        (root / "backlog/art.md").write_text("| id | item | pillar | size | depends | milestone | status |\n"
                                            "|---|---|---|---|---|---|---|\n"
                                            "| ART-001 | Draw rocks | River | S | | M1 | ready |\n")
        (self.path / "reports").mkdir()
        (self.path / "reports/WO-002-qa.md").write_text("Checked.")
        (self.path / "reports/ART-002-qa.md").write_text("No WO inferred.")
        (root.parent / "PLAN.md").write_text("First playable.")
        head = self.commit()
        with db.get_conn() as c:
            c.execute("INSERT INTO production_settings VALUES ('river','reviewstudio','','test')")
            c.execute("""UPDATE production_orders SET source_commit=?,git_json=json_set(git_json,'$.backlog','ART-001')
                         WHERE wo='WO-004'""", (head,))
            c.execute("UPDATE production_orders SET source_at='2025-12-01T00:00:00Z'")
            board = json.dumps(dict(depts=dict(art=dict(orders=[dict(id="WO-002")]))))
            c.execute("UPDATE projects SET board_json=?,board_updated_at='2026-01-01T00:00:00Z'", (board,))
            c.execute("""INSERT INTO reviews(id,project_slug,title,work_order,status,created_at,updated_at)
                         VALUES ('historic','river','Study','ART-012','answered','','')""")
            batch = migration.prepare("river", migration.manifest(c, "river"), self.repo, head)
        with self.assertRaises(ValueError), db.get_conn(immediate=True) as c:
            c.execute("UPDATE production_orders SET version=2 WHERE wo='WO-001'")
            migration.apply(c, batch)
        with db.get_conn(immediate=True) as c:
            self.assertEqual(c.execute("SELECT count(*) FROM studio_archive").fetchone()[0], 0)
            summary = migration.apply(c, batch)
            self.assertEqual(summary["carried"], {"WO-003": "round"})
            self.assertEqual(summary["header_only"], ["WO-004"])
            self.assertEqual(summary["linked_reports"], 1)
            self.assertEqual(summary["backlog_links"], 1)
            self.assertTrue(migration.apply(c, batch)["replayed"])
            self.assertEqual(c.execute("SELECT count(*) FROM native_work_orders").fetchone()[0], 4)
            self.assertEqual(c.execute("SELECT count(*) FROM department_results").fetchone()[0], 0)
            self.assertEqual(c.execute("SELECT count(*) FROM studio_decisions").fetchone()[0], 0)
            self.assertEqual(production.order_states(c, "river")["WO-002"]["stage"], "done")
            self.assertEqual([r["work_order"] for r in trial.team.queue(c, "river")], ["WO-003"])
            self.assertIn("Draw rocks", c.execute("""SELECT body_md FROM studio_current_documents
                                                    WHERE document_id='work-order/WO-004'""").fetchone()[0])

    def test_flag_conflicts(self):
        self.files["WO-001"].rename(self.path / "WO-005-other.md")
        (self.path / "WO-002-copy.md").write_text(self.files["WO-002"].read_text())
        p = self.files["WO-003"]
        p.write_text(p.read_text().replace("WO-003", "WO-004"))
        p = self.files["WO-004"]
        p.write_text(p.read_text() + "Edited scope\n")
        result = trial.rehearse(db.DB_PATH, "river", self.repo, self.commit())
        self.assertEqual(result["missing"], ["WO-001"])
        self.assertEqual(result["extras"], ["WO-005"])
        self.assertEqual(result["duplicates"], ["WO-002"])
        self.assertEqual(set(result["mismatches"]), {"WO-003", "WO-004"})
        self.assertEqual(result["matched"], 0)


if __name__ == "__main__":
    unittest.main()
