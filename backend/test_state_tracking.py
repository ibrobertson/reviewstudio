"""Regression checks for shared cards, rejected writes and the committed state journal."""
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient
from test_multi_creator import make_client
from test_team_collaboration import PW, mcp_call
from test_planning import change


def rejected(conn, query, code, *args):
    try:
        conn.execute(query, args)
    except sqlite3.IntegrityError as exc:
        assert code in str(exc), exc
    else:
        raise AssertionError(f"Missing guard {code}")


def run():
    with TemporaryDirectory() as td:
        owner = make_client(Path(td))
        import db
        import state_tracking
        setup = owner.post("/api/auth/setup", json=dict(username="studio",password=PW)).raise_for_status().json()
        agent = TestClient(owner.app,headers={"X-API-Key":setup["api_key"]})
        base = "/api/projects/river"
        history = "/api/admin/state-history"
        for game in ("river","lake"):
            owner.post("/api/projects",json=dict(name=game,slug=game)).raise_for_status()

        def timeline(**params):
            resp = owner.get(history,params={"project":"river",**params}).raise_for_status()
            assert resp.headers["cache-control"] == "no-store"
            return resp.json()

        def tool(name, **args):
            res = mcp_call(agent,"tools/call",dict(name=name,arguments=dict(project="river",**args))).json()["result"]
            assert not res["isError"], res
            return res["structuredContent"]

        assert agent.get(history,params={"project":"river"}).status_code==403
        assert TestClient(owner.app).get(history,params={"project":"river"}).status_code==401
        assert not timeline()["items"]
        wo = "WO-001"
        owner.post(base+"/production/orders/import",json=dict(
            format="reviewstudio.work-orders",version=1,idempotency_key="import-wo",
            orders=[dict(id=wo,title="Sunlit bank",dept="art",status="ready")])).raise_for_status()
        owner.post(base+"/production/status-owner",json={"status_owner":"reviewstudio"}).raise_for_status()
        private = "PRIVATE_SAMPLE_CONTENT"
        target = dict(state="confirmed",title="River",criteria=["See"],outcome_md=private)
        edits = [change(kind="milestone",item_id="M1",**target),
                 change(kind="feature",item_id="F-001",milestone_id="M1",**target),
                 change(feature_id="F-001",milestone_id="M1",wo=wo,state="confirmed")]
        bad = change(feature_id="F-001",milestone_id="M1",wo=wo,state="confirmed")
        assert owner.post(base+"/roadmap",json=dict(changes=edits+[bad])).status_code==409
        assert not timeline(stream="roadmap_revisions")["items"]
        response = owner.post(base+"/roadmap",json=dict(changes=edits)).raise_for_status()
        assert len(timeline(q=response.headers["x-request-id"])["items"])==3
        answer = change(target="item",target_id="F-001",milestone_id="M1",revision=1,decision="accepted",evidence_md=private)
        owner.post(base+"/roadmap/decisions",json=answer).raise_for_status()
        assert timeline(stream="studio_decisions")["items"][0]["value"]=="accepted"

        claim = agent.post("/api/claims",json=dict(project_slug="river",target_type="wo",target_id=wo,
            branch="bank",dept="art",note=private)).raise_for_status()
        cid = claim.json()["claim"]["id"]
        row, = timeline(q=claim.headers["x-request-id"])["items"]
        assert row["key_id"]==setup["api_key_meta"]["id"] and row["user_id"]
        assert row["value"]=="active" and row["entity"]==str(cid)
        beat = f"/api/claims/{cid}/heartbeat"
        agent.post(beat,json={}).raise_for_status()
        failure = agent.post(beat,json={"state":"in_review"})
        assert failure.status_code==409 and "STATE_SUBMISSION_REQUIRED" in failure.text
        assert owner.get("/api/admin/logs",params={"q":failure.headers["x-request-id"]}).json()["items"][0]["code"]=="STATE_SUBMISSION_REQUIRED"
        assert len(timeline(stream="claims")["items"])==1
        with sqlite3.connect(db.DB_PATH) as conn:
            rejected(conn, "UPDATE claims SET state='in_review' WHERE id=?", "STATE_SUBMISSION_REQUIRED",cid)
            rejected(conn, "UPDATE claims SET state='invalid' WHERE id=?", "STATE_CLAIMS_INVALID",cid)
            rejected(conn, "UPDATE production_orders SET stage='blocked'", "STATE_ORDER_VERSION")
            rejected(conn, "UPDATE production_orders SET stage='done',version=version+1,ops_version=version+1", "STATE_ORDER_RESERVED")
            rejected(conn, "UPDATE production_orders SET stage='ready_to_integrate',version=version+1,ops_version=version+1",
                     "STATE_APPROVAL_REQUIRED")
            rejected(conn, "UPDATE roadmap_feature_orders SET state='removed'", "STATE_LINK_VERSION")
            rejected(conn, "UPDATE state_history SET value='done'", "STATE_HISTORY_IMMUTABLE")
            rejected(conn, "DELETE FROM state_history", "STATE_HISTORY_IMMUTABLE")
            rejected(conn, """INSERT INTO roadmap_revisions
                SELECT project_slug,item_id,milestone_id,revision+1,outcome_md,criteria_json,'retired',
                       position,author_user_id,author_key_id,created_at,supporting
                FROM roadmap_revisions WHERE item_id='M1'""","STATE_MILESTONE_IN_USE")
            rejected(conn, """INSERT INTO roadmap_revisions
                SELECT project_slug,item_id,milestone_id,revision+2,outcome_md,criteria_json,state,
                       position,author_user_id,author_key_id,created_at,supporting
                FROM roadmap_revisions WHERE item_id='F-001'""","STATE_TARGET_VERSION")
        assert not timeline()["issues"]

        def card(status):
            snap = tool("get_production_snapshot")["orders"][0]
            current = snap["card"]
            assert current["id"]==wo and current["status"]==status, current
            assert owner.get(base+"/team").json()["claims"][0]["card"] == current
            board = owner.get(base+"/board").json()
            assert board["project_name"] == "river"
            assert board["board"]["depts"]["art"]["orders"][0]["card"]==current
            assert board["active_claims"][0]["card"]==current
            assert agent.get("/api/claims?project=river").json()["claims"][0]["checkout_status"]==status
            assert tool("get_producer_brief")["startup"]["checkouts"][0]["checkout_status"]==status
            assert tool("get_my_work")["claims"][0]["checkout_status"]==status
            assert tool("get_assignment",claim_id=cid)["checkout"]["checkout_status"]==status
            return current

        # A concurrent publication cannot splice a later checkout into the snapshot.
        import production
        import workflow
        with production.read_only_conn() as observer:
            def check_read(*args, **kwargs):
                assert observer.in_transaction
                return original(*args, **kwargs)
            original = workflow.checkout_states
            with patch.object(workflow, "checkout_states", check_read):
                production.build_snapshot(observer, "river")
                assert not observer.in_transaction
                observer.execute("BEGIN")
                production.build_snapshot(observer, "river")
                assert observer.in_transaction
        card("checked_out")
        meta = dict(project_slug="river",title="Bank",work_order=wo,dept="art",branch="bank")
        rid = agent.post("/api/reviews",data={"metadata":json.dumps(meta)}).raise_for_status().json()["review"]["id"]
        card("awaiting_review")
        owner.post(f"/api/reviews/{rid}/feedback",json={"decision":"approved"}).raise_for_status()
        approved = card("approved")
        assert owner.get(f"/api/reviews/{rid}").json()["review"]["card"]==approved
        assert owner.get("/api/reviews?project=river").json()["reviews"][0]["card"]==approved
        assert owner.get(base+"/roadmap/summary").json()["feedback"][0]["card"]==approved
        assert owner.delete(f"/api/reviews/{rid}").status_code==409
        with sqlite3.connect(db.DB_PATH) as conn:
            rejected(conn,"UPDATE claims SET state='completed',verified_main=?,merged_commit=? WHERE id=?",
                "STATE_MERGE_UNVERIFIED","b"*40,"a"*40,cid)
            rejected(conn,"UPDATE reviews SET work_order='WO-999' WHERE id=?","STATE_REVIEW_REFERENCED",rid)
        changes = timeline(stream="claims")["items"]
        assert [(c["previous"],c["value"]) for c in changes]==[("active","in_review"),(None,"active")]
        head = timeline(limit=1)
        assert head["next"] and timeline(before=head["next"])["items"][0]["seq"]<head["next"]
        assert not timeline(project="lake")["items"] and private not in json.dumps(timeline())
        db.init_db()
        assert timeline(limit=1)==head
        with db.get_conn() as conn:
            assert not conn.execute("PRAGMA foreign_key_check").fetchall()
            for spec in state_tracking.streams():
                assert conn.execute("SELECT count(*) FROM sqlite_master WHERE type='trigger' AND name GLOB ?",
                                    ("track_"+spec.table+"_*",)).fetchone()[0]>=3
            assert conn.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
        # Install over an older, inconsistent checkout. No guessed review, no duplicate inventory.
        with patch.object(db, "DB_PATH",Path(td)/"upgrade.db"):
            with patch("state_tracking.install"):
                db.init_db()
            with db.get_conn() as conn:
                conn.execute("INSERT INTO users(username,display_name,password_hash,created_at) VALUES('owner','Owner','x','')")
                conn.execute("INSERT INTO projects(slug,name,departments_json,created_at) VALUES('old','Old','[]','')")
                conn.execute("""INSERT INTO claims(project_slug,target_type,target_id,work_order,claimed_by_user_id,
                    state,claimed_at,heartbeat_at,expires_at) VALUES ('old','wo','WO-002','WO-002',1,'in_review','','','')""")
            db.init_db()
            db.init_db()
            with db.get_conn() as conn:
                assert conn.execute("SELECT count(*) FROM state_history WHERE action='baseline'").fetchone()[0]==1
                assert state_tracking.audit(conn,"old")[0]["code"]=="CHECKOUT_NO_REVIEW"
                conn.execute("UPDATE claims SET state='released'")
                assert not state_tracking.audit(conn,"old")
                rejected(conn,"UPDATE claims SET state='active'","STATE_CHECKOUT_CLOSED")
                conn.execute("DELETE FROM projects WHERE slug='old'")
                assert not conn.execute("SELECT 1 FROM state_history").fetchall()
        print("PASS shared cards, history, rollback, SQL rules, permissions, upgrade, recovery and deletion")


if __name__ == "__main__":
    run()
