"""Watch every ReviewStudio pairing on this computer from one process.

Shows notifications and reports confirmed usage limits. Never starts a model
turn, claims work or sends a session heartbeat. See docs/WATCHER.md.
Standard library only.
"""
import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
from urllib.error import HTTPError

import producer_connection
import producer_quota
import producer_watch
import review_listener

POLL = 15           # seconds between delivery polls and pairing scans
RETRY_MAX = 300     # longest wait after repeated errors
QUOTA_CLIENTS = ("Agy", "Codex")
# Work an agent can pick up is logged. These need the person, so they pop up.
LABELS = {"feedback": "answer", "redlines": "redline", "decisions": "decision", "tickets": "ticket",
          "replies": "reply", "question": "question", "merge": "merge", "resume": "order to resume"}


class Stopped(Exception):
    pass


def state_dir():
    base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
    return base / "reviewstudio" / "watcher"


def write_json(path, value):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False, encoding="utf-8") as out:
        json.dump(value, out)
    os.replace(out.name, path)


def read_json(path, default):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, type(default)) else default
    except (OSError, ValueError):
        return default


def as_key(value):
    """JSON turns the watch's tuple keys into lists. Turn them back."""
    return tuple(map(as_key, value)) if isinstance(value, list) else value


def describe(keys):
    """Counts only. Review content never reaches the desktop or the log."""
    counts = {}
    for key in keys:
        if key[0] in LABELS:
            counts[key[0]] = counts.get(key[0], 0) + 1
    names = []
    for kind, label in LABELS.items():
        n = counts.get(kind, 0)
        if n:
            plural = {"reply": "replies", "order to resume": "orders to resume"}.get(label, label + "s")
            names.append(f"{n} {label if n == 1 else plural}")
    return ", ".join(names)


