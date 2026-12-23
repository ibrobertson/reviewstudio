"""Exercise four independent producer keys through the shipped stdio adapter and a local bare remote."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile

import httpx

from test_multi_machine import git, github, init_clone, server, TOOLS


class Producer:
    def __init__(self, url, project, key, folder):
        self.project = project
        self.env = dict(PATH=os.environ["PATH"], HOME=str(folder), REVIEW_STUDIO_URL=url,
                        REVIEW_STUDIO_API_KEY=key, REVIEW_STUDIO_REMOTE="origin",
                        REVIEW_STUDIO_REPO=str(folder))
        self.folder = folder

    def rpc(self, method, **params):
        # A fresh interpreter and no conversation state on every call.
        req = dict(jsonrpc="2.0", id=1, method=method, params=params)
        output = subprocess.run([sys.executable, str(TOOLS / "reviewstudio_mcp.py")], cwd=self.folder,
                                env=self.env, input=json.dumps(req)+"\n", text=True,
                                timeout=30, check=True, capture_output=True)
        reply = json.loads(output.stdout)
        assert "result" in reply, str(reply.get("error"))[:400]
        return reply["result"]

    def __call__(self, name, *, error=None, **args):
        args.setdefault("project", self.project)
        result = self.rpc("tools/call", name=name, arguments=args)
        if error:
            assert result["isError"] and f"HTTP {error}" in result["content"][0]["text"], name
            return
        assert not result["isError"], (name, result["content"][0]["text"][:350])
        return result["structuredContent"]


def post(browser, path, **args):
    response = browser.post("/api/" + path, json=args)
    assert response.is_success, (path, response.status_code, response.text[:250])
    return response.json()


def run(project="studio-test", seed=None, inspect=None):
    with tempfile.TemporaryDirectory(prefix="studio-validation-") as td, ExitStack() as stack:
        root = Path(td)
        bare = root / "origin.git"
        subprocess.run(["git", "init", "--bare", "-b", "main", str(bare)], check=True, capture_output=True)
        main = init_clone(bare, root / "integration", "Integration")
        (main / "pace.txt").write_text("1\n")
        git.git(main, "add", "pace.txt")
        git.git(main, "commit", "-m", "Seed")
        git.git(main, "push", "origin", "main")
        password = secrets.token_urlsafe(24)
        if seed:
            key = seed(root, password)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        url = f"http://127.0.0.1:{port}"
        stack.enter_context(server(root, port))

        def browser():
            return stack.enter_context(httpx.Client(base_url=url, trust_env=False, timeout=20))

        owner = browser()
        if seed:
            post(owner, "auth/login", username="lead", password=password)
        else:
            key = post(owner, "auth/setup", username="lead", display_name="Lead", password=password)["api_key"]
            post(owner, "projects", slug=project, name="Studio trial")
        lead = Producer(url, project, key, main)
        if not seed:
            common = dict(state="confirmed", expected_version=0, outcome_md="Movement", criteria=["Check pace"])
            lead("update_roadmap", changes=[
                dict(common, kind="milestone", item_id="M1", title="Start", idempotency_key="stage-start"),
                dict(common, kind="feature", item_id="F-001", milestone_id="M1", title="Walk",
                     idempotency_key="feature-walk")])
        plan = lead("get_roadmap")
        feature = next(i for i in plan["items"] if i["kind"] == "feature" and i["state"] == "confirmed"
                       and i["milestone_id"] == "M1" and i["criteria"])
        devs = {}
        for client in ("codex", "claude", "agy", "opencode"):
            uid = post(owner, "admin/users", username=client, password=password)["user"]["id"]
            post(owner, f"admin/users/{uid}/grants", scope_type="project", scope_value=project,
                 project_slug=project, permission="contributor")
            user = browser()
            post(user, "auth/login", username=client, password=password)
            label = client + " on Test"
            response = post(user, "admin/api-keys", name=label, project_slug=project)
            dev = Producer(url, project, response["key"], init_clone(bare, root / client, client))
            dev.uid, dev.kid, dev.label = uid, response["api_key"]["id"], label
            devs[client] = dev
        if inspect:
            inspect(root, owner, lead, devs)
        github.connect(owner, project)
        title = "Check the walking pace"
        wo = lead("create_work_order", title=title, dept="engineering", milestone_id="M1",
                  feature_id=feature["item_id"], brief_md="Verify the movement setting.",
                  idempotency_key="pace-trial")["wo"]
        for client in devs:
            lead("get_game_setup")
            startup = lead("get_producer_brief")["startup"]
            inbox = lead("get_inbox", startup_revision=startup["revision"])
            request = lead("request_production_session", client=client, scope=[wo],
                           startup_token=inbox["startup_token"], idempotency_key="request-"+client)
            grant = post(owner, f"projects/{project}/production/requests/{request['request_id']}/decide",
                         approve=True, client=client)
            lease = lead("acquire_producer_session", client=client, grant_id=grant["grant_id"],
                         idempotency_key="acquire-"+client)
            assert lease["client"] == client
            lead("end_production_session", lease_id=lease["lease_id"], fence=lease["fence"],
                 idempotency_key="finish-"+client)
        before = lead("get_roadmap")

        def take(dev):
            return dev("claim_next_work", target_type="wo", wo=wo, paths=["pace.txt"], agent_name=dev.label)["claim"]

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(take, devs.values()))
        claim, = [r for r in results if r]
        first = next(name for name, dev in devs.items() if dev.kid == claim["claimed_by_key_id"])
        cid = claim["id"]
        transfer = f"claims/{cid}/reassign"

        def assign(dev):
            return dev("get_assignment", claim_id=cid, expected_key_id=dev.kid)

        print("PASS one checkout from four simultaneous producers", flush=True)
        chain = [first] + [name for name in devs if name != first]
        previous = None
        for client in chain:
            dev = devs[client]
            if previous:
                post(owner, transfer, user_id=dev.uid, key_id=dev.kid)
                previous("get_assignment", claim_id=cid, error=403)
                assert not previous("get_producer_brief")["checkouts"]
            package = assign(dev)
            contract = {field: package[field] for field in ("role", "dept", "brief", "documents",
                        "targets", "checks", "return_fields", "format", "version")}
            assert package["order"]["wo"] == wo and package["order"]["title"] == title
            if previous:
                assert contract == baseline, [k for k in contract if contract[k] != baseline[k]]
            else:
                baseline = contract
            assert package["role"] == "gameplay-engineer" and package["brief"]["source"] == "reviewstudio"
            assert package["checkout"]["claimed_by_user_id"] == dev.uid
            assert package["checkout"]["agent_name"] == dev.label
            progress = dict(claim_id=cid, wo=wo, client=client, role=package["role"], next_step="Check pace")
            run = dev("record_worker_progress", **progress, idempotency_key="start-"+client,
                      incomplete_checks=["Replay"], evidence=["Checkpoint"], note="Resume here")
            if not previous:
                first_run = run["worker_run_id"]
                for name, change, error in [("duplicate", {}, 409), ("wrong-role", {"role": "artist"}, 422),
                                            ("branch", {"role": "qa", "branch": "another"}, 409),
                                            ("path", {"role": "qa", "paths": ["elsewhere.txt"]}, 409)]:
                    dev("record_worker_progress", **dict(progress, **change), error=error,
                        idempotency_key="invalid-"+name)
                check = dict(progress, role="qa")
                qa = dev("record_worker_progress", **check, idempotency_key="parallel-qa")
                dev("record_worker_progress", **check, worker_run_id=qa["worker_run_id"], expected_version=1,
                    state="done", idempotency_key="finish-qa")
                active = assign(dev)
                assert active["order"]["worker_state"] == "live"
                assert active["handoff"]["note"] == "Resume here"
            dev("record_worker_progress", wo=wo, claim_id=cid, next_step="Check pace",
                worker_run_id=run["worker_run_id"], expected_version=1,
                state="interrupted", interruption="Switching machines", idempotency_key="stop-"+client)
            if not previous:
                dev("record_worker_progress", wo=wo, claim_id=cid, next_step="Check pace",
                    worker_run_id=first_run, expected_version=1, state="interrupted", evidence=[],
                    interruption="Switching machines", idempotency_key="stop-"+client, error=409)
            previous = dev
        print("PASS consistent assignment contract and worker progress", flush=True)
        source = dev
        review = source("submit_for_review", claim_id=cid, title=title, round_label="Round 1",
                        note="Check movement target.")["review"]
        rid = review["id"]
        fid = post(owner, f"reviews/{rid}/feedback", decision="changes_requested",
                   general_comment="Use two units.")["feedback"]["id"]

        def inbox(person):
            return {r["id"] for r in person("get_inbox", mine=True)["feedback"]}

        assert fid in inbox(source)
        dest = devs[first]
        post(owner, transfer, user_id=dest.uid, key_id=dest.kid)
        assert all((fid in inbox(person)) == (person is dest) for person in devs.values())
        current = assign(dest)
        dest("record_worker_progress", claim_id=cid, wo=wo, worker_run_id=first_run, expected_version=2,
             next_step="Stale resume", idempotency_key="old-checkpoint", error=409)
        assert current["handoff"]["note"] == "Resume here"
        assert current["handoff"]["incomplete_checks"] == ["Replay"]
        assert current["handoff"]["evidence"] == ["Checkpoint"]
        assert [f["id"] for f in current["pending_feedback"]] == [fid]
        source("get_assignment", claim_id=cid, error=403)
        dest("advance_work_order", wo=wo, claim_id=cid, feedback_ids=[fid], disposition="revise", review_id=rid,
             expected_version=current["order"]["version"], to_stage="running", next_actor="engineering",
             next_step="Set pace to two", idempotency_key="apply-pace")
        assert fid not in inbox(dest)
        print("PASS corrected routing, checkpoint recovery and acknowledgement", flush=True)
        wt = Path(dest("prepare_worktree", claim_id=cid)["worktree"])
        (wt / "pace.txt").write_text("2\n")
        git.git(wt, "add", "pace.txt")
        git.git(wt, "commit", "-m", wo+" Adjust movement")
        head = git.git(wt, "rev-parse", "HEAD")
        assert (wt / "pace.txt").read_text().strip() == "2"
        for phase in ("result", "editor"):
            package = assign(dest)
            template = package["result_template" if phase == "result" else "editor_template"]
            checks = template["checks_and_results"] if phase == "result" else [dict(name="Verify review package")]
            worker = dest("record_worker_progress", claim_id=cid, wo=wo, client=first, role=template["role"],
                          next_step="Verify change", idempotency_key="verify-"+phase)
            report = dict(template, status="done", revision=head, summary="Checked the change", next_step="Review",
                          changed_paths=["pace.txt"] if phase == "result" else [],
                          evidence=[dict(id="read", kind="text", description="Fixture pace is two")],
                          checks_and_results=[dict(c, outcome="pass", evidence_ids=["read"]) for c in checks])
            if phase == "editor":
                report["editor_decision"] = "READY"
            dest("submit_department_result", claim_id=cid, result=report, idempotency_key="report-"+phase,
                 worker_run_id=worker["worker_run_id"], worker_run_version=worker["version"])
        assert assign(dest)["workflow"]["review"]["state"] == "ready"
        second = dest("submit_worktree", claim_id=cid, title=title, note="Verify pace.", round_label="Round 2")["review"]
        assert not lead("list_merge_queue")["queue"]
        feedback = f"reviews/{second['id']}/feedback"
        discussion = post(owner, feedback, decision="pow_wow", general_comment="Discuss the pace.")
        assert discussion["review_status"] == "pow_wow"
        assert "pow_wow" in assign(dest)["edit_holds"]
        assert not lead("list_merge_queue")["queue"]
        post(owner, feedback, decision="approved")
        assert "pow_wow" not in assign(dest)["edit_holds"]
        print("PASS discussion blocks integration until explicit approval", flush=True)
        assert lead("list_merge_queue")["queue"][0]["commit_sha"] == head
        result = git.merge_next(lead, main, project, remote="origin")
        assert result["verified_main"] == git.git(bare, "rev-parse", "main")
        assert (main / "pace.txt").read_text().strip() == "2"
        after = lead("get_roadmap")
        for old, new in zip(before["items"], after["items"], strict=True):
            prev, now = old.pop("work_orders"), new.pop("work_orders")
            assert old == new  # No change to acceptance, criteria or scope.
            if old["milestone_id"] == "M1" and old["item_id"] in ("M1", feature["item_id"]):
                assert now["done"] == prev["done"] + 1 and now["open"] == prev["open"] - 1
            else:
                assert prev == now
        assert after["coverage"]["assigned"]["done"] == before["coverage"]["assigned"]["done"] + 1
        order = next(o for o in lead("get_production_snapshot", include_done=True)["orders"] if o["wo"] == wo)
        assert order["merged"] and order["stage"] == "done" and not order["claims"]
        startup = lead("get_producer_brief")["startup"]
        assert not any(f["wo"] == wo for f in startup["pending_feedback"])
        assert any(f["review_id"] == second["id"] and f["reason"] == "completed_order"
                   for f in startup["feedback_history"])
        print("PASS verified main, completion, roadmap progress and separate acceptance")


if __name__ == "__main__":
    run()
