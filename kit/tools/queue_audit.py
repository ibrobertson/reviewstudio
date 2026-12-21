"""Read-only producer checks. No network, status changes, or approvals."""
from __future__ import annotations

import datetime as dt
import re
from pathlib import PurePosixPath
import subprocess
from pathlib import Path


def field(o, name):
    value = o.get(name, "").strip(" `")
    return "" if value.startswith("<") or value.lower() in {"none", "tbd", "-", "—"} else value


def review_id(s):
    return s.strip(" `").removeprefix("reviews/").strip("/")


def answered(root):
    """Match the exact round, including filed replies. Never infer from a WO alone."""
    result = set()
    inbox = root / "docs/studio/inbox"
    for folder in (inbox, inbox / "filed"):
        for f in folder.glob("answers_*.md"):
            text = f.read_text(encoding="utf-8")
            match = re.search(r"(?m)^answers:[ \t]*(\S+)", text)
            answers = re.findall(r"(?mi)^Answer:[ \t]*(.*)$", text)
            complete = re.search(r"(?mi)^decision: +(answered|approved|changes_requested) *$", text)
            if match and (complete or (answers and all(a.strip() for a in answers))):
                if not any(a.strip().upper().startswith("POW WOW") for a in answers):
                    result.add(review_id(match[1]))
    return result


def stamp(value):
    try:
        return dt.datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except (ValueError, OverflowError, OSError):
        return None


def age(root, o, fallback, now):
    # Use the gate clock, never a prose edit or file checkout timestamp.
    dates = [stamp(field(o, k)) for k in ("review started", "gate activity")]
    if any(t is not None and t <= now for t in dates):
        return (now - max(t for t in dates if t is not None and t <= now)) / 86400
    if o["status_n"] in ("in progress", "in review", "waiting on user"):
        try:
            output = subprocess.run(
                ["git", "-C", str(root), "log", "-1", "--format=%ct",
                 "-G", r"^\| (Status|Review|Revision|Gate activity) \|",
                 o.get("_source") or "HEAD", "--", o["file"]],
                capture_output=True, text=True, timeout=5).stdout.strip()
            if output.isdigit():
                return (now - int(output)) / 86400
        except (OSError, subprocess.TimeoutExpired):
            pass
    return fallback(root, o["file"])


def refs(value):
    return set(re.findall(r"\b[A-Z]+-\d+\b", value))


def issues(root, orders, backlog, now):
    """Return actionable discrepancies, not normal pending reviews or valid holds."""
    replies = answered(root)
    by_id = {o["id"]: o["status_n"] for o in orders}
    by_id.update({b["id"]: b["status"].split(" (")[0].strip().lower()
                  for b in backlog if b.get("id") and b.get("status")})
    links = {}
    rows = []
    for o in orders:
        ident, state = o["id"], o["status_n"]
        for bid in refs(o.get("backlog", "")):
            links.setdefault(bid, set()).add(state)
        def add(reason):
            rows.append((ident, reason))
        review = review_id(field(o, "review"))
        if state == "done" and o.get("_live"):
            add("The work branch is still unmerged. Return to integration review.")
        if state == "done" and ("suite" in o or "verified main" in o or field(o, "revision")):
            if field(o, "suite").upper() != "PASS":
                add("Record a passing suite on main before closing.")
            tested = field(o, "verified main")
            revision = field(o, "revision")
            if not revision or not re.fullmatch(r"[0-9a-fA-F]{7,40}", tested) or not revision_on(root, revision, tested):
                add("Show that the reviewed revision is included in the tested main commit.")
            if not tested or not all(revision_on(root, tested, branch) for branch in ("refs/heads/main", "refs/remotes/origin/main")):
                add("Verify the tested commit on main and fetched origin/main.")
        if state == "waiting on user":
            if not review:
                add("No review ID. Route the package to the editor before asking the director.")
            elif review in replies:
                add("Answer received. Apply it and route the next step to the owner.")
        if state == "in progress" and not field(o, "worker"):
            add("Confirm the live worker or return to ready. A branch alone is not a worker.")
        if state == "in review":
            missing = [k for k in ("reviewer", "revision", "gate", "review started") if not field(o, k)]
            if missing:
                add("Record " + ", ".join(missing) + ".")
            for key in ("review started", "gate activity"):
                if field(o, key) and (stamp(field(o, key)) is None or stamp(field(o, key)) > now):
                    add("Correct the " + key + " timestamp.")
            rev = field(o, "revision")
            if rev and o.get("_source") and not revision_on(root, rev, o["_source"]):
                add("The reviewed commit is absent from the work branch. Reconcile the revision.")
            if not o.get("reported"):
                add("Attach the current report before review.")
        if state in ("in progress", "in review") and o.get("_merged"):
            add("Local base contains the branch. Check the suite and ReviewStudio’s GitHub confirmation.")
        if o.get("_stale"):
            add("Merged branch status differs. Main retained. Reconcile the old checkout.")
        if state == "blocked":
            deps = refs(field(o, "blocked by") or o.get("status", ""))
            if not deps and not field(o, "blocked by") and "(" not in o.get("status", ""):
                add("Name the blocker and how to resume.")
            for dep in sorted(deps):
                if by_id.get(dep) == "done":
                    add(dep + " is done. Recheck this hold.")
        if state in ("in progress", "in review", "ready") and field(o, "editor").upper() == "READY":
            add("Editor cleared the package. Producer should publish this round now.")
        if state in ("in review", "in progress", "waiting on user") and o.get("_age", 0) >= 2:
            add("48 hours without gate activity. " + (
                "Check for replies and remind once." if state == "waiting on user"
                else "Assign a check, return the work or document a blocker."))
    for bid, state in by_id.items():
        if bid.startswith("WO-"):
            continue
        states = links.get(bid, set())
        if state == "in review" and "in review" not in states:
            rows.append((bid, "Backlog says in review without a linked review. Reconcile the owner and status."))
        elif state == "done" and "in review" in states:
            rows.append((bid, "Check the linked review before treating the backlog scope as complete."))
    for f in sorted((root / "docs/studio/inbox").glob("*.md")):
        if f.name.startswith(("answers_", "decisions_", "ticket_", "redline_")):
            rows.append((f.name, "Apply and file the incoming item before handoff."))
    return rows


