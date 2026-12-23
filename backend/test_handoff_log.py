"""Multi-user, multi-harness handoff log tests. All data lives in a disposable directory."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import time
from unittest.mock import patch

from fastapi.testclient import TestClient
from test_multi_creator import make_client
from test_team_collaboration import PW, login, mcp_call


def run():
    with TemporaryDirectory() as td:
        owner = make_client(Path(td))
        import db
        import diagnostics
        from handoff_log import Scan

        def post(path, **args):
            return owner.post(path, json=args).raise_for_status().json()

        post("/api/auth/setup", username="studio", password=PW)
        game = "stream"
        post("/api/projects", slug=game, name="Stream")

        def agent(name, dept, harness):
            browser = owner
            if name != "studio":
                uid = post("/api/admin/users", username=name, password=PW)["user"]["id"]
                post(f"/api/admin/users/{uid}/grants", scope_type="dept", scope_value=dept,
                     project_slug=game, permission="contributor")
                browser = login(owner.app, name)
            key = browser.post("/api/admin/api-keys", json=dict(name="PRIVATE_KEY_LABEL", project_slug=game)
                               ).raise_for_status().json()
            kid = key["api_key"]["id"]
            if harness:
                browser.put(f"/api/projects/{game}/game-setup/producers/{kid}",
                            json=dict(harness=harness, computer="PRIVATE_DEVICE")).raise_for_status()
            return TestClient(owner.app, headers={"X-API-Key":key["key"]}), kid

        a, ka = agent("studio", None, "Codex")
        b, kb = agent("robin", "art", "Claude")
        c, _ = agent("quinn", "engineering", None)

        def scan(client, tool="get_producer_brief"):
            response = mcp_call(client, "tools/call", dict(name=tool, arguments=dict(project=game)))
            result = response.json()["result"]
            assert not result["isError"], result
            return response.headers["x-request-id"]

        def events(project=game, **params):
            return owner.get("/api/admin/logs", params=dict(project=project, source="handoff", **params)
                             ).raise_for_status().json()["items"]

        post("/api/projects/stream/production/orders/import", format="reviewstudio.work-orders",
             version=1, idempotency_key="import-one", orders=[dict(id="WO-001",title="Hill",dept="art",status="ready")])
        cid = a.post("/api/claims", json=dict(project_slug=game, target_type="wo", target_id="WO-001",
                     branch="bank", dept="art")).raise_for_status().json()["claim"]["id"]
        with db.get_conn() as conn:
            run = conn.execute("""INSERT INTO production_worker_runs(project_slug,wo,role,claim_id,state,interruption,
                last_progress_at,created_at,updated_at) VALUES(?, 'WO-001','artist',?,'interrupted','PRIVATE_NOTE','','','')""",
                (game,cid)).lastrowid
        observed = scan(b, "get_game_setup")
        first, = events()
        assert first["trace_id"] == observed and first["operation"] == "flag_raised"
        assert first["username"] == "robin" and first["key_id"] == kb and first["harness"] == "Claude"
        assert first["current_flag"]["holder_username"] == "studio" and first["current_flag"]["holder_key_id"] == ka
        assert first["current_flag"]["worker_run_id"] == run and first["previous_flag"] is None
        assert not events("elsewhere") and first["level"] == "warning"
        assert events(q="Claude") == events(q="@robin") == events(q="user:"+str(first["user_id"])) == [first]
        scan(a)
        scan(c)  # An empty engineering-only response cannot resolve an art alert.
        assert events() == [first]
        assert b.get("/api/admin/logs?source=handoff").status_code == 403

        with db.get_conn() as conn:
            conn.execute("""UPDATE production_worker_runs SET state='running',last_progress_at='2020-01-01T00:00:00Z',
                            version=version+1 WHERE id=?""", (run,))
        scan(a, "get_game_setup")
        scan(b)
        changed, old = events()
        assert old == first and changed["operation"] == "flag_changed"
        assert changed["username"] == "studio" and changed["harness"] == "Codex"
        assert changed["previous_flag"] == first["current_flag"] and changed["code"] == "WORKER_UNCONFIRMED"
        with db.get_conn() as conn:
            conn.execute("UPDATE production_worker_runs SET last_progress_at=?,version=version+1 WHERE id=?", (db.utc_now(),run))
        scan(c)
        assert len(events()) == 2
        scan(b)
        scan(a)
        resolved, _, _ = events()
        assert resolved["operation"] == "flag_resolved" and resolved["username"] == "robin"
        assert resolved["current_flag"] is None and resolved["previous_flag"] == changed["current_flag"]
        assert resolved["level"] == "info"
        assert not any(s in json.dumps(events()) for s in ("PRIVATE_DEVICE", "PRIVATE_NOTE", "PRIVATE_KEY_LABEL", PW))

        # Simultaneous and late scans. Different worker runs and dependencies have independent histories.
        flag = dict(wo="WO-004", kind="handoff", code="WORKER_INTERRUPTED", worker_run_id=3,
                    next_step="PRIVATE_STEP", note="PRIVATE_NOTE")
        dep = dict(wo="WO-004", kind="dependency", code="DEPENDENCY_RECHECK", prerequisites=["WO-005","WO-007"])
        other = dict(flag, worker_run_id=8)
        broken = dict(wo="WO-005", kind="stuck", code="CHECKOUT_NO_REVIEW", claim_id=4)
        check = dict(wo="WO-006", kind="check", code="CHECK_UNASSIGNED")
        now = time.time_ns()
        def report(n, items, scope=None):
            event = dict(source="mcp", project="other", operation="get_game_setup", code="", level="info")
            diagnostics.write(event, scan=Scan(observed_ns=now+n, flags=items, scope=scope))
        original = [flag, dep, other, broken, check]
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda n:report(n, original), range(1, 9)))
        assert len(events("other")) == 5
        assert events("other", level="error")[0]["code"] == "CHECKOUT_NO_REVIEW"
        report(10, [flag, dict(dep, prerequisites=list(reversed(dep["prerequisites"]))), other, broken, check])
        assert len(events("other")) == 5
        report(12, [dict(dep, prerequisites=["WO-007"]), other], {"WO-004"})
        report(11, original)
        assert sorted(e["operation"] for e in events("other")[:2]) == ["flag_changed","flag_resolved"]
        report(13, [])
        report(9, original)
        assert len(events("other")) == 11
        report(14, [flag])
        assert events("other")[0]["operation"] == "flag_raised" and len(events("other")) == 12
        assert "PRIVATE" not in json.dumps(events("other"))
        report(16, [dep, flag])
        report(17, [dict(dep, prerequisites=["WO-005"]), other], set())
        seen = events("other")
        assert len(seen) == 14 and seen[0]["current_flag"]["worker_run_id"] == 8
        report(18, [dep, flag, other])
        assert events("other") == seen
        with patch.object(diagnostics, "MAX_ROWS", 2):
            report(19, [])
        with closing(diagnostics.connect()) as conn:
            assert not conn.execute("pragma foreign_key_check").fetchall()
            assert conn.execute("select count(*) from log_context").fetchone()[0] <= 2
        print("PASS handoff lifecycle, observers, harnesses, scopes, deduplication, concurrency, privacy and pruning")


if __name__ == "__main__":
    run()
