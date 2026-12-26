"""Native WO lifecycle against the application, MCP and two clones of a throwaway Git remote."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import test_github_fixture as github
import secrets
import subprocess
import tempfile

from fastapi.testclient import TestClient
from test_multi_creator import make_client
from test_multi_machine import init_clone, git
from test_team_collaboration import mcp_call

GAME = "example"
BASE = "/api/projects/" + GAME
ORDERS = BASE + "/work-orders"


def run():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        owner = make_client(root / "data")
        password = secrets.token_urlsafe(24)
        owner.post("/api/auth/setup", json=dict(username="director", display_name="Director",
                                                password=password)).raise_for_status()
        for slug in (GAME, "other"):
            owner.post("/api/projects", json=dict(slug=slug, name=slug)).raise_for_status()

        def user(name, role):
            uid = owner.post("/api/admin/users", json=dict(username=name, password=password)).json()["user"]["id"]
            owner.post(f"/api/admin/users/{uid}/grants", json=dict(
                scope_type="project", scope_value=GAME, project_slug=GAME, permission=role)).raise_for_status()
            client = TestClient(owner.app)
            client.post("/api/auth/login", json=dict(username=name, password=password)).raise_for_status()
            return client

        def producer(client):
            key = client.post("/api/admin/api-keys", json=dict(name="Producer", project_slug=GAME)).json()["key"]
            return TestClient(owner.app, headers={"X-API-Key": key})

        def tools(client):
            def call(name, **args):
                result = mcp_call(client, "tools/call", {"name": name, "arguments": args}).json()["result"]
                assert not result["isError"], (name, result["content"][0]["text"])
                return result["structuredContent"]
            return call

        def snap():
            r = owner.get(BASE + "/production?include_done=true").raise_for_status().json()
            return next(o for o in r["orders"] if o["wo"] == wo)

        lead = user("lead", "lead")
        dev = user("developer", "contributor")
        director_key, lead_key, dev_key = map(producer, (owner, lead, dev))
        plan, work = tools(lead_key), tools(dev_key)
        new = dict(title="Tune walking speed", dept="engineering", brief_md="# Goal\nMove at 3 m/s.",
                   idempotency_key="create-speed")
        for client in (dev, dev_key):
            assert client.post(ORDERS, json={**new,"milestone_id":"M1","feature_id":"F-001"}).status_code == 403
        assert lead_key.post("/api/projects/other/work-orders", json={**new,"milestone_id":"M1","feature_id":"F-001"}).status_code == 403
        assert lead.post(ORDERS, json=new).status_code == 422
        new.update(milestone_id="M1", feature_id="F-001")
        assert lead.post(ORDERS, json=new).status_code == 422
        def target(kind, item, state="confirmed", version=0, **fields):
            return dict(kind=kind, item_id=item, state=state, title=item, outcome_md="Walk", criteria=["Check pace"],
                        expected_version=version, idempotency_key="target-"+item+"-"+str(version), **fields)
        plan("update_roadmap", project=GAME, changes=[
            target("milestone", "M1"), target("milestone", "M2"),
            target("feature", "F-001", "proposed", milestone_id="M1")])
        assert lead.post(ORDERS, json=new).status_code == 422
        plan("update_roadmap", project=GAME, changes=[target("feature", "F-001", version=1, milestone_id="M1")])
        assert lead.post(ORDERS, json={**new, "milestone_id": "M2"}).status_code == 422
        assert owner.post("/api/projects/other/work-orders", json=new).status_code == 422
        assert lead.post(ORDERS, json={**new, "dept": "unknown"}).status_code == 422
        made = plan("create_work_order", project=GAME, **new)
        wo = made["wo"]
        assert wo == "WO-001" and made["brief_revision"] == 1, made
        assert lead_key.post(ORDERS, json=new).json()["replayed"]
        assert lead_key.post(ORDERS, json={**new, "feature_id":"F-002"}).status_code == 409
        assert work("get_work_order", project=GAME, wo=wo)["targets"] == [{"milestone_id":"M1","feature_id":"F-001"}]
        assert len(plan("get_roadmap",project=GAME)["links"]) == 1
        assert lead_key.post(ORDERS, json={**new, "title": "Mismatch"}).status_code == 409
        assert snap()["stage"] == "ready" and snap()["source"] == "reviewstudio"
        assert work("get_work_order", project=GAME, wo=wo)["brief_md"] == new["brief_md"]
        edit = dict(brief_md="# Goal\nMove at 4 m/s.\n", expected_revision=1, idempotency_key="revise-speed")
        assert dev_key.patch(f"{ORDERS}/{wo}", json=edit).status_code == 403
        assert lead.patch(f"{ORDERS}/{wo}", json=edit).json()["brief_revision"] == 2
        assert owner.patch(f"{ORDERS}/{wo}", json=edit).status_code == 409
        assert plan("get_work_order", project=GAME, wo=wo, revision=1)["brief_md"] == new["brief_md"]
        assert owner.get(f"{ORDERS}/{wo}").json()["brief_md"] == edit["brief_md"]
        payload = dict(format="reviewstudio.work-orders", version=1, idempotency_key="old-kit-0001",
                       orders=[dict(id=wo, title="Stale", status="done"), dict(id="WO-040", title="Git", status="ready")])
        result = lead.post(BASE + "/production/orders/import", json=payload).json()
        assert result["conflicts"][0]["wo"] == wo and result["applied"] == ["WO-040"], result
        for mode in ("reviewstudio", "git"):
            owner.post(BASE + "/production/status-owner", json={"status_owner": mode}).raise_for_status()
            if mode == "reviewstudio":
                blocked = {**payload, "idempotency_key": "legacy-creation",
                           "orders": [dict(id="WO-099", title="Unplanned", status="ready")]}
                result = lead.post(BASE + "/production/orders/import", json=blocked).json()
                assert result["conflicts"][0]["wo"] == "WO-099" and not result["applied"]
            assert snap()["stage"] == "ready" and snap()["title"] == new["title"]
            assert wo not in {o["wo"] for o in owner.get(BASE + "/production/orders/export").json()["orders"]}
        available = work("list_available_work", project=GAME)["items"]
        ready = next(o for o in available if o["work_order"] == wo)
        assert ready["source"] == "reviewstudio" and ready["brief_revision"] == 2
        assert owner.get(BASE + "/production").json()["sources"]["native_orders"] == 1
        print("PASS permissions, atomic creation, retries, revision history and stale Git isolation")
        bare = root / "remote.git"
        subprocess.run(["git", "init", "--bare", "-b", "main", str(bare)], check=True, capture_output=True)
        main = init_clone(bare, root / "lead", "Lead")
        (main / "speed.txt").write_text("2\n")
        git.git(main, "add", "speed.txt")
        git.git(main, "commit", "-m", "Seed")
        git.git(main, "push", "-u", "origin", "main")
        github.transport(root, bare)
        url = BASE + "/game-setup"
        assert lead.post(url + "/key").status_code == 403
        assert director_key.get(url).status_code == 403
        saved = github.connect(owner, GAME)
        assert owner.put(url, json={"repository": "-bad/injection"}).status_code == 422
        assert owner.put(url, json={"repository": "example/unreachable"}).status_code == 503
        assert owner.get(url).json() == saved
        repo = init_clone(bare, root / "dev", "Developer")
        claim = dict(project_slug=GAME, target_type="wo", target_id=wo, paths=["speed.txt"])
        cid = work("claim_work", **claim)["claim"]["id"]
        package = work("get_assignment", project=GAME, claim_id=cid)
        assert package["brief"] == dict(source="reviewstudio", revision=2, body_md=edit["brief_md"])
        assert package["checkout"]["paths"] == ["speed.txt"] and package["order"]["title"] == new["title"]
        assert work("get_my_work", project=GAME)["claims"][0]["brief_revision"] == 2
        assert snap()["stage"] == "claimed" and snap()["claims"][0]["dept"] == "engineering"
        assert owner.post("/api/claims", json=claim).status_code == 409
        wt = Path(git.prepare(work, repo, GAME, cid, remote="origin")["worktree"])
        (wt / "speed.txt").write_text("4\n")
        git.git(wt, "add", "speed.txt")
        git.git(wt, "commit", "-m", wo+" Adjust speed")
        # The API and MCP use the same transaction. A failed attempt cannot publish or supersede a round.
        import json
        head = git.git(wt, "rev-parse", "HEAD")
        def package_now():
            return work("get_assignment", project=GAME, claim_id=cid)
        def readiness():
            return package_now()["workflow"]["review"]
        def reject(commit):
            data = dict(project_slug=GAME, title=new["title"], work_order=wo, dept="engineering",
                        branch=package_now()["checkout"]["branch"], commit_sha=commit)
            response = dev_key.post("/api/reviews", data={"metadata":json.dumps(data)})
            assert response.status_code == 409, response.text
            assert not package_now()["reviews"] and package_now()["checkout"]["state"] == "active"
        assert readiness()["state"] == "blocked"
        reject(head)
        template = package_now()["result_template"]
        report = dict(template, revision=head, summary="Pace", status="done", changed_paths=["speed.txt"],
                      next_step="Check pace", evidence=[dict(id="test",kind="text",description="Walk pass")],
                      checks_and_results=[dict(c,outcome="pass",evidence_ids=["test"]) for c in template["checks_and_results"]])
        def record(key, **patch):
            return work("submit_department_result", project=GAME, claim_id=cid, idempotency_key=key,
                        result=dict(report, **patch))
        partial = record("partial-scope",status="partial")
        assert partial["workflow"]["review"]["state"] == "blocked"
        reject(head)
        record("report-ready")
        assert readiness()["state"] == "needs_editor"
        reject(head)
        editorial = dict(role="review-editor", editor_decision="READY", changed_paths=[],
                         reviewed_result_ids=package_now()["editor_template"]["reviewed_result_ids"],
                         checks_and_results=[dict(name="Check presentation",outcome="pass",evidence_ids=["test"])])
        record("editor-ready",**editorial)
        assert readiness()["state"] == "ready"
        reject("f"*40)
        record("report-newer",remaining_risks=["Test failed"])
        retry = record("editor-ready",**editorial)
        assert retry["replayed"] and retry["workflow"]["review"]["state"] == "blocked"
        reject(head)
        final_report = record("report-revised")
        assert readiness()["state"] == "needs_editor"
        stale = mcp_call(dev_key, "tools/call", {"name":"submit_department_result", "arguments": {
            "project": GAME, "result":dict(report,**editorial), "claim_id":cid, "idempotency_key":"old-clearance"}})
        assert stale.json()["result"]["isError"]
        editorial["reviewed_result_ids"] = package_now()["editor_template"]["reviewed_result_ids"]
        editor = record("editor-revised",**editorial)
        assert readiness()["result_ids"] == [final_report["result_id"],editor["result_id"]]
        submitted = git.submit(work, wt, GAME, cid, new["title"], "Check the new speed",
                               remote="origin", round_label="Round 1")["review"]
        rid = submitted["id"]
        assert submitted["brief_revision"] == 2 and snap()["stage"] == "awaiting_director"
        detail = owner.get("/api/reviews/"+rid).json()["review"]
        assert detail["brief_revision"] == 2 and detail["work_order_title"] == new["title"]
        library = owner.get("/api/reviews", params={"project": GAME}).json()["reviews"]
        assert next(r for r in library if r["id"] == rid)["work_order_title"] == new["title"]
        assert work("get_work_order", project=GAME, wo=wo)["review_ids"] == [rid]
        assert lead.patch(f"{ORDERS}/{wo}", json={**edit, "expected_revision": 2, "idempotency_key": "edit-again"}).status_code == 409
        assert not plan("list_merge_queue", project=GAME)["queue"]
        owner.post(f"/api/reviews/{rid}/feedback", json={"decision": "approved"}).raise_for_status()
        assert plan("list_merge_queue", project=GAME)["queue"][0]["brief_revision"] == 2
        gate = package_now()["workflow"]["integration"]
        assert gate["can_begin"] and gate["next_in_queue"] and gate["result_ids"] == [final_report["result_id"], editor["result_id"]]
        # New prerequisites suspend an approved delivery until the dependency is resolved.
        for version, state in enumerate(("confirmed","resolved")):
            plan("update_roadmap",project=GAME,changes=[dict(waiting_wo=wo,prerequisite_wo="WO-040",
                expected_version=version,reason_md="Check route",state=state,idempotency_key="dependency-"+state)])
            if not version:
                assert not plan("list_merge_queue",project=GAME)["queue"]
                assert not plan("begin_merge",project=GAME)["item"]
                assert "WO-040" in package_now()["workflow"]["integration"]["reasons"][0]
                assert snap()["stage"] != "ready_to_integrate"
        assert package_now()["workflow"]["integration"]["next_in_queue"]
        assert dev_key.post(f"/api/claims/{cid}/complete").status_code == 409
        assert snap()["stage"] != "done"
        # A producer reports success before a push. Even a real approved SHA cannot prove it landed.
        attempt = plan("begin_merge", project=GAME)["attempt"]
        assert owner.put(url, json={"repository": "example/game"}).status_code == 409
        locked = package_now()["workflow"]
        assert locked["handoff"]["state"] == "locked" and not locked["integration"]["can_begin"]
        wrong = mcp_call(lead_key, "tools/call", {"name": "finish_merge", "arguments": {
            "project": GAME, "attempt": attempt, "merged": True, "integration_commit": submitted["commit_sha"]
        }}).json()["result"]
        assert wrong["isError"] and "does not confirm" in wrong["content"][0]["text"], wrong
        assert not plan("list_merge_queue", project=GAME)["lock"]
        assert not snap()["merged"] and snap()["stage"] != "done"
        assert plan("list_merge_queue", project=GAME)["queue"][0]["review_id"] == rid
        # A local merge and failed connection must be recoverable without another approval or merge.
        git.git(main, "fetch", "origin", submitted["branch"])
        git.git(main, "merge", "--no-ff", "FETCH_HEAD", "-m", "Local integration")
        local = git.git(main, "rev-parse", "HEAD")
        from unittest.mock import patch
        with patch.dict("os.environ", REVIEW_STUDIO_GIT_KEYS=str(root / "missing-keys")):
            attempt = plan("begin_merge", project=GAME)["attempt"]
            lost = mcp_call(lead_key, "tools/call", {"name": "finish_merge", "arguments": {
                "project": GAME, "attempt": attempt, "merged": True, "integration_commit": local
            }}).json()["result"]
            assert lost["isError"] and "deploy key" in lost["content"][0]["text"]
        assert not plan("list_merge_queue", project=GAME)["lock"] and not snap()["merged"]
        result = git.merge_next(plan, main, GAME, remote="origin")
        assert result["head"] == local
        assert result["verified_main"] == git.git(bare, "rev-parse", "main")
        assert result["merged"] and git.git(bare, "rev-parse", "main") == result["head"]
        assert git.git(bare, "ls-tree", "-r", "--name-only", "main") == "speed.txt"
        assert git.git(bare, "show", "main:speed.txt") == "4"
        assert git.is_ancestor(main, git.git(wt, "rev-parse", "HEAD"), result["head"])
        assert snap()["stage"] == "done" and snap()["revision"] == result["head"] and snap()["merged"]
        assert not snap()["claims"] and not plan("list_merge_queue", project=GAME)["queue"]
        assert owner.post("/api/claims", json=claim).status_code == 409
        assert wo not in {o["wo"] for o in owner.get(BASE + "/production").json()["orders"]}
        print("PASS checkout, pinned brief and commit, human approval, Git push, integration and completion")
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(client.post, ORDERS, json={**new, "idempotency_key": "parallel-"+str(i)})
                    for i, client in enumerate((owner, director_key))]
            assert {job.result().json()["wo"] for job in jobs} == {"WO-041", "WO-042"}
        print("PASS concurrent issuance")
        assert lead.get(f"{ORDERS}/{wo}?revision=0").status_code == 422
        other = "WO-041"
        cid2 = plan("claim_work", **{**claim, "target_id": other})["claim"]["id"]
        args = dict(project=GAME, claim_id=cid2, title=new["title"])
        first = plan("submit_for_review", **args, round_label="Round 1", note="Check walking pace.")["review"]
        assert first["brief_revision"] == 1
        update = {**edit, "idempotency_key": "second-round-brief"}
        assert lead_key.patch(f"{ORDERS}/{other}", json=update).status_code == 409
        owner.post(f"/api/reviews/{first['id']}/feedback", json={
            "decision": "changes_requested", "general_comment": "Increase the speed."}).raise_for_status()
        assert plan("edit_work_order", project=GAME, wo=other, **update)["brief_revision"] == 2
        assert plan("edit_work_order", project=GAME, wo=other, **update)["replayed"]
        second = plan("submit_for_review", **args, round_label="Round 2", note="Recheck at 4 m/s.")["review"]
        listed = {r["id"]: r["brief_revision"] for r in plan("list_reviews", project=GAME)["reviews"]}
        for number, review, brief in ((1, first, new), (2, second, edit)):
            assert listed[review["id"]] == number
            pinned = plan("get_work_order", project=GAME, wo=other, revision=number)
            assert pinned["review_ids"] == [review["id"]] and pinned["brief_md"] == brief["brief_md"]
            detail = owner.get("/api/reviews/" + review["id"]).json()["review"]
            assert detail["brief_revision"] == number and detail["title"] == new["title"]
        print("PASS two rounds retain the same title and their respective briefs after changes requested")
        followup = dict(project_slug=GAME, title=new["title"], dept=new["dept"],
                        thread_key=other, round_label="Round 3")
        payload = {"metadata": json.dumps(followup)}
        assert dev_key.post("/api/reviews", data=payload).status_code == 409
        third = lead_key.post("/api/reviews", data=payload).raise_for_status().json()["review"]
        assert third["work_order"] == other and third["brief_revision"] == 2
        assert third["active_claim"]["id"] == cid2
        print("PASS inherited native order respects checkout and current brief")
        owner.delete(BASE).raise_for_status()


if __name__ == "__main__":
    run()
