"""Exercise managed and independent work through HTTP/MCP on a disposable database."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient
from test_multi_creator import make_client
from test_team_collaboration import PW, mcp_call


def run():
    with TemporaryDirectory() as td:
        owner = make_client(Path(td))
        import db
        game = "bend"
        base = "/api/projects/" + game
        owner.post("/api/auth/setup", json=dict(username="studio", password=PW)).raise_for_status()
        owner.post("/api/projects", json=dict(slug=game, name="Bend")).raise_for_status()
        orders = [dict(id=f"WO-00{i}", dept="art", title=f"Shape {i}", status="ready") for i in range(1, 6)]
        owner.post(base + "/production/orders/import", json=dict(format="reviewstudio.work-orders",
                   version=1, idempotency_key="test-import", orders=orders)).raise_for_status()

        def client(name):
            result = owner.post("/api/admin/api-keys", json=dict(name=name, project_slug=game)).raise_for_status().json()
            return TestClient(owner.app, headers={"X-API-Key": result["key"]}), result["api_key"]["id"]

        a, kid = client("Codex")
        b, _ = client("Other")
        route = f"{base}/dispatch/{kid}"

        def call(who, name, error=None, **kwargs):
            reply = mcp_call(who, "tools/call", dict(name=name, arguments=dict(project=game, **kwargs))).json()["result"]
            if error:
                assert reply["isError"] and error in reply["content"][0]["text"], reply
                return
            assert not reply["isError"], reply
            return reply["structuredContent"]

        def grant(tag):
            call(a, "get_game_setup")
            start = call(a, "get_producer_brief")["startup"]
            token = call(a, "get_inbox", mine=True, startup_revision=start["revision"])["startup_token"]
            req = call(a, "request_production_session", client="codex", scope=["WO-001", "WO-002", "WO-003"],
                       startup_token=token, max_workers=2, idempotency_key="request-" + tag)
            decision = owner.post(base + f"/production/requests/{req['request_id']}/decide",
                                  json=dict(approve=True, max_workers=1)).raise_for_status().json()
            return call(a, "acquire_producer_session", client="codex", grant_id=decision["grant_id"],
                        idempotency_key="acquire-" + tag)

        def reserve(who, i):
            return who.post("/api/claims", json=dict(project_slug=game, target_type="wo", target_id=f"WO-00{i}",
                            dept="art", branch=f"tree-{i}", paths=[f"tree-{i}.txt"]))

        def progress(i, tag, error=None, **kw):
            return call(a, "record_worker_progress", error, wo=f"WO-00{i}", idempotency_key="change-" + tag,
                        next_step="Review canopy", client="codex", **kw)

        def poll(client="codex", features=("session_deadline",)):
            return a.post(route + "/poll", json=dict(key_id=kid, client=client, features=features)).raise_for_status().json()["job"]

        def receipt(job, state):
            return a.post(route + f"/receipt/{job['id']}", json=dict(state=state, token=job["token"]))

        def active():
            return owner.get(base + "/production").raise_for_status().json()["authorization"]["session"]

        cid = reserve(a, 1).raise_for_status().json()["claim"]["id"]
        old = reserve(a, 4).raise_for_status().json()["claim"]["id"]
        meta = dict(project_slug=game, work_order="WO-002", dept="art", title="Shape 2")
        rid = owner.post("/api/reviews", data=dict(metadata=json.dumps(meta))).raise_for_status().json()["review"]["id"]
        a.post("/api/claims", json=dict(project_slug=game, target_type="review", target_id=rid,
               paths=["tree-2.txt"])).raise_for_status()
        lease = grant("one")
        assert active()["occupied_workers"] == 0
        assert reserve(a, 5).status_code == 403 and reserve(b, 3).status_code == 409
        assert reserve(b, 5).is_success and reserve(a, 3).is_success
        progress(4, "unscoped", "outside", claim_id=old)
        assert a.post(f"/api/claims/{old}/heartbeat", json={}).status_code == 403
        call(a, "submit_for_review", "outside", claim_id=old, title="Shape 4", note="Outside")
        print("PASS grant scope covers direct checkout, existing claims, progress, heartbeat and submission")

        owner.put(route, json=dict(action="notify")).raise_for_status()
        notice = poll()
        assert not notice["execute"]
        owner.put(route, json=dict(action="automatic")).raise_for_status()
        assert receipt(notice, "working").status_code == 409
        receipt(notice, "notified").raise_for_status()
        owner.put(route, json=dict(action="retry", delivery_id=notice["id"])).raise_for_status()
        register = base + f"/game-setup/producers/{kid}"
        machine = dict(harness="Codex", computer="Studio-01")
        owner.put(register, json=machine).raise_for_status()
        assert owner.get(route).json()["effective_mode"] == "automatic"
        assert not call(a, "get_game_setup")["interactive"]
        def interactive(enabled):
            owner.put(register + "/interactive", json=dict(machine, enabled=enabled)).raise_for_status()
        interactive(True)
        assert not call(a, "get_producer_brief", compact=True)["interactive"]
        call(a, "claim_next_work", "supervised", target_type="wo", wo="WO-003", interactive=True)
        info = owner.get(route).raise_for_status().json()
        assert info["mode"] == "automatic" and info["effective_mode"] == "notify"
        notice = poll()
        assert notice and not notice["execute"]
        interactive(False)
        assert receipt(notice, "working").status_code == 409
        receipt(notice, "notified").raise_for_status()
        owner.put(route, json=dict(action="retry", delivery_id=notice["id"])).raise_for_status()
        assert not poll("notify") and not poll("claude") and not poll(features=())
        print("PASS notify receipt cannot turn into execution on a mode change or wrong client")

        def race(i):
            args = dict(project=game, wo=f"WO-00{i}", client="codex", idempotency_key=f"race-worker-{i}",
                        next_step="Review canopy", note="Keep my handoff", incomplete_checks=["replay"])
            return mcp_call(a, "tools/call", dict(name="record_worker_progress", arguments=args)).json()["result"]

        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(race, [1, 3]))
        assert sum(r["isError"] for r in results) == 1
        assert "worker limit" in next(r for r in results if r["isError"])["content"][0]["text"]
        idx = next(j for j, r in enumerate(results) if not r["isError"])
        i = [1, 3][idx]
        saved = results[idx]["structuredContent"]
        assert active()["occupied_workers"] == 1 and not poll()
        run = dict(worker_run_id=saved["worker_run_id"], expected_version=1)
        progress(i, "saved", state="checkpointed", **run)
        run["expected_version"] = 2
        with db.get_conn() as conn:
            conn.execute("UPDATE production_leases SET heartbeat_at='2000-01-01T00:00:00Z'")
        assert active()["contact_lost"] and active()["occupied_workers"] == 1
        assert any(f["code"] == "WORKER_UNCONFIRMED" for f in call(b, "get_producer_brief")["startup"]["handoff_flags"])
        progress(i, "too-early", "heartbeat overdue", **run)
        call(a, "heartbeat_producer_session", lease_id=lease["lease_id"], fence=lease["fence"])
        assert not active()["contact_lost"]
        progress(i, "paused", state="interrupted", interruption="Confirmed stopped", **run)
        assert active()["occupied_workers"] == 0
        print("PASS concurrent limit, checkpoint slot retention, lost heartbeat and recovery")

        job = poll()
        assert job["execute"] and 0 < job["session_seconds"] <= 3600
        receipt(job, "working").raise_for_status()
        progress(1, "occupied", "worker limit")
        with db.get_conn() as conn:
            conn.execute("UPDATE production_leases SET expires_at='2000-01-01T00:00:00Z'")
        assert receipt(job, "working").status_code == 409
        assert a.post(f"/api/claims/{cid}/heartbeat", json={}).status_code == 409
        progress(1, "expired", "expired")
        call(a, "submit_for_review", "expired", claim_id=cid, title="Shape 1", note="Late")
        receipt(job, "failed").raise_for_status()
        owner.put(route, json=dict(action="retry", delivery_id=job["id"])).raise_for_status()
        assert not poll()
        fresh = grant("two")
        run["expected_version"] = 3
        progress(i, "old-run", "new lease and fence", **run)
        progress(i, "old-lease", "expired", **run, lease_id=lease["lease_id"], fence=lease["fence"])
        progress(i, "resume", **run, lease_id=fresh["lease_id"], fence=fresh["fence"])
        assert active()["occupied_workers"] == 1 and not poll()
        progress(i, "finished", worker_run_id=run["worker_run_id"], expected_version=4, state="done")
        retry = poll()
        assert retry["token"] != job["token"] and receipt(job, "working").status_code == 409
        receipt(retry, "working").raise_for_status()
        owner.delete(f"/api/admin/api-keys/{kid}").raise_for_status()
        assert not active() and not receipt(retry, "working").is_success
        print("PASS listener capacity, expiry, fresh authorization, retry token and key revocation")


if __name__ == "__main__":
    run()
