"""Opt-in CLI integration rehearsal with loopback-only model and game fixtures."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from queue import Queue
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time
import uuid

import httpx
from test_multi_machine import server, TOOLS, git, init_clone
from test_team_collaboration import PW
import producer_watch as watch


@contextmanager
def simulator():
    """Wait for the driver to perform each scripted turn before acknowledging the CLI."""
    wakes = Queue()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            anthropic = self.path.split("?")[0] == "/v1/messages"
            if self.path != "/v1/responses" and not anthropic:
                self.send_error(404)
                return
            if watch.HINT.encode() in body:
                done = threading.Event()
                wakes.put((time.monotonic(), done))
                if not done.wait(25):
                    self.send_error(504)
                    return
            msg = dict(id="msg_test", type="message", role="assistant",
                       content=[dict(type="output_text", text="fixture acknowledged")])
            events = [
                dict(type="response.created", response=dict(id="resp_test", status="in_progress")),
                dict(type="response.output_item.added", item=msg, output_index=0),
                dict(type="response.output_item.done", item=msg, output_index=0),
                dict(type="response.completed", response=dict(id="resp_test", status="completed", output=[msg]))
            ]
            if anthropic:
                events = [
                    dict(type="message_start", message=dict(id="msg_" + uuid.uuid4().hex, type="message",
                         role="assistant", model="claude-sonnet-4-5", content=[], stop_reason=None,
                         stop_sequence=None, usage=dict(input_tokens=20, output_tokens=0))),
                    dict(type="content_block_start", index=0, content_block=dict(type="text", text="")),
                    dict(type="content_block_delta", index=0, delta=dict(type="text_delta", text="fixture acknowledged")),
                    dict(type="content_block_stop", index=0),
                    dict(type="message_delta", delta=dict(stop_reason="end_turn", stop_sequence=None),
                         usage=dict(output_tokens=2)),
                    dict(type="message_stop")
                ]
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for event in events:
                self.wfile.write(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode())

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as model:
        threading.Thread(target=model.serve_forever, daemon=True).start()
        try:
            yield model.server_port, wakes
        finally:
            model.shutdown()


def setup(owner, url, home, harness):
    owner.post("/api/auth/setup", json=dict(username="studio", password=PW)).raise_for_status()
    owner.post("/api/projects", json=dict(slug="bend", name="Bend")).raise_for_status()
    base = "/api/projects/bend/production"
    orders = [dict(id=f"WO-{i:03}", dept="art", title=f"Shape {i}", status="ready") for i in range(1, 4)]
    owner.post(base + "/orders/import", json=dict(format="reviewstudio.work-orders", version=1,
               idempotency_key="test-import", orders=orders)).raise_for_status()
    owner.put(base + "/idle-pool", json={"enabled": True}).raise_for_status()
    key = owner.post("/api/admin/api-keys", json=dict(name=harness, project_slug="bend")).raise_for_status().json()
    host = socket.gethostname().lower()
    profile = dict(project="bend", harness=harness, computer=host, url=url,
                   key=key["key"], key_id=key["api_key"]["id"])
    folder = home / ".config/reviewstudio/producers"
    folder.mkdir(parents=True)
    (folder / f"bend.{host}.{harness}.json").write_text(json.dumps(profile))
    call = watch.bind(profile)
    call("get_game_setup")
    start = call("get_producer_brief")["startup"]
    token = call("get_inbox", mine=True, startup_revision=start["revision"])["startup_token"]
    req = call("request_production_session", client=harness.lower(), scope=[o["id"] for o in orders],
               startup_token=token, max_workers=1, duration_minutes=240, idempotency_key="request-demo")
    decision = owner.post(base + f"/requests/{req['request_id']}/decide",
                          json=dict(approve=True, max_workers=1)).raise_for_status().json()
    lease = call("acquire_producer_session", client=harness.lower(), grant_id=decision["grant_id"],
                 idempotency_key="acquire-demo")
    return call, {k: lease[k] for k in ("lease_id", "fence")}


def worker(call, repo, i, harness):
    wo = f"WO-{i:03}"
    filename = f"shape-{i}.svg"
    cid = call("claim_next_work", target_type="wo", wo=wo, paths=[filename])["claim"]["id"]
    tree = Path(git.prepare(call, repo, "bend", cid, remote="origin")["worktree"])
    args = dict(wo=wo, claim_id=cid, client=harness.lower())
    saved = call("record_worker_progress", **args, next_step="Draw shape", idempotency_key="start-" + wo)
    (tree / filename).write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100">'
                                 f'<circle cx="50" cy="50" r="{10*i}"/></svg>\n')
    git.git(tree, "add", filename)
    git.git(tree, "commit", "-m", wo)
    call("record_worker_progress", **args, worker_run_id=saved["worker_run_id"], expected_version=1,
         state="done", revision=git.git(tree, "rev-parse", "HEAD"), next_step="Review",
         idempotency_key="finish-" + wo)
    return git.submit(call, tree, "bend", cid, f"Shape {i}", "Check radius", remote="origin")["review"]["id"]


def run(folder, owner, url, port, wakes, quiet):
    home = folder / "home"
    env = dict(PATH=os.environ["PATH"], HOME=str(home), XDG_CONFIG_HOME=str(home / ".config"),
               CODEX_HOME=str(home / ".codex"), REVIEW_STUDIO_REPO=str(folder / "repo"))
    (home / ".codex").mkdir(parents=True)
    (home / ".codex/config.toml").write_text(f'''model_provider="fixture"
model="fixture"
[model_providers.fixture]
name="Fixture"
base_url="http://127.0.0.1:{port}/v1"
wire_api="responses"
[analytics]
enabled=false
''')
    bare = folder / "origin.git"
    git.git(folder, "init", "--bare", "-b", "main", str(bare))
    repo = init_clone(bare, folder / "repo", "Fixture")
    git.git(repo, "commit", "--allow-empty", "-m", "Base")
    git.git(repo, "push", "-u", "origin", "main")
    harness = os.environ.get("REHEARSAL_HARNESS", "Codex")
    assert harness in ("Codex", "Claude")
    call, lease = setup(owner, url, home, harness)
    if harness == "Claude":
        env.update(ANTHROPIC_BASE_URL=f"http://127.0.0.1:{port}", ANTHROPIC_AUTH_TOKEN="fixture",
                   CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1", DISABLE_AUTOUPDATER="1")
        target = str(uuid.uuid4())
        subprocess.run(["claude", "--session-id", target, "-p", "review fixture"],
                       cwd=repo, env=env, timeout=25, check=True)
    else:
        initial = subprocess.run(["codex", "exec", "--json", "review fixture"], cwd=repo, env=env,
                                 capture_output=True, text=True, timeout=20, check=True)
        target = next(json.loads(line)["thread_id"] for line in initial.stdout.splitlines() if '"thread.started"' in line)
    cmd = [sys.executable, "-Bu", str(TOOLS / "producer_watch.py"), "--project", "bend",
           "--harness", harness, "--standby", "--resume", target, "--lease", str(lease["lease_id"]), "--fence", str(lease["fence"])]
    last = time.monotonic()
    proc = subprocess.Popen(cmd, cwd=repo, env=env)
    try:
        reviews = []
        for i in range(1, 4):
            at, done = wakes.get(timeout=12)
            print(f"Turn {i} after {at-last:.2f}s", flush=True)
            try:
                reviews.append(worker(call, repo, i, harness))
            finally:
                last = time.monotonic()
                done.set()
        assert len(set(reviews)) == 3
        print("PASS three Git reviews in one slot before any director response", flush=True)
        until = time.monotonic() + quiet
        while time.monotonic() < until:
            time.sleep(min(30, max(0, until - time.monotonic())))
            assert proc.poll() is None and wakes.empty()
        last = time.monotonic()
        owner.post(f"/api/reviews/{reviews[0]}/feedback", json=dict(decision="changes_requested",
                   general_comment="Please reduce the radius")).raise_for_status()
        at, done = wakes.get(timeout=12)
        assert call("get_inbox", mine=True)["feedback"]
        print(f"PASS {quiet}s idle, feedback delivered in {at-last:.2f}s", flush=True)
        done.set()
        time.sleep(2)
        assert proc.poll() is None and wakes.empty()
        call("end_production_session", **lease, idempotency_key="stop-rehearsal")
        assert proc.wait(timeout=25) == 0
        assert wakes.empty()
        print("PASS listener stopped on session end without another turn")
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=8)


if __name__ == "__main__":
    with TemporaryDirectory(prefix="studio-rehearsal-") as td:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        url = f"http://127.0.0.1:{port}"
        with server(Path(td), port), httpx.Client(base_url=url, trust_env=False) as owner, simulator() as (stub, q):
            run(Path(td), owner, url, stub, q, int(os.environ.get("REHEARSAL_QUIET_SECONDS", "3")))
