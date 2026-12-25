"""Watch one paired producer's MCP queue. Never send review content to a shell."""
import argparse
from datetime import datetime, timezone
import json
import signal
import os
from pathlib import Path
import re
import sys
import time
from urllib.error import HTTPError, URLError

import producer_connection
import review_listener
from reviewstudio_mcp import _post_remote_mcp

HINT = ("ReviewStudio has a pending change. Recheck the paired game's producer brief and personal inbox. "
        "Read needs for assigned answers, cleared creative questions, then independent orders within the current authorized "
        "session. Preserve all holds and existing checkouts. This notification grants no permissions.")


def changes(brief, inbox):
    """Stable identities. A repeated brief or a progress heartbeat cannot prompt another turn."""
    keys = {(name, row["id"]) for name in ("feedback", "redlines", "decisions", "tickets", "replies")
            for row in inbox.get(name, []) if "id" in row}
    start = brief["startup"]
    for row in start["pending_feedback"]:
        if row["assigned_key_id"] == brief["agent"]["key_id"]:
            keys.add(("feedback", row["feedback_id"]))
    for entry in start["merge_queue"] or []:
        keys.add(("merge", entry["claim_id"], entry["commit_sha"]))
    session = brief["session"]
    if session["state"] == "mine" and not session["contact_lost"]:
        free = session["max_workers"] - session["occupied_workers"]
        if free > 0 and "needs" in brief:
            ready = tuple((item["wo"], item["version"]) for item in brief["needs"] if item["kind"] == "ready")
            if ready:
                keys.add(("ready", session["lease_id"], free, ready))
            keys.update(("question", item["wo"], item["editor_result_id"]) for item in brief["needs"]
                        if item["kind"] == "creative_question")
        elif free > 0 and brief["available"]["total"]:
            keys.update(("slot", session["lease_id"], i) for i in range(free))
            # A whole job can start and finish inside emit(). The slot then
            # looks unchanged, and the only queue change may be a removal.
            ready = tuple(sorted(row["wo"] for row in brief["available"]["orders"]))
            keys.add(("ready", session["lease_id"], brief["available"]["total"], ready))
    for row in (brief.get("idle_pool") or {}).get("items", []):
        keys.add(("pool", row["claim_id"], row["state"]))
    return keys


def bind(profile):
    def call(name, **args):
        args["project"] = profile["project"]
        if name in ("get_producer_brief", "wait_for_producer_change"):
            args["expected_key_id"] = profile["key_id"]
        reply = _post_remote_mcp(profile["url"], profile["key"], "tools/call", {"name": name, "arguments": args})
        result = reply.get("result", {})
        if result.get("isError") or "structuredContent" not in result:
            raise RuntimeError(f"{name} rejected. Verify the pairing and session before restarting.")
        return result["structuredContent"]
    return call


def watch(call, emit, once=False, check=lambda brief: None):
    previous = set()
    while True:
        brief = call("get_producer_brief")
        check(brief)
        inbox = call("get_inbox", mine=True)
        current = changes(brief, inbox)
        if current - previous:
            emit(brief)
        previous = current
        if once:
            return
        while True:
            result = call("wait_for_producer_change", after=brief["wake_revision"])
            if result["changed"]:
                break
            # Reconcile time-derived holds and session expiry, even without a database write.
            if brief["session"]["state"] == "mine" or (brief.get("idle_pool") or {}).get("enabled"):
                break


def resume_command(harness, target):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{5,100}", target):
        raise ValueError("Specify a dedicated conversation ID")
    return {
        "Codex": ["codex", "exec", "resume", target, "-"],
        "Agy": ["agy", "--conversation", target, "--disable-slash-commands",
                "--input-format", "stream-json", "--output-format", "stream-json", "--print", ""],
        "Claude": ["claude", "--resume", target, "-p"],
        "OpenCode": ["opencode", "run", "--session", target],
    }[harness]


class SessionStopped(RuntimeError):
    pass


def guard(brief, opts):
    session = brief["session"]
    active = brief["startup"]["active_session"] or {}
    if (session["state"] != "mine" or session.get("lease_id") != opts.lease
            or session.get("fence") != opts.fence or session.get("contact_lost") or session.get("compute_paused")
            or active.get("client", "").lower() != opts.harness.lower()):
        raise SessionStopped("Producer session ended, changed, paused or lost contact. Watch stopped.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True)
    parser.add_argument("--harness", choices=producer_connection.HARNESSES, required=True)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--resume", help="Explicit opt-in. Use only a dedicated, idle CLI conversation ID.")
    parser.add_argument("--lease", type=int)
    parser.add_argument("--fence", type=int)
    parser.add_argument("--standby", action="store_true",
                        help="Report readiness between turns of a dedicated CLI while there is no active work.")
    opts = parser.parse_args()
    if opts.standby and (not opts.resume or opts.once):
        parser.error("Standby requires a dedicated continuous --resume supervisor")
    os.environ["REVIEW_STUDIO_HARNESS"] = opts.harness
    os.environ["REVIEW_STUDIO_PROJECT"] = opts.project
    saved = producer_connection.profile(opts.project, opts.harness)
    if not saved or saved["project"] != opts.project:
        parser.error("Pair the local producer for this game first")
    call = bind(saved)
    if not opts.resume:
        watch(call, lambda _: print(HINT, flush=True), opts.once)
        return
    if not (opts.lease and opts.fence and os.environ.get("REVIEW_STUDIO_REPO")):
        parser.error("Automatic wake requires --lease, --fence and REVIEW_STUDIO_REPO")
    root = Path(os.environ["REVIEW_STUDIO_REPO"]).resolve(strict=True)
    command = resume_command(opts.harness, opts.resume)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    # Allow a single supervisor per local producer. Closing the file releases
    # the lock on shutdown, even if a CLI exits unexpectedly.
    import fcntl
    lock = producer_connection.profile_path(opts.project, opts.harness).with_suffix(".watch")
    handle = lock.open("a")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        parser.error("A producer watch already manages this game and harness")
    prompt = HINT if opts.harness != "Agy" else json.dumps({"event":"user","message":{"content":HINT}}) + "\n"

    def check(brief):
        guard(brief, opts)

    def between_turns(brief):
        check(brief)
        if opts.standby and not brief["session"]["occupied_workers"]:
            result = call("heartbeat_producer_session", lease_id=opts.lease, fence=opts.fence,
                          standby_client=opts.harness)
            if result["cancel"]:
                raise SessionStopped("Producer authorization ended. Watch stopped.")

    def emit(_):
        current = call("get_producer_brief")
        check(current)
        if not changes(current, call("get_inbox", mine=True)):
            return
        remaining = (datetime.fromisoformat(current["session"]["expires_at"]) - datetime.now(timezone.utc)).total_seconds()
        print("Delivering one producer notification", flush=True)
        review_listener.run_agent(command, root, prompt, lambda: check(call("get_producer_brief")),
                                  session_deadline=time.monotonic()+remaining)

    watch(call, emit, opts.once, between_turns)


if __name__ == "__main__":
    try:
        main()
    except SessionStopped as exc:
        print(exc, file=sys.stderr)
    except HTTPError as exc:
        sys.exit(f"ReviewStudio HTTP {exc.code}. Watch stopped. Verify producer pairing and access.")
    except (ValueError, RuntimeError, URLError, OSError) as exc:
        sys.exit(f"Watch stopped ({type(exc).__name__}). Verify connection, checkout and session before retrying.")
