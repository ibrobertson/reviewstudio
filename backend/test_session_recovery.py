"""Paired producer fencing, duplicate/lost replies and expiry on a disposable server."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient
from test_multi_creator import make_client
from test_team_collaboration import PW


def run():
    with TemporaryDirectory() as td:
        owner = make_client(Path(td))
        import db
        game = "bend"
        base = "/api/projects/bend"
        owner.post("/api/auth/setup", json=dict(username="studio", password=PW)).raise_for_status()
        owner.post("/api/projects", json=dict(slug=game, name="Bend")).raise_for_status()
        orders = [dict(id=wo, title=wo, dept="engineering", file=wo+".md", status="ready")
                  for wo in ("WO-401", "WO-376", "WO-402")]
        owner.post(base+"/production/orders/import", json=dict(format="reviewstudio.work-orders", version=1,
                   idempotency_key="load-orders", orders=orders)).raise_for_status()
        machine = dict(harness="Codex", computer="Test-host")
        token = owner.post(base+"/game-setup/pairings", json=machine).raise_for_status().json()["token"]
        profile = owner.post(base+"/game-setup/pairings/redeem", json=dict(**machine, token=token)).raise_for_status().json()
        key = {"X-API-Key": profile["key"]}
        control = {**key, "X-ReviewStudio-Supervisor": "a"*64}
        api = TestClient(owner.app)

        def tool(headers, name, **kw):
            data = dict(name=name, arguments=dict(project=game, **kw))
            resp = api.post("/mcp", headers=headers, json=dict(id=1, jsonrpc="2.0", method="tools/call", params=data))
            msg = resp.raise_for_status().json()
            if "error" in msg:
                return dict(isError=True, content=[dict(text=msg["error"]["message"])])
            return msg["result"]

        def call(headers, name, **kw):
            result = tool(headers, name, **kw)
            assert not result["isError"], result["content"][0]["text"]
            return result["structuredContent"]

        def fails(headers, name, **kw):
            result = tool(headers, name, **kw)
            assert result["isError"], result
            return result["content"][0]["text"]

        def session():
            return owner.get(base+"/production").raise_for_status().json()["authorization"]["session"]

        def approve(tag):
            call(key, "get_game_setup")
            start = call(key, "get_producer_brief")["startup"]
            token = call(key, "get_inbox", mine=True, startup_revision=start["revision"])["startup_token"]
            req = call(key, "request_production_session", client="codex", scope=["WO-376","WO-401"],
                       startup_token=token, duration_minutes=90, max_workers=1, idempotency_key="request-"+tag)
            grant = owner.post(base+f"/production/requests/{req['request_id']}/decide",
                               json=dict(approve=True, max_workers=1)).raise_for_status().json()
            args = dict(client="codex", grant_id=grant["grant_id"], recovery_computer="test-host",
                        idempotency_key="acquire-"+tag)
            fails(key, "acquire_producer_session", **args)
            assert session() is None
            first = call(control, "acquire_producer_session", **args)
            assert call(control, "acquire_producer_session", **args)["replayed"]
            return first, args

        def headers(lease):
            return {**control, "X-ReviewStudio-Session": f"{lease['lease_id']}:{lease['fence']}"}

        def ref(lease):
            return dict(lease_id=lease["lease_id"], fence=lease["fence"])

        def reconnect(lease, tag):
            return dict(**ref(lease), client="codex", computer="test-host", previous_stopped=True,
                        idempotency_key="reconnect-"+tag)

        first, args = approve("first")
        old = headers(first)
        claim = dict(project_slug=game, target_type="wo", target_id="WO-401", paths=["game.py"])
        assert api.post("/api/claims", headers=key, json=claim).status_code == 409
        import time
        reset = int(time.time())+3600
        fails(key, "report_compute_pause", client="codex", reset_at=reset)
        fails(old, "report_compute_pause", client="agy", reset_at=reset)
        fails(old, "report_compute_pause", client="codex", reset_at=reset+8*86400)
        for stamp in (reset,reset-1):
            assert call(old, "report_compute_pause", client="codex", reset_at=stamp)["quota_until"] == reset
        brief = call(old, "get_producer_brief")
        assert brief["compute_paused"] and not brief["needs"] and brief["session"]["compute_paused"]
        assert api.post("/api/claims", headers=old, json=claim).status_code == 409
        assert session()["expires_at"] == first["expires_at"]
        with db.get_conn(immediate=True) as conn:
            assert conn.execute("SELECT seen FROM listeners WHERE game=?", (game,)).fetchone()[0] == 0
            conn.execute("UPDATE listeners SET quota_until=1 WHERE game=?", (game,))
        assert not call(old,"get_producer_brief")["compute_paused"]
        print("PASS scoped quota, stale writer denial, reset without a new grant or fake capacity")
        cid = api.post("/api/claims", headers=old, json=claim).raise_for_status().json()["claim"]["id"]
        call(old, "report_producer_status", **ref(first), phase="recovering", reason="Rechecking startup",
             locations={"WO-401": dict(worktree="/test/game", revision="a"*40, branch="wo-401", dirty=False)})
        assert session()["recovery"]["locations"]["WO-401"]["worktree"] == "/test/game"
        attempts = [reconnect(first, str(i)) for i in range(2)]
        fails(key, "reconnect_producer_session", **attempts[0])
        fails(control, "reconnect_producer_session", **dict(attempts[0], computer="Other"))
        fails(control, "reconnect_producer_session", **dict(attempts[0], previous_stopped=False))
        with ThreadPoolExecutor(2) as pool:
            replies = list(pool.map(lambda a: tool(control, "reconnect_producer_session", **a), attempts))
        assert sum(r["isError"] for r in replies) == 1, replies
        winner = next(i for i, r in enumerate(replies) if not r["isError"])
        second = call(control, "reconnect_producer_session", **attempts[winner])
        assert second["replayed"] and second["fence"] == first["fence"]+1
        assert all(first[k] == second[k] for k in ("lease_id","expires_at","scope","max_workers"))
        assert session()["fence"] == second["fence"]
        now = headers(second)
        fails(control, "acquire_producer_session", **args)
        for bad in (key, old):
            fails(bad, "record_worker_progress", wo="WO-401", next_step="Edit", idempotency_key="bad-worker")
            fails(bad, "heartbeat_claim", claim_id=cid)
            fails(bad, "submit_department_result", claim_id=cid, result={}, idempotency_key="old-result")
            fails(bad, "end_production_session", **ref(first), idempotency_key="end-stale")
            meta = dict(project_slug=game, work_order="WO-401", title="WO-401", dept="engineering")
            assert api.post("/api/reviews", headers=bad, data=dict(metadata=json.dumps(meta))).status_code == 409
            assert api.post(base+f"/dispatch/{profile['key_id']}/poll", headers=bad,
                            json=dict(client="codex", key_id=profile["key_id"])).status_code == 409
        call(now, "heartbeat_claim", claim_id=cid)
        assert api.post("/api/claims", headers=now, json=dict(claim,target_id="WO-402",paths=["other"])).status_code == 403
        print("PASS one acquisition, one reconnect winner, lost replies, unchanged deadline, stale and missing writers")
        worker = call(now, "record_worker_progress", wo="WO-401", claim_id=cid, client="codex",
                      next_step="Inspect", idempotency_key="start-worker")
        assert "Verify the worker" in fails(control, "reconnect_producer_session", **reconnect(second,"busy"))
        call(now, "record_worker_progress", wo="WO-401", claim_id=cid, client="codex", state="interrupted",
             worker_run_id=worker["worker_run_id"], expected_version=1, next_step="Inspect before retry",
             interruption="Network", idempotency_key="interrupt-worker")
        owner.post(base+f"/production/grants/{args['grant_id']}/revoke").raise_for_status()
        fails(control, "reconnect_producer_session", **reconnect(second,"revoked"))
        fails(now, "heartbeat_claim", claim_id=cid)
        last = owner.get(base+"/production").json()["authorization"]["last_handoff"]
        assert last["recovery"]["locations"]["WO-401"]["worktree"] == "/test/game"
        third, _ = approve("expiry")
        call(headers(third), "report_producer_status", **ref(third), phase="blocked",
             locations={"WO-401": dict(worktree="/test/other", revision="b"*40, branch="saved", dirty=True)})
        with db.get_conn() as conn:
            conn.execute("UPDATE production_leases SET expires_at='2020-01-01T00:00:00Z' WHERE id=?", (third["lease_id"],))
        fails(control, "reconnect_producer_session", **reconnect(third,"expired"))
        fails(headers(third), "heartbeat_claim", claim_id=cid)
        assert not session()
        last = owner.get(base+"/production").json()["authorization"]["last_handoff"]
        assert last["lease_id"] == third["lease_id"] and last["recovery"]["locations"]["WO-401"]["dirty"]
        print("PASS live-worker hold, revocation and expiry")


if __name__ == "__main__":
    run()