def show(title, body):
    """Return "desktop" only when the notification service accepted the message."""
    print(f"{title}: {body}", flush=True)
    if not shutil.which("notify-send"):
        return "log"
    try:
        subprocess.run(["notify-send", "--app-name=ReviewStudio", "--", title, body], check=True, timeout=10,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return "desktop"
    except (OSError, subprocess.SubprocessError):
        return "log"


def explain(exc):
    """Short and safe for a log or status file. Server text is left out."""
    if isinstance(exc, HTTPError):
        if exc.code in (401, 403):
            return f"Access denied (HTTP {exc.code}). Repair the pairing in Game Setup."
        return f"HTTP {exc.code}"
    if isinstance(exc, RuntimeError):
        return review_listener.scrub(str(exc))[:200]
    return type(exc).__name__


class Quotas:
    """One probe per CLI, however many games it is paired with."""
    def __init__(self):
        self.lock = threading.Lock()
        self.monitors = {}

    def until(self, harness):
        with self.lock:
            return self.monitors.setdefault(harness, producer_quota.Monitor(harness)).check()


class Pairing:
    def __init__(self, saved, quotas):
        self.saved, self.quotas = saved, quotas
        self.project, self.harness = saved["project"], saved["harness"]
        self.title = f"{self.project} · {self.harness}"
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.checks = {}
        self.memory_path = state_dir() / f"{self.project}.{self.harness}.json"
        memory = read_json(self.memory_path, {})
        # A different key means a different inbox.
        self.memory = memory if memory.get("key_id") == saved["key_id"] else {"key_id": saved["key_id"]}
        self.remote = producer_watch.bind(saved)
        self.reported = 0
        self.args = SimpleNamespace(project=self.project, key_id=saved["key_id"], client="notify", once=False,
                                    connection=(saved["url"], saved["key"]), notice=self.delivery)

    def start(self):
        loops = {"deliveries": self.deliveries, "inbox": self.inbox}
        if self.harness in QUOTA_CLIENTS:
            loops["quota"] = self.quota
        else:
            self.note("quota", "unavailable", "no standalone quota check")
        for name, step in loops.items():
            self.note(name, "starting")
            threading.Thread(target=self.run, args=(name, step), name=f"{self.title} {name}", daemon=True).start()

    def note(self, name, state, detail="", ok=False):
        with self.lock:
            last = time.time() if ok else self.checks.get(name, {}).get("last_ok", 0)
            self.checks[name] = dict(state=state, detail=detail, last_ok=last)

    def status(self):
        with self.lock:
            return {name: dict(check) for name, check in self.checks.items()}

    def remember(self, **values):
        with self.lock:
            self.memory.update(values)
            write_json(self.memory_path, self.memory)

    def run(self, name, step):
        """Repeat one check. Errors stay inside this pairing and back off."""
        failures, previous = 0, ""
        while not self.stop.is_set():
            before = self.status()[name]["last_ok"]
            try:
                delay = step()
                failures, previous = 0, ""
            except Stopped:
                return
            except Exception as exc:
                if self.stop.is_set():
                    return
                # A long wait that breaks after working for a while is a first failure.
                failures = 1 if self.status()[name]["last_ok"] > before else failures + 1
                denied = isinstance(exc, HTTPError) and exc.code in (401, 403)
                delay = RETRY_MAX if denied else min(RETRY_MAX, POLL * 2 ** min(failures - 1, 5))
                reason = explain(exc)
                self.note(name, "retrying", reason)
                if reason != previous:
                    print(f"{self.title} {name}: {reason.rstrip('.')}. Retrying.", file=sys.stderr, flush=True)
                previous = reason
            self.stop.wait(delay)

    def supervised(self):
        return producer_connection.held(self.project, self.harness, ".watch")

    # Review deliveries
    def delivery(self, job):
        """Show one delivery. A retry after a lost receipt does not show it twice."""
        if self.stop.is_set():
            raise Stopped
        shown = dict(self.memory.get("deliveries", []))
        if job["id"] not in shown:
            body = f"Review {job['review_id']} has an update" if job["review_id"] else "Connection test"
            shown[job["id"]] = show(self.title, body)
            self.remember(deliveries=list(shown.items())[-100:])
        return shown[job["id"]]

    def deliveries(self):
        if producer_connection.held(self.project, self.harness, ".listen"):
            self.note("deliveries", "skipped", "another listener is running")
            return POLL
        review_listener.tick(self.args)
        self.note("deliveries", "ok", ok=True)
        return POLL

    # Producer brief and personal inbox
    def inbox(self):
        def call(name, **args):
            if self.stop.is_set():
                raise Stopped
            result = self.remote(name, **args)
            if self.stop.is_set():
                raise Stopped
            self.note("inbox", "ok", ok=True)
            return result

        def check(brief):
            if self.supervised() or brief.get("supervised"):
                self.note("inbox", "skipped", "a supervisor is running", ok=True)
                return False

        def emit(brief):
            text = describe(brief["changes"])
            if text:
                show(self.title, text)
            else:
                print(f"{self.title}: work is available to pick up", flush=True)

        producer_watch.watch(call, emit, check=check, previous={as_key(k) for k in self.memory.get("seen", [])},
                             save=lambda keys: self.remember(seen=list(keys)))

    # Usage limits
    def quota(self):
        if self.supervised():
            self.note("quota", "skipped", "a supervisor is running")
            return POLL
        until = self.quotas.until(self.harness)
        if until and until != self.reported:
            self.remote("report_compute_pause", client=self.harness.lower(), reset_at=until)
            self.reported = until
            print(f"{self.title}: usage limit reached until {datetime.fromtimestamp(until):%a %H:%M}", flush=True)
        self.note("quota", "ok", f"limit reached until {datetime.fromtimestamp(until):%a %H:%M}" if until
                  else "no limit detected", ok=True)
        return POLL


class Watcher:
    def __init__(self):
        self.pairings, self.broken, self.skipped = {}, {}, set()
        # Games with their own listener. Polling the same queue would take its deliveries.
        self.skip = set(os.getenv("REVIEW_STUDIO_WATCHER_SKIP", "").replace(",", " ").split())
        self.quotas = Quotas()

    def scan(self):
        """Follow added, repaired and removed pairings without a restart."""
        found, broken, skipped = {}, {}, set()
        folder, computer = producer_connection.directory(), producer_connection.computer()
        for path in sorted(folder.glob(f"*.{computer}.*.json")):
            project, _, harness = path.name.removesuffix(".json").partition(f".{computer}.")
            if project in self.skip:
                skipped.add(f"{project} · {harness}")
                continue
            try:
                mark = hashlib.sha256(path.read_bytes()).hexdigest()
                saved = producer_connection.profile(project, harness)
                if not saved or not all(saved[k] for k in ("url", "key", "key_id")):
                    raise ValueError
                found[path.name] = mark, saved
            except FileNotFoundError:
                continue
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                broken[path.name] = "Unreadable pairing. Repair it in Game Setup."
        for name, reason in broken.items():
            if name not in self.broken:
                print(f"{name}: {reason}", file=sys.stderr, flush=True)
        self.broken, self.skipped = broken, skipped
        for name, (mark, pairing) in list(self.pairings.items()):
            if name not in found or found[name][0] != mark:
                pairing.stop.set()
                del self.pairings[name]
                print(f"{pairing.title}: stopped watching", flush=True)
        for name, (mark, saved) in found.items():
            if name not in self.pairings:
                pairing = Pairing(saved, self.quotas)
                self.pairings[name] = mark, pairing
                print(f"{pairing.title}: watching", flush=True)
                pairing.start()

    def snapshot(self):
        rows = {p.title: p.status() for _, p in self.pairings.values()}
        rows.update({name: {"pairing": dict(state="error", detail=reason, last_ok=0)}
                     for name, reason in self.broken.items()})
        rows.update({title: {"pairing": dict(state="skipped", detail="left out in the watcher's settings", last_ok=0)}
                     for title in self.skipped})
        return dict(updated=time.time(), pairings=rows)


def print_status():
    data = read_json(state_dir() / "status.json", {})
    age = time.time() - data.get("updated", 0)
    running = age < POLL * 4
    if not data:
        print("The watcher has not run on this computer.")
        return 1
    print("Running" if running else f"Not running. Last seen {datetime.fromtimestamp(data['updated']):%Y-%m-%d %H:%M}.")
    if not data["pairings"]:
        print("No pairings on this computer. Connect a CLI in Game Setup → Producers.")
    healthy = running
    for title, checks in data["pairings"].items():
        print(f"\n{title}")
        for name, check in checks.items():
            seen = f"last contact {datetime.fromtimestamp(check['last_ok']):%H:%M:%S}" if check["last_ok"] else ""
            print("  " + "  ".join(filter(None, (f"{name:<11}{check['state']:<12}", check["detail"], seen))))
            healthy &= check["state"] not in ("retrying", "error")
    return 0 if healthy else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--status", action="store_true", help="Show each pairing, its last contact and any error")
    if parser.parse_args().status:
        return print_status()
    os.umask(0o077)
    # Session credentials belong to one producer. Never send them for every pairing.
    os.environ.pop("REVIEW_STUDIO_SESSION", None)
    state_dir().mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = producer_connection.hold(state_dir() / "watcher.lock")
    if not lock:
        print("A watcher is already running on this computer.", file=sys.stderr)
        return 1
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    watcher = Watcher()
    while True:
        try:
            watcher.scan()
            write_json(state_dir() / "status.json", watcher.snapshot())
        except OSError as exc:
            print("Status update failed:", type(exc).__name__, file=sys.stderr, flush=True)
        time.sleep(POLL)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(0)
