"""Status ownership (docs/status-ownership.md).

When a game hands live status to ReviewStudio: Git's status is taken once, events
(a checkout, a round, an answer, a release) move the stage with no producer call,
imports carry content only and flag hand edits of status, the export gives Git's
words for each order, and switching back to Git lets imports own status again.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from test_multi_creator import make_client
from test_production import login
from test_team_collaboration import PW, mcp_call

GAME = "brook"


def run() -> None:
    with TemporaryDirectory() as td:
        owner = make_client(Path(td) / "data")
        app = owner.app
        assert owner.post("/api/auth/setup", json=dict(username="studio", display_name="Studio",
                                                       password=PW)).status_code == 200
        assert owner.post("/api/projects", json=dict(slug=GAME, name="Brook")).status_code == 200
        lee_id = owner.post("/api/admin/users", json=dict(username="lee", display_name="Lee",
                                                          password=PW)).json()["user"]["id"]
        assert owner.post(f"/api/admin/users/{lee_id}/grants", json=dict(
            scope_type="project", scope_value=GAME, project_slug=GAME, permission="lead")).status_code == 200
        lee = login(app, "lee")
        r = owner.post("/api/admin/api-keys", json=dict(name="Producer", project_slug=GAME))
        agent = TestClient(app, headers={"X-API-Key": r.json()["key"]})
        assert owner.put(f"/api/projects/{GAME}/default-agent",
                         json=dict(key_id=r.json()["api_key"]["id"])).is_success
        base = f"/api/projects/{GAME}/production"

        def tool(name, **args):
            msg = mcp_call(agent, "tools/call", {"name": name, "arguments": args}).json()
            assert not msg["result"]["isError"], msg
            return msg["result"]["structuredContent"]

        def snap():
            return {o["wo"]: o for o in owner.get(base, params=dict(include_done=True)).json()["orders"]}

        def review(title, wo, questions=(), thread=""):
            meta = dict(project="Brook", project_slug=GAME, dept="art", title=title, note="Check", work_order=wo,
                        thread_key=thread,
                        questions=[{"q": q, "options": ["Yes", "No"]} for q in questions])
            r = owner.post("/api/reviews", data=dict(metadata=json.dumps(meta)))
            assert r.status_code == 200, r.text
            return r.json()["review"]["id"]

        n = [0]

        def export(orders, at):
            n[0] += 1
            return dict(format="reviewstudio.work-orders", version=1, idempotency_key=f"import-{n[0]:04d}",
                        source=dict(commit=f"{n[0]:040x}", committed_at=at), orders=orders)

        orders = [dict(id="WO-001", title="Pines", status="ready", owner="artist"),
                  dict(id="WO-002", title="Path", status="in review", owner="artist", reviewer="art-director"),
                  dict(id="WO-003", title="Grass", status="blocked (needs WO-001)", owner="artist"),
                  dict(id="WO-004", title="Birds", status="waiting on user", owner="designer")]

        # Nothing to switch before Git's orders are imported; only the owner, from the browser, may switch.
        assert owner.post(f"{base}/status-owner", json=dict(status_owner="reviewstudio")).status_code == 409
        assert agent.post(f"{base}/orders/import", json=export(orders, "2026-12-20T10:00:00Z")).status_code == 200
        assert agent.post(f"{base}/status-owner", json=dict(status_owner="reviewstudio")).status_code in (401, 403)
        assert lee.post(f"{base}/status-owner", json=dict(status_owner="reviewstudio")).status_code == 403
        r = owner.post(f"{base}/status-owner", json=dict(status_owner="reviewstudio"))
        assert r.status_code == 200 and r.json()["seeded"] == 4, r.text
        rows = snap()
        assert {w: rows[w]["stage"] for w in rows} == {"WO-001": "ready", "WO-002": "awaiting_check",
                                                        "WO-003": "blocked", "WO-004": "awaiting_producer"}
        assert rows["WO-002"]["next_actor"] == "art-director"
        assert owner.get(base).json()["status_owner"] == "reviewstudio"

        # Events move the stage with no producer call.
        c = agent.post("/api/claims", json=dict(project_slug=GAME, target_type="wo", target_id="WO-001",
                                                branch="study-001"))
        assert c.status_code == 200, c.text
        assert snap()["WO-001"]["stage"] == "claimed"
        assert agent.post(f"/api/claims/{c.json()['claim']['id']}/release", json={}).status_code == 200
        assert snap()["WO-001"]["stage"] == "ready"
        rid = review("Which birds?", "WO-004", questions=["Herons first?"])
        assert snap()["WO-004"]["stage"] == "awaiting_director"
        assert owner.post(f"/api/reviews/{rid}/feedback", json=dict(decision="answered",
                                                                    general_comment="Herons")).status_code == 200
        row = snap()["WO-004"]
        assert row["stage"] == "awaiting_producer" and row["pending_replies"][0]["comment"] == "Herons"

        # The producer routes the answer: one call records the disposition, acknowledges it and moves the stage.
        out = tool("advance_work_order", project=GAME, wo="WO-004", expected_version=row["version"], to_stage="running",
                   next_actor="designer", next_step="Study herons", review_id=rid, disposition="revise",
                   feedback_ids=[row["pending_replies"][0]["id"]], idempotency_key="adv-004-a")
        assert out["acked"] and snap()["WO-004"]["pending_replies"] == []

        # Exported in Git's words for board.py --sync-status.
        ex = {o["wo"]: o for o in owner.get(f"{base}/orders/export").json()["orders"]}
        assert ex["WO-003"]["status"] == "blocked (needs WO-001)" and ex["WO-003"]["blocked_by"] == "needs WO-001"
        assert ex["WO-002"]["status"] == "in review" and ex["WO-002"]["reviewer"] == "art-director"
        assert ex["WO-001"]["status"] == "ready"

        # Imports carry content only. A sync's own write is not a conflict; a hand edit of status is.
        synced = [dict(o, status=ex[o["id"]]["status"]) for o in orders]
        synced[0]["title"] = "Pines, fuller crowns"
        r = agent.post(f"{base}/orders/import", json=export(synced, "2026-12-20T11:00:00Z")).json()
        assert r["conflicts"] == [], r
        rows = snap()
        assert rows["WO-001"]["title"] == "Pines, fuller crowns" and rows["WO-003"]["stage"] == "blocked"
        hand = [dict(o) for o in synced]
        hand[2]["status"] = "ready"
        r = agent.post(f"{base}/orders/import", json=export(hand, "2026-12-20T12:00:00Z")).json()
        assert [c["wo"] for c in r["conflicts"]] == ["WO-003"], r
        assert snap()["WO-003"]["stage"] == "blocked"
        # A new order takes Git's status once.
        r = agent.post(f"{base}/orders/import", json=export(hand + [dict(id="WO-005", title="Logs", status="proposed")],
                                                            "2026-12-20T13:00:00Z")).json()
        assert snap()["WO-005"]["stage"] == "proposed"

        # A follow-up order continuing WO-003's thread does not put WO-003 in front of the director.
        first = review("Grass round", "WO-003", thread="grass")
        assert owner.post(f"/api/reviews/{first}/feedback", json=dict(decision="approved")).status_code == 200
        follow = review("Grass follow-up", "WO-006", questions=["Darker?"], thread="grass")
        rows = snap()
        # WO-003 still owes the routing of its own approval, but the follow-up's question is not its own.
        assert rows["WO-003"]["stage"] == "awaiting_producer"
        assert [(r["id"], r["status"]) for r in rows["WO-003"]["review"]["live"]] == [(first, "approved")]
        assert rows["WO-003"]["pending_replies"][0]["round_live"]
        assert rows["WO-006"]["stage"] == "awaiting_director"
        three = rows["WO-003"]
        tool("advance_work_order", project=GAME, wo="WO-003", expected_version=three["version"], to_stage="blocked",
             next_actor="producer", next_step="Blocked: needs WO-001", review_id=first, disposition="noted",
             feedback_ids=[three["pending_replies"][0]["id"]], idempotency_key="adv-003-a")
        assert snap()["WO-003"]["stage"] == "blocked"
        assert [x["id"] for x in rows["WO-006"]["review"]["live"]] == [follow]

        # Back to Git: imports own status again.
        assert owner.post(f"{base}/status-owner", json=dict(status_owner="git")).json()["status_owner"] == "git"
        r = agent.post(f"{base}/orders/import", json=export(hand, "2026-12-20T14:00:00Z")).json()
        assert r["conflicts"] == [] and snap()["WO-003"]["stage"] == "ready", r

        # An order can exist only in Production. Neither a checkout, a review, nor a board
        # publication should be needed to protect its number, even across digit boundaries.
        only_orders = [dict(id="WO-007", title="Bank plants", status="proposed"),
                       dict(id="WO-999", title="Reeds", status="ready"),
                       dict(id="WO-1000", title="Reed shadows", status="done")]
        r = agent.post(f"{base}/orders/import", json=export(only_orders, "2026-12-20T15:00:00Z"))
        assert r.is_success and r.json()["applied"] == [o["id"] for o in only_orders], r.text
        issued = tool("next_work_order", project_slug=GAME)
        assert issued["work_order"] == "WO-1001", issued
        assert owner.post(f"/api/projects/{GAME}/next-wo").json()["work_order"] == "WO-1002"
        print("PASS status ownership")


if __name__ == "__main__":
    run()
