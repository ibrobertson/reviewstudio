"""Run from repo root after building frontend/dist. Requires Node Playwright and Chromium."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time

import uvicorn
from fastapi.testclient import TestClient


def run():
    sys.path.insert(0, str(Path("backend").resolve()))
    with tempfile.TemporaryDirectory() as td, socket.socket() as sock:
        os.environ["REVIEW_STUDIO_DATA"] = td
        os.environ["REVIEW_STUDIO_STATIC"] = str(Path("frontend/dist").resolve())
        import app, community, db
        db.init_db()
        community.init_community()
        owner = TestClient(app.app)
        owner.post("/api/auth/setup", json=dict(username="studio", display_name="Studio",
                                                password="amber-otter-lantern-42")).raise_for_status()
        owner.post("/api/projects", json=dict(slug="river", name="River")).raise_for_status()
        meta = dict(project="River", project_slug="river", dept="art", thread_key="tree", title="Review buttons", questions=[
            dict(q="Which tree?", options=["Birch", "Maple"], proposal=0),
            dict(q="Why?", options=[], proposal=-1),
        ])
        # A newer advisory comment must not replace the director's previous decision.
        first = owner.post("/api/reviews", data=dict(metadata=json.dumps(dict(meta, title="First tree"))))
        feedback = "/api/reviews/" + first.raise_for_status().json()["review"]["id"] + "/feedback"
        owner.post(feedback, json=dict(decision="approved", general_comment="Discuss the canopy",
                   answers=[dict(q_index=0, question="Which tree?", pow_wow=True)])).raise_for_status()
        account = dict(username="viewer", password="amber-otter-lantern-42")
        uid = owner.post("/api/admin/users", json=dict(account, display_name="River Artist")).raise_for_status().json()["user"]["id"]
        owner.post("/api/admin/users", json=dict(account, username="guestartist", display_name="Guest Artist")).raise_for_status()
        owner.post(f"/api/admin/users/{uid}/grants", json=dict(scope_type="project", scope_value="river",
                   project_slug="river", permission="commenter")).raise_for_status()
        viewer = TestClient(app.app)
        viewer.post("/api/auth/login", json=account).raise_for_status()
        note = viewer.post(feedback, json=dict(general_comment="Try a maple")).raise_for_status()
        assert note.json()["feedback"]["advisory"]
        owner.post("/api/reviews", data=dict(metadata=json.dumps(meta))).raise_for_status()
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(app.app, log_level="error", lifespan="off"))
        thread = threading.Thread(target=server.run, kwargs=dict(sockets=[sock]), daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(.02)
            assert server.started
            env = dict(os.environ, REVIEW_STUDIO_URL=f"http://127.0.0.1:{sock.getsockname()[1]}")
            env["FIRST_REVIEW"] = first.json()["review"]["id"]
            env.pop("REVIEW_STUDIO_API_KEY", None)
            env.pop("REVIEW_HUB_API_KEY", None)
            subprocess.run(["node", "scripts/test_review_buttons.cjs"], check=True, env=env, timeout=90)
            subprocess.run(["node", "scripts/test_review_activity.cjs"], check=True, env=env, timeout=90)
            subprocess.run(["node", "scripts/test_collaboration.cjs"], check=True, env=env, timeout=90)
            subprocess.run(["node", "scripts/test_department_exchange.cjs"], check=True, env=env, timeout=90)
        finally:
            server.should_exit = True
            thread.join(3)


if __name__ == "__main__":
    run()
