"""One-click kit updates: the server hands an update to an idle listener only when asked (or when
automatic updates are on), records the result, and the updater keeps files edited locally."""
from __future__ import annotations

import io
import os
import sys
import tarfile
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient
from test_multi_creator import make_client
from test_team_collaboration import PW

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kit/tools"))

OLD = "a" * 40
NEW = "b" * 40


def server_flow() -> None:
    os.environ["REVIEW_STUDIO_KIT_COMMIT"] = NEW
    with tempfile.TemporaryDirectory() as td:
        owner = make_client(Path(td) / "data")
        owner.post("/api/auth/setup", json=dict(username="studio", display_name="Studio", password=PW))
        assert owner.post("/api/projects", json=dict(slug="river", name="River")).status_code == 200
        made = owner.post("/api/admin/api-keys", json=dict(name="Worker", project_slug="river")).json()
        kid = made["api_key"]["id"]
        agent = TestClient(owner.app, headers={"X-API-Key": made["key"]})
        route = f"/api/projects/river/dispatch/{kid}"

        def poll(commit=OLD, features=("kit_update",)):
            r = agent.post(route + "/poll", json=dict(client="notify", key_id=kid, kit_commit=commit,
                                                       features=list(features)))
            assert r.status_code == 200, r.text
            return r.json()

        def put(action):
            return owner.put(route, json=dict(action=action))

        # An old listener (no features) sees the banner but can't be updated with one click.
        assert poll(features=()).get("update_available") and "kit_update" not in poll(features=())
        status = owner.get(route).json()
        assert status["update_available"] and not status["kit_update_supported"]
        assert put("kit_update").status_code == 409

        # A current listener: nothing happens until the owner asks.
        assert "kit_update" not in poll()
        assert owner.get(route).json()["kit_update_supported"]
        assert put("kit_update").status_code == 200
        assert owner.get(route).json()["kit_update_pending"]
        first = poll()
        assert first["kit_update"] == {"commit": NEW} and first["job"] is None
        assert "kit_update" not in poll(), "handed out once, then waits for the report"
        assert owner.get(route).json()["kit_update_pending"]

        # The listener reports back; the page shows it and stops showing "Updating".
        r = agent.post(route + "/kit-update", json=dict(ok=True, from_commit=OLD, to_commit=NEW,
                       updated=["skills/producer/SKILL.md"], skipped=["STUDIO.md"], backed_up=[]))
        assert r.status_code == 200, r.text
        status = owner.get(route).json()
        assert not status["kit_update_pending"]
        assert status["kit_update_result"]["skipped"] == ["STUDIO.md"]
        assert status["kit_update_result"]["to_commit"] == NEW

        # Up to date: no offer, and asking again is refused.
        assert "kit_update" not in poll(commit=NEW)
        assert put("kit_update").status_code == 409

        # Only the browser owner may ask; the agent key may not.
        assert agent.put(route, json=dict(action="kit_update")).status_code == 403

        # Automatic updates: offered once per new server commit, not again after a failure.
        assert put("kit_auto_on").status_code == 200 and owner.get(route).json()["kit_auto_update"]
        os.environ["REVIEW_STUDIO_KIT_COMMIT"] = "c" * 40
        auto = poll(commit=NEW)
        assert auto["kit_update"] == {"commit": "c" * 40}
        agent.post(route + "/kit-update", json=dict(ok=False, from_commit=NEW, error="disk full"))
        assert "kit_update" not in poll(commit=NEW), "a failed automatic update isn't retried in a loop"
        assert put("kit_update").status_code == 200 and poll(commit=NEW)["kit_update"], "a click still retries"
        assert put("kit_auto_off").status_code == 200 and not owner.get(route).json()["kit_auto_update"]

        # Header status: my listener is behind; then a download while signed in is recorded.
        kit = owner.get("/api/kit/status").json()
        assert [l["key_id"] for l in kit["listeners_behind"]] == [kid] and kit["listeners_behind"][0]["one_click"]
        assert not kit["download_behind"]
        assert owner.get("/kit.tar.gz").status_code == 200
        assert owner.get("/api/kit/status").json()["downloaded_commit"] == "c" * 12
        os.environ["REVIEW_STUDIO_KIT_COMMIT"] = "d" * 40
        assert owner.get("/api/kit/status").json()["download_behind"]
        assert agent.get("/api/kit/status").status_code == 403
        anonymous = TestClient(owner.app)
        assert anonymous.get("/kit.tar.gz").status_code == 200
    os.environ.pop("REVIEW_STUDIO_KIT_COMMIT", None)


