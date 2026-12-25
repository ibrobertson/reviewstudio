"""Opt-in, project-scoped revision recipes for review_listener. Standard library only."""
import json
import os
from http.client import HTTPException
from pathlib import Path, PurePosixPath
import re
import stat
import threading
import time
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

from reviewstudio_mcp import _encode_multipart, _headers


def load(path, project, repo):
    if path.resolve().is_relative_to(repo.resolve()):
        raise ValueError("Keep the recipe outside the game checkout")
    data = json.loads(path.read_text(encoding="utf-8"))
    orders = data.get("orders")
    if data.get("project") != project or not isinstance(orders, dict) or not orders:
        raise ValueError("Recipe needs this project and specific work orders")
    for wo, spec in orders.items():
        if not re.fullmatch(r"WO-[0-9]+", wo) or spec.get("kind") not in ("code", "image", "video"):
            raise ValueError("Use an exact WO number and code, image or video")
        paths = spec.get("paths")
        if not isinstance(paths, list) or not paths or len(set(paths)) != len(paths):
            raise ValueError(f"{wo} needs unique reserved paths")
        for name in paths:
            p = PurePosixPath(name)
            if (not p.parts or p.is_absolute() or name != str(p) or ".." in p.parts
                    or ".git" in p.parts or re.search(r"[\\:*?\[\]\x00-\x1f]", name)):
                raise ValueError(f"Unsafe reservation for {wo}")
        argv = spec.get("check")
        if not isinstance(argv, list) or not argv or not all(isinstance(s, str) and s for s in argv):
            raise ValueError(f"{wo} needs a local check command")
        exe = Path(argv[0])
        if (not exe.is_absolute() or not exe.is_file() or not os.access(exe, os.X_OK)
                or exe.resolve().is_relative_to(repo.resolve())):
            raise ValueError("Use an absolute check executable outside the checkout")
    return orders


class Events:
    """Coalesce hints while busy. Periodic reconciliation covers lost connections."""
    def __init__(self, url, key, project):
        self.ready = threading.Event()
        self.denied = False
        self.project = project
        self.request = Request(url.rstrip("/") + "/api/events", headers=_headers(key))

    def listen(self):
        delay = 2
        while True:
            try:
                with urlopen(self.request, timeout=42) as stream:
                    for line in stream:
                        if not line.startswith(b"data:"):
                            continue
                        msg = json.loads(line[5:])
                        if msg.get("type") == "connected":
                            delay = 2
                            self.ready.set()
                        elif msg.get("type") == "feedback_submitted" and msg.get("project_slug") == self.project:
                            self.ready.set()
            except HTTPError as exc:
                if exc.code in (401, 403):
                    self.denied = True
                    self.ready.set()
                    return
            except (OSError, ValueError, HTTPException):
                pass
            time.sleep(delay)
            delay = min(60, delay * 2)


def pending(args, call):
    inbox = call("get_inbox", project=args.project, mine=True)
    marked = {r["review_id"] for r in inbox["redlines"]}
    return [f for f in inbox["feedback"]
            if f["project_slug"] == args.project and f["work_order"] in args.orders
            and f.get("round_live") and not f.get("advisory") and not f.get("requires_disposition")
            and f["review_id"] not in marked and f.get("author_role") == "owner"
            and not f.get("author_key_id") and f["decision"] == "changes_requested"
            and (f.get("answers") or (f.get("general_comment") or "").strip())]


def available(args, call, url, key):
    """Claim one routed request, then let dispatch decide whether execution is allowed."""
    requests = [f for f in pending(args, call) if not f.get("claim_id") and f["next_action"] == "checkout_revision"]
    if not requests:
        return False
    snapshot = production(url, key, args.project)
    if snapshot["authorization"]["session"]:
        return False
    for f in requests:
        wo = f["work_order"]
        order = next((o for o in snapshot["orders"] if o["wo"] == wo), None)
        if (not order or order["claims"] or order["worker_state"] != "none" or order["integration_holds"]
                or order["source"] == "reviewstudio"):
            continue
        if not call("check_conflicts", project=args.project, paths=args.orders[wo]["paths"])["available"]:
            continue
        claim = call("claim_work", project_slug=args.project, target_type="review", target_id=f["review_id"],
                     paths=args.orders[wo]["paths"], lease_hours=1,
                     note=f"Review listener on {args.repo.resolve()} for feedback {f['id']}")["claim"]
        print("Checked out", wo, claim["id"], flush=True)
        return True
    return False


def production(url, key, project):
    path = "/api/projects/" + quote(project, safe="") + "/production"
    with urlopen(Request(url.rstrip("/") + path, headers=_headers(key)), timeout=15) as response:
        return json.load(response)


def assignment(args, call, job, url, key):
    f = next((f for f in pending(args, call) if f["id"] == job["feedback_id"]
              and f["review_id"] == job["review_id"] and f["claim_id"] == job["claim_id"]
              and f["next_action"] == "revise"), None)
    if not f:
        raise ValueError("No current director revision within the local recipe")
    wo = f["work_order"]
    package = call("get_assignment", project=args.project, claim_id=job["claim_id"])
    current = production(url, key, args.project)
    order = next(o for o in current["orders"] if o["wo"] == wo)
    busy = [d for d in order["deliveries"] if d["state"] in ("received", "working", "stopping")]
    if (current["authorization"]["session"] or len(busy) != 1 or busy[0]["key_id"] != args.key_id
            or busy[0]["state"] != "working" or order["integration_holds"] or len(order["claims"]) != 1
            or any(busy[0][k] != job[k] for k in ("id", "claim_id", "review_id", "feedback_id"))):
        raise ValueError("Delivery ownership or production hold changed")
    claim = package["checkout"]
    if (package["project"] != args.project or package["agent"]["key_id"] != args.key_id
            or claim["id"] != job["claim_id"] or claim["claimed_by_key_id"] != args.key_id
            or package["order"]["wo"] != wo or claim["state"] != "active"
            or sorted(claim["paths"]) != sorted(args.orders[wo]["paths"])
            or package["workflow"]["review"]["state"] != "unmanaged"):
        raise ValueError("Check the assignment, reserved paths and editorial workflow")
    holds = set(package["edit_holds"]) - {"worker_active"}  # the exact working delivery above
    if holds:
        raise ValueError("Assignment held for " + ", ".join(sorted(holds)))
    return f, package


def read_output(folder, name, limit):
    path = folder / name
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not 0 < info.st_size <= limit:
        raise ValueError("Invalid check output " + name)
    return path.read_bytes()


def checked(folder, kind):
    note = read_output(folder, "note.md", 8192).decode().strip()
    if not note:
        raise ValueError("Check needs a review note")
    if kind == "code":
        return note, []
    if kind == "image":
        name, mime, signature = "preview.png", "image/png", b"\x89PNG\r\n\x1a\n"
    else:
        name, mime, signature = "preview.webm", "video/webm", b"\x1aE\xdf\xa3"
    data = read_output(folder, name, 64 * 1024 * 1024)
    if not data.startswith(signature):
        raise ValueError("Wrong preview format")
    return note, [("files", name, data, mime)]


def publish(url, key, token, files, review, branch, **fields):
    fields.update(project_slug=fields["project"], work_order=review["work_order"], branch=branch,
                  thread_key=review["thread_key"], supersede_previous=True)
    body, mime = _encode_multipart({"metadata": json.dumps(fields)}, files)
    headers = _headers(key, {"Content-Type": mime, "X-ReviewStudio-Delivery": token})
    req = Request(url.rstrip("/") + "/api/reviews", body, headers)
    with urlopen(req, timeout=120) as response:
        return json.load(response)
