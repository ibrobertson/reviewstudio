"""Exercise the real kit connector against a disposable ReviewStudio app."""
import io
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit

from fastapi.testclient import TestClient
from test_multi_creator import make_client
from test_team_collaboration import PW

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kit" / "tools"))
import producer_connection as kit
from reviewstudio_mcp import _load_config
from review_listener import listener_config


def run():
    with TemporaryDirectory() as td, patch.dict(os.environ, {"XDG_CONFIG_HOME": td}, clear=True), \
            patch("socket.gethostname", return_value="Studio-01"):
        browser = make_client(Path(td))
        browser.post("/api/auth/setup", json=dict(username="studio", display_name="Studio", password=PW)).raise_for_status()
        browser.post("/api/projects", json=dict(slug="stream", name="Stream")).raise_for_status()
        base = "/api/projects/stream/game-setup"
        pair = base + "/pairings"
        redeem = pair + "/redeem"
        machine = dict(harness="Codex", computer="Studio-01")
        anon = TestClient(browser.app)
        assert anon.post(pair, json=machine).status_code in (401, 403)

        def issue(**kwargs):
            response = browser.post(pair, json={**machine, **kwargs})
            assert response.status_code == 200, response.text
            assert response.headers["cache-control"] == "no-store"
            return response.json()["token"]

        def transport(req, **kwargs):
            response = anon.post(urlsplit(req.full_url).path, content=req.data, headers=dict(req.header_items()))
            assert response.is_success, response.text
            return io.BytesIO(response.content)

        def install(token, harness="Codex"):
            args = SimpleNamespace(url="https://studio.test", project="stream", harness=harness,
                                   computer="Studio-01", token=token)
            with patch("urllib.request.urlopen", transport):
                kit.connect(args)
            path = kit.profile_path("stream", harness)
            assert path.stat().st_mode & 0o077 == 0
            return json.loads(path.read_text())

        expired = issue()
        import db
        with db.get_conn() as conn:
            conn.execute("UPDATE producer_pairings SET expires=0")
        assert anon.post(redeem, json=dict(machine, token=expired)).status_code == 400
        old = issue()
        token = issue()
        assert anon.post(redeem, json=dict(machine, token=old)).status_code == 400
        assert anon.post(redeem, json=dict(machine, token=token, computer="Elsewhere")).status_code == 400
        codex = install(token)
        assert browser.get(base + "/overview").json()["producers"][0]["interactive"]
        assert anon.post(redeem, json=dict(machine, token=token)).status_code == 400
        assert browser.post(pair, json=machine).status_code == 409
        assert browser.get(base + "/overview").json()["producers"][0]["last_setup_at"]
        agent = TestClient(browser.app, headers={"X-API-Key": codex["key"]})
        assert agent.post(pair, json=machine).status_code == 403
        claude = install(issue(harness="Claude"), "Claude")
        assert claude["key"] != codex["key"]
        os.environ.update(REVIEW_STUDIO_HARNESS="Codex", REVIEW_STUDIO_API_KEY="legacy")
        assert _load_config("stream")[1] == codex["key"]
        assert _load_config("stream", "Claude")[1] == claude["key"]
        assert _load_config("other")[1] == "legacy"
        agy = install(issue(harness="Agy"), "Agy")
        assert len({codex["key"], claude["key"], agy["key"]}) == 3
        for name, saved in (("Codex", codex), ("Claude", claude), ("Agy", agy)):
            with patch.dict(os.environ, REVIEW_STUDIO_HARNESS=name, REVIEW_STUDIO_REQUIRE_PROFILE="1"):
                args = SimpleNamespace(project="stream", key_id=saved["key_id"])
                assert listener_config(args) == _load_config("stream") == (saved["url"], saved["key"])
                args.key_id += 1
                for reject in (lambda: listener_config(args), lambda: _load_config("other")):
                    try:
                        reject()
                    except ValueError:
                        pass
                    else:
                        raise AssertionError("Unexpected credential fallback")
        browser.put(base + f"/producers/{codex['key_id']}/interactive", json=dict(machine, enabled=False)).raise_for_status()
        fixed = install(issue(repair_id=codex["key_id"]))
        rows = browser.get(base + "/overview").json()["producers"]
        assert all(p["interactive"] == (p["own_id"] != fixed["key_id"]) for p in rows)
        assert fixed["key_id"] == codex["key_id"] and fixed["key"] != codex["key"]
        assert agent.post("/mcp", json=dict(jsonrpc="2.0", id=1, method="tools/list")).status_code in (401, 403)
        pending = issue(repair_id=fixed["key_id"])
        browser.delete('/api/admin/api-keys/' + str(fixed["key_id"])).raise_for_status()
        assert anon.post(redeem, json=dict(machine, token=pending)).status_code == 409
        print("PASS pairing, expiry, identity, MCP verification, isolation, repair and revocation")


if __name__ == "__main__":
    run()
