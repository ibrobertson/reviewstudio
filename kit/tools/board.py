#!/usr/bin/env python3
"""board.py: the legacy studio board for games with Git-managed work orders. See STUDIO.md.

    python <kit>/tools/board.py                 # print the board (run inside a game repo)
    python <kit>/tools/board.py --write         # also rewrite docs/studio/BOARD.md
    python <kit>/tools/board.py --next          # print the next free WO number
    python <kit>/tools/board.py --audit         # internal follow-ups, no edits
    python <kit>/tools/board.py --handoff       # nonzero until review findings are resolved
    python <kit>/tools/board.py --parallel 4    # nonoverlapping candidates for four free workers
    python <kit>/tools/board.py --check         # problems: missing fields, unknown status/owner, untriaged tickets
    python <kit>/tools/board.py --attention     # human decisions and separate producer follow-ups
    python <kit>/tools/board.py --html dir/roadmap.html  # roadmap.html and studio.js for the review site
                                                         # (send_review.py --board publishes them)
    python <kit>/tools/board.py --export-orders orders.json  # versioned export of every order, done included,
                                                         # for ReviewStudio production (send_review.py --import-orders)
    python <kit>/tools/board.py --sync-status --game G   # copy ReviewStudio-owned live status into headers, commit

A work order's header table (template: templates/docs/studio/work-orders/
WO-000-template.md) holds `| Status | ... |`, `| Owner | ... |`,
`| Backlog | ... |`, `| Milestone | ... |`, `| Gate | ... |`.
Backlogs are markdown tables in docs/studio/backlog/*.md with columns
id | item | pillar | size | depends | milestone | status.
Tickets the human files from the review site land in docs/studio/inbox/
(send_review.py --collect); the producer files each one as a backlog or
roadmap item and moves it to inbox/filed/ with a "Filed as" line.
Stdlib only.
"""
from __future__ import annotations

import argparse
import time
import order_evidence
import queue_audit as qa
import os
import re
import subprocess
import sys
from pathlib import Path

STATUSES = ["proposed", "ready", "in progress", "in review", "waiting on user", "blocked", "done"]
AGENTS = {"review-editor", "designer", "gameplay-engineer", "systems-engineer", "artist", "tech-artist",
          "art-director", "sound-designer", "qa", "code-reviewer", "producer"}


def repo_root() -> Path:
    try:
        out = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=True)
        return Path(out.stdout.strip())
    except Exception:
        return Path.cwd()


def rows(text: str) -> list[list[str]]:
    out = []
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("|") and s.endswith("|") and not re.match(r"^\|[\s:|-]+\|$", s):
            out.append([c.strip() for c in s.strip("|").split("|")])
    return out


def status_of(s: str) -> str:
    s = s.lower().strip("` *")
    for st in STATUSES:
        if s.startswith(st):
            return st
    return s or "?"


def order_context(text: str) -> dict:
    """Keep short excerpts from work-order sections intended for review."""
    text = re.sub(r"(?s)<!--.*?-->|(?m:^\s*`{3}.*?^\s*`{3})", "", text)
    parts = re.split(r"(?m)^##[ \t]+([^\n]+)\n", text)
    context = {}
    sections = {"goal": "goal", "objective": "goal", "scope": "goal", "description": "goal",
                "verdict": "report", "report": "report", "producer update": "report", "progress": "report",
                "user feedback": "feedback", "blocker": "blocker", "blocked by": "blocker",
                "decision needed": "blocker", "acceptance criteria": "criteria"}
    for heading, body in zip(["description", *parts[1::2]], parts[::2]):
        key = sections.get(heading.split(" (")[0].strip().lower())
        if not key:
            continue
        body = re.sub(r"(?m)^[ \t]*[|#].*$", "", body)
        body = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", body)
        value = " ".join(body.replace("`", "").replace("**", "").split())
        if value:
            context[key] = value if len(value) <= 700 else value[:700].rsplit(" ", 1)[0] + "…"
    return context


def read_orders(root: Path) -> list[dict]:
    order_evidence.clear_cache()
    orders = []
    for f in sorted((root / "docs/studio/work-orders").glob("WO-*.md")):
        if f.name.startswith("WO-000"):
            continue
        ev = order_evidence.evidence(root, f, f.read_text(encoding="utf-8"))
        text = ev["text"]
        m = re.search(r"^#[ \t]*(WO-\d+)[ \t]*[:–—·•|-]*(.*)$", text, re.M)
        wo = {"file": f.relative_to(root).as_posix(), "id": m.group(1) if m else f.stem[:6],
              "title": m.group(2).strip() if m else f.stem}
        for r in rows(text.split("\n## ", 1)[0]):
            if len(r) >= 2 and r[0]:
                wo[r[0].lower()] = r[1]
        wo["status_n"] = status_of(wo.get("status", ""))
        if wo["status_n"] != "done":
            wo["context"] = order_context(text)
        wo.update(reported=ev["reported"], _text=text, _merged=ev["merged"],
                  _stale=ev["stale"], _live=ev["live"], _errors=ev["report_errors"],
                  _source=ev["branch"] if not ev["merged"] and ev["branch"] else "HEAD")
        # A pinned isolated study is evidence only. Its old worker header must
        # never replace the producer's disposition on the integration line.
        study = qa.field(wo, "study ref")
        if re.fullmatch(r"refs/remotes/origin/study-\d+", study):
            wo["_source"] = study
            wo["_merged"] = False
        if wo["status_n"] in ("in review", "in progress", "waiting on user"):
            wo["_age"] = qa.age(root, wo, last_change, time.time())
        orders.append(wo)
    return orders


