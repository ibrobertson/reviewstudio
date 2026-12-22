"""Library access, lossless Markdown, edition guards and MCP dispatch links."""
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
        edits.append(target("feature", "F-001", milestone_id="M1"))
        edits.append(change(feature_id="F-001", milestone_id="M1", wo="WO-338", state="confirmed"))
        mcp("update_roadmap", changes=edits)
        native = mcp("create_work_order", title="Work", dept="engineering", brief_md="Native instructions",
                     milestone_id="M1", feature_id="F-001", idempotency_key="native-create")
        def board_rows():
            depts = owner.get(base+"/board").json()["board"]["depts"]
            return [o for d in depts.values() for o in d["orders"] if o["id"] == native["wo"]]

        assert board_rows()[0]["title"] == "Work"  # No published board or status switch required.
        owner.post(base+"/production/status-owner", json={"status_owner": "reviewstudio"}).raise_for_status()
        stale = {"id": native["wo"], "title": "Archive", "status": "done"}
        board = dict(depts=dict(art=dict(orders=[stale], backlog_html="<p>Backlog</p>"),
                                engineering=dict(orders=orders+[stale])))
        owner.post(base+"/board", json={"board": board}).raise_for_status()
        current, = board_rows()
        assert current["title"] == "Work" and current["status"] == "ready"
        assert "Backlog" in owner.get(base+"/board").json()["board"]["depts"]["art"]["backlog_html"]
        url = base + "/documents"
        reserved = "work-order/" + native["wo"]
        assert owner.get(url+"/detail", params={"document_id": reserved}).status_code == 404
        assert owner.post(url+"/decisions", json=change(target="document", target_id=reserved, revision=1,
                          decision="accepted", evidence_md="Reserved")).status_code == 409
        doc = change(document_id="docs/design/river.md", title="River", kind="design",
                     body_md="# River\r\n\r\n  drift 🎣  \r\n", item_ids=["F-001"], work_orders=["WO-341"],
                     expected_decision_version=0, source_commit="a"*40)
        assert not mcp("list_documents")["total"]
        for bad in [{"document_id": "work-order/WO-338"}, {"kind": "work-order-archive"},
                    {"work_orders": ["WO-999"]}, {"body_md": "  "}]:
            assert owner.post(url, json={**doc, **bad}).status_code >= 400
        result = mcp("save_document", **doc)
        assert result["revision"] == 1 and mcp("save_document", **doc)["replayed"]
        assert agent.get("/api/projects/other/documents").status_code == 403
        assert not owner.get("/api/projects/other/documents").json()["total"]
        key = {"document_id": doc["document_id"]}
        assert owner.get("/api/projects/other/documents/detail", params=key).status_code == 404
        entry = mcp("list_documents", search="DrIFt", item_id="F-001", wo="WO-341")["documents"][0]
        assert "body_md" not in entry and entry["approval_status"] == "pending_approval"
        assert not mcp("list_documents", kind="audio")["total"]
        assert not mcp("list_documents", offset=1)["documents"]
        assert owner.get(base+"/roadmap?include_production=true").json()["documents"] == [entry]
        read = mcp("get_document", **key)
        assert read["body_md"] == doc["body_md"] and read["original_commit"] == doc["source_commit"]
        assert read["via_agent"] and read["work_orders"] == doc["work_orders"]
        part = mcp("get_document", **key, length=10)
        assert part["body_md"] + mcp("get_document", **key, offset=part["next_offset"])["body_md"] == doc["body_md"]
        brief = mcp("get_producer_brief")
        order = next(o for o in brief["available"]["orders"] if o["wo"] == "WO-338")
        assert order["documents"] == [dict(key, revision=1, approval_status="pending_approval")]
        # Feature links resolve through the same confirmed plan in all three tools.
        assert mcp("list_documents", wo=native["wo"])["documents"] == [entry]
        held = mcp("claim_next_work", target_type="wo", wo=native["wo"])["claim"]
        def assignment(**kwargs):
            return mcp("get_assignment", claim_id=held["id"], **kwargs)
        pack = assignment()
        assert pack["documents"] == [entry] and pack["targets"][0]["criteria"] == ["Play"]
        assert pack["brief"]["body_md"] == "Native instructions"
        assert assignment(include_document_text=True)["documents"][0]["body_md"] == doc["body_md"]
        assert pack["document_changes"] is None
        mcp("record_worker_progress", claim_id=held["id"], wo=native["wo"], next_step="Read",
            idempotency_key="start-worker")
        assert assignment()["document_changes"] == []
        choice = change(target="document", target_id=doc["document_id"], revision=1,
                        decision="accepted", evidence_md="Read and checked")
        for denied in (agent, lead):
            assert denied.post(url+"/decisions", json=choice).status_code == 403
        owner.post(url+"/decisions", json=choice).raise_for_status()
        assert owner.post(url+"/decisions", json=dict(choice, idempotency_key=uuid4().hex)).status_code == 409
        assert assignment()["documents"][0]["approval_status"] == "accepted"
        assert assignment()["document_changes"] == [dict(key, at_start=[1,0], now=[1,1])]
        assert "recheck_documents" in assignment()["edit_holds"]
        assert assignment()["documents"][0]["decision_evidence_md"] == "Read and checked"
        update = dict(doc, idempotency_key=uuid4().hex, expected_version=1, body_md="New", item_ids=[], work_orders=[])
        del update["source_commit"]
        assert lead.post(url, json=update).status_code == 409
        update["expected_decision_version"] = 1
        lead.post(url, json=update).raise_for_status()
        assert owner.post(url+"/decisions", json=dict(choice, idempotency_key=uuid4().hex)).status_code == 409
        assert lead.post(url, json=dict(update, idempotency_key=uuid4().hex)).status_code == 409
        assert not assignment()["documents"]
        assert assignment()["document_changes"] == [dict(key, at_start=[1,0], now=None)]
        latest = mcp("get_document", **key)
        assert latest["revision"] == 2 and latest["body_md"] == "New" and not latest["via_agent"]
        assert latest["approval_status"] == "pending_approval" and not latest["decisions"]
        assert not latest["item_ids"] and not latest["work_orders"]
        assert not mcp("list_documents", item_id="F-001")["total"]
        old = mcp("get_document", **key, revision=1)
        assert old["decisions"][0]["evidence_md"] == choice["evidence_md"]
        assert old["approval_status"] == "accepted" and old["body_md"] == doc["body_md"]
        assert old["item_ids"] == ["F-001"] and len(old["history"]) == 2
        print("Document library tests passed")


if __name__ == "__main__":
    run()
