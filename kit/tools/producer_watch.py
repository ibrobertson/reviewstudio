"""Watch one paired producer's MCP queue. Never send review content to a shell."""
import argparse
from datetime import datetime, timezone
import json
import signal
import subprocess
import os
from pathlib import Path
import re
import sys
import time
from urllib.error import HTTPError, URLError

import producer_connection
import review_listener
import producer_quota
import team_git
from reviewstudio_mcp import _post_remote_mcp

HINT = ("ReviewStudio has a pending change. Recheck the paired game's producer brief and personal inbox. "
        "Read needs for assigned answers, cleared creative questions and independent orders. "
        "For restore needs, claim the exact WO with its saved branch and use prepare_worktree "
        "to verify the saved revision before edits. Stay within the current authorized "
        "session. Preserve all holds and existing checkouts. This notification grants no permissions.")


def changes(brief, inbox, *, ready_elsewhere=False):
    """Stable identities. A repeated brief or a progress heartbeat cannot prompt another turn."""
    keys = {(name, row["id"]) for name in ("feedback", "redlines", "decisions", "tickets", "replies")
            for row in inbox.get(name, []) if "id" in row}
    start = brief["startup"]
    if "pending_feedback" in brief:
        keys.update(("feedback", f["feedback_id"]) for f in brief["pending_feedback"]
                    if f["round_live"] and f["next_action"] != "history")
    else:
        for row in start["pending_feedback"]:
            if row["assigned_key_id"] == brief["agent"]["key_id"]:
                keys.add(("feedback", row["feedback_id"]))
    for entry in start["merge_queue"] or []:
        keys.add(("merge", entry["claim_id"], entry["commit_sha"]))
    session = brief["session"]
    if (brief.get("interactive") or (session["state"] == "mine" and not session["contact_lost"])) and not brief.get("compute_paused"):
        free = 1 if brief.get("interactive") else session["max_workers"] - session["occupied_workers"]
        if free > 0 and "needs" in brief:
            ready = tuple((item["wo"], item["version"]) for item in brief["needs"]
                          if item["kind"] in ("ready", "restore"))
            if ready or ready_elsewhere:
                keys.add(("ready", session.get("lease_id"), free, brief.get("ready_revision", ready)))
            keys.update(("resume", i["claim_id"], i["assignment_version"], i["version"], i["results"])
                        for i in brief["needs"] if i["kind"] == "resume")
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


def watch(call, emit, once=False, check=lambda brief: None, previous=(), save=lambda keys: None):
    """Pass previous and save to keep announced items across restarts."""
    previous = set(previous)
    options = {}
    known_revision, has_ready = None, False
    while True:
        brief = call("get_producer_brief", **options)
        # Compact needs cover only the visible orders. The revision covers every
        # eligible order, so one full read per changed, ambiguous page suffices.
        enabled = brief.get("interactive") or brief["session"]["state"] == "mine"
        if not enabled or brief.get("compute_paused"):
            known_revision, has_ready = None, False
        elif brief.get("ready_revision") != known_revision:
            page = brief.get("available", {})
            has_ready = any(n["kind"] in ("ready", "restore") for n in brief.get("needs", []))
            if options and not has_ready and page.get("total", 0) > len(page.get("orders", [])):
                brief = call("get_producer_brief")
                has_ready = any(n["kind"] in ("ready", "restore") for n in brief["needs"])
            known_revision = None if brief.get("compute_paused") else brief.get("ready_revision")
        if "interactive" in brief:
            options = {"compact": True}
        if check(brief) is not False:
            inbox = call("get_inbox", mine=True)
            current = changes(brief, inbox, ready_elsewhere=has_ready)
            fresh = current - previous
            if not fresh or emit(dict(brief, changes=fresh)) is not False:
                if current != previous:
                    save(current)
                previous = current
        if once:
            return
        while True:
            result = call("wait_for_producer_change", after=brief["wake_revision"])
            if result["changed"]:
                break
            # Reconcile time-derived holds and session expiry, even without a database write.
            if brief.get("interactive") or brief["session"]["state"] == "mine" or (brief.get("idle_pool") or {}).get("enabled"):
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