def read_backlog(root: Path) -> list[dict]:
    items = []
    for f in sorted((root / "docs/studio/backlog").glob("*.md")):
        if f.name.startswith("_"):
            continue
        head = None
        for r in rows(f.read_text(encoding="utf-8")):
            if r and r[0].lower() == "id":
                head = [h.lower() for h in r]
                continue
            if head and len(r) == len(head):
                d = dict(zip(head, r))
                d["dept"] = f.stem
                items.append(d)
    return items


STUCK_DAYS = 2


def last_change(root: Path, rel: str) -> float:
    """Days since the file last changed (git commit, or mtime if newer/uncommitted)."""
    import time
    p = root / rel
    t = p.stat().st_mtime if p.exists() else time.time()
    try:
        out = subprocess.run(["git", "-C", str(root), "log", "-1", "--format=%ct", "--", rel],
                             capture_output=True, text=True).stdout.strip()
        if out:
            t = max(t, float(out)) if p.exists() and subprocess.run(
                ["git", "-C", str(root), "diff", "--quiet", "--", rel]).returncode else float(out)
    except Exception:
        pass
    return (time.time() - t) / 86400


def read_answers(root: Path) -> list[dict]:
    """The human's answers waiting in docs/studio/inbox/ (from the review
    site's answer box): answers_<review>.md and decisions_<stamp>.md. Each
    section is {"file", "review" or "", "head", "answer", "pow_wow"}."""
    out = []
    d = root / "docs/studio/inbox"
    for f in sorted(list(d.glob("answers_*.md")) + list(d.glob("decisions_*.md"))):
        text = f.read_text(encoding="utf-8")
        fm = text.split("\n---\n", 1)[0]
        review = (re.search(r"(?m)^answers:\s*(\S+)", fm) or [None, ""])[1]
        for m in re.finditer(r"(?ms)^## (.+?)\n(.*?)(?=^## |\Z)", text):
            head, body = m.group(1).strip(), m.group(2)
            ans = (re.search(r"(?m)^Answer:\s*(.*)$", body) or [None, ""])[1].strip()
            out.append({"file": f.name, "review": review, "head": head, "answer": ans,
                        "pow_wow": ans.upper().startswith("POW WOW")})
    return out


HUB_ANSWERED: set[str] = set()   # rounds answered in ReviewStudio (filled by load_hub_answers)


def load_hub_answers(game: str, hub: str = "") -> str:
    """Learn which review rounds already have the director's answer in ReviewStudio.

    Answers collected through MCP leave no file in docs/studio/inbox, so without this the
    board would send answered questions back to the director. Returns a note when the
    studio cannot be reached; the board then works from the repository alone."""
    import json
    import urllib.request
    try:
        from reviewstudio_mcp import _load_config
        url, key = _load_config(game)
    except Exception:
        url, key = "", ""
    url = (hub or url).rstrip("/")
    if not url or not key or not game:
        return ""
    proj = re.sub(r"[^a-z0-9]+", "-", game.lower()).strip("-")
    try:
        req = urllib.request.Request(f"{url}/api/projects/{proj}/production", headers={"X-API-Key": key})
        with urllib.request.urlopen(req, timeout=10) as resp:
            snap = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        return f"ReviewStudio not reachable ({type(exc).__name__}); answers collected there are not reflected"
    for o in snap.get("orders", []):
        for r in o.get("review", {}).get("live", []):
            if r.get("status") not in ("needs_review", "superseded"):
                HUB_ANSWERED.add(r["id"])
        for f in o.get("pending_replies", []):
            HUB_ANSWERED.add(f["review_id"])
    return ""


