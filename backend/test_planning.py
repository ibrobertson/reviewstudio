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
        assert lead.get("/api/projects/other/roadmap").status_code == 403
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
        print("PASS project isolation, atomic edits, separate milestone acceptance and one checkout for shared WO")


if __name__ == "__main__":
    run()
