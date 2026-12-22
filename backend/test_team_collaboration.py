"""Tests for team roles (contributor/lead/co_owner + dept scope), atomic checkouts, claim-aware inbox, next-wo, and /mcp."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import sys
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

from test_community import png_bytes
from test_multi_creator import make_client

PW = "amber-otter-lantern-42"


def login(app, username: str) -> TestClient:
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"username": username, "password": PW})
    assert r.status_code == 200, r.text
    return c


def mcp_call(client: TestClient, method: str, params: dict | None = None, req_id: int = 1):
    return client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": req_id, "method": method, "params": params or {}},
    )


def run_all_tests() -> None:
    with tempfile.TemporaryDirectory() as td:
        owner = make_client(Path(td))
        app = sys.modules["app"].app
        db = sys.modules["db"]

        # 1. Setup owner + create project + create team members (all without can_create_projects)
        r = owner.post("/api/auth/setup", json={"username": "raid", "display_name": "Raid", "password": PW})
        assert r.status_code == 200, r.text
        owner_key = r.json()["api_key"]
        owner_agent = TestClient(app, headers={"X-API-Key": owner_key})

        r = owner.post("/api/projects", json={"slug": "mend-river", "name": "Mend River"})
        assert r.status_code == 200, r.text

        users: dict[str, int] = {}
        for uname, dname in (
            ("alice", "Alice"),
            ("bob", "Bob"),
            ("carol", "Carol"),
            ("dave", "Dave"),
            ("eve", "Eve"),
        ):
            r = owner.post("/api/admin/users", json={"username": uname, "display_name": dname, "password": PW})
            assert r.status_code == 200, r.text
            users[uname] = r.json()["user"]["id"]

        # Validate co_owner cannot be granted at dept scope
        r = owner.post(
            f"/api/admin/users/{users['carol']}/grants",
            json={"scope_type": "dept", "project_slug": "mend-river", "scope_value": "art", "permission": "co_owner"},
        )
        assert r.status_code == 400, r.text

        # Grant roles:
        # - alice: contributor on dept:art
        # - bob: lead on dept:art + contributor on project
        # - carol: co_owner on project
        # - dave: contributor on project
        # - eve: viewer on project
        grants = [
            ("alice", "dept", "art", "contributor"),
            ("bob", "project", "mend-river", "contributor"),
            ("bob", "dept", "art", "lead"),
            ("carol", "project", "mend-river", "co_owner"),
            ("dave", "project", "mend-river", "contributor"),
            ("eve", "project", "mend-river", "viewer"),
        ]
        for uname, st, sv, perm in grants:
            r = owner.post(
                f"/api/admin/users/{users[uname]}/grants",
                json={"scope_type": st, "project_slug": "mend-river", "scope_value": sv, "permission": perm},
            )
            assert r.status_code == 200, (uname, r.text)

        alice = login(app, "alice")
        bob = login(app, "bob")
        carol = login(app, "carol")
        dave = login(app, "dave")
        eve = login(app, "eve")

        # 2. Contributor without can_create_projects CAN create an Agent API key scoped to their shared game; viewer cannot
        assert eve.post("/api/admin/api-keys", json={"name": "Eve Key"}).status_code == 403
        r = alice.post("/api/admin/api-keys", json={"name": "Alice Art Agent", "project_slug": "mend-river"})
        assert r.status_code == 200, r.text
        alice_agent = TestClient(app, headers={"X-API-Key": r.json()["key"]})

        r = dave.post("/api/admin/api-keys", json={"name": "Dave Agent", "project_slug": "mend-river"})
        assert r.status_code == 200, r.text
        dave_agent = TestClient(app, headers={"X-API-Key": r.json()["key"]})

        r = bob.post("/api/admin/api-keys", json={"name": "Bob Lead Agent", "project_slug": "mend-river"})
        assert r.status_code == 200, r.text
        bob_agent = TestClient(app, headers={"X-API-Key": r.json()["key"]})

        # 3. Dept-scoped contributor agent can upload to art, NOT engineering
        r = alice_agent.post(
            "/api/reviews",
            data={"metadata": json.dumps({"project": "Mend River", "project_slug": "mend-river", "title": "Eng test", "dept": "engineering"})},
        )
        assert r.status_code == 403, r.text

        # The legacy number allocator follows the same project-level authoring rule.
        for contributor in (alice_agent, bob_agent, dave_agent):
            assert contributor.post("/api/projects/mend-river/next-wo").status_code == 403
        r1 = owner_agent.post("/api/projects/mend-river/next-wo")
        r2 = carol.post("/api/projects/mend-river/next-wo")
        assert r1.status_code == 200 and r2.status_code == 200
        assert r1.json()["work_order"] == "WO-001"
        assert r2.json()["work_order"] == "WO-002"

        # Alice uploads WO-001 to art with branch + pr_url
        r = alice_agent.post(
            "/api/reviews",
            data={
                "metadata": json.dumps({
                    "project": "Mend River",
                    "project_slug": "mend-river",
                    "title": "Trout Blockout R1",
                    "dept": "art",
                    "work_order": "WO-001",
                    "thread_key": "WO-001",
                    "branch": "wo-001",
                    "pr_url": "https://github.com/example/game/pull/11",
                })
            },
            files=[("files", ("trout.png", png_bytes((80, 45)), "image/png"))],
        )
        assert r.status_code == 200, r.text
        art_rev_id = r.json()["review"]["id"]
        assert r.json()["review"]["branch"] == "wo-001"
        assert r.json()["review"]["pr_url"] == "https://github.com/example/game/pull/11"
        assert r.json()["review"]["created_by_user_id"] == users["alice"]

        # Dave uploads WO-002 to engineering
        r = dave_agent.post(
            "/api/reviews",
            data={
                "metadata": json.dumps({
                    "project": "Mend River",
                    "project_slug": "mend-river",
                    "title": "Cast Physics R1",
                    "dept": "engineering",
                    "work_order": "WO-002",
                    "thread_key": "WO-002",
                    "branch": "wo-002",
                })
            },
        )
        assert r.status_code == 200, r.text
        eng_rev_id = r.json()["review"]["id"]

        # 4. Lead vs Contributor decision authority
        # Alice (contributor) submitting feedback is advisory (does NOT change status)
        r = alice.post(f"/api/reviews/{art_rev_id}/feedback", json={"decision": "approved", "general_comment": "Looks fine to me"})
        assert r.status_code == 200 and r.json()["feedback"]["advisory"] is True
        assert r.json()["review_status"] == "needs_review"

        # Bob (lead on art, contributor on eng) submits official changes_requested on art -> changes status!
        r = bob.post(f"/api/reviews/{art_rev_id}/feedback", json={"decision": "changes_requested", "general_comment": "Fix tail fin"})
        assert r.status_code == 200 and r.json()["feedback"]["advisory"] is False
        assert r.json()["review_status"] == "changes_requested"

        # Bob on engineering (only contributor there) is advisory!
        r = bob.post(f"/api/reviews/{eng_rev_id}/feedback", json={"decision": "approved", "general_comment": "Nice"})
        assert r.status_code == 200 and r.json()["feedback"]["advisory"] is True
        assert r.json()["review_status"] == "needs_review"

        # Carol (co_owner) CAN manage grants & approve engineering, CANNOT delete project!
        r = carol.post(f"/api/reviews/{eng_rev_id}/feedback", json={"decision": "changes_requested", "general_comment": "Tighten drag"})
        assert r.status_code == 200 and r.json()["feedback"]["advisory"] is False
        assert r.json()["review_status"] == "changes_requested"
        assert carol.delete("/api/projects/mend-river").status_code == 403
        r = carol.post(
            f"/api/admin/users/{users['eve']}/grants",
            json={"scope_type": "project", "project_slug": "mend-river", "scope_value": "mend-river", "permission": "commenter"},
        )
        assert r.status_code == 200, r.text

        # 5. Atomic checkouts, review<->WO linking, path-overlap warnings, round upload -> in_review
        r = alice_agent.post(
            "/api/claims",
            json={
                "project_slug": "mend-river",
                "target_type": "review",
                "target_id": art_rev_id,
                "branch": "wo-001",
                "paths": ["assets/models/trout/", "scenes/river.tscn"],
                "note": "Fixing tail fin",
            },
        )
        assert r.status_code == 200, r.text
        alice_claim_id = r.json()["claim"]["id"]
        assert r.json()["claim"]["work_order"] == "WO-001"
        assert r.json()["path_warnings"] == []

        # Dave tries to check out WO-001 directly -> 409 Conflict!
        r = dave_agent.post(
            "/api/claims",
            json={"project_slug": "mend-river", "target_type": "wo", "target_id": "WO-001"},
        )
        assert r.status_code == 409, r.text

        # Dave must choose a disjoint path even when using a legacy client.
        r = dave_agent.post(
            "/api/claims",
            json={
                "project_slug": "mend-river",
                "target_type": "review",
                "target_id": eng_rev_id,
                "branch": "wo-002",
                "paths": ["scenes/"],
            },
        )
        assert r.status_code == 409 and r.json()["detail"]["path_warnings"]
        r = dave_agent.post("/api/claims", json={
            "project_slug": "mend-river", "target_type": "review",
            "target_id": eng_rev_id, "paths": ["scripts/player"], "branch": "wo-002",
        })
        assert r.status_code == 200, r.text
        dave_claim_id = r.json()["claim"]["id"]
        heartbeat = f"/api/claims/{dave_claim_id}/heartbeat"
        assert dave_agent.post(heartbeat, json={"paths": ["Scenes/./river.tscn"]}).status_code == 409
        assert dave_agent.post(heartbeat, json={"paths": ["scripts/../scenes"]}).status_code == 422
        assert dave_agent.post(heartbeat, json={}).json()["claim"]["paths"] == ["scripts/player"]

        # 6. Claim-aware inbox: Alice only sees WO-001 feedback, Dave only sees WO-002 feedback!
        r_a = alice_agent.get("/api/inbox?project=mend-river")
        r_d = dave_agent.get("/api/inbox?project=mend-river")
        assert r_a.status_code == 200 and r_d.status_code == 200
        a_fb_revs = {f["review_id"] for f in r_a.json()["feedback"]}
        d_fb_revs = {f["review_id"] for f in r_d.json()["feedback"]}
        assert art_rev_id in a_fb_revs and eng_rev_id not in a_fb_revs
        assert eng_rev_id in d_fb_revs and art_rev_id not in d_fb_revs

        # Dave cannot ack Alice's feedback item!
        alice_fb_id = r_a.json()["feedback"][0]["id"]
        r = dave_agent.post("/api/inbox/ack", json={"feedback_ids": [alice_fb_id], "collected_by": "dave"})
        assert r.status_code == 200
        # Still uncollected in Alice's inbox!
        assert any(f["id"] == alice_fb_id for f in alice_agent.get("/api/inbox?project=mend-river").json()["feedback"])

        # Shared ticket pool: Owner files a ticket; neither Alice nor Dave gets it in `tickets`, both see it in `unclaimed_tickets`
        r = owner.post(
            "/api/tickets",
            json={"project_slug": "mend-river", "title": "Water ripple jitter", "area": "art", "priority": "soon"},
        )
        assert r.status_code == 200, r.text
        tk_id = r.json()["ticket"]["id"]
        a_in = alice_agent.get("/api/inbox?project=mend-river").json()
        assert tk_id not in [t["id"] for t in a_in["tickets"]]
        assert tk_id in [t["id"] for t in a_in["unclaimed_tickets"]]

        # Alice claims the ticket -> moves into Alice's `tickets`, gone from Dave's `unclaimed_tickets`
        r = alice_agent.post(
            "/api/claims",
            json={"project_slug": "mend-river", "target_type": "ticket", "target_id": tk_id},
        )
        assert r.status_code == 200, r.text
        tk_claim_id = r.json()["claim"]["id"]
        assert tk_id in [t["id"] for t in alice_agent.get("/api/inbox?project=mend-river").json()["tickets"]]
        assert tk_id not in [t["id"] for t in dave_agent.get("/api/inbox?project=mend-river").json()["unclaimed_tickets"]]

        # 7. Uploading Round 2 on WO-001 flips Alice's claim to in_review & attaches PR link
        r = alice_agent.post(
            "/api/reviews",
            data={
                "metadata": json.dumps({
                    "project": "Mend River",
                    "project_slug": "mend-river",
                    "title": "Trout Blockout R2",
                    "dept": "art",
                    "work_order": "WO-001",
                    "thread_key": "WO-001",
                    "round_label": "Round 2",
                    "branch": "wo-001",
                    "pr_url": "https://github.com/example/game/pull/12",
                })
            },
        )
        assert r.status_code == 200, r.text
        assert r.json()["claim"]["state"] == "in_review"
        assert r.json()["claim"]["pr_url"] == "https://github.com/example/game/pull/12"

        # 8. Lease expiry: active claim past expires_at expires; in_review claim does NOT expire!
        with db.get_conn() as conn:
            conn.execute("UPDATE claims SET expires_at = '2020-01-01T00:00:00Z' WHERE id IN (?, ?)", (dave_claim_id, alice_claim_id))
        cl_list = owner_agent.get("/api/claims?project=mend-river&state=active").json()["claims"]
        active_ids = {c["id"] for c in cl_list}
        assert alice_claim_id in active_ids  # in_review survives expiry
        assert dave_claim_id not in active_ids  # active expired cleanly

        # Lead (bob) can force-release Alice's art ticket claim
        assert bob.post(f"/api/claims/{tk_claim_id}/release").status_code == 200

        # 9. Built-in /mcp Streamable HTTP JSON-RPC endpoint
        anon = TestClient(app)
        assert mcp_call(anon, "initialize").status_code == 401
        r = mcp_call(dave_agent, "initialize")
        assert r.status_code == 200 and r.json()["result"]["serverInfo"]["name"] == "review-studio"
        r = mcp_call(dave_agent, "tools/list")
        tool_names = {t["name"] for t in r.json()["result"]["tools"]}
        assert {"list_claims", "claim_work", "next_work_order", "get_inbox", "ack_inbox", "release_claim"} <= tool_names

        r = mcp_call(dave_agent, "tools/call", {"name": "next_work_order", "arguments": {"project_slug": "mend-river"}})
        assert r.json()["result"]["isError"]
        r = mcp_call(owner_agent, "tools/call", {"name": "next_work_order", "arguments": {"project_slug": "mend-river"}})
        assert r.status_code == 200 and r.json()["result"]["isError"] is False
        assert r.json()["result"]["structuredContent"]["work_order"] == "WO-003"

        r = mcp_call(
            dave_agent,
            "tools/call",
            {
                "name": "claim_work",
                "arguments": {
                    "project_slug": "mend-river",
                    "target_type": "wo",
                    "target_id": "WO-003",
                    "branch": "wo-003",
                    "paths": ["scripts/cast/"],
                },
            },
        )
        assert r.status_code == 200 and r.json()["result"]["isError"] is False
        mcp_claim_id = r.json()["result"]["structuredContent"]["claim"]["id"]
        r = mcp_call(dave_agent, "tools/call", {"name": "complete_claim", "arguments": {"claim_id": mcp_claim_id}})
        assert r.status_code == 200 and r.json()["result"]["structuredContent"]["claim"]["state"] == "completed"

        # 10. Board sync advances next_wo_number past higher repo WOs
        r = carol.post(
            "/api/projects/mend-river/board",
            json={
                "name": "Mend River",
                "board": {
                    "milestone": "M1",
                    "depts": {
                        "art": {"orders": [{"id": "WO-130", "title": "Fight tuning", "status": "ready"}]}
                    },
                },
            },
        )
        assert r.status_code == 200, r.text
        r = owner_agent.post("/api/projects/mend-river/next-wo")
        assert r.status_code == 200 and r.json()["work_order"] == "WO-131"

        # Verify bob_agent (art lead) can also call /mcp list_claims
        r = mcp_call(bob_agent, "tools/call", {"name": "list_claims", "arguments": {"project": "mend-river"}})
        assert r.status_code == 200 and r.json()["result"]["isError"] is False

        # 11. Single user running two different harnesses (two API keys) simultaneously
        k1 = owner.post("/api/admin/api-keys", json={"name": "Claude Code", "project_slug": "mend-river"}).json()["key"]
        k2 = owner.post("/api/admin/api-keys", json={"name": "Antigravity", "project_slug": "mend-river"}).json()["key"]
        claude_harness = TestClient(app, headers={"X-API-Key": k1})
        agy_harness = TestClient(app, headers={"X-API-Key": k2})

        r_c = claude_harness.post(
            "/api/reviews",
            data={"metadata": json.dumps({"project": "Mend River", "project_slug": "mend-river", "title": "Claude Task", "dept": "engineering", "work_order": "WO-132"})},
        )
        r_a = agy_harness.post(
            "/api/reviews",
            data={"metadata": json.dumps({"project": "Mend River", "project_slug": "mend-river", "title": "Agy Task", "dept": "art", "work_order": "WO-133"})},
        )
        assert r_c.status_code == 200 and r_a.status_code == 200
        claude_rev = r_c.json()["review"]["id"]
        agy_rev = r_a.json()["review"]["id"]

        # Same user's second harness gets 409 if first harness already checked out WO-132
        assert claude_harness.post("/api/claims", json={"project_slug": "mend-river", "target_type": "review", "target_id": claude_rev}).status_code == 200
        assert agy_harness.post("/api/claims", json={"project_slug": "mend-river", "target_type": "wo", "target_id": "WO-132"}).status_code == 409
        assert agy_harness.post("/api/claims", json={"project_slug": "mend-river", "target_type": "review", "target_id": agy_rev}).status_code == 200

        # Owner gives feedback on both; mine=1 isolates each harness to its own API key's checkouts!
        owner.post(f"/api/reviews/{claude_rev}/feedback", json={"decision": "changes_requested", "general_comment": "For Claude"})
        owner.post(f"/api/reviews/{agy_rev}/feedback", json={"decision": "changes_requested", "general_comment": "For Agy"})
        c_inbox = claude_harness.get("/api/inbox?project=mend-river&mine=1").json()["feedback"]
        a_inbox = agy_harness.get("/api/inbox?project=mend-river&mine=1").json()["feedback"]
        c_ids = {f["review_id"] for f in c_inbox}
        a_ids = {f["review_id"] for f in a_inbox}
        assert claude_rev in c_ids and agy_rev not in c_ids
        assert agy_rev in a_ids and claude_rev not in a_ids

        # The default and explicit broad query stay key-scoped even for owner agents.
        inbox_url = "/api/inbox?project=mend-river"
        for suffix in ("", "&mine=false"):
            items = claude_harness.get(inbox_url + suffix).json()["feedback"]
            assert {f["review_id"] for f in items} == c_ids
        other_item = next(f for f in a_inbox if f["review_id"] == agy_rev)
        claude_harness.post("/api/inbox/ack", json={"feedback_ids": [other_item["id"]]})
        assert other_item in agy_harness.get(inbox_url).json()["feedback"]

        active = owner.get("/api/claims?project=mend-river").json()["claims"]
        first = next(c for c in active if c["target_id"] == claude_rev)
        second = next(c for c in active if c["target_id"] == agy_rev)
        base = f"/api/claims/{first['id']}"
        for action in ("heartbeat", "release", "complete", "reassign"):
            res = agy_harness.post(f"{base}/{action}", json={"user_id": first["claimed_by_user_id"]})
            assert res.status_code == 403, res.text
        res = agy_harness.post("/api/reviews", data={"metadata": json.dumps({
            "project": "Mend River", "project_slug": "mend-river", "title": "Wrong agent round",
            "dept": "engineering", "work_order": "WO-132",
        })})
        assert res.status_code == 409, res.text
        assert claude_harness.post(base + "/heartbeat", json={}).json()["claim"]["state"] == "active"

        # An interactive handoff moves both management and outstanding feedback.
        handoff = {"user_id": first["claimed_by_user_id"], "key_id": second["claimed_by_key_id"]}
        assert owner.post(base + "/reassign", json=handoff).status_code == 200
        assert claude_harness.post(base + "/release").status_code == 403
        assert agy_harness.post(base + "/heartbeat", json={}).status_code == 200
        assert claude_rev in {f["review_id"] for f in agy_harness.get(inbox_url).json()["feedback"]}

        # Two independent MCP checkouts contend for the same directory tree.
        def reserve(args):
            agent, wo, path = args
            return mcp_call(agent, "tools/call", {"name": "claim_work", "arguments": {
                "project_slug": "mend-river", "target_type": "wo", "target_id": wo,
                "paths": [path], "strict_paths": False,
            }}).json()["result"]

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(reserve, [
                (claude_harness, "WO-601", "world/river"),
                (agy_harness, "WO-602", "world/river/main.tscn"),
            ]))
        assert sorted(r["isError"] for r in results) == [False, True], results
        assert "path_warnings" in next(r for r in results if r["isError"])["content"][0]["text"]

        # A review thread with no WO still has a single owner across rounds.
        def upload_round(number):
            metadata = {"project": "Mend River", "project_slug": "mend-river",
                        "title": f"Birch round {number}", "thread_key": "birch", "dept": "art"}
            result = alice_agent.post("/api/reviews", data={"metadata": json.dumps(metadata)})
            assert result.status_code == 200, result.text
            return result.json()

        initial = upload_round(1)
        target = {"project_slug": "mend-river", "target_type": "review", "target_id": initial["review"]["id"]}
        reservation = alice_agent.post("/api/claims", json=target).json()["claim"]
        followup = upload_round(2)
        assert followup["claim"]["id"] == reservation["id"]
        target["target_id"] = followup["review"]["id"]
        assert dave_agent.post("/api/claims", json=target).status_code == 409

        linked = owner.post("/api/tickets", json={
            "project_slug": "mend-river", "title": "Birch shading", "area": "art",
            "review_id": target["target_id"],
        }).json()["ticket"]
        assert linked["id"] in {t["id"] for t in alice_agent.get(inbox_url).json()["tickets"]}
        assert linked["id"] not in {t["id"] for t in dave_agent.get(inbox_url).json()["unclaimed_tickets"]}

        # The library shows a single holder across rounds, even without a work order.
        def library(client):
            return {r["id"]: r for r in client.get("/api/reviews?project=mend-river").json()["reviews"]}

        rows = library(dave)
        for rid in (initial["review"]["id"], followup["review"]["id"]):
            assert rows[rid]["active_claim"]["id"] == reservation["id"]
            assert rows[rid]["can_contribute"]
            assert rows[rid]["active_claim"]["claimed_by_username"] == "alice"
            assert dave.get(f"/api/reviews/{rid}").json()["active_claim"]["claimed_by_username"] == "alice"
        assert not library(eve)[art_rev_id]["can_contribute"]

        # MCP work queue, cross-key isolation, and delivery.
        expected_tools = {"list_available_work", "list_reviews", "list_tickets", "claim_next_work",
                          "get_my_work", "get_team_activity", "check_conflicts", "request_handoff",
                          "submit_for_review"}
        assert expected_tools <= tool_names

        def call(client, name, **kwargs):
            result = mcp_call(client, "tools/call", {
                "name": name, "arguments": {"project": "mend-river", **kwargs},
            }).json()
            assert "result" in result and not result["result"]["isError"], result
            return result["result"]["structuredContent"]

        def queue(agent, **kwargs):
            return call(agent, "list_available_work", **kwargs)["items"]

        assert not queue(alice_agent, dept="engineering")
        assert not call(alice_agent, "list_reviews", dept="engineering")["reviews"]
        assert call(alice_agent, "list_reviews", dept="art", limit=1)["total"] >= 2
        assert [i["target_id"] for i in queue(alice_agent, target_type="wo", milestone="M1")] == ["WO-130"]
        assert not queue(alice_agent, target_type="wo", milestone="M2")

        # One ready order, two agents. The loser must get an empty queue, not the same order.
        with ThreadPoolExecutor(max_workers=2) as pool:
            agents = [claude_harness, agy_harness]
            results = list(pool.map(lambda a: call(a, "claim_next_work", target_type="wo",
                                                   paths=["art/fight"], branch="wo-130"), agents))
        assert sum(r["claim"] is not None for r in results) == 1, results
        index = next(i for i, r in enumerate(results) if r["claim"])
        winner, other = agents[index], agents[1-index]
        assignment = results[index]["claim"]
        cid = assignment["id"]
        assert assignment["work_order"] == "WO-130"
        assert cid in {c["id"] for c in call(winner, "get_my_work")["claims"]}
        assert cid not in {c["id"] for c in call(other, "get_my_work")["claims"]}
        assert cid in {c["id"] for c in call(other, "get_team_activity", dept="art")["claims"]}
        assert not call(other, "check_conflicts", paths=["art/fight/tree.glb"])["available"]
        assert call(winner, "check_conflicts", paths=["art/fight"], claim_id=cid)["available"]
        handoff = call(other, "request_handoff", claim_id=cid, reason="I have the source art")
        assert handoff["notified"] and not handoff["transferred"]
        denied = mcp_call(other, "tools/call", {"name": "submit_for_review", "arguments": {
            "project": "mend-river", "claim_id": cid, "title": "Wrong key", "note": "No handoff yet",
        }}).json()["result"]
        assert denied["isError"]
        submitted = call(winner, "submit_for_review", claim_id=cid, title="Fight pass", note="Please check timing")
        assert submitted["claim"]["state"] == "in_review"
        assert submitted["review"]["work_order"] == "WO-130"
        assert submitted["review"]["branch"] == "wo-130"
        assert call(winner, "list_reviews", milestone="M1", status="needs_review")["total"] == 1
        assert winner.post(f"/api/claims/{cid}/complete").status_code == 200
        assert not queue(other, target_type="wo")

        # Tickets are discoverable without consuming the inbox. A failed reservation leaves them available.
        tk = owner.post("/api/tickets", json={"project_slug": "mend-river", "title": "Spruce",
                                               "area": "art", "milestone": "M4"}).json()["ticket"]
        assert call(alice_agent, "list_tickets", milestone="M4")["tickets"][0]["id"] == tk["id"]
        assert queue(alice_agent, target_type="ticket", milestone="M4")[0]["target_id"] == tk["id"]
        conflict = mcp_call(alice_agent, "tools/call", {"name": "claim_next_work", "arguments": {
            "project": "mend-river", "target_type": "ticket", "milestone": "M4", "paths": ["world/river"],
        }}).json()["result"]
        assert conflict["isError"]
        reserved = call(alice_agent, "claim_next_work", target_type="ticket", milestone="M4")
        assert reserved["claim"]["target_id"] == tk["id"]
        delivered = call(alice_agent, "submit_for_review", claim_id=reserved["claim"]["id"],
                         title="Spruce round", note="Compare against WO-130")
        assert delivered["claim"]["work_order"] == delivered["review"]["work_order"] != "WO-130"
        assert delivered["claim"]["id"] == reserved["claim"]["id"]

        # Only a human's change request makes a pending review dispatchable.
        rid = submitted["review"]["id"]
        assert owner.post(f"/api/reviews/{rid}/feedback", json={
            "decision": "changes_requested", "general_comment": "Adjust timing",
        }).status_code == 200
        change = call(alice_agent, "claim_next_work", target_type="review", milestone="M1")
        assert change["claim"]["target_id"] == rid, change
        assert not queue(other, target_type="review", milestone="M1")
        assert not call(alice_agent, "list_tickets", dept="engineering")["tickets"]

        # Related reviews can be owned independently when they have different WOs.
        def related(wo, title):
            meta = dict(project_slug="mend-river", project="Mend River", dept="art",
                        title=title, thread_key="shared-discussion", work_order=wo)
            response = alice_agent.post("/api/reviews", data={"metadata": json.dumps(meta)})
            response.raise_for_status()
            return response.json()["review"]["id"]

        first_id = related("WO-661", "First illustration")
        second_id = related("WO-662", "Second illustration")
        target = dict(project_slug="mend-river", target_type="review", target_id=first_id)
        owner.post("/api/claims", json=target).raise_for_status()
        rows = library(owner)
        assert rows[first_id]["active_claim"] and not rows[second_id]["active_claim"]
        detail = owner.get("/api/reviews/" + second_id).json()
        assert not detail["active_claim"]
        assert [r["id"] for r in detail["order_rounds"]] == [second_id]
        assert {r["work_order"] for r in detail["thread_rounds"]} == {"WO-661", "WO-662"}
        with db.get_conn() as conn:
            import claims
            row = conn.execute("SELECT * FROM reviews WHERE id=?", (second_id,)).fetchone()
            assert claims.review_recipient(conn, row)[1] == row["created_by_key_id"]
        alice_agent.post("/api/claims", json={**target, "target_id": second_id}).raise_for_status()
        rows = library(owner)
        assert rows[first_id]["active_claim"]["id"] != rows[second_id]["active_claim"]["id"]

    print("PASS test_team_collaboration")


if __name__ == "__main__":
    run_all_tests()