def attention(root: Path, orders: list[dict]) -> list[dict]:
    """What the producer must put in front of the human, most urgent first.
    Items the human has answered (inbox) drop out; questions they ticked
    Pow Wow come first, as topics to talk through with the producer."""
    out = []
    answers = read_answers(root)
    answered_reviews = qa.answered(root) | {qa.review_id(a["review"]) for a in answers if a["pow_wow"]}
    answered_heads = {a["head"].split(":", 1)[0].strip().lower() for a in answers if not a["review"]}   # "proposal WO-009"
    for a in answers:
        pid = a["review"] or a["head"].split(":", 1)[0].split(" ", 1)[-1]
        if a["pow_wow"] and f"pow wow {pid}".lower() not in answered_heads:   # a reply on the Reviews home clears it
            out.append({"kind": "pow wow", "id": pid,
                        "title": re.sub(r"^\d+\.\s*", "", a["head"])[:140],
                        "why": "you asked to talk this through: say \"pow wow\"", "review": a["review"]})
    for o in orders:
        text = o.get("_text") or (root / o["file"]).read_text(encoding="utf-8")
        age = o.get("_age")
        if age is None and o["status_n"] in ("in review", "in progress", "waiting on user"):
            age = last_change(root, o["file"])
        st = o["status_n"]
        review = o.get("review", "").strip("` ")
        # A published round owns its questions. A reply to an earlier round
        # or standalone decision on the same order must not hide this one.
        if (st == "waiting on user" and qa.field(o, "review") and qa.review_id(review) not in answered_reviews
                and qa.review_id(review) in HUB_ANSWERED):
            out.append({"kind": "stuck", "id": o["id"], "title": o["title"],
                        "why": "answered in ReviewStudio: apply the answer to the order", "review": review})
        elif st == "waiting on user" and qa.field(o, "review") and qa.review_id(review) not in answered_reviews:
            out.append({"kind": "review", "id": o["id"], "title": o["title"],
                        "why": "open the review " + review + (f" (waiting {age:.0f} days)" if age >= 1 else ""),
                        "review": review})
        if st == "blocked":
            out.append({"kind": "stuck", "id": o["id"], "title": o["title"],
                        "why": "blocked: " + (o.get("status", "").split("(", 1)[-1].rstrip(")") or "see the work order"), "review": review})
        elif st in ("in progress", "in review") and age >= STUCK_DAYS:
            out.append({"kind": "stuck", "id": o["id"], "title": o["title"],
                        "why": f"{st} without a gate update for {age:.0f} days", "review": review})
        gates = re.findall(r"(?im)^(?:#+\s*)?gate\b.*\b(PASS|FAIL)", text)
        last_pass = max((k for k, g in enumerate(gates) if g.upper() == "PASS"), default=-1)
        fails = sum(1 for g in gates[last_pass + 1:] if g.upper() == "FAIL")   # only fails since the last pass
        if fails >= 2 and st != "done":
            out.append({"kind": "stuck", "id": o["id"], "title": o["title"],
                        "why": f"failed its gate {fails} times: producer to investigate", "review": review})
        for m in re.finditer(r"(?im)^Toolkit proposal:(?![ \t]*none\b)[ \t]*(.*)$", text):
            title = m.group(1).strip() or next((re.sub(r"^[-*\s]*(\*\*)?What:(\*\*)?\s*", "", l).strip()
                                                for l in text[m.end():].splitlines() if l.strip()), "")
            if f"proposal {o['id']}".lower() in answered_heads:
                continue
            if not re.search(r"(?im)^Toolkit decision:", text[m.end():]):
                out.append({"kind": "proposal", "id": o["id"], "title": title[:120],
                            "why": "toolkit proposal: approve or decline", "review": ""})
    order = {"pow wow": 0, "review": 1, "decision": 2, "stuck": 3, "proposal": 4}
    return sorted(out, key=lambda a: order[a["kind"]])


def read_tickets(root: Path, filed: bool = False) -> list[dict]:
    d = root / "docs/studio/inbox" / ("filed" if filed else "")
    out = []
    for f in sorted(d.glob("ticket_*.md")):
        text = f.read_text(encoding="utf-8")
        fm, _, body = text.partition("\n---\n")
        tk = {"file": f.name, "body": body.strip()}
        for line in fm.splitlines():
            k, _, v = line.partition(":")
            if v:
                tk[k.strip()] = v.strip()
        m = re.search(r"Filed as:?\s*(.+)", text)
        tk["filed_as"] = m.group(1).strip() if m else ""
        out.append(tk)
    return out


