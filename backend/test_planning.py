"""HTTP, MCP and concurrent checkout coverage using one temporary game."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import secrets
import tempfile
from uuid import uuid4

from fastapi.testclient import TestClient
from test_multi_creator import make_client
from test_team_collaboration import mcp_call


def change(**fields):
    return {"expected_version": 0, "idempotency_key": uuid4().hex, **fields}


def run():
    with tempfile.TemporaryDirectory() as td:
        owner = make_client(Path(td))
        password = secrets.token_urlsafe(24)
        owner.post("/api/auth/setup", json=dict(username="director", password=password)).raise_for_status()
        for slug in ("game", "other"):
            owner.post("/api/projects", json=dict(slug=slug, name=slug)).raise_for_status()
        key = owner.post("/api/admin/api-keys", json=dict(name="Test producer", project_slug="game")).json()["key"]
        agent = TestClient(owner.app, headers={"X-API-Key": key})
        uid = owner.post("/api/admin/users", json=dict(username="lead", password=password)).json()["user"]["id"]
        owner.post(f"/api/admin/users/{uid}/grants", json=dict(
            scope_type="project", scope_value="game", project_slug="game", permission="lead")).raise_for_status()
        lead = TestClient(owner.app)
        lead.post("/api/auth/login", json=dict(username="lead", password=password)).raise_for_status()
        base = "/api/projects/game"
        url = base + "/roadmap"
        assert agent.get("/api/projects/other/roadmap").status_code == 403
        denied = mcp_call(agent, "tools/call", {"name": "get_producer_brief", "arguments": {"project": "other"}})
        assert denied.json()["result"]["isError"]
        assert lead.get("/api/projects/other/roadmap").status_code == 403
        assert lead.get("/api/projects/other/roadmap/summary").status_code == 403
        assert agent.get("/api/projects/other/roadmap/summary").status_code == 403
        summary = url + "/summary"
        empty = owner.get(summary).json()
        assert empty["milestone"] is None and empty["orders"]["total"] == 0
        assert not empty["feedback"] and not empty["queued"] and empty["first"] is None
        assert not owner.get(url).json()["items"]
        orders = [dict(id="WO-"+n, title="Order "+n, status="ready") for n in ("338","341","377")]
        owner.post(base+"/production/orders/import", json=dict(
            format="reviewstudio.work-orders", version=1, idempotency_key="import-orders", orders=orders)).raise_for_status()

        def mcp(name, **kwargs):
            result = mcp_call(agent, "tools/call", {"name": name, "arguments": {"project": "game", **kwargs}}).json()["result"]
            assert not result["isError"], result
            return result["structuredContent"]

        def target(kind, item, **fields):
            return change(kind=kind, item_id=item, title=item, outcome_md="Goal", criteria=["Play"], state="confirmed", **fields)

        edits = [target("milestone", "M1"), target("milestone", "M2")]
        for ms in ("M1", "M2"):
            edits.append(target("feature", "F-001", milestone_id=ms))
            edits.append(change(feature_id="F-001", milestone_id=ms, wo="WO-338", state="confirmed"))
        for wo in ("WO-338", "WO-341"):
            edits.append(change(waiting_wo=wo, prerequisite_wo="WO-377", state="confirmed", reason_md="Tests"))
        bad = change(waiting_wo="WO-377", prerequisite_wo="WO-338", state="confirmed", reason_md="Cycle")
        assert owner.post(url, json={"changes": edits+[bad]}).status_code == 422
        assert not mcp("get_roadmap")["items"]
        assert len(mcp("update_roadmap", changes=edits)["results"]) == len(edits)
        assert lead.post(url, json={"changes": edits}).status_code == 409
        assert agent.post(url, json={"changes": edits}).json()["results"][0]["replayed"]
        decision = change(target="item", target_id="F-001", milestone_id="M1", revision=1,
                          decision="accepted", evidence_md="Played", check_evidence={"1": "Passed"})
        for denied in (lead, agent):
            assert denied.post(url+"/decisions", json=decision).status_code == 403
        owner.post(url+"/decisions", json=decision).raise_for_status()
        assert owner.post(url+"/decisions", json={**decision, "idempotency_key": uuid4().hex}).status_code == 409
        plan = mcp("get_roadmap")
        assert [f["decision"] for f in plan["items"] if f["kind"] == "feature"] == ["accepted", None]
        assert len(plan["links"]) == len(plan["dependencies"]) == 2
        assert not owner.get("/api/projects/other/roadmap").json()["dependencies"]
        blocked = {o["wo"]: o["card"]["status"] for o in mcp("get_production_snapshot")["orders"]}
        assert blocked == {"WO-338": "blocked", "WO-341": "blocked", "WO-377": "ready"}, blocked

        def reserve(client):
            return mcp_call(client, "tools/call", {"name": "claim_work", "arguments": {
                "project_slug": "game", "target_type": "wo", "target_id": "WO-377", "work_order": "WO-377",
            }}).json()["result"]["isError"]

        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(reserve, [lead, agent])) == [False, True]
        snapshot = owner.get(url+"?include_production=true").json()
        assert snapshot["items"] == plan["items"]
        assert [(o["wo"], len(o["claims"])) for o in snapshot["production"]["orders"] if o["claims"]] == [("WO-377", 1)]
        assert snapshot["coverage"] == plan["coverage"] == {
            "all": {"total": 3, "open": 3, "done": 0},
            "assigned": {"total": 1, "open": 1, "done": 0},
            "unassigned": ["WO-341", "WO-377"]}
        assert all(t["work_orders"]["total"] == 1 for t in snapshot["items"])
        supporting = target("feature", "F-002", milestone_id="M1", supporting=True)
        def link(wo, state, version=0):
            return change(feature_id="F-002", milestone_id="M1", wo=wo, state=state, expected_version=version)
        mcp("update_roadmap", changes=[supporting, link("WO-338", "confirmed"), link("WO-341", "proposed")])
        assert mcp("get_roadmap")["coverage"] == plan["coverage"]
        mcp("update_roadmap", changes=[change(current_milestone="M1", priority_md="First")])
        home = lead.get(summary).json()
        assert home["orders"] == plan["coverage"]["all"]
        assert home["waiting"] == 2 and home["checkouts"] == 1 and [w["state"] for w in home["workers"]] == ["unknown"]
        assert home["milestone"]["required"] == home["milestone"]["accepted"] == 1
        assert home["milestone"]["work_orders"] == plan["coverage"]["assigned"]
        board = lead.get(base + "/board").json()
        assert board["current_milestone"] == "M1"
        assert len(board["active_claims"]) == home["checkouts"]
        assert lead.get(base + "/team").json()["claims"][0]["id"] == board["active_claims"][0]["id"]
        mcp("update_roadmap", changes=[link("WO-341", "confirmed", 1)])
        owner.post(base+"/production/orders/import", json=dict(
            format="reviewstudio.work-orders", version=1, idempotency_key="finish-order",
            orders=[{**orders[1], "status": "done"}])).raise_for_status()
        current = mcp("get_roadmap")
        assert current["coverage"]["assigned"] == {"total": 2, "open": 1, "done": 1}, current["coverage"]
        assert next(t for t in current["items"] if t["item_id"] == "M1")["work_orders"] == current["coverage"]["assigned"]
        assert next(t for t in current["items"] if t["item_id"] == "M2")["work_orders"]["total"] == 1
        mcp("update_roadmap", changes=[link("WO-341", "removed", 2)])
        assert mcp("get_roadmap")["coverage"]["unassigned"] == ["WO-341", "WO-377"]
        mcp("update_roadmap", changes=[link("WO-341", "confirmed", 3)])
        mcp("update_roadmap", changes=[{**supporting, **change(expected_version=1), "state": "retired"}])
        assert mcp("get_roadmap")["coverage"]["unassigned"] == ["WO-341", "WO-377"]
        history = url + "/history?item_id=F-001&milestone_id=M1"
        assert agent.get(history.replace("/game/", "/other/")).status_code == 403
        assert owner.get(history.replace("/game/", "/other/")).status_code == 404
        assert owner.get(history.replace("M1", "M2")).json()["revisions"][0]["decisions"] == []
        edit = target("feature", "F-001", milestone_id="M1", expected_version=1,
                      expected_decision_version=0, supporting=True)
        assert lead.post(url, json={"changes": [edit]}).status_code == 409
        edit["expected_decision_version"] = 1
        edit["criteria"] = ["Try the revised route"]
        lead.post(url, json={"changes": [edit]}).raise_for_status()
        latest, first = agent.get(history).json()["revisions"]
        assert latest["revision"] == 2 and latest["supporting"] and latest["decisions"] == []
        assert latest["criteria"] == edit["criteria"] and first["criteria"] == ["Play"]
        assert first["decisions"][0]["check_evidence"] == {"1": "Passed"}
        assert first["decisions"][0]["decision"] == "accepted"
        assert lead.post(url, json={"changes": [{**edit, **change(expected_version=1)}]}).status_code == 409
        # Move a checked-out WO. Even if the second edit conflicts, the first must roll back.
        source = change(feature_id="F-001", milestone_id="M1", wo="WO-377",
                        expected_revision=2, state="confirmed")
        destination = change(feature_id="F-001", milestone_id="M2", wo="WO-377",
                             expected_revision=1, state="confirmed")
        lead.post(url, json={"changes": [source]}).raise_for_status()
        remove = {**source, **change(expected_version=1), "state": "removed"}
        for stale in ({"expected_revision": 2}, {"expected_version": 1}):
            assert lead.post(url, json={"changes": [remove, {**destination, **stale}]}).status_code == 409
            assert [l["milestone_id"] for l in mcp("get_roadmap")["links"] if l["wo"] == "WO-377"] == ["M1"]
        move = {"changes": [remove, destination]}
        lead.post(url, json=move).raise_for_status()
        assert all(r["replayed"] for r in lead.post(url, json=move).json()["results"])
        current = owner.get(url+"?include_production=true").json()
        assert [(l["milestone_id"], l["state"]) for l in current["links"] if l["wo"] == "WO-377"] == [
            ("M1", "removed"), ("M2", "confirmed")]
        def checkout(data):
            row = next(o for o in data["production"]["orders"] if o["wo"] == "WO-377")
            assert len(row["claims"]) == 1
            return row["claims"][0]["id"], row["stage"], row["review"]

        assert checkout(snapshot) == checkout(current)
        # Shared WO-338 waits on 377, so neither milestone can dispatch it yet.
        assert mcp("get_producer_brief")["available"]["total"] == 0
        assert mcp("claim_next_work", target_type="wo", milestone="M1")["claim"] is None
        direct = dict(project_slug="game", target_type="wo", target_id="WO-338")
        rejected = agent.post("/api/claims", json=direct)
        assert rejected.status_code == 409 and "WO-377" in rejected.text
        assert mcp_call(agent, "tools/call", {"name": "claim_work", "arguments": direct}).json()["result"]["isError"]
        mcp("update_roadmap", changes=[
            change(waiting_wo="WO-338", prerequisite_wo="WO-377", state="resolved",
                   expected_version=1, reason_md="Verified"),
            change(current_milestone="M2", priority_md="Try the revised route", expected_version=1)])
        available = mcp("get_producer_brief")
        assert available["priority"]["current_milestone"] == "M2"
        home = owner.get(summary).json()
        assert home["milestone"]["accepted"] == 0 and home["milestone"]["required"] == 1
        assert home["waiting"] == 0
        assert owner.get(base + "/board").json()["current_milestone"] == "M2"
        assert owner.get(base + "/overview").json()["project"]["milestone"] == "M2"
        item, = available["available"]["orders"]
        assert item["wo"] == "WO-338" and len(item["targets"]) == 2
        assert mcp("list_available_work", target_type="wo")["items"][0]["milestone"] == "M2"
        for ms in ("M1", "M2"):
            selected, = mcp("list_available_work", target_type="wo", milestone=ms)["items"]
            assert selected["work_order"] == "WO-338" and selected["milestone"] == ms
        mcp("update_roadmap", changes=[change(feature_id="F-001", milestone_id="M1",
            wo="WO-338", state="removed", expected_version=1)])
        assert not mcp("list_available_work", target_type="wo", milestone="M1")["items"]
        held = mcp("claim_next_work", target_type="wo", milestone="M2")["claim"]
        assert held["work_order"] == "WO-338"
        mcp("update_roadmap", changes=[change(waiting_wo="WO-338", prerequisite_wo="WO-377",
            state="confirmed", expected_version=2, reason_md="More checks")])
        pack = mcp("get_assignment", claim_id=held["id"])
        assert pack["waits_for"] == ["WO-377"] and "blocked" in pack["edit_holds"]
        progress = dict(project="game", wo="WO-338", claim_id=held["id"], next_step="Verify", idempotency_key="try-runner")
        failed = mcp_call(agent, "tools/call", {"name": "record_worker_progress", "arguments": progress}).json()["result"]
        assert failed["isError"] and "WO-377" in failed["content"][0]["text"]
        assert not mcp("get_producer_brief")["available"]["total"]
        print("PASS project isolation, atomic edits, separate milestone acceptance and one checkout for shared WO")


if __name__ == "__main__":
    run()