def guard(brief, opts, *, allow_pause=False):
    session = brief["session"]
    active = brief["startup"]["active_session"] or {}
    if brief.get("supervised"):
        raise SessionStopped("The paired supervisor already owns this run.")
    if (session["state"] != "mine" or session.get("lease_id") != opts.lease
            or session.get("fence") != opts.fence or session.get("contact_lost")
            or (session.get("compute_paused") and not allow_pause)
            or active.get("client", "").lower() != opts.harness.lower()):
        raise SessionStopped("Producer session ended, changed, paused or lost contact. Watch stopped.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True)
    parser.add_argument("--harness", choices=producer_connection.HARNESSES, required=True)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--quota-only", action="store_true",
                        help="Report limits for a paired interactive Agy or Codex. Never start a turn.")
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
    if opts.quota_only:
        if opts.harness not in ("Agy", "Codex") or opts.resume or opts.lease or opts.fence or opts.standby:
            parser.error("Use --quota-only with a standalone Agy or Codex pairing")
        monitor = producer_quota.Monitor(opts.harness)
        while True:
            until = monitor.check()
            if until:
                call("report_compute_pause", client=monitor.client, reset_at=until)
                print("Compute pause reported until", datetime.fromtimestamp(until, timezone.utc), flush=True)
            if opts.once:
                return
            time.sleep(max(1, monitor.next_check - time.time()))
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

    monitor = producer_quota.Monitor(opts.harness)

    def check(brief):
        guard(brief, opts, allow_pause=True)

    def blocked(brief):
        if brief["session"].get("compute_paused"):
            return True
        until = monitor.check()
        if until:
            call("report_compute_pause", client=monitor.client, reset_at=until)
            return True
        return False

    def between_turns(brief):
        check(brief)
        paused = blocked(brief)
        if opts.standby and not brief["session"]["occupied_workers"]:
            result = call("heartbeat_producer_session", lease_id=opts.lease, fence=opts.fence,
                          standby_client=opts.harness, **({"paused_standby": True} if paused else {}))
            if result["cancel"]:
                raise SessionStopped("Producer authorization ended. Watch stopped.")

        return not paused

    def emit(_):
        current = call("get_producer_brief")
        check(current)
        if blocked(current):
            return False
        if not changes(current, call("get_inbox", mine=True)):
            return
        remaining = (datetime.fromisoformat(current["session"]["expires_at"]) - datetime.now(timezone.utc)).total_seconds()
        print("Delivering one producer notification", flush=True)
        before = {c["claim_id"] for c in current["checkouts"]}
        try:
            review_listener.run_agent(command, root, prompt, lambda: check(call("get_producer_brief")),
                                      session_deadline=time.monotonic()+remaining, monitor=monitor)
        except review_listener.QuotaBlocked as exc:
            latest = call("get_producer_brief")
            check(latest)
            call("report_compute_pause", client=monitor.client, reset_at=exc.until)
            if (getattr(exc, "stopped", False) and not latest["session"]["occupied_workers"]
                    and not latest["session"].get("scope") and (latest.get("idle_pool") or {}).get("enabled")):
                # A dedicated wake owns only the new work it acquired this turn.
                for row in latest["checkouts"]:
                    if row["claim_id"] in before or row["state"] != "active":
                        continue
                    try:
                        team_git.pause_worktree(call, root, opts.project, row["claim_id"],
                                                os.getenv("REVIEW_STUDIO_REMOTE", ""))
                    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError):
                        print("Preserved checkout", row["claim_id"], "for inspection", file=sys.stderr)
            if not getattr(exc, "stopped", False):
                raise SessionStopped("Verify remaining writers before restarting the producer.")
            return False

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