def render(orders: list[dict], backlog: list[dict]) -> str:
    out = ["# Studio board", "",
           "Generated by `python <kit>/tools/board.py --write` from the work orders; edit those, not this.", ""]
    need = attention(ROOT, orders)
    for label, producer in [("Needs you", False), ("Producer follow-ups", True)]:
        group = [a for a in need if (a["kind"] == "stuck") == producer]
        if group:
            out += [f"## {label} ({len(group)})", ""] + [f"- **{a['kind']}** {a['id']} {a['title']}: {a['why']}" for a in group] + [""]
    inbox = read_tickets(ROOT)
    if inbox:
        out += [f"## Inbox: {len(inbox)} tickets to file", "", "| ticket | title | type | area | priority |", "|---|---|---|---|---|"]
        out += [f"| {t.get('ticket', '')} | {t.get('title', '')} | {t.get('type', '')} | {t.get('area', '')} | {t.get('priority', '')} |" for t in inbox]
        out.append("")
    for st in STATUSES:
        group = [o for o in orders if o["status_n"] == st]
        if not group or st == "done":
            continue
        out += [f"## {st.capitalize()}", "", "| WO | title | owner | backlog | milestone | gate |", "|---|---|---|---|---|---|"]
        for o in group:
            gate = o.get("gate", "")
            if st == "in review" and qa.field(o, "reviewer"):
                gate = f"{o['reviewer']} · {o.get('revision', '')} · {gate}"
            out.append(f"| [{o['id']}](work-orders/{Path(o['file']).name}) | {o['title']} | "
                       f"{o.get('owner', '')} | {o.get('backlog', '')} | {o.get('milestone', '')} | {gate} |")
        out.append("")
    done = [o for o in orders if o["status_n"] == "done"]
    out += [f"## Done ({len(done)})", ""] + [f"- {o['id']} {o['title']} ({o.get('owner', '')})" for o in done[-15:]] + [""]
    if backlog:
        out += ["## Backlog by department", "", "| department | open | M1 open | done |", "|---|---|---|---|"]
        for dept in sorted({b["dept"] for b in backlog}):
            items = [b for b in backlog if b["dept"] == dept]
            open_ = [b for b in items if status_of(b.get("status", "")) != "done"]
            m1 = [b for b in open_ if b.get("milestone", "").upper().startswith("M1")]
            out.append(f"| {dept} | {len(open_)} | {len(m1)} | {len(items) - len(open_)} |")
        out.append("")
    return "\n".join(out)


def check(orders: list[dict], backlog: list[dict]) -> list[str]:
    probs = []
    ids = {b.get("id") for b in backlog}
    for o in orders:
        for k in ("status", "owner", "gate"):
            if not o.get(k):
                probs.append(f"{o['id']}: no {k}")
        if o["status_n"] not in STATUSES:
            probs.append(f"{o['id']}: unknown status '{o.get('status')}'")
        if o.get("owner") and o["owner"].strip("` ") not in AGENTS:
            probs.append(f"{o['id']}: unknown owner '{o['owner']}'")
        for bid in re.findall(r"[A-Z]+-\d+", o.get("backlog", "")):
            if bid not in ids:
                probs.append(f"{o['id']}: backlog item {bid} not found")
        for error in o.get("_errors", []):
            probs.append(f"{o['id']}: {error}")
        if o["status_n"] in ("in review", "done") and not o["reported"]:
            probs.append(f"{o['id']}: status {o['status_n']} but no verified report")
    for tk in read_tickets(ROOT):
        probs.append(f"ticket {tk.get('ticket', tk['file'])} not filed yet ({tk.get('title', '')})")
    for f in sorted({a["file"] for a in read_answers(ROOT)}):
        probs.append(f"answers {f} not applied yet (apply them, then move the file to inbox/filed/)")
    seen = set()
    for b in backlog:
        if b.get("id") in seen:
            probs.append(f"backlog id {b.get('id')} used twice")
        seen.add(b.get("id"))
    return probs


ROOT = Path(".")


