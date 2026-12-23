"""Write ReviewStudio's live order status into the Git work-order headers.

Used when a game's status is owned by ReviewStudio (docs/status-ownership.md in
ReviewStudio). Git keeps a readable copy of the live fields; nobody edits them by
hand. `board.py --sync-status` runs this on the integration line and commits the
result as "Sync order status from ReviewStudio", and `board.py --audit` flags any
other commit that changed a live field.
"""
from __future__ import annotations

import json
import re
import subprocess
import urllib.request
from pathlib import Path

MARKER = "docs/studio/STATUS-OWNER.md"
COMMIT_SUBJECT = "Sync order status from ReviewStudio"
# Header label -> export key. Status is always written; the others only when ReviewStudio has a value.
LIVE_FIELDS = {"Status": "status", "Reviewer": "reviewer", "Revision": "revision", "Review": "review",
               "Review started": "review_started", "Gate activity": "gate_activity", "Blocked by": "blocked_by"}
MARKER_TEXT = """# Work-order status is owned by ReviewStudio

ReviewStudio records each order's live state: status, reviewer, revision, review round,
review start, gate activity and what blocks it. `board.py --sync-status` copies it into
the order headers on the integration line.

Do not edit Status, Reviewer, Revision, Review, Review started, Gate activity or Blocked by
by hand, and never change them on a worker branch. Record changes with the production
tools (`advance_work_order`, `record_worker_progress`), then run `board.py --sync-status`.
`board.py --audit` reports any other change to these lines.
"""


ARCHIVED = "<!-- reviewstudio: git-records-archived -->"


def archived(root: Path) -> bool:
    marker = root / MARKER
    return marker.is_file() and ARCHIVED in marker.read_text(encoding="utf-8").splitlines()


def owned(root: Path) -> bool:
    return (root / MARKER).is_file()


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True).stdout


def integration_branch(root: Path) -> str:
    try:
        return _git(root, "symbolic-ref", "--short", "refs/remotes/origin/HEAD").strip().split("/", 1)[1]
    except (subprocess.CalledProcessError, IndexError):
        return "main"


def fetch(game: str, hub: str = "") -> dict:
    from reviewstudio_mcp import _load_config
    url, key = _load_config(game)
    url = (hub or url).rstrip("/")
    if not url or not key:
        raise RuntimeError("ReviewStudio URL and API key are not configured")
    proj = re.sub(r"[^a-z0-9]+", "-", game.lower()).strip("-")
    req = urllib.request.Request(f"{url}/api/projects/{proj}/production/orders/export", headers={"X-API-Key": key})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _set_rows(text: str, values: dict[str, str], clear: set[str]) -> str:
    """Set or add header rows in the first table, before the first ## section."""
    head, sep, rest = text.partition("\n## ")
    lines = head.split("\n")
    seen = set()
    for i, line in enumerate(lines):
        m = re.match(r"^\|\s*([^|]+?)\s*\|(.*)\|\s*$", line)
        if not m:
            continue
        label = m.group(1)
        if label in values:
            lines[i] = f"| {label} | {values[label]} |"
            seen.add(label)
        elif label in clear:
            lines[i] = None
    lines = [x for x in lines if x is not None]
    missing = [k for k in values if k not in seen and values[k]]
    if missing:
        at = next((i for i, x in enumerate(lines) if re.match(r"^\|\s*Status\s*\|", x)), None)
        if at is None:   # no table: start one under the title
            title = next((i for i, x in enumerate(lines) if x.startswith("# ")), 0)
            lines[title + 1:title + 1] = ["", "| Field | Value |", "|---|---|"]
            at = title + 3
        lines[at + 1:at + 1] = [f"| {k} | {values[k]} |" for k in missing]
    return "\n".join(lines) + sep + rest


def apply(root: Path, export: dict, orders: list[dict]) -> list[str]:
    """Rewrite the live header fields. Returns the files changed."""
    by_wo = {o["wo"]: o for o in export.get("orders", [])}
    changed = []
    for o in orders:
        x = by_wo.get(o["id"])
        if not x:
            continue
        if x["stage"] == "done" and o.get("status_n") == "done":
            continue   # settled history: leave it as written
        values = {"Status": x["status"]}
        active = x["status"].split(" (")[0] in ("in progress", "in review", "waiting on user")
        for label, key in LIVE_FIELDS.items():
            if label == "Status" or not x.get(key):
                continue
            if label == "Gate activity" and not active:
                continue   # board.py ages only active orders by it; elsewhere it would churn
            values[label] = str(x[key])
        clear = {"Blocked by"} if x["stage"] != "blocked" else set()
        path = root / o["file"]
        text = path.read_text(encoding="utf-8")
        old = re.search(r"^\|\s*Status\s*\|\s*(.*?)\s*\|\s*$", text.split("\n## ", 1)[0], re.M)
        if old and "(" not in values["Status"] and old.group(1).split(" (")[0].strip("` *").lower() == values["Status"]:
            values["Status"] = old.group(1)   # same status: keep the producer's note in brackets
        new = _set_rows(text, values, clear)
        if new != text:
            path.write_text(new, encoding="utf-8")
            changed.append(o["file"])
    marker = root / MARKER
    if not marker.is_file() or marker.read_text(encoding="utf-8") != MARKER_TEXT:
        marker.write_text(MARKER_TEXT, encoding="utf-8")
        changed.append(MARKER)
    return changed


def commit(root: Path, files: list[str], export: dict) -> str:
    if not files:
        return ""
    _git(root, "add", "--", *files)
    msg = f"{COMMIT_SUBJECT}\n\nReviewStudio event cursor {export.get('cursor')}, {export.get('generated_at')}."
    _git(root, "commit", "-q", "-m", msg, "--", *files)
    return _git(root, "rev-parse", "--short", "HEAD").strip()


_LIVE_LINE = re.compile(r"^[+-]\|\s*(" + "|".join(re.escape(k) for k in LIVE_FIELDS) + r")\s*\|")


def hand_edits(root: Path, limit: int = 200) -> list[tuple[str, str]]:
    """Commits since the last sync that changed a live field of an existing order, merges included."""
    try:
        last = _git(root, "log", "-1", "--format=%H", f"--grep=^{COMMIT_SUBJECT}", "HEAD").strip()
        span = [f"{last}..HEAD"] if last else ["-n", str(limit), "HEAD"]
        log = _git(root, "log", "--no-merges", "--format=%H %s", *span, "--", "docs/studio/work-orders").splitlines()
    except subprocess.CalledProcessError:
        return []
    out = []
    for line in log:
        sha, _, subject = line.partition(" ")
        if subject.startswith(COMMIT_SUBJECT):
            continue
        diff = _git(root, "show", "-U0", "--diff-filter=M", "--format=", sha, "--", "docs/studio/work-orders")
        current, fields = "", {}
        for d in diff.splitlines():
            m = re.match(r"^\+\+\+ b/.*?(WO-\d+)", d)
            if m:
                current = m.group(1)
            elif current and _LIVE_LINE.match(d):
                fields.setdefault(current, set()).add(_LIVE_LINE.match(d).group(1))
        for wo, labels in fields.items():
            out.append((wo, f"commit {sha[:8]} ({subject[:60]}) edited {', '.join(sorted(labels))} by hand; "
                            "ReviewStudio owns status. Record the change with advance_work_order, then run "
                            "board.py --sync-status"))
    return out
