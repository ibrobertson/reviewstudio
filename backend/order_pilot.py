"""Offline operator tool. No HTTP or MCP route. Activate only the named, prechecked Git briefs."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys
import time

import db
import production
import rehearse_orders as trial
import team


def fingerprint(row):
    return hashlib.sha256(json.dumps(dict(row), sort_keys=True).encode()).hexdigest()


def prepare(c, game, repo, head, selected):
    """Prepare from an operator's copy and pinned tree. No project data belongs in the release."""
    orders = {r["wo"]: r for r in c.execute("SELECT * FROM production_orders WHERE project_slug=?", (game,))}
    report, matched = trial.reconcile(repo, head, orders)
    if report["head"] != head or not selected or len(set(selected)) != len(selected):
        raise ValueError("Pin a full revision and distinct WO numbers")
    if set(selected) - matched.keys() or report["duplicates"]:
        raise ValueError("Reconcile changed or duplicate orders first")
    items = {}
    for wo in selected:
        path, old, new, _, _ = matched[wo]
        items[wo] = dict(path=path, original=old.decode(), current=new.decode(), row=fingerprint(orders[wo]))
    return {"game": game, "head": head, "items": items}


def check_order(row, view, item):
    wo = row["wo"]
    if (fingerprint(row) != item["row"] or json.loads(row["git_json"])["file"] != item["path"]
            or row["stage"] != "ready" or view["stage"] != "ready" or view["source"] != "import"
            or view["merged"] or view["claims"] or view["pending_replies"]
            or view["review"]["rounds"] or view["review"]["linked"]):
        raise ValueError(f"{wo} changed or is no longer eligible")
    original, current = item["original"].encode(), item["current"].encode()
    a, b = trial.split(original), trial.split(current)
    changed = {k for k in a[2].keys() | b[2].keys() if a[2].get(k) != b[2].get(k)}
    if (a[:2] != (wo, trial.title(row["title"])) or a[:2] != b[:2] or a[3] != b[3]
            or not b[3].strip() or b[2].get("review") or b[2].get("blocked by") or changed - trial.LIVE):
        raise ValueError(f"Unexpected Git content for {wo}")
    return item["path"], original, current, b[3], None


def store_briefs(c, game, orders, head, matched, now):
    c.execute("""CREATE TEMP TABLE trial_sources(project_slug,document_id,revision,path,source_commit,sha256,
                 PRIMARY KEY(project_slug,document_id,revision))""")
    trial.stage(c, game, orders, {"dependencies": {}, "head": head}, matched, now)
    trial.activate(c, game, matched)
    count = 0
    for r in c.execute("""SELECT t.*,d.body_md,l.wo FROM trial_sources t
                         JOIN studio_document_revisions d USING(project_slug,document_id,revision)
                         JOIN studio_document_links l USING(project_slug,document_id,revision)"""):
        wo = r["wo"]
        if (wo not in matched or hashlib.sha256(r["body_md"].encode()).hexdigest() != r["sha256"]
                or r["document_id"].partition("/")[2] != wo):
            raise RuntimeError("Archive readback failed")
        c.execute("INSERT INTO work_order_sources VALUES (?,?,?,?,?,?,?)",
                  (game, wo, r["document_id"], r["revision"], r["path"], r["source_commit"], r["sha256"]))
        count += 1
    if count != sum(2 + (v[1] != v[2]) for v in matched.values()):
        raise RuntimeError("Missing original or brief")
    c.execute("DROP TABLE temp.trial_sources")
    return count


def apply(c, bundle):
    """Caller owns a BEGIN IMMEDIATE transaction. Any exception must abort the batch."""
    if not c.in_transaction:
        raise ValueError("Use an immediate transaction")
    game, head, items = bundle["game"], bundle["head"], bundle["items"]
    if not items or not re.fullmatch("[0-9a-f]{40}", head):
        raise ValueError("Invalid pilot")
    batch = fingerprint(bundle)
    previous = c.execute("""SELECT seq FROM production_events WHERE project_slug=?
                           AND kind='work_orders_migrated' AND subject=?""", (game, batch)).fetchone()
    if previous:
        return {"replayed": True, "event": previous[0]}
    now = time.time()
    before = production.build_snapshot(c, game, include_done=True, now=now)
    queue = team.queue(c, game)
    saved = trial.history(c, game)
    if before["status_owner"] != "reviewstudio" or team.lock_info(c, game):
        raise ValueError("Check the status owner and active integration")
    views = {o["wo"]: o for o in before["orders"]}
    orders = {r["wo"]: r for r in c.execute("SELECT * FROM production_orders WHERE project_slug=?", (game,))}
    matched = {wo: check_order(orders[wo], views[wo], item) for wo, item in items.items()}
    for wo in items:
        if c.execute("""SELECT 1 FROM claims WHERE project_slug=? AND work_order=?
                      AND state IN ('active','in_review')""", (game, wo)).fetchone():
            raise ValueError(f"Outstanding checkout on {wo}")
    count = store_briefs(c, game, orders, head, matched, now)
    changes = trial.compare(c, game, now, before, queue)
    if changes or trial.history(c, game) != saved or c.execute("PRAGMA foreign_key_check").fetchone():
        raise RuntimeError(f"Migration changed existing state: {changes}")
    result = {"head": head, "orders": sorted(items), "archives": count - len(items)}
    event = production.record_event(c, game, "work_orders_migrated", batch, result)
    return {**result, "event": event, "replayed": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game")
    parser.add_argument("commit")
    parser.add_argument("orders", nargs="+")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--prepare", type=Path, metavar="REPOSITORY")
    mode.add_argument("--preview", action="store_true")
    mode.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if args.prepare:
        with db.get_conn() as conn:
            conn.execute("PRAGMA query_only=ON")
            result = prepare(conn, args.game, args.prepare, args.commit, args.orders)
    else:
        manifest = json.load(sys.stdin)
        if (manifest["game"] != args.game or manifest["head"] != args.commit
                or sorted(manifest["items"]) != sorted(args.orders)):
            parser.error("Project, commit and exact order list must match the prepared batch")
        with db.get_conn(immediate=True) as conn:
            result = apply(conn, manifest)
            if args.preview:
                conn.rollback()
                result["rolled_back"] = True
    print(json.dumps(result))