def md_html(md: str) -> str:
    """Just enough Markdown for the studio docs: headings, tables, lists, paragraphs, code, bold."""
    import html as H
    def inline(s: str) -> str:
        s = H.escape(s)
        s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
        s = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", s)
        return re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1", s)
    out, para, table, lst = [], [], [], []
    def flush():
        if para:
            out.append("<p>" + inline(" ".join(para)) + "</p>"); para.clear()
        if lst:
            out.append("<ul>" + "".join(f"<li>{inline(x)}</li>" for x in lst) + "</ul>"); lst.clear()
        if table:
            rs = rows("\n".join(table)); table.clear()
            if rs:
                out.append("<table><tr>" + "".join(f"<th>{inline(c)}</th>" for c in rs[0]) + "</tr>"
                           + "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in rs[1:]) + "</table>")
    for line in md.splitlines():
        s = line.rstrip()
        if s.startswith("|"):
            if para or lst: flush()
            table.append(s); continue
        if table: flush()
        m = re.match(r"^(#{1,4})\s+(.*)", s)
        if m:
            flush(); n = len(m.group(1)) + 1
            hid = re.sub(r"[^a-z0-9]+", "-", re.sub(r"\(.*?\)|:.*", "", m.group(2)).lower()).strip("-")
            out.append(f'<h{n} id="{hid}">{inline(m.group(2))}</h{n}>'); continue
        m = re.match(r"^\s*(?:[-*]|\d+\.)\s+(?:\[[ x]\]\s*)?(.*)", s)
        if m:
            if para: flush()
            lst.append(m.group(1)); continue
        if not s.strip():
            flush(); continue
        if lst and line.startswith("  "):
            lst[-1] += " " + s.strip(); continue
        para.append(s.strip())
    flush()
    return "\n".join(out)


DEPT_FILE = Path(__file__).resolve().parent.parent / "review-site/departments.json"


def departments() -> list[dict]:
    import json
    return json.loads(DEPT_FILE.read_text(encoding="utf-8"))


def current_milestone(root: Path) -> str:
    road = root / "docs/studio/ROADMAP.md"
    if road.exists():
        for r in rows(road.read_text(encoding="utf-8")):
            if len(r) > 1 and re.match(r"M\d+$", r[0]) and any("current" in c.lower() for c in r[1:]):
                return r[0]
    return "M1"


def studio_data(root: Path, orders: list[dict], backlog: list[dict]) -> dict:
    """Everything the review site shows that comes from the repo (studio.js)."""
    import datetime as dt
    ms = current_milestone(root)
    owner_dept = {ag: d["id"] for d in departments() for ag in d.get("agents", [])}
    need = attention(root, orders)
    stuck_ids = {row["id"] for row in need if row["kind"] == "stuck"}
    depts = {}
    names = [d["id"] for d in departments()] + sorted({b["dept"] for b in backlog} - {d["id"] for d in departments()})
    for dep in names:
        items = [b for b in backlog if b["dept"] == dep]
        f = root / "docs/studio/backlog" / f"{dep}.md"
        st = [status_of(b.get("status", "")) for b in items]
        opn = [b for b, s in zip(items, st) if s != "done"]
        mine = [o for o in orders if owner_dept.get(o.get("owner", "").strip("` ")) == dep
                or any(bid.split("-")[0] == {"engineering": "ENG", "systems": "SYS", "design": "DES", "art": "ART",
                       "tech-art": "TA", "audio": "AUD", "qa": "QA", "pipeline": "PIPE", "release": "REL"}.get(dep)
                       for bid in re.findall(r"[A-Z]+-\d+", o.get("backlog", "")))]
        if not items and not mine and not f.exists():
            continue
        depts[dep] = {
            "total": len(items), "open": len(opn), "done": st.count("done"),
            "cur_open": len([b for b in opn if b.get("milestone", "").strip().upper().startswith(ms)]),
            "in_progress": len([s for s in st if s in ("in progress", "in review")]),
            "waiting": len([o for o in mine if o["status_n"] == "waiting on user"]),
            "by_milestone": {m: len([b for b in opn if b.get("milestone", "").strip().upper().startswith(m)])
                             for m in sorted({b.get("milestone", "").strip().upper()[:2] for b in opn if b.get("milestone")})},
            "orders": [{"id": o["id"], "title": o["title"], "status": o["status_n"], "owner": o.get("owner", ""),
                        "context": o.get("context", {}) if o["id"] in stuck_ids else {}, "gate": o.get("gate", ""),
                        "reviewer": o.get("reviewer", ""), "revision": o.get("revision", ""),
                        "review": o.get("review", "").strip("` ")}
                       for o in mine if o["status_n"] != "done"],
            "backlog_html": md_html("\n".join(l for l in f.read_text(encoding="utf-8").splitlines() if l.startswith("|")))
                            if f.exists() else "",
        }
    # A board status is not a human approval. In particular, never clear a
    # changes_requested round or a shared review by moving a WO to ready.
    resolved_reviews = []
    return {"milestone": ms, "updated": dt.datetime.now().strftime("%Y-%m-%d %H:%M"), "depts": depts,
            "resolved_reviews": resolved_reviews,
            "attention": [{k: x[k] for k in ("kind", "id", "title", "why", "review", "options", "proposal") if k in x}
                          for x in need if x["kind"] != "stuck"]}


ORDERS_FORMAT = "reviewstudio.work-orders"
ORDERS_VERSION = 1


def export_orders(root: Path, orders: list[dict], backlog: list[dict]) -> dict:
    """Every work order, done included, in the versioned format ReviewStudio imports.

    Git stays authoritative for the order itself. The source commit and time let
    ReviewStudio refuse a stale export instead of overwriting newer answers."""
    import datetime as dt
    import hashlib
    import json

    def git(*args: str) -> str:
        try:
            return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True,
                                  timeout=10).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return ""

    commit = git("rev-parse", "HEAD")
    dirty = bool(git("status", "--porcelain", "--", "docs/studio/work-orders"))
    committed = git("show", "-s", "--format=%cI", "HEAD") if commit else ""
    if dirty or not committed:   # uncommitted edits are newer than HEAD
        committed = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
    else:
        committed = dt.datetime.fromisoformat(committed).astimezone(dt.timezone.utc).isoformat()
    owner_dept = {ag: d["id"] for d in departments() for ag in d.get("agents", [])}
    findings: dict[str, list[str]] = {}
    for ident, reason in qa.issues(root, orders, backlog, time.time()):
        findings.setdefault(ident, []).append(reason)
    out = []
    for o in orders:
        owner = qa.field(o, "owner")
        out.append({
            "id": o["id"], "title": o["title"], "file": o["file"], "status": o.get("status", "").strip(" `"),
            "owner": owner, "dept": owner_dept.get(owner, ""), "milestone": qa.field(o, "milestone"),
            "gate": qa.field(o, "gate"), "reviewer": qa.field(o, "reviewer"), "revision": qa.field(o, "revision"),
            "review": qa.field(o, "review"), "review_started": qa.field(o, "review started"),
            "gate_activity": qa.field(o, "gate activity"), "depends": qa.field(o, "depends"),
            "backlog": qa.field(o, "backlog"),
            "branch": o["_source"] if o.get("_source") not in (None, "", "HEAD") else "",
            "merged": bool(o.get("_merged")), "live": bool(o.get("_live")), "stale": bool(o.get("_stale")),
            "reported": bool(o.get("reported")), "findings": findings.get(o["id"], [])[:30],
        })
    source = {"commit": commit, "committed_at": committed, "dirty": dirty,
              "branch": git("rev-parse", "--abbrev-ref", "HEAD")}
    digest = hashlib.sha256(json.dumps([source, out], sort_keys=True).encode()).hexdigest()[:32]
    return {"format": ORDERS_FORMAT, "version": ORDERS_VERSION, "source": source, "orders": out,
            "idempotency_key": f"orders-{digest}"}


