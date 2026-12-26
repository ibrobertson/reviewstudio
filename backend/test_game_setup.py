"""Game Setup isolation, routing and MCP parity."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json

from fastapi.testclient import TestClient
from test_multi_creator import make_client
from test_team_collaboration import PW, login, mcp_call


def test_direct_upgrade():
    """Rehearse upgrading old defaults and recorded choices, then starting again."""
    import sqlite3
    import db
    import session_limits
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript("""
        CREATE TABLE producer_profiles(project_slug, key_id, interactive);
        CREATE TABLE api_keys(id, project_slug, revoked, expires_at);
        CREATE TABLE listeners(game, key_id, mode);
        CREATE TABLE producer_recovery(lease_id);
        CREATE TABLE production_leases(id,project_slug,holder_key_id,state,expires_at);
        CREATE TABLE production_events(seq INTEGER PRIMARY KEY, project_slug, kind, subject, payload_json);
        INSERT INTO listeners VALUES ('stream',2,'automatic'), ('stream',4,'automatic');
        INSERT INTO production_events VALUES
          (1,'stream','interactive_policy','3','{"enabled":true}'),
          (2,'stream','interactive_policy','3','{"enabled":false}'),
          (3,'other','interactive_policy','1','{"enabled":false}');
    """)
    for kid in range(1,8):
        c.execute("INSERT INTO producer_profiles VALUES ('stream',?,?)", (kid, int(kid==4)))
        c.execute("INSERT INTO api_keys VALUES (?,?,?,?)", (kid, "" if kid==5 else "stream",
                  int(kid==6), '2000-01-01T00:00:00Z' if kid==7 else ''))
    for _ in range(2):
        db._producer_defaults(c)
        assert [session_limits.interactive(c, "stream", k) for k in range(1,8)] == [
            True, False, False, True, False, False, False]
        assert session_limits.delivery_mode(c, "stream", 2, "automatic") == "automatic"
        assert session_limits.delivery_mode(c, "stream", 4, "automatic") == "notify"
    c.close()
    print("PASS old defaults, explicit owner choices, shared, revoked and expired keys across restart")


def run():
    test_direct_upgrade()
    with TemporaryDirectory() as td:
        owner = make_client(Path(td))
        game = "stream"
        base = f"/api/projects/{game}/production"

        def post(browser, path, **args):
            response = browser.post(path, json=args)
            assert response.is_success, response.text
            return response.json()

        post(owner, "/api/auth/setup", username="studio", display_name="Studio", password=PW)
        post(owner, "/api/projects", slug=game, name="Stream")
        uid = post(owner, "/api/admin/users", username="robin", display_name="Robin", password=PW)["user"]["id"]
        post(owner, f"/api/admin/users/{uid}/grants", scope_type="project", scope_value=game,
             project_slug=game, permission="contributor")
        robin = login(owner.app, "robin")

        def key(browser, name):
            r = post(browser, "/api/admin/api-keys", name=name, project_slug=game)
            return r["api_key"]["id"], TestClient(owner.app, headers={"X-API-Key": r["key"]})

        _, lead = key(owner, "Producer A")
        bid, b = key(robin, "Producer B")
        cid, c = key(robin, "Producer C")

        def tool(agent, name, error=None, **args):
            result = mcp_call(agent, "tools/call", dict(name=name, arguments=dict(project=game, **args))).json()["result"]
            if error:
                assert result["isError"] and f"HTTP {error}" in result["content"][0]["text"], result
                return
            assert not result["isError"], result
            return result["structuredContent"]

        import db
        url = f"/api/projects/{game}/game-setup"
        setup = url + "/overview"
        register = url + f"/producers/{bid}"
        machine = dict(harness="Codex", computer="Studio-01")
        post(owner, "/api/projects", slug="other", name="Other")
        other = post(owner, "/api/admin/api-keys", name="Elsewhere", project_slug="other")["api_key"]["id"]
        assert owner.put(url+f"/producers/{other}", json=machine).status_code == 400
        assert robin.get(url).status_code == 403
        assert b.get(setup).status_code == 403
        assert b.put(register, json=machine).status_code == 403
        assert owner.put(register, json=machine).status_code == 400
        assert owner.delete(register).status_code == 400
        assert robin.put(register, json=dict(machine, computer="bad/path")).status_code == 422
        assert robin.put(register, json=dict(machine, harness="nonsense")).status_code == 422
        assert not tool(b, "get_game_setup")["agent"]["profile"]
        tool(robin, "get_game_setup", 403)
        assert not owner.get(setup).json()["producers"]
        data = robin.put(register, json=machine).json()
        assert len(data["keys"]) == 2 and not data["permissions"]["create_work_order"]
        assert len(data["producers"]) == 1 and not data["producers"][0]["last_setup_at"]
        assert not owner.get("/api/projects/other/game-setup/overview").json()["producers"]
        tool(b, "get_game_setup", 409, expected_key_id=cid)
        assert not owner.get(setup).json()["producers"][0]["last_setup_at"]
        setup_b = tool(b, "get_game_setup", expected_key_id=bid)
        view = owner.get(setup).json()
        assert view["permissions"]["accept"] and view["producers"][0]["last_setup_at"]
        assert view["producers"][0]["user"] == "Robin"
        policy = register + "/interactive"
        enable = dict(machine, enabled=True)
        assert setup_b["interactive"] and view["producers"][0]["direct_override"] is None
        assert tool(b, "get_producer_brief", compact=True)["interactive"]
        assert robin.put(policy, json=enable).status_code == b.put(policy, json=enable).status_code == 403
        assert owner.put(policy, json=dict(enable, computer="Wrong")).status_code == 409
        assert owner.put(policy, json=dict(enable, enabled=False)).json()["producers"][0]["direct_override"] is False
        tool(b, "claim_next_work", 403, target_type="wo", wo="WO-001", interactive=True)
        assert owner.put(policy, json=enable).json()["producers"][0]["interactive"]
        assert tool(b, "get_game_setup")["interactive"]
        assert tool(b, "get_producer_brief", compact=True)["interactive"]
        assert not tool(c, "get_producer_brief", compact=True)["interactive"]
        assert not owner.put(policy, json=dict(enable, enabled=False)).json()["producers"][0]["interactive"]
        assert not tool(b, "get_producer_brief")["interactive"]
        default = owner.put(policy, json=dict(enable, enabled=None)).raise_for_status().json()["producers"][0]
        assert default["interactive"] and default["direct_override"] is None
        route = f"/api/projects/{game}/dispatch/{bid}"
        for action in ("automatic", "notify", "automatic", "manual"):
            result = robin.put(route, json=dict(action=action)).raise_for_status().json()
            assert result["mode"] == result["effective_mode"] == action
            assert tool(b, "get_producer_brief")["interactive"] == (action != "automatic")
            assert owner.get(setup).json()["producers"][0]["interactive"] == (action != "automatic")
        print("PASS direct by default, owner override and reset, automatic delivery retains execution")
        assert "Producer B" not in json.dumps(view)
        for k in ["workflow", "skills", "departments", "github", "common_checks"]:
            assert setup_b[k] == data[k], k
        for k in ["producers", "keys", "public_key", "key_prefix", "key_hash", "Producer C"]:
            assert json.dumps(k) not in json.dumps(setup_b), k
        assert not tool(lead, "get_game_setup")["permissions"]["accept"]
        assert tool(lead, "get_game_setup")["permissions"]["create_work_order"]
        assert tool(b, "get_producer_brief")["agent"]["profile"] == dict(machine, label="Codex on Studio-01")
        assert not tool(c, "get_producer_brief")["agent"]["profile"]
        assert robin.put(register, json=machine).json()["producers"][0]["last_setup_at"]
        roles = {role for dept in db.DEFAULT_DEPARTMENTS for role in dept["agents"]} | {"review-editor"}
        assert roles == set(data["skills"])
        kit = Path(db.__file__).resolve().parents[1]/"kit"
        for skills in data["skills"].values():
            assert all((kit/"skills"/skill/"SKILL.md").is_file() for skill in skills)

        orders = [dict(id=f"WO-{n:03}", title=f"Pines {n}", status="ready", owner="artist", dept="art", file=f"orders/WO-{n:03}.md")
                  for n in range(1, 5)]
        post(owner, f"/api/projects/{game}/board", name="Stream", board=dict(depts=dict(art=dict(orders=orders))))
        post(lead, base+"/orders/import", format="reviewstudio.work-orders", version=1, idempotency_key="import-1000",
             source=dict(commit="1"*40, committed_at="2026-12-20T10:00:00Z"), orders=orders)
        post(owner, base+"/status-owner", status_owner="reviewstudio")
        claim = tool(b, "claim_next_work", target_type="wo", wo="WO-001")["claim"]
        assert claim["agent_name"] == "Codex on Studio-01"
        path = f"/api/claims/{claim['id']}"
        assert post(b, path+"/heartbeat", agent_name="Other")["claim"]["agent_name"] == claim["agent_name"]
        assert robin.put(url+f"/producers/{cid}", json=dict(harness="Claude", computer="Studio-02")).is_success
        post(robin, path+"/reassign", user_id=uid, key_id=cid)
        assert post(c, path+"/heartbeat")["claim"]["agent_name"] == "Claude on Studio-02"
        assert robin.put(f"/api/projects/{game}/default-agent", json=dict(key_id=bid)).is_success
        automatic = post(robin, "/api/claims", project_slug=game, target_type="wo", target_id="WO-002")
        assert automatic["claim"]["agent_name"] == "Codex on Studio-01"
        owner.put(policy, json=dict(enable, enabled=False)).raise_for_status()
        assert robin.put(register, json=dict(machine, computer="Studio-03")).is_success
        assert not tool(b, "get_producer_brief")["interactive"]
        assert not any(p["last_setup_at"] for p in owner.get(setup).json()["producers"])
        assert robin.delete(register).is_success
        assert not tool(b, "get_game_setup")["agent"]["profile"]
        assert tool(b, "get_producer_brief")["checkouts"][0]["wo"] == "WO-002"
        with db.get_conn() as conn:
            conn.execute("UPDATE projects SET departments_json=? WHERE slug=?",
                         (json.dumps([dict(id="art", agents=["artist", "designer"])]), game))
            conn.execute("UPDATE api_keys SET revoked=1 WHERE id=?", (cid,))
            conn.execute("UPDATE api_keys SET expires_at='2020-01-01' WHERE id=?", (bid,))
        assert robin.put(register, json=machine).status_code == 400
        assert not robin.get(setup).json()["keys"] and not owner.get(setup).json()["producers"]
        drift = tool(lead, "get_game_setup")
        assert drift["departments"][0]["roles"] == ["artist"] and len(drift["issues"]) >= 9
        with db.get_conn() as conn:
            conn.execute("UPDATE projects SET departments_json=? WHERE slug=?",
                         (json.dumps([{}, dict(id="art", agents="artist"), dict(id="qa", agents=["qa"]),
                            dict(id="qa", agents=["code-reviewer"])]), game))
        assert all(not d["roles"] for d in tool(lead, "get_game_setup")["departments"])
        print("PASS Game Setup permissions, identity, routing, department drift and MCP parity")


if __name__ == "__main__":
    run()
