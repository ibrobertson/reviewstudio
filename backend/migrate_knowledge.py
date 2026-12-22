"""Offline, one-time import from a pinned, reviewed Git tree. Never called from a request."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import time

import order_pilot
import production
import rehearse_orders as trial
import roadmap
import team


def digest(body):
    return hashlib.sha256(body.encode()).hexdigest()


def manifest(c, game):
    return [dict(r) for r in c.execute("""SELECT p.wo,p.title,p.stage,p.dept,p.version,p.source_commit,p.git_json
        FROM production_orders p LEFT JOIN native_work_orders USING(project_slug,wo)
        WHERE p.project_slug=? AND document_id IS NULL""", (game,))]


def prepare(game, headers, repo, head):
    """Use committed blobs only. The operator transports the resulting sealed batch separately from code."""
    orders = {r["wo"]: r for r in headers}
    report, matched = trial.reconcile(repo, head, orders)
    if not orders or report["head"] != head or matched.keys() != orders.keys():
        raise ValueError("Check the revision, missing orders and changed content")
    items = {wo: dict(path=path, original=old.decode(), current=new.decode(),
                      row=order_pilot.fingerprint(orders[wo])) for wo, (path, old, new, _, _) in matched.items()}
    files = {}
    for entry in trial.git(repo, "ls-tree", "-rz", head, "--", "docs").split(b"\0"):
        if not entry:
            continue
        info, path = entry.decode().split("\t", 1)
        if not path.endswith(".md") or not (path.startswith("docs/studio/") or path in
                ("docs/PLAN.md", "docs/README.md", "docs/DESIGN.md")):
            continue
        if str(Path(path).parent) + "/" == trial.ROOT and path != trial.ROOT + "WO-000-template.md":
            continue
        mode, kind, oid = info.split()
        if mode not in ("100644", "100755") or kind != "blob":
            raise ValueError(path)
        files[path] = trial.git(repo, "cat-file", "blob", oid).decode()
    return dict(game=game, head=head, items=items, files=files)


def backlog_rows(text):
    header = ["id", "item", "pillar", "size", "depends", "milestone", "status"]
    lines = [[v.strip() for v in line.strip()[1:-1].split("|")]
             for line in text.splitlines() if line.strip().startswith("|")]
    if len(lines) < 3 or lines[0] != header or not all(re.fullmatch("[-:]+", f) for f in lines[1]):
        raise ValueError("Unknown backlog table")
    for row in lines[2:]:
        if len(row) != 7 or not re.fullmatch("[A-Z]+-[0-9]+", row[0]) or not row[1]:
            raise ValueError("Check backlog entry " + row[0])
        yield row


def archive(c, game, head, files, now):
    known = {r[0] for r in c.execute("SELECT wo FROM production_orders WHERE project_slug=?", (game,))}
    tally, backlog = Counter(), {}
    for path, text in files.items():
        if "\0" in text or not path.startswith("docs/") or ".." in Path(path).parts:
            raise ValueError(path)
        if c.execute("SELECT 1 FROM studio_documents WHERE project_slug=? AND document_id=?", (game, path)).fetchone():
            tally["already_in_library"] += 1
            continue
        wo = None
        if path == "docs/PLAN.md":
            cmd = roadmap.LibraryEdition(document_id=path, kind="production-plan", title="Production plan",
                  body_md=text, expected_version=0, expected_decision_version=0, item_ids=[], work_orders=[],
                  source_commit=head, idempotency_key="plan-" + digest(text))
            roadmap._document(c, game, cmd, (0, None, now))
            tally["plan"] += 1
            continue
        if path.startswith("docs/studio/backlog/"):
            kind = "backlog"
            for item, body, *fields in backlog_rows(text):
                c.execute("INSERT INTO backlog_revisions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                          (game, item, 1, Path(path).stem, body, *fields, now, 0, None))
                backlog[item] = body
        elif path.startswith(trial.ROOT + "reports/"):
            kind = "report"
            match = re.match(r"(WO-\d+)\b", path[len(trial.ROOT + "reports/"):].upper())
            if match and match[1] in known:
                wo = match[1]
                tally["linked_reports"] += 1
        elif path.startswith("docs/studio/inbox/"):
            kind = "inbox"
        elif path.endswith("/PRODUCER-HANDOFF.md"):
            kind = "handoff"
        else:
            kind = "operations"
        c.execute("INSERT INTO studio_archive VALUES (?,?,?,?,?,?,?)", (game, path, kind, wo, head, digest(text), text))
        tally[kind] += 1
    links = set()
    for wo, data in c.execute("SELECT wo,git_json FROM production_orders WHERE project_slug=?", (game,)):
        code = json.loads(data).get("backlog", "").strip()
        # Only plain IDs in the Backlog field. Never parse inferred relations out of prose.
        for ref in code.split(","):
            if ref.strip() in backlog:
                links.add((game, ref.strip(), wo))
    c.executemany("INSERT INTO backlog_orders(project_slug,item_id,wo) VALUES(?,?,?)", sorted(links))
    tally.update(backlog_items=len(backlog), backlog_links=len(links))
    return dict(tally), backlog


def validated(row, item, backlog):
    wo = row["wo"]
    if (order_pilot.fingerprint(row) != item["row"] or
            json.loads(row["git_json"])["file"] != item["path"]):
        raise ValueError("Refresh changed order " + wo)
    old, new = item["original"].encode(), item["current"].encode()
    a, b = trial.split(old), trial.split(new)
    delta = {k for k in a[2].keys() | b[2].keys() if a[2].get(k) != b[2].get(k)}
    if a[:2] != (wo, trial.title(row["title"])) or a[:2] != b[:2] or a[3] != b[3] or delta - trial.LIVE:
        raise ValueError("Check changed content for " + wo)
    body = b[3]
    if not body.strip():
        code = b[2].get("backlog")
        if code not in backlog or code != json.loads(row["git_json"]).get("backlog"):
            raise ValueError("Empty brief without exact backlog record for " + wo)
        body = ("**Source note** The original order had no written brief. Confirm scope before new work.\n\n"
                f"## Recorded backlog item {code}\n\n{backlog[code]}\n\n## Recorded gate\n\n{b[2].get('gate', '')}\n")
    return item["path"], old, new, body, None


def apply(c, bundle):
    """Caller supplies an immediate transaction and rolls it back on failure or preview."""
    game, head, items = bundle["game"], bundle["head"], bundle["items"]
    if not c.in_transaction or not items or not re.fullmatch("[0-9a-f]{40}", head):
        raise ValueError("Expected a pinned batch and immediate transaction")
    batch = order_pilot.fingerprint(bundle)
    previous = c.execute("""SELECT payload_json FROM production_events WHERE project_slug=?
        AND kind='studio_knowledge_migrated' AND subject=?""", (game, batch)).fetchone()
    if previous:
        return dict(json.loads(previous[0]), replayed=True)
    orders = {r["wo"]: r for r in manifest(c, game)}
    if orders.keys() != items.keys() or production.status_owner(c, game) != "reviewstudio" or team.lock_info(c, game):
        raise ValueError("Check order set, status authority or integration lock")
    for table in ("production_worker_runs", "department_results"):
        active = "AND state IN ('running','checkpointed')" if table == "production_worker_runs" else ""
        if any(r[0] in items for r in c.execute(f"SELECT wo FROM {table} WHERE project_slug=? {active}", (game,))):
            raise ValueError("Reconcile current workers or results before changing assignment revisions")
    now = time.time()
    before = production.build_snapshot(c, game, include_done=True, now=now)
    queue = team.queue(c, game)
    saved = trial.history(c, game)
    tally, backlog = archive(c, game, head, bundle["files"], production._stamp(now))
    matched = {wo: validated(orders[wo], item, backlog) for wo, item in items.items()}
    count = order_pilot.store_briefs(c, game, orders, head, matched, now)
    # Carry over only the actual round submitted on an outstanding checkout. Never infer a round from a file.
    carried = {}
    for row in c.execute("""SELECT c.work_order,c.submitted_review,r.work_order AS reviewed_wo
        FROM claims c LEFT JOIN reviews r ON r.project_slug=c.project_slug AND r.id=c.submitted_review
        WHERE c.project_slug=? AND c.state='in_review'""", (game,)):
        wo = row["work_order"]
        if wo not in items:
            continue
        if row["reviewed_wo"] != wo:
            raise ValueError("Resolve ambiguous submitted review for " + wo)
        carried[wo] = row["submitted_review"]
        c.execute("INSERT INTO native_review_briefs VALUES (?,?,?,?,1)",
                  (row["submitted_review"], game, wo, "work-order/" + wo))
    for entry in queue:
        if entry["work_order"] in carried:
            entry["brief_revision"] = 1
    changes = trial.compare(c, game, now, before, queue)
    if changes or saved != trial.history(c, game) or c.execute("PRAGMA foreign_key_check").fetchone():
        raise RuntimeError(f"Existing state changed: {changes}")
    result = dict(head=head, orders=len(items), sources=count, carried=carried, **tally,
                  header_only=sorted(wo for wo, v in matched.items() if not trial.split(v[2])[3].strip()))
    if tally.get("plan"):
        production.record_event(c, game, "roadmap.libraryedition", "docs/PLAN.md",
                                dict(document_id="docs/PLAN.md", source_commit=head, revision=1))
    production.record_event(c, game, "studio_knowledge_migrated", batch, result)
    return result