def overlap(left, right):
    return any(a == b or a.startswith(b + "/") or b.startswith(a + "/") for a in left for b in right)


def paths(o):
    return {str(PurePosixPath(p.strip(" `").replace("\\", "/"))).casefold()
            for p in field(o, "paths").split(",") if p.strip(" `/")}


def dispatch(orders, backlog, limit):
    """Candidates only. Missing ownership is never interpreted as safe concurrency."""
    done = {o["id"] for o in orders if o["status_n"] == "done"}
    done.update(b["id"] for b in backlog if b.get("status", "").lower().startswith("done"))
    prerequisites = {b["id"]: refs(b.get("depends", "")) for b in backlog if b.get("id")}
    busy = set()
    lanes = set()
    for o in orders:
        if o["status_n"] in ("in progress", "in review", "waiting on user", "blocked"):
            busy.update(paths(o))
            if o["status_n"] == "in progress":
                lanes.add(field(o, "lane"))
    selected, deferred = [], []
    priority = lambda o: (int(o["priority"]) if field(o, "priority").isdigit() else 9999, o["id"])
    for o in sorted(orders, key=priority):
        if o["status_n"] != "ready":
            continue
        owned = paths(o)
        deps = refs(field(o, "depends"))
        for bid in refs(field(o, "backlog")):
            deps.update(prerequisites.get(bid, set()))
        deps -= done
        if deps:
            reason = "check " + ", ".join(sorted(deps))
        elif any(".." in p.split("/") or p in ("", ".") or p.startswith("/") or ":" in p or "*" in p for p in owned):
            reason = "use explicit repository paths"
        elif not owned:
            reason = "declare owned paths"
        elif overlap(owned, busy):
            reason = "shared path"
        elif field(o, "lane") and field(o, "lane") in lanes:
            reason = "shared resource lane"
        elif len(selected) >= limit:
            reason = "next slot"
        else:
            busy.update(owned)
            selected.append(o)
            lanes.add(field(o, "lane"))
            continue
        deferred.append((o["id"], reason))
    return selected, deferred


def after_event(root):
    """Warn after a successful external operation without changing its result."""
    if not (Path(root) / "docs/studio/work-orders").is_dir():
        return
    import sys
    try:
        r = subprocess.run([sys.executable, str(Path(__file__).with_name("board.py")),
                            "--root", str(root), "--audit"], stdout=sys.stderr, timeout=90)
        if r.returncode:
            print("Producer audit unavailable. Run board.py --audit.", file=sys.stderr)
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"Producer audit unavailable ({exc}). Run board.py --audit.", file=sys.stderr)


def revision_on(root, revision, ref):
    if not re.fullmatch(r"[0-9a-fA-F]{7,40}", revision):
        return False
    try:
        return subprocess.run(["git", "-C", str(root), "merge-base", "--is-ancestor", revision, ref],
                              capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def install_merge_check(root):
    """Local opt-in only. Never replace an existing hook or change core.hooksPath."""
    import shlex
    import sys
    cmd = ["git", "-C", str(root)]
    if subprocess.run(cmd + ["config", "--get", "core.hooksPath"], capture_output=True).returncode == 0:
        raise ValueError("Custom hooks configured. Add board.py --audit to the existing post-merge process.")
    folder = subprocess.check_output(cmd + ["rev-parse", "--path-format=absolute", "--git-common-dir"],
                                     text=True).strip()
    hook = Path(folder) / "hooks/post-merge"
    command = shlex.join([sys.executable, str(Path(__file__).resolve().with_name("board.py")), "--audit"])
    script = '#!/bin/sh\n# ReviewStudio read-only queue check\n' + command + ' >&2 || echo "Check producer audit" >&2\n'
    if hook.is_symlink() or (hook.exists() and hook.read_text() != script):
        raise ValueError("Existing post-merge hook preserved. Add board.py --audit there.")
    hook.parent.mkdir(exist_ok=True)
    if not hook.exists():
        with hook.open("x") as f:
            f.write(script)
    hook.chmod(0o755)
    return hook
