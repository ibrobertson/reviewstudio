"""End-to-end tests for Priority 1 features (#28 inline diff, #29 failure logs, #30 kit version/updater, #31 cleanup)."""
from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import test_github_fixture as github
import secrets
import socket
import subprocess
import sys
import tempfile
import time

import httpx

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "kit/tools"
sys.path.insert(0, str(TOOLS))
import team_git as git  # noqa: E402
import update_kit  # noqa: E402

GAME = "p1-studio"
SERVER_KIT_COMMIT = "aaaa1111bbbb2222cccc3333dddd4444eeee5555"


@contextmanager
def server(folder: Path, port: int):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("REVIEW_STUDIO_", "REVIEW_HUB_"))}
    github.transport(folder, folder / "origin.git", env)
    env["REVIEW_STUDIO_DATA"] = str(folder / "data")
    env["REVIEW_STUDIO_KIT_COMMIT"] = SERVER_KIT_COMMIT
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", str(port), "--log-level", "error"],
        cwd=ROOT / "backend",
        env=env,
    )
    try:
        with httpx.Client(trust_env=False) as client:
            for _ in range(150):
                assert proc.poll() is None, "ReviewStudio server exited unexpectedly"
                try:
                    if client.get(f"http://127.0.0.1:{port}/api/health").is_success:
                        break
                except httpx.TransportError:
                    pass
                time.sleep(0.05)
            else:
                raise TimeoutError("Local ReviewStudio server failed to start")
        yield
    finally:
        proc.terminate()
        proc.wait(timeout=15)


def init_clone(bare: Path, dest: Path, name: str) -> Path:
    subprocess.run(["git", "clone", str(bare), str(dest)], check=True, capture_output=True)
    git.git(dest, "config", "user.name", name)
    git.git(dest, "config", "user.email", f"{name.lower().replace(' ', '.')}@example.invalid")
    return dest