def shell(game: str, title: str, cls: str, body: str) -> str:
    import html as H
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>{H.escape(game)}: {H.escape(title)}</title>
<link rel="stylesheet" href="_site/site.css">
<style>
.rv-board, .rv-roadmap {{ max-width: 84rem; }} .rv-board h2, .rv-roadmap h2 {{ font-size: 1.15rem; margin-top: 1.5rem; }}
.rv-board table, .rv-roadmap table {{ border-collapse: collapse; background: #fff; margin: .5rem 0; font-size: 14px; }}
.rv-board td, .rv-board th, .rv-roadmap td, .rv-roadmap th {{ border: 1px solid #ddd3c4; padding: 3px 8px; text-align: left; vertical-align: top; }}
.rv-board th, .rv-roadmap th {{ background: #efe8dc; }} .rv-roadmap td.n {{ text-align: right; }}
.rv-roadmap .sumt a {{ color: inherit; }}
</style></head><body class="{cls}">
<div id="rvnav"></div>
<h1>{H.escape(game)}: {H.escape(title)}</h1>
{body}
<script src="reviews.js"></script>
<script>
function openHash() {{ const d = document.getElementById(location.hash.slice(1));
  if (d && d.tagName === 'DETAILS') d.open = true; if (d) d.scrollIntoView(); }}
window.addEventListener('hashchange', openHash); openHash();
</script>
</body></html>
"""


def in_flight_html(root: Path, orders: list[dict]) -> str:
    """Work orders (by status) and the human's filed tickets, for the roadmap page."""
    import html as H
    body = render(orders, []).split("\n", 3)[-1]
    body = re.sub(r"(?s)## Needs you.*?(?=\n## |\Z)", "", body)
    body = re.sub(r"(?s)## Backlog by department.*?(?=\n## |\Z)", "", body)
    out = '<h2 id="work-orders">In progress: work orders</h2>' + (md_html(body) if orders and body.strip() else "<p>None yet.</p>")
    filed = read_tickets(root, filed=True)
    waiting = read_tickets(root)
    out += "<h2 id='tickets'>Your tickets</h2>"
    if waiting:
        out += f"<p>{len(waiting)} waiting to be filed by the producer.</p>"
    out += ("<table><tr><th>ticket</th><th>title</th><th>filed as</th></tr>" + "".join(
        f"<tr><td>{H.escape(t.get('ticket', ''))}</td><td>{H.escape(t.get('title', ''))}</td><td>{H.escape(t['filed_as'])}</td></tr>"
        for t in filed[-30:]) + "</table>" if filed else "<p>None filed yet: use <b>+ Ticket</b> on any page.</p>")
    return out


def roadmap_html(root: Path, game: str, data: dict, orders: list[dict]) -> str:
    import html as H
    ms = data["milestone"]
    allms = sorted({m for d in data["depts"].values() for m in d["by_milestone"]})
    names = {d["id"]: d["name"] for d in departments()}
    head = "<tr><th>department</th><th>open</th>" + "".join(f"<th>{m} open</th>" for m in allms) + "<th>in progress</th><th>waiting on you</th><th>done</th><th>total</th></tr>"
    body, tot = [], {"open": 0, "in_progress": 0, "waiting": 0, "done": 0, "total": 0, **{m: 0 for m in allms}}
    for dep, x in data["depts"].items():
        for k in ("open", "in_progress", "waiting", "done", "total"):
            tot[k] += x[k]
        for m in allms:
            tot[m] += x["by_milestone"].get(m, 0)
        body.append(f'<tr><td><a href="dept-{H.escape(dep)}.html">{H.escape(names.get(dep, dep))}</a></td><td class="n">{x["open"]}</td>'
                    + "".join(f'<td class="n">{x["by_milestone"].get(m, 0) or ""}</td>' for m in allms)
                    + f'<td class="n">{x["in_progress"] or ""}</td><td class="n">{x["waiting"] or ""}</td><td class="n">{x["done"]}</td><td class="n">{x["total"]}</td></tr>')
    body.append("<tr><th>all</th>" + "".join(f'<th class="n">{tot[k]}</th>' for k in ["open", *allms, "in_progress", "waiting", "done", "total"]) + "</tr>")
    road = root / "docs/studio/ROADMAP.md"
    text = md_html(road.read_text(encoding="utf-8")) if road.exists() else "<p>No ROADMAP.md yet.</p>"
    text = re.sub(r"^<h2[^>]*>Roadmap[^<]*</h2>", "", text)
    return shell(game, "roadmap", "rv-overview rv-roadmap",
                 f"<p>Current milestone: <b>{H.escape(ms)}</b>. Numbers as of {H.escape(data['updated'])}.</p>"
                 f'<h2 id="summary">Backlog summary</h2><table class="sumt">{head}{"".join(body)}</table>'
                 + in_flight_html(root, orders)
                 + f'<h2 id="plan">The plan</h2>{text}')


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--root", help="game repo (default: git root of cwd)")
    p.add_argument("--write", action="store_true")
    p.add_argument("--force", action="store_true", help="allow --write on non-main branches in team repos; "
                   "let --sync-status overwrite unrecorded hand edits")
    p.add_argument("--next", action="store_true")
    p.add_argument("--hub", default="", help="optional ReviewStudio URL for server-minted --next WO numbers")
    p.add_argument("--install-merge-check", action="store_true", help="install a local read-only post-merge audit")
    p.add_argument("--audit", action="store_true", help="read-only producer warnings")
    p.add_argument("--handoff", action="store_true", help="require actionable reviews and valid board records")
    p.add_argument("--parallel", type=int, metavar="SLOTS", help="list path-disjoint ready candidates")
    p.add_argument("--check", action="store_true")
    p.add_argument("--attention", action="store_true")
    p.add_argument("--html", help="write the board as an HTML page here")
    p.add_argument("--game", help="title for --html or hub --next (default: repo folder name)")
    p.add_argument("--export-orders", metavar="FILE",
                   help="write every work order (done included) as versioned JSON for ReviewStudio; - for stdout")
    p.add_argument("--sync-status", action="store_true",
                   help="copy ReviewStudio's live order status into the headers on the integration line and commit")
    a = p.parse_args()
    global ROOT
    root = ROOT = Path(a.root) if a.root else repo_root()
    if not (root / "docs/studio").is_dir():
        print(f"no docs/studio in {root} (apply the kit first)", file=sys.stderr)
        return 2
    # Explicit, offline cutover marker. A post-merge hook may run without a producer key.
    import status_sync
    if status_sync.archived(root):
        message = "Git studio records are archived. Use ReviewStudio get_producer_brief and get_roadmap."
        if a.audit and not any((a.write, a.next, a.handoff, a.parallel is not None, a.check, a.attention,
                                a.html, a.export_orders, a.sync_status, a.install_merge_check)):
            print(message, file=sys.stderr)
            return 0
        p.error(message)
    if a.install_merge_check:
        try:
            print(qa.install_merge_check(root))
            return 0
        except (OSError, ValueError, subprocess.CalledProcessError) as exc:
            p.error(str(exc))
    orders, backlog = read_orders(root), read_backlog(root)
    if (a.attention or a.html or a.handoff) and a.game:
        note = load_hub_answers(a.game, a.hub)
        if note:
            print(f"note: {note}", file=sys.stderr)
    if a.next:
        from reviewstudio_mcp import _load_config
        hub_url = (a.hub or _load_config(a.game or "")[0]).strip()
        if hub_url and not a.game:
            p.error("Provide --game for server work-order numbering")
        if hub_url and a.game:
            sr = Path(__file__).with_name("send_review.py")
            if sr.is_file():
                r = subprocess.run([sys.executable, str(sr), "--game", a.game, "--hub", hub_url, "--next-wo"])
                return r.returncode
            p.error("Missing send_review.py for server work-order numbering")
        n = max([int(re.sub(r"\D", "", o["id"]) or 0) for o in orders] + [0]) + 1
        print(f"WO-{n:03d}")
        return 0
    if a.sync_status:
        if not a.game:
            p.error("Provide --game for --sync-status")
        branch = subprocess.run(["git", "-C", str(root), "rev-parse", "--abbrev-ref", "HEAD"],
                                capture_output=True, text=True).stdout.strip()
        line = status_sync.integration_branch(root)
        if branch != line:
            p.error(f"--sync-status runs on the integration line ({line}), not {branch or 'a detached HEAD'}")
        try:
            export = status_sync.fetch(a.game, a.hub)
        except Exception as exc:
            print(f"ReviewStudio not reachable ({exc}); status not synced", file=sys.stderr)
            return 1
        if export.get("status_owner") != "reviewstudio":
            print("ReviewStudio does not own this game's status yet; Git headers stay as they are.", file=sys.stderr)
            return 1
        edits = status_sync.hand_edits(root) if status_sync.owned(root) else []
        for wo, why in edits:
            print(f"HAND-EDIT {wo} — {why}", file=sys.stderr)
        if edits and not a.force:
            print("Not synced: record these changes in ReviewStudio first, or pass --force to overwrite them.",
                  file=sys.stderr)
            return 1
        changed = status_sync.apply(root, export, orders)
        sha = status_sync.commit(root, changed, export)
        print(f"SYNC: {len(changed)} file(s) updated" + (f" in {sha}" if sha else "; Git already matches ReviewStudio"))
        return 0
    if a.export_orders:
        import json
        data = json.dumps(export_orders(root, orders, backlog), indent=1)
        if a.export_orders == "-":
            print(data)
        else:
            Path(a.export_orders).write_text(data + "\n", encoding="utf-8")
            print(f"wrote {a.export_orders} ({len(orders)} work orders)", file=sys.stderr)
        return 0
    if a.parallel is not None:
        if a.parallel < 0:
            p.error("SLOTS must be nonnegative")
        selected, held = qa.dispatch(orders, backlog, a.parallel)
        for o in selected:
            print(f"CANDIDATE {o['id']} {o['owner']} {o['title']} — {o['paths']}")
        for ident, reason in held:
            print(f"DEFER {ident} — {reason}")
        print(f"{len(selected)} candidate(s). Confirm claims, shared rules, live workers and resource lanes before dispatch.")
        return 0
    if a.audit or a.handoff or a.write or a.html or a.attention:
        findings = qa.issues(root, orders, backlog, time.time())
        if status_sync.owned(root):
            findings += status_sync.hand_edits(root)
        for ident, reason in findings:
            print(f"PRODUCER {ident} — {reason}", file=sys.stderr)
        if a.audit or a.handoff:
            print(f"QUEUE: {len(findings)} action(s), {sum(o['status_n']=='in review' for o in orders)} in review")
        if a.audit and not (a.handoff or a.check or a.write or a.html or a.attention):
            return 0
    if a.check or a.handoff:
        probs = check(orders, backlog)
        for pr in probs:
            print("BOARD:", pr)
        print(f"BOARD-CHECK: {'PASS' if not probs else 'FAIL'} ({len(orders)} work orders, {len(backlog)} backlog items, {len(probs)} problems)")
        failed = bool(probs or (a.handoff and findings))
        if a.handoff:
            print("HANDOFF: FAIL" if failed else "HANDOFF: PASS")
        return int(failed)
    if a.attention:
        need = attention(root, orders)
        for x in need:
            label = "PRODUCER" if x["kind"] == "stuck" else "NEEDS-YOU"
            print(f"{label}: {x['kind']} {x['id']} {x['title']}: {x['why']}")
        alerts = sum(x["kind"] == "stuck" for x in need)
        print(f"ATTENTION: {len(need) - alerts} item(s) for the human, {alerts} producer follow-up(s)")
        return 0
    if a.html:
        import json
        out = Path(a.html)
        out.parent.mkdir(parents=True, exist_ok=True)
        game = a.game or root.name
        data = studio_data(root, orders, backlog)
        out.write_text(roadmap_html(root, game, data, orders), encoding="utf-8")
        out.with_name("studio.js").write_text("window.STUDIO = " + json.dumps(data) + ";\n", encoding="utf-8")
        print(f"wrote {out}, studio.js", file=sys.stderr)
        return 0
    text = render(orders, backlog)
    print(text)
    if a.write:
        branch = ""
        try:
            branch = subprocess.run(
                ["git", "-C", str(root), "rev-parse", "--abbrev-ref", "HEAD"],
                capture_output=True, text=True, check=True,
            ).stdout.strip()
        except Exception:
            pass
        if branch and branch not in ("main", "master", "HEAD") and not a.force:
            print(
                f"note: on branch '{branch}' — in team repos, avoid committing docs/studio/BOARD.md on feature branches "
                "(regenerate on main after merge, or pass --force)",
                file=sys.stderr,
            )
        (root / "docs/studio/BOARD.md").write_text(text + "\n", encoding="utf-8")
        print(f"wrote docs/studio/BOARD.md", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
