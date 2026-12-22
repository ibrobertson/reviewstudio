"""A complete producer round trip in a disposable game, including retries and handoff."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
import secrets
import tempfile
from uuid import uuid4

from fastapi.testclient import TestClient
from test_multi_creator import make_client
from test_team_collaboration import mcp_call


def run():
    with tempfile.TemporaryDirectory() as root:
        owner = make_client(Path(root))
        owner.post("/api/auth/setup", json=dict(username="director", password=secrets.token_urlsafe(24))).raise_for_status()
        for game in ("game", "other"):
            owner.post("/api/projects", json=dict(slug=game, name=game)).raise_for_status()

        def key(name):
            k = owner.post("/api/admin/api-keys", json=dict(name=name, project_slug="game")).json()
            return k["api_key"]["id"], TestClient(owner.app, headers={"X-API-Key": k["key"]})

        aid, agent = key("Claude on A")
        bid, second = key("Codex on B")

        def tool(name, client=agent, error=None, **args):
            response = mcp_call(client, "tools/call", dict(name=name, arguments=dict(project="game", **args))).json()
            assert "result" in response, response
            result = response["result"]
            if error:
                assert result["isError"] and f"HTTP {error}" in result["content"][0]["text"], result
                return
            assert not result["isError"], result
            return result["structuredContent"]

        def item(kind, ident, **fields):
            return dict(idempotency_key=uuid4().hex, expected_version=0, kind=kind, item_id=ident,
                        title=ident, outcome_md="Move", criteria=["Player moves"], state="confirmed", **fields)

        tool("update_roadmap", changes=[item("milestone","M1"), item("feature","F-001",milestone_id="M1")])
        native = tool("create_work_order", title="Walk upstream", dept="engineering", brief_md="Use input",
                      milestone_id="M1", feature_id="F-001", idempotency_key="native-create")
        wo = native["wo"]
        claim = tool("claim_next_work", target_type="wo", wo=wo, paths=["src/walk"], branch="walk")["claim"]
        cid = claim["id"]
        assignment = tool("get_assignment", claim_id=cid)
        template = assignment["result_template"]
        assert template["assignment_revision"] == assignment["assignment_revision"]
        check, = template["checks_and_results"]
        assert check["criterion_id"] == "M1/F-001/1"
        assert check["outcome"] == "not_run"
        check.update(outcome="pass", evidence_ids=["test"])
        template.update(status="done", summary="Walked upstream", revision="a"*40, changed_paths=["src/walk/move.gd"],
                        evidence=[dict(id="test", kind="text", description="PASS movement test")],
                        next_step="Check the walking speed")
        worker = tool("record_worker_progress", wo=wo, claim_id=cid, role=template["role"],
                      next_step="Walk", idempotency_key="worker-start")
        running = tool("get_assignment", claim_id=cid)
        submit = dict(result=template, claim_id=cid, worker_run_id=worker["worker_run_id"],
                      worker_run_version=worker["version"], idempotency_key="first-result")
        send = "submit_department_result"
        get = "get_department_results"
        url = "/api/projects/game/production/results"
        tool(send, second, 403, **submit)
        tool(send, error=409, **submit, expected_key_id=bid)
        tool(send, error=409, **{**submit, "worker_run_id": 999})
        tool(send, error=409, **dict(submit, worker_run_version=999))
        for overrides, code in [
            (dict(wo="WO-999"),409), (dict(role="artist"),422), (dict(assignment_revision="0"*64),409),
            (dict(changed_paths=["src"]),422), (dict(changed_paths=["src/walker/file"]),422),
            (dict(changed_paths=["src/walk/../other"]),422), (dict(evidence=[]),422),
            (dict(checks_and_results=[check, check]),422),
            (dict(checks_and_results=[dict(check,name="Different")]),422),
        ]:
            tool(send, error=code, **{**submit,"result":dict(template,**overrides)})
        assert not tool(get, wo=wo)["results"]
        with ThreadPoolExecutor(max_workers=2) as pool:
            receipts = list(pool.map(lambda _: tool(send, **submit), range(2)))
        assert sum(bool(r.get("replayed")) for r in receipts) == 1
        first = receipts[0]
        assert not first["published"] and first["gaps"] == []
        assert first["review_draft"]["title"] == "Walk upstream" and first["review_draft"]["round_label"] == "Round 1"
        tool(send, error=409, **{**submit, "result":dict(template, summary="Replacement")})
        current = tool("get_assignment", claim_id=cid)
        assert current["latest_result"]["result_id"] == first["result_id"]
        assert running["order"]["worker_state"] == "live" and current["order"]["worker_state"] != "live"
        assert current["order"]["version"] == running["order"]["version"] and current["reviews"] == []
        assert current["handoff"]["next_step"] == template["next_step"]
        assert current["checkout"]["state"] == "active"
        assert owner.get(url+"/"+wo).json()["results"][0]["summary"] == template["summary"]
        assert agent.get(url.replace("game","other")+"/"+wo).status_code == 403
        assert TestClient(owner.app).get(url+"/"+wo).status_code in (401,403)
        subsequent = {k:v for k,v in submit.items() if not k.startswith("worker_run")}
        partial = dict(template, status="partial", checks_and_results=[], evidence=[], revision="")
        assert tool(send, error=422, **dict(subsequent, idempotency_key="readonly-1",
                    result=dict(template, role="code-reviewer"))) is None
        saved = tool(send, **dict(subsequent, idempotency_key="second-result",result=partial))
        assert "No evidence supplied" in saved["gaps"] and saved["review_draft"]["needs_follow_up"]
        assert any("Player moves" in g for g in saved["gaps"])
        page = tool(get, wo=wo, limit=1)
        assert page["results"][0]["status"] == "partial"
        assert tool(get, wo=wo, before_id=page["next_before_id"])["results"][0]["result_id"] == first["result_id"]

        # Binary evidence is private. A retry includes the file bytes in the request identity.
        report = deepcopy(template)
        report["evidence"].append(dict(id="frame", kind="screenshot", description="Upstream view", filename="walk.png"))
        meta = dict(subsequent, project="game", result=report, idempotency_key="image-result")
        def upload(content):
            return agent.post(url,data={"metadata":json.dumps(meta)},files={"files":("walk.png",content,"image/png")})
        import io
        from PIL import Image
        data = io.BytesIO()
        Image.new("RGB", (3,3)).save(data, format="PNG")
        png = data.getvalue()
        assert upload(b"not a screenshot").status_code == 422
        uploaded = upload(png)
        assert uploaded.status_code == 200 and not uploaded.json()["gaps"], uploaded.text
        assert upload(png).json()["replayed"]
        assert upload(png+b"changed").status_code == 409
        link = f"{url}/{wo}/{uploaded.json()['result_id']}/frame"
        assert tool(get, wo=wo)["results"][0]["evidence"][1]["download"] == link
        assert owner.get(link).content == png and agent.get(link).content == png
        assert TestClient(owner.app).get(link).status_code in (401,403)
        assert agent.get(link.replace("game","other")).status_code == 403
        assert owner.get(link.replace(wo,"WO-999")).status_code == 404
        assert len(tool(get,wo=wo)["results"]) == 3

        tool("save_document", document_id="docs/GAME_BRIEF.md", title="Game", kind="game-brief", body_md="New goal",
             item_ids=[], work_orders=[], expected_version=0, expected_decision_version=0, idempotency_key="add-brief")
        tool(send, error=409, **dict(submit,idempotency_key="stale-result"))
        assert tool(send, **submit)["replayed"]
        owner.post(f"/api/claims/{cid}/reassign",json=dict(user_id=claim["claimed_by_user_id"],key_id=bid)).raise_for_status()
        tool(send,error=403,**submit)
        pack = tool("get_assignment",second,claim_id=cid)
        assert pack["latest_result"]["next_step"] == template["next_step"]
        assert tool(get,second,wo=wo)["results"][0]["agent"] == claim["agent_name"]
        tool(send,second,409,**dict(submit, result=dict(template,assignment_revision=pack["assignment_revision"])))
        second.post(f"/api/claims/{cid}/release").raise_for_status()
        tool(send,second,409,**submit)
        assert len(tool(get,second,wo=wo)["results"]) == 3
        art = tool("create_work_order", title="River reeds", dept="art", brief_md="Model",
                   milestone_id="M1", feature_id="F-001", idempotency_key="native-reeds")
        work = tool("claim_next_work", target_type="wo", wo=art["wo"])["claim"]
        pack = tool("get_assignment", claim_id=work["id"])
        report = dict(template, wo=art["wo"], assignment_revision=pack["assignment_revision"],
                      role="artist", changed_paths=[], revision="")
        receipt = tool(send, claim_id=work["id"], result=report, idempotency_key="reeds-report")
        assert any("Missing presentation" in g for g in receipt["gaps"])
        import db
        db.init_db()
        with db.get_conn() as conn:
            assert conn.execute("SELECT count(*) FROM department_results WHERE role='artist' AND status='done'").fetchone()[0] == 1
            assert not conn.execute("PRAGMA foreign_key_check").fetchall()
        assert len(tool(get, wo=wo)["results"]) == 3
        print("PASS department results, reservations, assignment revisions, retries, evidence, history and transfer")


if __name__ == "__main__":
    run()