def run():
    with tempfile.TemporaryDirectory(prefix="studio-p1-") as td:
        folder = Path(td)
        bare = folder / "origin.git"
        subprocess.run(["git", "init", "--bare", "-b", "main", str(bare)], check=True, capture_output=True)

        seed = init_clone(bare, folder / "seed", "Seed")
        (seed / "movement.json").write_text(json.dumps({"walk_speed": 1}) + "\n")
        (seed / "scenery.json").write_text(json.dumps({"pine_count": 1}) + "\n")
        (seed / "big.txt").write_text("line\n")
        git.git(seed, "add", ".")
        git.git(seed, "commit", "-m", "Initial")
        git.git(seed, "push", "-u", "origin", "main")

        dev_repo = init_clone(bare, folder / "dev" / "game", "Dev")
        lead_repo = init_clone(bare, folder / "lead" / "game", "Lead")

        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        url = f"http://127.0.0.1:{port}"

        def make_http(api_key: str | None = None) -> httpx.Client:
            return httpx.Client(
                base_url=url,
                headers={"X-API-Key": api_key} if api_key else {},
                timeout=20,
                trust_env=False,
            )

        def post(c: httpx.Client, path: str, **kw):
            r = c.post("/api/" + path, json=kw)
            assert r.is_success, (path, r.status_code, r.text[:240])
            return r.json()

        def mcp_tool(c: httpx.Client):
            def call(name: str, **args):
                msg = c.post(
                    "/mcp",
                    json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}},
                ).raise_for_status().json()
                assert not msg["result"]["isError"], msg["result"]["content"][0]["text"]
                return msg["result"]["structuredContent"]
            return call

        with server(folder, port):
            owner = make_http()
            pw = secrets.token_urlsafe(24)
            owner_key = post(owner, "auth/setup", username="lead", display_name="Lead", password=pw)["api_key"]
            post(owner, "projects", slug=GAME, name="P1 Studio")
            github.connect(owner, GAME)
            key_resp = post(owner, "admin/api-keys", name="dev-agent", project_slug=GAME)
            dev_key = key_resp["key"]
            dev_kid = key_resp["api_key"]["id"]
            owner.put(f"/api/projects/{GAME}/default-agent", json={"key_id": dev_kid}).raise_for_status()
            owner.put(f"/api/projects/{GAME}/dispatch/{dev_kid}", json={"action": "automatic"}).raise_for_status()

            dev_agent = make_http(dev_key)
            lead_call = mcp_tool(make_http(owner_key))
            dev_call = mcp_tool(dev_agent)

            # ---- Feature #30: Listener version check & update_kit.py ----
            poll_stale = dev_agent.post(
                f"/api/projects/{GAME}/dispatch/{dev_kid}/poll",
                json={"client": "custom", "key_id": dev_kid, "kit_commit": "00009999aaaa"},
            ).raise_for_status().json()
            assert poll_stale["update_available"] is True
            assert poll_stale["server_kit_commit"] == SERVER_KIT_COMMIT[:12]

            snap_stale = owner.get(f"/api/projects/{GAME}/dispatch/{dev_kid}").raise_for_status().json()
            assert snap_stale["update_available"] is True
            assert snap_stale["kit_commit"] == "00009999aaaa"
            assert snap_stale["server_kit_commit"] == SERVER_KIT_COMMIT[:12]

            poll_fresh = dev_agent.post(
                f"/api/projects/{GAME}/dispatch/{dev_kid}/poll",
                json={"client": "custom", "key_id": dev_kid, "kit_commit": SERVER_KIT_COMMIT[:7]},
            ).raise_for_status().json()
            assert poll_fresh["update_available"] is False
            snap_fresh = owner.get(f"/api/projects/{GAME}/dispatch/{dev_kid}").raise_for_status().json()
            assert snap_fresh["update_available"] is False

            # Test update_kit.py against live /kit.tar.gz
            fake_kit = folder / "fake-kit"
            (fake_kit / "tools").mkdir(parents=True)
            old_team_git = b"# outdated team_git\n"
            custom_listener = b"# user customized listener\n"
            (fake_kit / "tools/team_git.py").write_bytes(old_team_git)
            (fake_kit / "tools/review_listener.py").write_bytes(custom_listener)
            (fake_kit / ".kit-origin").write_text(update_kit.format_origin({
                "source": f"{url}/kit.tar.gz",
                "version": "ReviewStudio 1.18.0",
                "commit": "00009999",
                "copied": "2026-12-16T00:00:00Z",
                "files": {
                    "tools/team_git.py": update_kit.sha256_bytes(old_team_git),
                    # Different hash recorded so review_listener.py looks locally modified!
                    "tools/review_listener.py": "0" * 64,
                },
            }))
            dry = update_kit.update_kit(fake_kit, url, check_only=True)
            assert "tools/team_git.py" in dry["updated"]
            assert "tools/review_listener.py" in dry["skipped_modified"]
            assert (fake_kit / "tools/team_git.py").read_bytes() == old_team_git

            real_upd = update_kit.update_kit(fake_kit, url)
            assert real_upd["server_commit"] == SERVER_KIT_COMMIT[:12]
            assert "tools/team_git.py" in real_upd["updated"]
            assert "tools/review_listener.py" in real_upd["skipped_modified"]
            assert (fake_kit / "tools/team_git.py").read_bytes() != old_team_git
            assert (fake_kit / "tools/review_listener.py").read_bytes() == custom_listener
            assert SERVER_KIT_COMMIT[:12] in (fake_kit / ".kit-origin").read_text()

            forced = update_kit.update_kit(fake_kit, url, force=True)
            assert "tools/review_listener.py" in forced["updated"]
            assert (fake_kit / "tools/review_listener.py.bak").read_bytes() == custom_listener
            print("PASS #30: listener kit version check and safe one-command update_kit.py")

            # ---- Feature #29: Listener failure logs + secret scrubbing ----
            meta = {"project": "P1 Studio", "project_slug": GAME, "dept": "systems", "title": "Fail test", "note": "Check logs"}
            rev_fail = owner.post("/api/reviews", data={"metadata": json.dumps(meta)}).raise_for_status().json()["review"]["id"]
            cid_fail = post(owner, "claims", project_slug=GAME, target_type="review", target_id=rev_fail,
                            paths=["movement.json"])["claim"]["id"]
            fail_worker = folder / "fail_worker.py"
            fail_worker.write_text(
                "import sys\n"
                "sys.stdin.read()\n"
                "print('Simulated compile failure on line 42', file=sys.stderr)\n"
                "print('Leaky token rhk_secret_test_key should be scrubbed', file=sys.stderr)\n"
                "sys.exit(7)\n"
            )
            env = dict(os.environ, REVIEW_STUDIO_URL=url, REVIEW_STUDIO_API_KEY=dev_key)
            proc = subprocess.run(
                [sys.executable, str(TOOLS / "review_listener.py"), "--once", "--project", GAME,
                 "--key-id", str(dev_kid), "--repo", str(dev_repo), "--remote", "origin",
                 "--client", "custom", "--", sys.executable, str(fail_worker)],
                env=env, cwd=dev_repo.parent, capture_output=True, text=True, timeout=30,
            )
            assert proc.returncode == 1
            snap_fail = owner.get(f"/api/projects/{GAME}/dispatch/{dev_kid}").raise_for_status().json()
            d_fail = snap_fail["deliveries"][0]
            assert d_fail["state"] == "failed"
            assert "code 7" in d_fail["error_summary"], d_fail
            assert "Simulated compile failure on line 42" in d_fail["error_detail"], d_fail
            assert "rhk_secret_test_key" not in d_fail["error_detail"]
            assert "[redacted]" in d_fail["error_detail"]

            team_dash = owner.get(f"/api/projects/{GAME}/team").raise_for_status().json()
            claim_row = next(c for c in team_dash["claims"] if c["id"] == cid_fail)
            assert claim_row["latest_failure"] is not None
            assert "code 7" in claim_row["latest_failure"]["error_summary"]
            assert "rhk_secret_test_key" not in claim_row["latest_failure"]["error_detail"]

            # Retry clears the stored error summary/detail.
            retried = owner.put(
                f"/api/projects/{GAME}/dispatch/{dev_kid}",
                json={"action": "retry", "delivery_id": d_fail["id"]},
            ).raise_for_status().json()
            d_retry = next(d for d in retried["deliveries"] if d["id"] == d_fail["id"])
            assert d_retry["state"] == "queued" and d_retry["error_summary"] == "" and d_retry["error_detail"] == ""
            print("PASS #29: listener failure logs captured, scrubbed, shown on dispatch + team, and cleared on retry")

            # ---- Feature #28: Inline Git diff preview on submitted rounds ----
            ok_worker = folder / "ok_worker.py"
            ok_worker.write_text(
                "import json, sys\nfrom pathlib import Path\n"
                "sys.stdin.read()\n"
                "Path('movement.json').write_text(json.dumps({'walk_speed': 4}) + '\\n')\n"
            )
            proc2 = subprocess.run(
                [sys.executable, str(TOOLS / "review_listener.py"), "--once", "--project", GAME,
                 "--key-id", str(dev_kid), "--repo", str(dev_repo), "--remote", "origin",
                 "--client", "custom", "--", sys.executable, str(ok_worker)],
                env=env, cwd=dev_repo.parent, capture_output=True, text=True, timeout=30,
            )
            assert proc2.returncode == 0, proc2.stderr
            team_dash2 = owner.get(f"/api/projects/{GAME}/team").raise_for_status().json()
            sub_rid = next(c["review_id"] for c in team_dash2["claims"] if c["id"] == cid_fail)
            detail = owner.get(f"/api/reviews/{sub_rid}").raise_for_status().json()["review"]
            assert "movement.json" in detail["diff_stat"], detail["diff_stat"]
            assert '-{"walk_speed": 1}' in detail["diff_text"], detail["diff_text"]
            assert '+{"walk_speed": 4}' in detail["diff_text"], detail["diff_text"]

            # Also verify diff truncation helper on large diffs.
            cid_big = dev_call("claim_work", project_slug=GAME, target_type="wo", target_id="WO-901",
                               paths=["big.txt"], dept="systems")["claim"]["id"]
            info_big = git.prepare(dev_call, dev_repo, GAME, cid_big, remote="origin")
            wt_big = Path(info_big["worktree"])
            (wt_big / "big.txt").write_text("x" * 70000 + "\n")
            git.git(wt_big, "commit", "-am", "Large file")
            big_stat, big_diff = git.build_diff(wt_big, "refs/remotes/origin/main", git.git(wt_big, "rev-parse", "HEAD"))
            assert "big.txt" in big_stat and "[diff truncated" in big_diff
            post(owner, f"claims/{cid_big}/release")
            print("PASS #28: inline Git diff stat, unified diff, and truncation verified")

            # ---- Feature #31: merge-next --prune and team_git cleanup ----
            post(owner, f"reviews/{sub_rid}/feedback", decision="approved")
            merged_res = git.merge_next(lead_call, lead_repo, GAME, remote="origin", prune=True)
            assert merged_res["merged"] is True and merged_res["pruned_remote"] is True
            remote_heads = git.git(bare, "for-each-ref", "--format=%(refname:short)", "refs/heads").splitlines()
            assert f"studio/claim-{cid_fail}" not in remote_heads, remote_heads

            # Leave cid_fail's worktree clean & completed, make cid_big's released worktree dirty,
            # and create an active checkout cid_act that must NEVER be cleaned up.
            (wt_big / "big.txt").write_text("uncommitted draft\n")
            cid_act = dev_call("claim_work", project_slug=GAME, target_type="wo", target_id="WO-902",
                               paths=["scenery.json"], dept="systems")["claim"]["id"]
            info_act = git.prepare(dev_call, dev_repo, GAME, cid_act, remote="origin")
            wt_act = Path(info_act["worktree"])
            wt_done = dev_repo.parent / f"{dev_repo.name}-claim-{cid_fail}"
            assert wt_done.exists() and wt_big.exists() and wt_act.exists()

            # Sync dev_repo main so cid_fail branch is recognized as merged locally too.
            git.git(dev_repo, "pull", "--ff-only", "origin", "main")

            dry_clean = git.cleanup(dev_call, dev_repo, GAME, dry_run=True)
            assert str(wt_done) in dry_clean["removed_worktrees"]
            assert any(s.get("claim_id") == cid_big and "dirty" in s["reason"] for s in dry_clean["skipped"])
            assert wt_done.exists()  # dry run didn't delete anything

            res_clean = git.cleanup(dev_call, dev_repo, GAME)
            assert str(wt_done) in res_clean["removed_worktrees"]
            assert f"studio/claim-{cid_fail}" in res_clean["removed_branches"]
            assert not wt_done.exists()
            assert wt_big.exists()  # dirty released worktree preserved!
            assert wt_act.exists()  # active worktree preserved!
            print("PASS #31: merge-next --prune deleted remote branch; cleanup removed completed worktree and preserved dirty/active ones")


if __name__ == "__main__":
    run()
