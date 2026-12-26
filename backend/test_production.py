"""Production sessions, phases 1 and 2 (docs/production-sessions.md).

Phase 1: the snapshot is read-only, counts each live round once, separates the
director's questions from internal work and shows unknown workers as unknown.
Phase 2: versioned imports, answer dispositions committed with their
acknowledgement, idempotent retries, and a session handed from one client to
another under a fresh owner authorization, without launching anything.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from test_multi_creator import make_client
from test_team_collaboration import PW, mcp_call

GAME = "river"
SKIP_TABLES = {"sessions", "api_keys", "login_failures", "sqlite_sequence"}


def login(app, username: str) -> TestClient:
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"username": username, "password": PW})
    assert r.status_code == 200, r.text
    return c


def table_digest() -> str:
    """Hash of every row that production data could live in (auth bookkeeping excluded)."""
    db = sys.modules["db"]
    h = hashlib.sha256()
    with db.get_conn() as conn:
        names = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        for name in names:
            if name in SKIP_TABLES:
                continue
            for row in conn.execute(f"SELECT * FROM {name} ORDER BY rowid"):
                h.update(json.dumps([name, *list(row)], default=str).encode())
    return h.hexdigest()


def count(table: str, where: str = "1=1", args: tuple = ()) -> int:
    with sys.modules["db"].get_conn() as conn:
        return conn.execute(f"SELECT COUNT(*) FROM {table} WHERE {where}", args).fetchone()[0]


def run() -> None:
    with TemporaryDirectory() as td:
        owner = make_client(Path(td) / "data")
        app = owner.app
        setup = owner.post("/api/auth/setup", json=dict(username="studio", display_name="Studio", password=PW))
        assert setup.status_code == 200, setup.text
        owner_key = setup.json()["api_key"]
        assert owner.post("/api/projects", json=dict(slug=GAME, name="River")).status_code == 200
        lee_id = owner.post("/api/admin/users", json=dict(username="lee", display_name="Lee", password=PW)).json()["user"]["id"]
        assert owner.post(f"/api/admin/users/{lee_id}/grants", json=dict(
            scope_type="project", scope_value=GAME, project_slug=GAME, permission="lead")).status_code == 200
        lee = login(app, "lee")

        def key(browser, name):
            r = browser.post("/api/admin/api-keys", json=dict(name=name, project_slug=GAME))
            assert r.status_code == 200, r.text
            return r.json()["api_key"]["id"], TestClient(app, headers={"X-API-Key": r.json()["key"]})

        codex_id, codex = key(owner, "Codex producer")
        claude_id, claude = key(owner, "Claude producer")
        assert owner.put(f"/api/projects/{GAME}/default-agent", json=dict(key_id=codex_id)).is_success
        lee_key_id, lee_agent = key(lee, "Lee agent")
        owner_api = TestClient(app, headers={"X-API-Key": owner_key})

        def tool(who, name, expect_error=False, **args):
            msg = mcp_call(who, "tools/call", {"name": name, "arguments": args}).json()
            assert "result" in msg, msg
            if expect_error:
                assert msg["result"]["isError"], msg
                return msg["result"]["content"][0]["text"]
            assert not msg["result"]["isError"], msg
            return msg["result"]["structuredContent"]

        def review(title, wo, questions=(), thread="", supersede=False):
            meta = dict(project="River", project_slug=GAME, dept="engineering", title=title, note="Check",
                        work_order=wo, thread_key=thread, supersede_previous=supersede,
                        questions=[{"q": q, "options": ["Yes", "No"]} for q in questions])
            r = owner.post("/api/reviews", data=dict(metadata=json.dumps(meta)))
            assert r.status_code == 200, r.text
            return r.json()["review"]["id"]

        # ---- Phase 1 fixtures: a published board plus live review data ----
        board = {"milestone": "M1", "depts": {"engineering": {"orders": [
            {"id": "WO-001", "title": "Ready work", "status": "ready", "owner": "gameplay-engineer"},
            {"id": "WO-002", "title": "Needs a check", "status": "in review", "owner": "qa", "reviewer": "qa",
             "gate": "run the cast tests"},
            {"id": "WO-003", "title": "Director question", "status": "waiting on user", "owner": "designer"},
            {"id": "WO-004", "title": "Branch only", "status": "in progress", "owner": "gameplay-engineer"},
            {"id": "WO-005", "title": "Blocked", "status": "blocked (needs WO-001)", "owner": "artist"},
            {"id": "WO-006", "title": "Two rounds", "status": "in review", "owner": "artist"},
            {"id": "WO-007", "title": "Answered", "status": "in review", "owner": "artist"},
            {"id": "WO-008", "title": "Checked out", "status": "ready", "owner": "artist"},
            {"id": "WO-009", "title": "No reviewer", "status": "in review", "owner": "artist"},
        ]}}}
        assert owner.post(f"/api/projects/{GAME}/board", json=dict(name="River", board=board)).status_code == 200
        r_question = review("Which pool layout?", "WO-003", questions=["Use layout B?"])
        first = review("Pines round 1", "WO-006", thread="pines")
        second = review("Pines round 2", "WO-006", thread="pines", supersede=True)
        r_answered = review("Riffle pass", "WO-007")
        old = review("Old settled round", "WO-050")
        assert owner.post(f"/api/reviews/{old}/feedback", json=dict(decision="approved")).status_code == 200
        with sys.modules["db"].get_conn() as conn:   # collected long ago, before the board was published
            conn.execute("UPDATE feedback_entries SET collected_at='2000-01-01T00:00:00Z', created_at='2000-01-01T00:00:00Z' "
                         "WHERE review_id=?", (old,))
        assert owner.post(f"/api/reviews/{r_answered}/feedback",
                          json=dict(decision="changes_requested", general_comment="Lower the rocks")).status_code == 200
        # WO-003's answer was collected but Git still waits on that round: the producer owes it.
        r_collected = review("Pick the path edge", "WO-013", questions=["Hard edge?"])
        assert owner.post(f"/api/reviews/{r_collected}/feedback", json=dict(decision="answered",
                          general_comment="Soft edge")).status_code == 200
        with sys.modules["db"].get_conn() as conn:
            conn.execute("UPDATE feedback_entries SET collected_at='2000-01-01T00:00:00Z', created_at='2000-01-01T00:00:00Z' "
                         "WHERE review_id=?", (r_collected,))
        board["depts"]["engineering"]["orders"] += [
            {"id": "WO-013", "title": "Path edge", "status": "waiting on user", "owner": "designer", "review": r_collected},
            {"id": "WO-014", "title": "Blocked but held", "status": "blocked (needs WO-013)", "owner": "artist"}]
        assert owner.post(f"/api/projects/{GAME}/board", json=dict(name="River", board=board)).status_code == 200
        assert codex.post("/api/claims", json=dict(project_slug=GAME, target_type="wo", target_id="WO-014")).status_code == 200
        claim = codex.post("/api/claims", json=dict(project_slug=GAME, target_type="wo", target_id="WO-008",
                                                     branch="studio/wo-008"))
        assert claim.status_code == 200, claim.text
        # A listener on Automatic acts on answers; the dashboard names it.
        poll = codex.post(f"/api/projects/{GAME}/dispatch/{codex_id}/poll", json=dict(client="codex", key_id=codex_id))
        assert poll.status_code == 200, poll.text
        assert owner.put(f"/api/projects/{GAME}/dispatch/{codex_id}", json=dict(action="automatic")).status_code == 200

        before = table_digest()
        snap = owner.get(f"/api/projects/{GAME}/production")
        assert snap.status_code == 200, snap.text
        snap = snap.json()
        via_mcp = tool(codex, "get_production_snapshot", project=GAME)
        assert table_digest() == before, "a dashboard read must not write anything"
        assert snap["format"] == "reviewstudio.production-snapshot" and snap["version"] == 1
        assert [o["wo"] for o in snap["orders"]] == [o["wo"] for o in via_mcp["orders"]]
        rows = {o["wo"]: o for o in snap["orders"]}

        assert rows["WO-001"]["stage"] == "ready" and rows["WO-001"]["category"] == "queue"
        assert rows["WO-002"]["stage"] == "awaiting_check" and rows["WO-002"]["next_actor"] == "qa"
        assert rows["WO-003"]["stage"] == "awaiting_director" and rows["WO-003"]["category"] == "director"
        assert rows["WO-004"]["stage"] == "in_progress" and rows["WO-004"]["worker_state"] == "unknown"
        assert "branch alone is not a worker" in rows["WO-004"]["worker_note"]
        assert rows["WO-005"]["stage"] == "blocked" and "WO-001" in rows["WO-005"]["next_step"]
        assert rows["WO-006"]["stage"] == "awaiting_director"
        assert [x["id"] for x in rows["WO-006"]["review"]["live"]] == [second]
        assert rows["WO-007"]["stage"] == "awaiting_producer" and rows["WO-007"]["category"] == "internal"
        assert rows["WO-007"]["pending_replies"][0]["comment"] == "Lower the rocks"
        assert rows["WO-008"]["stage"] == "claimed" and rows["WO-008"]["worker_state"] == "unknown"
        assert rows["WO-009"]["next_actor"] == "producer" and "No reviewer" in rows["WO-009"]["next_step"]
        assert rows["WO-013"]["stage"] == "awaiting_producer" and rows["WO-013"]["pending_replies"][0]["comment"] == "Soft edge"
        assert rows["WO-014"]["stage"] == "blocked" and "checkout #" in rows["WO-014"]["next_step"]
        assert "WO-050" not in rows and "unknown" not in {o["stage"] for o in snap["orders"]}
        queue = [q["review_id"] for q in snap["director_queue"]]
        assert sorted(queue) == sorted([r_question, second]), queue      # each live round once; round 1 is gone
        assert first not in queue
        assert {q["review_id"]: q["kind"] for q in snap["director_queue"]} == {r_question: "decision", second: "preview"}
        assert snap["authorization"]["mode"] == "paused"
        assert snap["authorization"]["answer_runners"][0]["key_id"] == codex_id
        assert snap["capacity"]["online"] == snap["capacity"]["free"] == 1
        with sys.modules["db"].get_conn() as conn:
            conn.execute("UPDATE listeners SET seen=0 WHERE key_id=?", (codex_id,))
        offline = owner.get(f"/api/projects/{GAME}/production").json()
        assert not offline["authorization"]["answer_runners"] and offline["capacity"]["free"] == 0
        for client, mode in [("notify", "automatic"), ("codex", "notify"), ("codex", "manual")]:
            owner.put(f"/api/projects/{GAME}/dispatch/{codex_id}", json=dict(action=mode))
            codex.post(f"/api/projects/{GAME}/dispatch/{codex_id}/poll", json=dict(client=client, key_id=codex_id))
            idle = owner.get(f"/api/projects/{GAME}/production").json()
            assert idle["capacity"]["online"] == 1 and idle["capacity"]["free"] == 0
            assert not idle["authorization"]["answer_runners"]
        owner.put(f"/api/projects/{GAME}/dispatch/{codex_id}", json=dict(action="manual"))

        # Strangers and share links cannot read production.
        assert TestClient(app).get(f"/api/projects/{GAME}/production").status_code in (401, 403)
        owner.post("/api/admin/users", json=dict(username="sam", display_name="Sam", password=PW)).json()["user"]["id"]
        assert login(app, "sam").get(f"/api/projects/{GAME}/production").status_code == 403

        # ---- Phase 2: versioned import ----
        export = {"format": "reviewstudio.work-orders", "version": 1,
                  "source": {"commit": "a" * 40, "committed_at": "2026-12-20T17:00:00Z"},
                  "orders": [
                      {"id": "WO-007", "title": "Answered", "status": "in review", "owner": "artist",
                       "review": r_answered, "branch": "studio/wo-007"},
                      {"id": "WO-010", "title": "Done long ago", "status": "done", "owner": "qa"},
                      {"id": "WO-011", "title": "Merged, no disposition", "status": "in review", "owner": "qa",
                       "merged": True, "findings": ["Record reviewer, revision, review started."]},
                  ],
                  "idempotency_key": "import-0001"}
        assert codex.post(f"/api/projects/{GAME}/production/orders/import", json=export).status_code == 200
        res = owner.post(f"/api/projects/{GAME}/production/orders/import", json=export).json()
        assert res.get("replayed") is True or res["applied"] == [], res     # same key from another actor is a new request
        again = codex.post(f"/api/projects/{GAME}/production/orders/import", json=export).json()
        assert again["replayed"] is True
        clash = codex.post(f"/api/projects/{GAME}/production/orders/import", json={**export, "orders": export["orders"][:1]})
        assert clash.status_code == 409
        assert lee_agent.post(f"/api/projects/{GAME}/production/orders/import",
                              json={**export, "idempotency_key": "lee-import-1"}).status_code == 200
        full = owner.get(f"/api/projects/{GAME}/production?include_done=true").json()
        rows = {o["wo"]: o for o in full["orders"]}
        assert rows["WO-010"]["stage"] == "done"
        assert rows["WO-011"]["stage"] == "awaiting_check" and not rows["WO-011"]["merged"]
        assert rows["WO-011"]["findings"]
        assert "WO-010" not in {o["wo"] for o in owner.get(f"/api/projects/{GAME}/production").json()["orders"]}
        version7 = rows["WO-007"]["version"]

        # ---- Phase 2: routing an answer commits its disposition with the acknowledgement ----
        fid = rows["WO-007"]["pending_replies"][0]["id"]
        advance = dict(project=GAME, wo="WO-007", expected_version=version7 + 5, to_stage="ready",
                       next_actor="gameplay-engineer", next_step="Lower the rocks by 20 cm, then resubmit",
                       review_id=r_answered, feedback_ids=[fid], disposition="revise", idempotency_key="adv-007-a")
        stale = tool(codex, "advance_work_order", expect_error=True, **advance)
        assert "version_conflict" in stale
        assert count("production_dispositions") == 0
        advance["expected_version"] = version7
        done = tool(codex, "advance_work_order", **advance)
        assert done["acked"] == [fid] and done["stage"] == "ready"
        assert tool(codex, "advance_work_order", **advance)["replayed"] is True
        retry = tool(codex, "advance_work_order", expect_error=True, **{**advance, "idempotency_key": "adv-007-old"})
        assert "version_conflict" in retry       # an old client's retry cannot apply twice
        assert count("production_dispositions") == 1
        with sys.modules["db"].get_conn() as conn:
            fb = conn.execute("SELECT collected_at FROM feedback_entries WHERE id=?", (fid,)).fetchone()
            disp = conn.execute("SELECT * FROM production_dispositions WHERE feedback_id=?", (fid,)).fetchone()
        assert fb["collected_at"] and json.loads(disp["answer_json"])["comment"] == "Lower the rocks"
        assert disp["review_id"] == r_answered
        rows = {o["wo"]: o for o in owner.get(f"/api/projects/{GAME}/production").json()["orders"]}
        assert rows["WO-007"]["stage"] == "ready" and not rows["WO-007"]["pending_replies"]

        version6 = rows["WO-006"]["version"]
        assert version6 > 0
        # An answer on a superseded round cannot be routed as if it were the live one.
        assert tool(codex, "advance_work_order", expect_error=True, project=GAME, wo="WO-006", expected_version=version6,
                    to_stage="ready_to_integrate", next_step="merge", review_id=first, evidence=["tests"],
                    idempotency_key="adv-006-a")
        # Approval is never inferred: ready to integrate needs the approved live round and evidence.
        assert owner.post(f"/api/reviews/{second}/feedback", json=dict(decision="approved")).status_code == 200
        assert "evidence" in tool(codex, "advance_work_order", expect_error=True, project=GAME, wo="WO-006",
                                  expected_version=version6, to_stage="ready_to_integrate", next_step="merge",
                                  review_id=second, idempotency_key="adv-006-b")
        ok = tool(codex, "advance_work_order", project=GAME, wo="WO-006", expected_version=version6,
                  to_stage="ready_to_integrate", next_step="merge after tests", review_id=second,
                  evidence=["godot_check PASS"], idempotency_key="adv-006-c")
        assert ok["version"] == version6 + 1
        assert "integration" in tool(codex, "advance_work_order", expect_error=True, project=GAME, wo="WO-006",
                                     expected_version=ok["version"], to_stage="done", next_step="closed",
                                     evidence=["tests"], idempotency_key="adv-006-d")
        # A contributor without a checkout cannot advance another producer's order.
        robin_id = owner.post("/api/admin/users", json=dict(username="robin", display_name="Robin", password=PW)).json()["user"]["id"]
        owner.post(f"/api/admin/users/{robin_id}/grants", json=dict(scope_type="project", scope_value=GAME,
                   project_slug=GAME, permission="contributor"))
        robin = login(app, "robin")
        rr = robin.post(f"/api/projects/{GAME}/production/orders/advance", json={**advance, "idempotency_key": "robin-adv-1"})
        assert rr.status_code == 403, rr.text

        # ---- Phase 2: a stale board upload cannot overwrite newer state or reopen an old round ----
        older = {**export, "source": {"commit": "b" * 40, "committed_at": "2026-12-19T09:00:00Z"},
                 "orders": [{"id": "WO-007", "title": "Answered", "status": "waiting on user", "review": r_answered}],
                 "idempotency_key": "import-older"}
        res = codex.post(f"/api/projects/{GAME}/production/orders/import", json=older).json()
        assert res["conflicts"] and "older" in res["conflicts"][0]["reason"]
        newer_but_blind = {**older, "source": {"commit": "c" * 40, "committed_at": "2026-12-21T09:00:00Z"},
                           "idempotency_key": "import-blind"}
        res = codex.post(f"/api/projects/{GAME}/production/orders/import", json=newer_but_blind).json()
        assert res["conflicts"] and "production changes" in res["conflicts"][0]["reason"]
        snap = owner.get(f"/api/projects/{GAME}/production").json()
        assert {o["wo"]: o for o in snap["orders"]}["WO-007"]["stage"] == "ready"
        assert len(snap["conflicts"]) == 2
        live_link = {**export, "source": {"commit": "d" * 40, "committed_at": "2026-12-22T09:00:00Z"},
                     "orders": [{"id": "WO-012", "title": "Pines follow-up", "status": "in review", "review": second}],
                     "idempotency_key": "import-pines-live"}
        assert codex.post(f"/api/projects/{GAME}/production/orders/import", json=live_link).json()["applied"] == ["WO-012"]
        old_round = {**live_link, "source": {"commit": "e" * 40, "committed_at": "2026-12-23T09:00:00Z"},
                     "orders": [{"id": "WO-012", "title": "Pines follow-up", "status": "in review", "review": first}],
                     "idempotency_key": "import-pines-old"}
        res = codex.post(f"/api/projects/{GAME}/production/orders/import", json=old_round).json()
        assert res["conflicts"] and "older than the stored round" in res["conflicts"][0]["reason"], res
        conflict_id = owner.get(f"/api/projects/{GAME}/production").json()["conflicts"][0]["id"]
        assert robin.post(f"/api/projects/{GAME}/production/conflicts/{conflict_id}/resolve").status_code == 403
        assert lee.post(f"/api/projects/{GAME}/production/conflicts/{conflict_id}/resolve").status_code == 200

        # ---- Phase 2: sessions are requested by clients and authorized only by the owner ----
        def startup(agent):
            tool(agent, "get_game_setup", project=GAME)
            brief = tool(agent, "get_producer_brief", project=GAME)
            return tool(agent, "get_inbox", project=GAME, startup_revision=brief["startup"]["revision"])["startup_token"]

        deliveries_before = count("deliveries")
        req = tool(codex, "request_production_session", project=GAME, startup_token=startup(codex), client="codex", scope=["WO-007"],
                   max_workers=2, duration_minutes=60, reason="Revise WO-007", idempotency_key="req-codex-1")
        assert req["state"] == "pending" and req["authorized"] is False
        assert tool(codex, "request_production_session", project=GAME, startup_token=startup(codex), client="codex", scope=["wo-7"],
                    max_workers=2, duration_minutes=60, idempotency_key="req-codex-2")["request_id"] == req["request_id"]
        notices = "/api/notifications?view=unread"
        assert owner.get(notices).json()["producer_requests"] == [
            {"id": req["request_id"], "project_slug": GAME, "client": "codex"}]
        assert lee.get(notices).json()["producer_requests"] == []
        assert owner_api.get(notices).status_code == 403
        decide = f"/api/projects/{GAME}/production/requests/{req['request_id']}/decide"
        assert codex.post(decide, json=dict(approve=True)).status_code == 403          # the model cannot approve
        assert owner_api.post(decide, json=dict(approve=True)).status_code == 403      # nor the owner's own API key
        assert lee.post(decide, json=dict(approve=True)).status_code == 403            # nor a lead
        assert tool(codex, "get_production_snapshot", project=GAME)["authorization"]["grants"] == []
        grant = owner.post(decide, json=dict(approve=True))
        assert grant.status_code == 200, grant.text
        assert owner.get(notices).json()["producer_requests"] == []
        grant_a = grant.json()["grant_id"]
        assert owner.post(decide, json=dict(approve=True)).status_code == 409         # one decision per request
        assert tool(claude, "acquire_producer_session", expect_error=True, project=GAME, grant_id=grant_a,
                    client="claude", idempotency_key="acq-claude-0")                   # another key
        assert tool(codex, "acquire_producer_session", expect_error=True, project=GAME, grant_id=grant_a,
                    client="claude", idempotency_key="acq-codex-0")                    # another client
        lease_a = tool(codex, "acquire_producer_session", project=GAME, grant_id=grant_a, client="codex",
                       idempotency_key="acq-codex-1")
        assert lease_a["fence"] == 1 and lease_a["max_workers"] == 2 and lease_a["scope"] == ["WO-007"]
        assert tool(codex, "acquire_producer_session", project=GAME, grant_id=grant_a, client="codex",
                    idempotency_key="acq-codex-1")["replayed"] is True
        assert tool(codex, "acquire_producer_session", expect_error=True, project=GAME, grant_id=grant_a,
                    client="codex", idempotency_key="acq-codex-2")                     # a grant is used once
        beat = tool(codex, "heartbeat_producer_session", project=GAME, lease_id=lease_a["lease_id"], fence=1)
        assert beat["cancel"] is False and beat["expires_at"] == lease_a["expires_at"]
        assert beat["authorization_extended"] is False

        # An unrelated key cannot write to the leased order without a checkout.
        assert "Another producer" in tool(lee_agent, "record_worker_progress", expect_error=True, project=GAME,
                                          wo="WO-007", next_step="x", idempotency_key="lee-progress-1")
        progress = dict(project=GAME, wo="WO-007", client="codex", role="gameplay-engineer", agent_name="engineer",
                        branch="studio/wo-007-rocks", revision="1234abcd", gate="godot_check",
                        next_step="Run the riffle replay, then resubmit round 2",
                        incomplete_checks=["riffle replay", "godot_check"], evidence=["unit tests PASS"],
                        native_resume_id="codex-thread-42", lease_id=lease_a["lease_id"], fence=1,
                        idempotency_key="prog-a-1")
        saved = tool(codex, "record_worker_progress", **progress)
        assert saved["version"] == 1 and saved["authorization_extended"] is False
        assert tool(codex, "record_worker_progress", **progress)["replayed"] is True
        assert count("production_checkpoints") == 1
        # A second request from Claude cannot start while Codex's session is live.
        req_b = tool(claude, "request_production_session", project=GAME, startup_token=startup(claude), client="claude", scope=["WO-007"],
                     idempotency_key="req-claude-1")
        grant_b = owner.post(f"/api/projects/{GAME}/production/requests/{req_b['request_id']}/decide",
                             json=dict(approve=True)).json()["grant_id"]
        assert "Another producer" in tool(claude, "acquire_producer_session", expect_error=True, project=GAME,
                                          grant_id=grant_b, client="claude", idempotency_key="acq-claude-1")
        # Codex stops after saving its work and leaves a handoff.
        ended = tool(codex, "end_production_session", project=GAME, lease_id=lease_a["lease_id"], fence=1,
                     summary="Rocks lowered; replay not yet run", next_steps=["Run the riffle replay"],
                     idempotency_key="end-codex-1")
        assert ended["state"] == "ended" and ended["handoff"]["open_worker_runs"][0]["id"] == saved["worker_run_id"]
        assert tool(codex, "heartbeat_producer_session", project=GAME, lease_id=lease_a["lease_id"], fence=1)["cancel"]

        # Claude takes over under its own fresh authorization and finds everything without a transcript.
        lease_b = tool(claude, "acquire_producer_session", project=GAME, grant_id=grant_b, client="claude",
                       idempotency_key="acq-claude-2")
        assert lease_b["fence"] == 2
        snap = tool(claude, "get_production_snapshot", project=GAME)
        assert snap["authorization"]["session"]["client"] == "claude"
        assert snap["authorization"]["last_handoff"]["summary"] == "Rocks lowered; replay not yet run"
        handoff = {o["wo"]: o for o in snap["orders"]}["WO-007"]["handoff"]
        assert handoff["branch"] == "studio/wo-007-rocks" and handoff["revision"] == "1234abcd"
        assert handoff["incomplete_checks"] == ["riffle replay", "godot_check"]
        assert handoff["latest_reply"]["comment"] == "Lower the rocks"
        assert handoff["worker_run"]["native_resume_id"] == "codex-thread-42"
        events = tool(claude, "get_production_events", project=GAME, after=0)
        kinds = [e["kind"] for e in events["events"]]
        assert kinds.index("session_started") < kinds.index("worker_progress") < kinds.index("session_ended")
        assert tool(claude, "get_production_events", project=GAME, after=events["cursor"])["events"] == []

        # Codex's late retries change nothing: replays return the stored result, new writes are fenced off.
        assert tool(codex, "record_worker_progress", **progress)["replayed"] is True
        late = tool(codex, "record_worker_progress", expect_error=True,
                    **{**progress, "worker_run_id": saved["worker_run_id"], "expected_version": 1,
                       "idempotency_key": "prog-a-2"})
        assert "ended" in late or "expired" in late
        assert "Another producer" in tool(codex, "record_worker_progress", expect_error=True,
                                          **{**progress, "lease_id": None, "fence": None, "idempotency_key": "prog-a-3"})
        assert count("production_checkpoints") == 1 and count("production_worker_runs") == 1
        # Claude continues the same worker run with the version it read from the handoff.
        cont = tool(claude, "record_worker_progress", **{**progress, "client": "claude", "lease_id": lease_b["lease_id"],
                                                         "fence": 2, "worker_run_id": saved["worker_run_id"],
                                                         "expected_version": 1, "incomplete_checks": ["godot_check"],
                                                         "idempotency_key": "prog-b-1"})
        assert cont["version"] == 2
        assert count("production_worker_runs") == 1

        with sys.modules["db"].get_conn() as conn:
            conn.execute("UPDATE production_leases SET expires_at='2000-01-01T00:00:00Z' WHERE id=?", (lease_b["lease_id"],))
        expired = owner.get(f"/api/projects/{GAME}/production").json()["authorization"]
        assert expired["mode"] == "paused" and expired["session"] is None
        with sys.modules["db"].get_conn() as conn:
            conn.execute("UPDATE production_leases SET expires_at=? WHERE id=?", (lease_b["expires_at"], lease_b["lease_id"]))

        # The director stops the session. The holder learns to stop on its next heartbeat.
        assert lee.post(f"/api/projects/{GAME}/production/grants/{grant_b}/revoke").status_code == 403
        assert owner.post(f"/api/projects/{GAME}/production/grants/{grant_b}/revoke").json()["lease_ended"]
        assert tool(claude, "heartbeat_producer_session", project=GAME, lease_id=lease_b["lease_id"], fence=2)["cancel"]
        assert owner.get(f"/api/projects/{GAME}/production").json()["authorization"]["mode"] == "paused"

        # An approved grant that expires unused can no longer start a session.
        req_c = tool(claude, "request_production_session", project=GAME, startup_token=startup(claude), client="claude", idempotency_key="req-claude-3",
                     reason="later")
        grant_c = owner.post(f"/api/projects/{GAME}/production/requests/{req_c['request_id']}/decide",
                             json=dict(approve=True)).json()["grant_id"]
        with sys.modules["db"].get_conn() as conn:
            conn.execute("UPDATE production_grants SET expires_at='2000-01-01T00:00:00Z' WHERE id=?", (grant_c,))
        assert "expired" in tool(claude, "acquire_producer_session", expect_error=True, project=GAME, grant_id=grant_c,
                                 client="claude", idempotency_key="acq-claude-3")
        # Declining leaves nothing to start.
        req_d = tool(claude, "request_production_session", project=GAME, startup_token=startup(claude), client="claude", idempotency_key="req-claude-4",
                     reason="decline me")
        assert owner.post(f"/api/projects/{GAME}/production/requests/{req_d['request_id']}/decide",
                          json=dict(approve=False)).json()["state"] == "declined"

        assert all(r["id"] != req_d["request_id"] for r in owner.get(notices).json()["producer_requests"])

        # Nothing in phases 1 and 2 queues or launches work.
        assert count("deliveries") == deliveries_before
        assert owner.delete(f"/api/projects/{GAME}").status_code == 200
        assert count("production_events") == 0 and count("production_leases") == 0
        print("PASS production sessions phases 1 and 2")


if __name__ == "__main__":
    run()
