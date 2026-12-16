"""Browser checkout routing and authenticated MCP pickup in a disposable studio."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient
from test_multi_creator import make_client
from test_team_collaboration import login, mcp_call, PW


def run():
    with TemporaryDirectory() as td:
        owner = make_client(Path(td))
        owner.post("/api/auth/setup", json=dict(username="studio", display_name="Studio", password=PW))
        for slug in ("river", "lake"):
            assert owner.post("/api/projects", json=dict(slug=slug, name=slug.title())).status_code == 200
        uid = owner.post("/api/admin/users", json=dict(username="robin", display_name="Robin", password=PW)).json()["user"]["id"]
        assert owner.post(f"/api/admin/users/{uid}/grants", json=dict(
            scope_type="project", scope_value="river", project_slug="river", permission="contributor")).status_code == 200
        user = login(owner.app, "robin")
        keys = "/api/admin/api-keys"
        route = "/api/projects/river/default-agent"

        def key(browser, name):
            result = browser.post(keys, json=dict(name=name, project_slug="river")).json()
            return result["api_key"]["id"], TestClient(owner.app, headers={"X-API-Key": result["key"]})

        a, first = key(user, "First")
        b, second = key(user, "Second")
        foreign, _ = key(owner, "Foreign")
        assert owner.put("/api/projects/lake/default-agent", json=dict(key_id=foreign)).status_code == 400
        assert user.put(route, json=dict(key_id=foreign)).status_code == 400
        assert first.put(route, json=dict(key_id=a)).status_code == 403
        assert user.put(route, json=dict(key_id=a)).json()["default_agents"] == {"river": a}
        assert owner.get(keys).json()["default_agents"] == {}
        import db
        db.init_db()
        assert user.get(keys).json()["default_agents"] == {"river": a}

        def checkout(expected, **override):
            metadata = dict(project="River", project_slug="river", dept="art", title="Test checkout")
            rid = owner.post("/api/reviews", data=dict(metadata=json.dumps(metadata))).json()["review"]["id"]
            target = dict(project_slug="river", target_type="review", target_id=rid)
            assert user.post("/api/claims", json=dict(**target, assign_key_id=foreign)).status_code == 400
            claim = user.post("/api/claims", json=dict(**target, **override)).json()["claim"]
            assert claim["claimed_by_user_id"] == uid and claim["claimed_by_key_id"] == expected
            assert owner.post(f"/api/reviews/{rid}/feedback", json=dict(
                decision="changes_requested", general_comment="Check tree")).status_code == 200
            return rid

        one = checkout(a)
        assert user.put(route, json=dict(key_id=b)).status_code == 200
        two = checkout(b)
        three = checkout(a, assign_key_id=a)
        checkout(None, assign_key_id=None)
        for agent, kid, assigned in [(first, a, {one, three}), (second, b, {two})]:
            def call(name):
                args = dict(name=name, arguments=dict(project="river"))
                return mcp_call(agent, "tools/call", args).json()["result"]["structuredContent"]

            work = call("get_my_work")
            assert work["agent"]["key_id"] == kid
            assert {c["target_id"] for c in work["claims"]} == assigned
            assert {f["review_id"] for f in call("get_inbox")["feedback"]} == assigned
        assert user.put(route, json=dict(key_id=None)).json()["default_agents"] == {}
        checkout(None)
        assert user.put(route, json=dict(key_id=b)).status_code == 200
        assert user.delete(f"{keys}/{b}").status_code == 200
        assert user.get(keys).json()["default_agents"] == {}
        assert user.put(route, json=dict(key_id=a)).status_code == 200
        with db.get_conn() as conn:
            conn.execute("UPDATE api_keys SET expires_at='2000-01-01T00:00:00Z' WHERE id=?", (a,))
        assert user.get(keys).json()["default_agents"] == {}
        checkout(None)


if __name__ == "__main__":
    run()
