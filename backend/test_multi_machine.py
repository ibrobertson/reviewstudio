"""End-to-end multi-machine collaboration test (US clone + UK clone + Lead clone + bare Git remote)."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
import os
from pathlib import Path
import test_github_fixture as github
import secrets
import socket
import stat
import subprocess
import sys
import tempfile
import time

import httpx

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "kit/tools"
sys.path.insert(0, str(TOOLS))
import team_git as git  # noqa: E402

GAME = "cross-pond"


@contextmanager
def server(folder: Path, port: int):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("REVIEW_STUDIO_", "REVIEW_HUB_"))}
    github.transport(folder, folder / "origin.git", env)
    env["REVIEW_STUDIO_DATA"] = str(folder / "data")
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


def init_clone(remote_bare: Path, dest: Path, name: str) -> Path:
    subprocess.run(["git", "clone", str(remote_bare), str(dest)], check=True, capture_output=True)
    git.git(dest, "config", "user.name", name)
    git.git(dest, "config", "user.email", f"{name.lower().replace(' ', '.')}@example.invalid")
    return dest


def run():
    with tempfile.TemporaryDirectory(prefix="studio-multi-machine-") as td:
        folder = Path(td)
        bare = folder / "origin.git"
        subprocess.run(["git", "init", "--bare", "-b", "main", str(bare)], check=True, capture_output=True)

        # Seed the shared remote repo with a small disposable game.
        seed = init_clone(bare, folder / "seed", "Seed")
        (seed / "movement.json").write_text(json.dumps({"walk_speed": 1}) + "\n")
        (seed / "scenery.json").write_text(json.dumps({"pine_count": 1}) + "\n")
        (seed / "inventory.json").write_text(json.dumps({"slots": 1}) + "\n")
        (seed / "game.py").write_text(
            "import json\nfrom pathlib import Path\n"
            "print(json.dumps({k: v for p in sorted(Path('.').glob('*.json')) "
            "for k, v in json.loads(p.read_text()).items()}))\n"
        )
        git.git(seed, "add", ".")
        git.git(seed, "commit", "-m", "Initial game")
        git.git(seed, "push", "-u", "origin", "main")

        # Three completely separate clones simulating US dev, UK dev, and Lead integration machine.
        us_repo = init_clone(bare, folder / "us-machine" / "game", "US Dev")
        uk_repo = init_clone(bare, folder / "uk-machine" / "game", "UK Dev")
        lead_repo = init_clone(bare, folder / "lead-machine" / "game", "Lead")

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

        worker_script = folder / "edit_json.py"
        worker_script.write_text(
            "import json, sys\nfrom pathlib import Path\n"
            "sys.stdin.read()\n"
            "Path(sys.argv[1]).write_text(json.dumps({sys.argv[2]: int(sys.argv[3])}) + '\\n')\n"
        )

        with server(folder, port):
            owner = make_http()
            pw = secrets.token_urlsafe(24)
            lead_key = post(owner, "auth/setup", username="lead", display_name="Lead", password=pw)["api_key"]
            lead_agent = make_http(lead_key)
            lead_call = mcp_tool(lead_agent)
            post(owner, "projects", slug=GAME, name="Cross Pond")
            github.connect(owner, GAME)

            devs = {}
            for uname, repo in (("us_dev", us_repo), ("uk_dev", uk_repo)):
                uid = post(owner, "admin/users", username=uname, display_name=uname.upper(), password=pw)["user"]["id"]
                post(owner, f"admin/users/{uid}/grants", scope_type="project", scope_value=GAME,
                     project_slug=GAME, permission="contributor")
                browser = make_http()
                post(browser, "auth/login", username=uname, password=pw)
                key_resp = post(browser, "admin/api-keys", name=f"{uname}-agent", project_slug=GAME)
                kid = key_resp["api_key"]["id"]
                browser.put(f"/api/projects/{GAME}/default-agent", json={"key_id": kid}).raise_for_status()
                browser.put(f"/api/projects/{GAME}/dispatch/{kid}", json={"action": "automatic"}).raise_for_status()
                devs[uname] = {
                    "uid": uid,
                    "browser": browser,
                    "key": key_resp["key"],
                    "key_id": kid,
                    "agent": make_http(key_resp["key"]),
                    "call": mcp_tool(make_http(key_resp["key"])),
                    "repo": repo,
                }

            def create_review(title: str, note: str) -> str:
                meta = {"project": "Cross Pond", "project_slug": GAME, "dept": "systems", "title": title, "note": note}
                return owner.post("/api/reviews", data={"metadata": json.dumps(meta)}).raise_for_status().json()["review"]["id"]

            def run_listener(uname: str, filename: str, field: str, value: int, remote: str = "origin"):
                d = devs[uname]
                env = dict(os.environ, REVIEW_STUDIO_URL=url, REVIEW_STUDIO_API_KEY=d["key"])
                cmd = [
                    sys.executable, str(TOOLS / "review_listener.py"),
                    "--once", "--project", GAME, "--key-id", str(d["key_id"]),
                    "--repo", str(d["repo"]), "--remote", remote, "--client", "custom",
                    "--", sys.executable, str(worker_script), filename, field, str(value),
                ]
                proc = subprocess.run(cmd, env=env, cwd=d["repo"].parent, capture_output=True, text=True, timeout=60)
                assert proc.returncode == 0, f"{uname} listener failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"

            def latest_review_for_claim(cid: int) -> str:
                rows = owner.get(f"/api/projects/{GAME}/team").raise_for_status().json()["claims"]
                return next(r["review_id"] for r in rows if r["id"] == cid)

            # 1. Parallel work on US and UK clones with --remote origin.
            rev_us = create_review("Movement tuning", "Set walk_speed to 4")
            rev_uk = create_review("Scenery density", "Set pine_count to 5")
            cid_us = post(devs["us_dev"]["browser"], "claims", project_slug=GAME,
                          target_type="review", target_id=rev_us, paths=["movement.json"])["claim"]["id"]
            cid_uk = post(devs["uk_dev"]["browser"], "claims", project_slug=GAME,
                          target_type="review", target_id=rev_uk, paths=["scenery.json"])["claim"]["id"]

            with ThreadPoolExecutor(2) as pool:
                f1 = pool.submit(run_listener, "us_dev", "movement.json", "walk_speed", 4)
                f2 = pool.submit(run_listener, "uk_dev", "scenery.json", "pine_count", 5)
                f1.result()
                f2.result()

            # Both work branches must exist on the bare remote; local mains remain untouched.
            remote_heads = git.git(bare, "for-each-ref", "--format=%(refname:short)", "refs/heads").splitlines()
            assert f"studio/claim-{cid_us}" in remote_heads, remote_heads
            assert f"studio/claim-{cid_uk}" in remote_heads, remote_heads
            assert json.loads((us_repo / "movement.json").read_text()) == {"walk_speed": 1}
            assert json.loads((uk_repo / "scenery.json").read_text()) == {"pine_count": 1}
            print("PASS 1: concurrent US + UK listeners fetched, committed, and pushed to origin")

            # 2. Cross-machine handoff: UK -> US -> UK on the same checkout.
            sub_uk_r1 = latest_review_for_claim(cid_uk)
            post(owner, f"reviews/{sub_uk_r1}/feedback", decision="changes_requested", general_comment="Set pine_count to 8")
            post(owner, f"claims/{cid_uk}/reassign", user_id=devs["us_dev"]["uid"], key_id=devs["us_dev"]["key_id"])
            # US clone has never seen UK's branch locally — listener fetches it via --remote origin.
            run_listener("us_dev", "scenery.json", "pine_count", 8)
            sub_uk_r2 = latest_review_for_claim(cid_uk)
            assert sub_uk_r2 != sub_uk_r1

            # Hand back to UK whose existing worktree still sits at pine_count=5 — must fast-forward to 8 first.
            post(owner, f"reviews/{sub_uk_r2}/feedback", decision="changes_requested", general_comment="Set pine_count to 9")
            post(owner, f"claims/{cid_uk}/reassign", user_id=devs["uk_dev"]["uid"], key_id=devs["uk_dev"]["key_id"])
            run_listener("uk_dev", "scenery.json", "pine_count", 9)
            sub_uk_r3 = latest_review_for_claim(cid_uk)
            uk_worktree = uk_repo.parent / f"{uk_repo.name}-claim-{cid_uk}"
            assert json.loads((uk_worktree / "scenery.json").read_text()) == {"pine_count": 9}
            print("PASS 2: cross-machine handoff UK -> US -> UK fast-forwarded and preserved history")

            # 3. Lead integrates both approved reviews from lead_repo using --remote origin.
            sub_us = latest_review_for_claim(cid_us)
            post(owner, f"reviews/{sub_us}/feedback", decision="approved")
            post(owner, f"reviews/{sub_uk_r3}/feedback", decision="approved")
            assert len(lead_call("list_merge_queue", project=GAME)["queue"]) == 2
            assert git.merge_next(lead_call, lead_repo, GAME, remote="origin")["merged"]
            assert git.merge_next(lead_call, lead_repo, GAME, remote="origin")["merged"]
            assert not git.merge_next(lead_call, lead_repo, GAME, remote="origin")["merged"]

            # Pull origin/main on US clone and verify combined state (intentionally leave UK local main stale for step 4!).
            git.git(us_repo, "pull", "--ff-only", "origin", "main")
            us_state = json.loads(subprocess.check_output([sys.executable, "game.py"], cwd=us_repo))
            assert us_state == {"pine_count": 9, "slots": 1, "walk_speed": 4}, us_state
            print("PASS 3: lead merged remote branches and pushed updated main to origin")

            # 4. Stale local main on UK clone must not cause false unreserved-file errors on submit.
            assert json.loads((uk_repo / "movement.json").read_text()) == {"walk_speed": 1}  # still stale locally
            rev_inv = create_review("Inventory expansion", "Set slots to 7")
            cid_inv = post(devs["uk_dev"]["browser"], "claims", project_slug=GAME,
                           target_type="review", target_id=rev_inv, paths=["inventory.json"])["claim"]["id"]
            run_listener("uk_dev", "inventory.json", "slots", 7)
            sub_inv = latest_review_for_claim(cid_inv)
            post(owner, f"reviews/{sub_inv}/feedback", decision="approved")
            assert git.merge_next(lead_call, lead_repo, GAME, remote="origin")["merged"]

            git.git(uk_repo, "pull", "--ff-only", "origin", "main")
            final_state = json.loads(subprocess.check_output([sys.executable, "game.py"], cwd=uk_repo))
            assert final_state == {"pine_count": 9, "slots": 7, "walk_speed": 4}, final_state
            print("PASS 4: stale local main handled cleanly via origin/main; final game state:", final_state)

            # 5. Guard: post-approval unreviewed push to origin/<branch> blocks merge_next.
            cid_guard = devs["uk_dev"]["call"](
                "claim_work", project_slug=GAME, target_type="wo", target_id="WO-501",
                paths=["inventory.json"], dept="systems",
            )["claim"]["id"]
            info = git.prepare(devs["uk_dev"]["call"], uk_repo, GAME, cid_guard, remote="origin")
            wt = Path(info["worktree"])
            (wt / "inventory.json").write_text(json.dumps({"slots": 10}) + "\n")
            git.git(wt, "add", "inventory.json")
            git.git(wt, "commit", "-m", "Approved slots 10")
            rid_guard = git.submit(devs["uk_dev"]["call"], wt, GAME, cid_guard, "Slots 10", "Ready", remote="origin")["review"]["id"]
            post(owner, f"reviews/{rid_guard}/feedback", decision="approved")
            # Sneak an unapproved commit onto origin/<branch>.
            (wt / "inventory.json").write_text(json.dumps({"slots": 99}) + "\n")
            git.git(wt, "commit", "-am", "Unreviewed tweak")
            git.git(wt, "push", "origin", f"refs/heads/{info['branch']}:refs/heads/{info['branch']}")
            try:
                git.merge_next(lead_call, lead_repo, GAME, remote="origin")
            except ValueError as exc:
                assert "changed since approval" in str(exc), exc
            else:
                raise AssertionError("Expected post-approval remote push to be rejected")
            assert not git.git(lead_repo, "status", "--porcelain")
            post(owner, f"reviews/{rid_guard}/feedback", decision="changes_requested", general_comment="Re-submit")
            post(owner, f"claims/{cid_guard}/release")
            print("PASS 5: post-approval remote push rejected cleanly")

            # 6. Guard: diverged branch refuses to overwrite local commits on prepare.
            cid_div = devs["uk_dev"]["call"](
                "claim_work", project_slug=GAME, target_type="wo", target_id="WO-502",
                paths=["movement.json"], dept="systems",
            )["claim"]["id"]
            info_uk = git.prepare(devs["uk_dev"]["call"], uk_repo, GAME, cid_div, remote="origin")
            wt_uk = Path(info_uk["worktree"])
            (wt_uk / "movement.json").write_text(json.dumps({"walk_speed": 11}) + "\n")
            git.git(wt_uk, "commit", "-am", "UK unpushed commit")
            uk_local_sha = git.git(wt_uk, "rev-parse", "HEAD")

            # Simulate another machine pushing a different commit to the same remote branch.
            git.git(us_repo, "pull", "--ff-only", "origin", "main")
            git.git(us_repo, "checkout", "-b", info_uk["branch"])
            (us_repo / "movement.json").write_text(json.dumps({"walk_speed": 12}) + "\n")
            git.git(us_repo, "commit", "-am", "US competing commit")
            git.git(us_repo, "push", "origin", f"refs/heads/{info_uk['branch']}:refs/heads/{info_uk['branch']}")
            git.git(us_repo, "checkout", "main")
            git.git(us_repo, "branch", "-D", info_uk["branch"])

            try:
                git.prepare(devs["uk_dev"]["call"], uk_repo, GAME, cid_div, remote="origin")
            except ValueError as exc:
                assert "diverged" in str(exc), exc
            else:
                raise AssertionError("Expected diverged branch error")
            assert git.git(wt_uk, "rev-parse", "HEAD") == uk_local_sha
            post(owner, f"claims/{cid_div}/release")
            print("PASS 6: diverged remote branch preserved local commit without force overwrite")

            # 7. Guard: failed push during merge_next rolls back local main and keeps queue open.
            cid_rb = devs["us_dev"]["call"](
                "claim_work", project_slug=GAME, target_type="wo", target_id="WO-503",
                paths=["scenery.json"], dept="systems",
            )["claim"]["id"]
            info_rb = git.prepare(devs["us_dev"]["call"], us_repo, GAME, cid_rb, remote="origin")
            wt_rb = Path(info_rb["worktree"])
            (wt_rb / "scenery.json").write_text(json.dumps({"pine_count": 15}) + "\n")
            git.git(wt_rb, "commit", "-am", "Pine count 15")
            rid_rb = git.submit(devs["us_dev"]["call"], wt_rb, GAME, cid_rb, "Pines 15", "Check", remote="origin")["review"]["id"]
            post(owner, f"reviews/{rid_rb}/feedback", decision="approved")

            # Install a temporary pre-receive hook that rejects pushing main.
            hook = bare / "hooks" / "pre-receive"
            hook.write_text("#!/bin/sh\necho 'Simulated push failure' >&2\nexit 1\n")
            hook.chmod(hook.stat().st_mode | stat.S_IEXEC)
            before_lead_head = git.git(lead_repo, "rev-parse", "HEAD")
            try:
                try:
                    git.merge_next(lead_call, lead_repo, GAME, remote="origin")
                except RuntimeError as exc:
                    assert "Simulated push failure" in str(exc) or "failed" in str(exc).lower(), exc
                else:
                    raise AssertionError("Expected push failure")
                assert git.git(lead_repo, "rev-parse", "HEAD") == before_lead_head
                assert not git.git(lead_repo, "status", "--porcelain")
                assert len(lead_call("list_merge_queue", project=GAME)["queue"]) == 1
                assert owner.get(f"/api/projects/{GAME}/team").raise_for_status().json()["lock"] is None
            finally:
                hook.unlink(missing_ok=True)

            # Retry after remote recovers succeeds cleanly.
            assert git.merge_next(lead_call, lead_repo, GAME, remote="origin")["merged"]
            git.git(us_repo, "pull", "--ff-only", "origin", "main")
            assert json.loads((us_repo / "scenery.json").read_text()) == {"pine_count": 15}
            print("PASS 7: failed push rolled back local main, unlocked queue, and retried cleanly")


if __name__ == "__main__":
    run()