def make_archive(files: dict[str, bytes], commit: str) -> bytes:
    import hashlib
    origin = ["source: http://hub/kit.tar.gz", "version: test", f"commit: {commit}", "copied: now", "files:"]
    origin += [f"{hashlib.sha256(d).hexdigest()}  {rel}" for rel, d in sorted(files.items())]
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for rel, data in [*files.items(), (".kit-origin", ("\n".join(origin) + "\n").encode())]:
            info = tarfile.TarInfo(f"claude-gamedev-kit/{rel}")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def updater_flow() -> None:
    import update_kit as up

    v1 = {"skills/producer/SKILL.md": b"v1 rules", "tools/x.py": b"v1", "STUDIO.md": b"v1 studio",
          "AGENTS.md": b"v1 agents"}
    v2 = {"skills/producer/SKILL.md": b"v2 rules", "tools/x.py": b"v2", "STUDIO.md": b"v2 studio",
          "AGENTS.md": b"v2 agents", "skills/new/SKILL.md": b"new skill"}
    with tempfile.TemporaryDirectory() as td:
        kit = Path(td) / "kit"
        archives = {"v1": make_archive(v1, OLD), "v2": make_archive(v2, NEW)}
        current = ["v1"]
        up.fetch_kit_archive = lambda url: _parse(archives[current[0]])
        up.update_kit(kit, "http://hub")                      # first install from v1
        assert (kit / "skills/producer/SKILL.md").read_bytes() == b"v1 rules"
        (kit / "STUDIO.md").write_bytes(b"my own studio notes")  # edited on this machine
        (kit / "AGENTS.md").unlink()                            # and one file removed locally
        current[0] = "v2"
        res = up.update_kit(kit, "http://hub")
        assert (kit / "skills/producer/SKILL.md").read_bytes() == b"v2 rules", "rules update by default now"
        assert (kit / "skills/new/SKILL.md").is_file() and up.needs_install(res)
        assert res["skipped_modified"] == ["STUDIO.md"]
        assert (kit / "STUDIO.md").read_bytes() == b"my own studio notes"
        assert res["server_commit_full"] == NEW
        res_tools = up.update_kit(kit, "http://hub", tools_only=True)
        assert all(r.startswith("tools/") or r == "TEAM.md" for r in res_tools["updated"])

        # A file that exists but was never recorded as an upstream copy is backed up before replacing.
        kit2 = Path(td) / "kit2"
        (kit2 / "tools").mkdir(parents=True)
        (kit2 / "tools/x.py").write_bytes(b"someone's own script")
        res2 = up.update_kit(kit2, "http://hub")
        assert res2["backed_up"] == ["tools/x.py"]
        assert (kit2 / "tools/x.py.bak").read_bytes() == b"someone's own script"


def listener_flow() -> None:
    import review_listener as rl
    import update_kit as up
    posted = []
    up.update_kit = lambda kit_dir, url: {"updated": ["skills/new/SKILL.md"], "skipped_modified": ["STUDIO.md"],
                                          "backed_up": [], "server_commit_full": NEW}
    up.run_install = lambda kit_dir: (True, "linked")
    changed = rl.update_kit_now(lambda path, **kw: posted.append((path, kw)), "http://hub", NEW)
    assert changed and posted[0][0] == "/kit-update"
    report = posted[0][1]
    assert report["ok"] and report["to_commit"] == NEW and report["skipped"] == ["STUDIO.md"] and not report["error"]

    def boom(kit_dir, url):
        raise OSError("disk full")
    up.update_kit = boom
    posted.clear()
    assert not rl.update_kit_now(lambda path, **kw: posted.append((path, kw)), "http://hub", NEW)
    assert not posted[0][1]["ok"] and "disk full" in posted[0][1]["error"]


def _parse(raw: bytes):
    import update_kit as up
    entries, meta = {}, None
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as tar:
        for m in tar.getmembers():
            rel = m.name.split("/", 1)[1]
            data = tar.extractfile(m).read()
            if rel == ".kit-origin":
                meta = up.parse_origin(data.decode())
            else:
                entries[rel] = (data, 0o644)
    return meta, entries


if __name__ == "__main__":
    server_flow()
    updater_flow()
    listener_flow()
    print("kit update tests passed")
