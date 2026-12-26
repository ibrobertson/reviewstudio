"""Run against a disposable application. No production data or model is used."""
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

from test_multi_creator import make_client
from test_team_collaboration import PW


def run():
    with TemporaryDirectory() as folder:
        owner = make_client(Path(folder))
        import db
        import production
        import review_parents
        owner.post("/api/auth/setup", json=dict(username="river", password=PW)).raise_for_status()
        for game in ("bend", "lake"):
            owner.post("/api/projects", json=dict(slug=game, name=game)).raise_for_status()

        def post(title, project="bend", **fields):
            meta = dict(title=title, project_slug=project, dept="art", **fields)
            resp = owner.post("/api/reviews", data=dict(metadata=json.dumps(meta)))
            assert resp.is_success, resp.text
            return resp.json()["review"]

        with ThreadPoolExecutor(2) as pool:
            a, b = pool.map(lambda i: post(f"Pine canopy round {i}", thread_key="pines"), [1, 2])
        assert a["work_order"] == b["work_order"] == "WO-001"
        c = post("Canopy pass", thread_key="pines", supersede_previous=True)
        assert c["work_order"] == "WO-001"
        assert owner.get("/api/reviews/"+a["id"]).json()["review"]["status"] == "superseded"
        other = post("Board color", work_order="wo_20")
        assert other["work_order"] == "WO-020"
        assert post("New topic")["work_order"] == "WO-021"
        assert post("Deep water", project="lake", work_order="WO-031")["work_order"] == "WO-031"
        legacy = post("Shape of a cottonwood", work_order="ART-021")
        assert legacy["work_order"] == "WO-022"
        # A discussion can start on an explicit WO, even when later rounds omit it.
        post("Cascade", thread_key="cascade", work_order="WO-198")
        prior = post("Waterfall", thread_key="cascade", work_order="WO-198")
        post("Other game", project="lake", thread_key="cascade", work_order="WO-077")
        followup = post("Lower falls", thread_key="cascade", supersede_previous=True)
        assert followup["work_order"] == "WO-198", followup
        assert owner.get("/api/reviews/"+prior["id"]).json()["review"]["status"] == "superseded"
        assert post("Other pass", project="lake", thread_key="cascade")["work_order"] == "WO-077"
        assert post("Compare", note="See WO-900", thread_key="cascade")["work_order"] == "WO-198"
        assert post("A different concept")["work_order"] == "WO-199"
        # A thread with two WOs must never silently pick one, including an automatic WO.
        for thread in ("cascade", "pines"):
            selected = post("Parallel pass", work_order="WO-200", thread_key=thread)
            ambiguous = dict(project_slug="bend", dept="art", title="Try again", thread_key=thread,
                             note="Compare with WO-198", supersede_previous=True)
            response = owner.post("/api/reviews", data=dict(metadata=json.dumps(ambiguous)))
            assert response.status_code == 409 and "Several orders" in response.text, response.text
            assert owner.get("/api/reviews/"+selected["id"]).json()["review"]["status"] == "needs_review"
            assert post("Follow up", thread_key=thread, work_order="WO-200")["work_order"] == "WO-200"
        assert post("New subject")["work_order"] == "WO-201"
        path = "/api/reviews/" + c["id"]
        for raw in ("WO-031", "WO-999", "", "ART-021"):
            assert owner.patch(path, json=dict(work_order=raw)).status_code == 422
        with db.get_conn(immediate=True) as conn:
            assert not review_parents.missing(conn)
            parents = production.order_states(conn, "bend")
            assert parents["WO-001"]["title"] == "Pine canopy"
            assert not any(p["stage"] == "ready" for p in parents.values())
            for sql in (
                    "UPDATE reviews SET work_order='' WHERE project_slug='bend'",
                    "UPDATE reviews SET project_slug='lake' WHERE project_slug='bend'",
                    "DELETE FROM production_orders WHERE project_slug='bend'",
                    "UPDATE production_orders SET wo='WO-099' WHERE project_slug='bend'",
                    "INSERT INTO reviews(id,project_slug,title,created_at,updated_at) VALUES ('x','bend','X','','')"):
                try:
                    conn.execute(sql)
                except sqlite3.IntegrityError as exc:
                    assert str(exc) in ("STATE_REVIEW_PARENT_REQUIRED", "STATE_ORDER_HAS_REVIEWS"), exc
                else:
                    raise AssertionError(sql)
            conn.execute("DELETE FROM projects WHERE slug='lake'")
            assert not review_parents.missing(conn)
            count = len(parents)
            conn.execute("DROP TRIGGER review_parent_insert")
            conn.execute("""INSERT INTO reviews(id,project_slug,title,created_at,updated_at)
                VALUES ('legacy','bend','River color','','')""")
            conn.execute("""INSERT INTO claims(project_slug,target_type,target_id,claimed_by_user_id,
                claimed_at,heartbeat_at,expires_at)
                SELECT 'bend','review','legacy',id,'','',? FROM users LIMIT 1""", (db.utc_offset(hours=1),))
            # Legacy submissions with a known order inherit its identity, including
            # previously integrated work. Simulate the pre-guard import of merge evidence.
            conn.execute("DROP TRIGGER state_claim_insert")
            for rid, status, wo, tip in (("submitted", "in_review", "WO-020", ""),
                                         ("verified", "completed", "WO-021", "b"*40)):
                conn.execute("""INSERT INTO reviews(id,project_slug,title,created_at,updated_at)
                              VALUES (?,'bend','Legacy delivery','','')""", (rid,))
                conn.execute("""INSERT INTO claims(project_slug,target_type,target_id,claimed_by_user_id,
                    work_order,state,submitted_review,verified_main,claimed_at,heartbeat_at,expires_at)
                    SELECT 'bend','wo',?,id,?,?,?,?,'','','' FROM users LIMIT 1""", (wo,wo,status,rid,tip))
        db.init_db()
        db.init_db()
        with db.get_conn() as conn:
            assert not review_parents.missing(conn)
            assert len(production.order_states(conn, "bend")) == count + 1
            parent = conn.execute("SELECT work_order FROM reviews WHERE id='legacy'").fetchone()[0]
            assert parent and conn.execute("SELECT work_order FROM claims WHERE target_id='legacy'").fetchone()[0] == parent
            try:
                conn.execute("UPDATE reviews SET work_order='WO-001' WHERE id='legacy'")
            except sqlite3.IntegrityError as exc:
                assert "STATE_REVIEW_REFERENCED" in str(exc)
            else:
                raise AssertionError("Move guard missing after upgrade")
            linked = conn.execute("""SELECT r.work_order,c.work_order,c.verified_main FROM reviews r
                JOIN claims c ON c.submitted_review=r.id WHERE r.id IN ('submitted','verified') ORDER BY r.id""")
            assert [tuple(row) for row in linked] == [("WO-020", "WO-020", ""), ("WO-021", "WO-021", "b"*40)]
            assert not conn.execute("PRAGMA foreign_key_check").fetchall()
        print("PASS atomic same-thread uploads, orphan rejection, cross-game isolation, legacy migration and cascades")


if __name__ == "__main__":
    run()
