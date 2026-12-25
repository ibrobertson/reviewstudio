"""Loopback revision rehearsal. Requires GStreamer with PNG, VP8 and WebM support."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

import httpx
from test_multi_machine import server, TOOLS, git, init_clone
from test_team_collaboration import PW


def worker():
    payload = json.loads(sys.stdin.read().split("\n", 1)[1])
    assert "REVIEW_STUDIO_API_KEY" not in os.environ
    assert len(payload["feedback"]) == 1
    value = int(payload["feedback"][0]["general_comment"])
    Path(payload["paths"][0]).write_text(f"speed = {value}\n")


def check(output):
    params = json.load(sys.stdin)
    text = Path(params["wo"] + ".py").read_text()
    speed = int(text.split()[-1])
    assert 1 < speed <= 8
    kind = params["kind"]
    if kind != "code":
        png = kind == "image"
        pipeline = ["gst-launch-1.0", "-q", "videotestsrc", "pattern=ball",
                    f"num-buffers={1 if png else 8}", "!", f"video/x-raw,width=160,height=90,framerate={speed}/1",
                    "!", *(["pngenc"] if png else ["vp8enc", "!", "webmmux"]), "!", "filesink",
                    "location=" + str(output / ("preview.png" if png else "preview.webm"))]
        subprocess.run(pipeline, check=True)
    (output / "note.md").write_text(f"Speed is now {speed}. Confirm the updated {kind}.")


def run(root, url, owner):
    bare = root / "origin.git"
    git.git(root, "init", "--bare", "-b", "main", str(bare))
    repo = init_clone(bare, root / "game", "Test Producer")
    owner.post("/api/auth/setup", json=dict(username="studio", password=PW)).raise_for_status()
    owner.post("/api/projects", json=dict(slug="bend", name="Bend")).raise_for_status()
    base = "/api/projects/bend"
    orders = []
    recipes = {}
    for i, kind in enumerate(["code", "image", "video", "code", "code", "code"], start=1):
        wo = f"WO-{i:03}"
        dept = dict(code="engineering", image="art", video="tech-art")[kind]
        orders.append(dict(id=wo, title=f"Motion {i}", dept=dept, status="ready", file=wo+".md",
                           owner="artist" if dept == "art" else ""))
        (repo / (wo+".md")).write_text("Tune the speed in response to the director.")
        (repo / (wo+".py")).write_text("speed = 1\n")
        if i != 5:
            recipes[wo] = dict(kind=kind, paths=[wo+".py"], check=[sys.executable, "-B", __file__, "check"])
    git.git(repo, "add", ".")
    git.git(repo, "commit", "-m", "Base")
    git.git(repo, "push", "-u", "origin", "main")
    recipe = root / "orders.json"
    recipe.write_text(json.dumps(dict(project="bend", orders=recipes)))
    owner.post(base+"/production/orders/import", json=dict(format="reviewstudio.work-orders", version=1,
               idempotency_key="fixture-orders", orders=orders)).raise_for_status()
    host = socket.gethostname().lower()
    env = dict(PATH=os.environ["PATH"], HOME=str(root), XDG_CONFIG_HOME=str(root/".config"),
               REVIEW_STUDIO_HARNESS="Codex", REVIEW_STUDIO_REQUIRE_PROFILE="1")
    token = owner.post(base+"/game-setup/pairings", json=dict(harness="Codex", computer=host)).raise_for_status().json()["token"]
    subprocess.run([sys.executable, "-B", str(TOOLS/"producer_connection.py"), url, "bend", "Codex", host, token],
                   env=env, check=True, timeout=20)
    paired = json.loads((root/f".config/reviewstudio/producers/bend.{host}.Codex.json").read_text())
    kid = paired["key_id"]
    owner.put(base+"/default-agent", json=dict(key_id=kid)).raise_for_status()
    route = base+f"/dispatch/{kid}"
    cmd = [sys.executable, "-B", str(TOOLS/"review_listener.py"), "--project", "bend", "--key-id", str(kid),
           "--recipe", str(recipe), "--repo", str(repo), "--remote", "origin", "--client", "custom"]
    agent = ["--", sys.executable, "-B", __file__, "worker"]
    rids = []
    for order in orders:
        meta = dict(project_slug="bend", dept=order["dept"], title=order["title"], work_order=order["id"])
        rids.append(owner.post("/api/reviews", data=dict(metadata=json.dumps(meta))).raise_for_status().json()["review"]["id"])

    def feedback(rid, note, decision="changes_requested"):
        owner.post(f"/api/reviews/{rid}/feedback", json=dict(decision=decision, general_comment=note)).raise_for_status()

    def mode(action):
        owner.put(route, json=dict(action=action)).raise_for_status()

    def detail(rid):
        return owner.get("/api/reviews/"+rid).raise_for_status().json()

    def once():
        subprocess.run(cmd+["--once"]+agent, env=env, check=True, timeout=20)

    def wait_for(predicate):
        start = time.monotonic()
        while time.monotonic()-start < 20:
            deliveries = owner.get(route).raise_for_status().json()["deliveries"]
            if predicate(deliveries):
                return time.monotonic()-start
            time.sleep(0.05)
        raise AssertionError(deliveries)

    feedback(rids[0], "4")
    feedback(rids[3], "Looks good. Optional polish later.", "approved")
    feedback(rids[4], "3")
    for action in ("manual", "notify"):
        mode(action)
        once()
        assert not detail(rids[0])["active_claim"]
    mode("automatic")
    once()
    assert detail(rids[0])["active_claim"], owner.get(route).json()
    process = subprocess.Popen(cmd+agent, env=env)
    try:
        time.sleep(0.6)
        start = time.monotonic()
        feedback(rids[1], "5")
        feedback(rids[2], "8")
        wait_for(lambda ds: any(d["review_id"] == rids[1] and d["state"] in ("working", "submitted") for d in ds))
        wake = time.monotonic() - start
        print(f"First media request reached working in {wake:.2f}s", flush=True)
        assert wake < 12, "Expected an event wakeup before the 15-second backstop"
        wait_for(lambda ds: sum(d["state"] == "submitted" for d in ds) == 3)
        elapsed = time.monotonic() - start
        print(f"Both media revisions returned in {elapsed:.2f}s", flush=True)
        for i, rid in enumerate(rids[:3]):
            claim = detail(rid)["active_claim"]
            latest = detail(detail(rid)["current_round_id"])
            review = latest["review"]
            assert review["status"] == "needs_review" and review["work_order"] == orders[i]["id"]
            assert review["title"] == orders[i]["title"] and review["round_label"]
            assert review["commit_sha"] == git.git(bare, "rev-parse", claim["branch"])
            assert "+speed = " in review["diff_text"] and len(latest["media"]) == int(i != 0)
            if i:
                media = latest["media"][0]
                assert media["kind"] == ["code", "image", "video"][i]
                file = root / media["filename"]
                file.write_bytes(owner.get(media["url"]).raise_for_status().content)
                subprocess.run(["gst-launch-1.0", "-q", "filesrc", f"location={file}", "!", "decodebin",
                                "!", "fakesink"], timeout=10, check=True)
        second = detail(rids[0])["current_round_id"]
        feedback(second, "6")
        wait_for(lambda ds: sum(d["state"] == "submitted" for d in ds) == 4)
        third = detail(second)["current_round_id"]
        feedback(third, "Perfect. Maybe add trails someday.", "approved")
        wait_for(lambda ds: any(d["review_id"] == third and d["state"] == "notified" for d in ds))
        assert detail(third)["review"]["status"] == "approved"
        assert "trails" in detail(third)["feedback_history"][0]["general_comment"]
        feedback(rids[5], "100")
        wait_for(lambda ds: any(d["review_id"] == rids[5] and d["state"] == "failed" for d in ds))
        assert detail(rids[5])["current_round_id"] == rids[5]
    finally:
        process.terminate()
        process.wait(timeout=10)
    once()
    assert not detail(rids[3])["active_claim"] and not detail(rids[4])["active_claim"]
    assert len(owner.get(route).json()["deliveries"]) == 6
    assert git.git(bare, "rev-parse", "main") == git.git(repo, "rev-parse", "main")
    # Simulate a late upload after the owner either corrects an answer or pauses execution.
    with httpx.Client(base_url=url, headers={"X-API-Key": paired["key"]}, trust_env=False) as agent:
        inbox = git.client((url, paired["key"]))("get_inbox", project="bend", mine=True)
        pending = {f["review_id"] for f in inbox["feedback"]}
        assert not pending.intersection(rids[:3]+[second]) and {rids[4], rids[5]} <= pending
        feedback(rids[5], "5")
        job = agent.post(route+"/poll", json=dict(client="custom", key_id=kid)).raise_for_status().json()["job"]
        assert job["review_id"] == rids[5] and job["execute"]
        agent.post(route+f"/receipt/{job['id']}", json=dict(state="working", token=job["token"])).raise_for_status()
        meta = dict(project_slug="bend", dept="engineering", title="Motion 6", work_order="WO-006")
        def late_upload():
            res = agent.post("/api/reviews", headers={"X-ReviewStudio-Delivery": job["token"]},
                             data={"metadata": json.dumps(meta)})
            assert res.status_code == 409 and "delivery changed" in res.text, res.text
            assert detail(rids[5])["current_round_id"] == rids[5]
        feedback(rids[5], "6")
        late_upload()
        mode("manual")
        late_upload()
    print("Scoped listener rehearsal passed")


if __name__ == "__main__":
    if sys.argv[1:2] == ["worker"]:
        worker()
    elif sys.argv[1:2] == ["check"]:
        check(Path(sys.argv[2]))
    else:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        address = f"http://127.0.0.1:{port}"
        with TemporaryDirectory() as td, server(Path(td), port), httpx.Client(base_url=address, trust_env=False) as browser:
            run(Path(td), address, browser)
