"""Compare imported orders to committed Markdown. All trial writes go to an in-memory copy."""
from __future__ import annotations

import argparse
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import time

from auth import Actor
import production
import roadmap
import team

ROOT = "docs/studio/work-orders/"
HEADING = re.compile(r"# (WO-\d+)\b(.*)")
HEADER = re.compile(r"^# [^\n]+\n(?:[ \t]*\n)*(?:\|[^\n]*\n)+")
LIVE = {"status", "review", "review started", "gate activity", "blocked by", "worktree",
        "prior worktree", "reviewer", "branch", "assignment", "revision", "study ref", "paths"}


def git(repo, *args, data=None):
    return subprocess.run(["git", "-C", repo, *args], input=data, stdout=subprocess.PIPE, check=True).stdout


def files(repo, commit):
    """Read blobs by ID so local edits, symlinks and Git filters cannot affect the trial."""
    entries = git(repo, "ls-tree", "-z", commit, "--", ROOT)
    refs = {}
    for item in entries.split(b"\0"):
        if not item:
            continue
        info, path = item.decode().split("\t", 1)
        mode, kind, oid = info.split()
        if path.endswith(".md") and path != ROOT + "WO-000-template.md":
            if kind != "blob" or mode not in ("100644", "100755"):
                raise ValueError(f"Unexpected tree entry: {path}")
            refs[path] = oid
    blobs = git(repo, "cat-file", "--batch", data=b"".join((oid + "\n").encode() for oid in refs.values()))
    found = defaultdict(list)
    offset = 0
    for path, expected in refs.items():
        end = blobs.index(b"\n", offset)
        oid, kind, size = blobs[offset:end].decode().split()
        if oid != expected or kind != "blob":
            raise ValueError(f"Missing blob for {path}")
        offset = end + 1
        raw = blobs[offset:offset + int(size)]
        offset += len(raw) + 1
        match = re.match(r"(WO-\d+)\b", Path(path).name)
        found[match[1] if match else path].append((path, raw))
    return found


def title(text):
    return text.lstrip(" \t:·—–-").strip()


def split(raw):
    text = raw.decode("utf-8-sig").replace("\r\n", "\n")
    header = HEADER.match(text)
    heading = HEADING.fullmatch(text.partition("\n")[0])
    if not header or not heading:
        raise ValueError("Unknown heading or metadata layout")
    fields = {}
    for line in header[0].splitlines()[1:]:
        if not line.startswith("|"):
            continue
        key, sep, value = line[1:].rstrip().rstrip("|").partition("|")
        key = key.strip().casefold()
        if key in ("", "field") or key.startswith("---"):
            continue
        if not sep or key in fields:
            raise ValueError("Ambiguous metadata")
        fields[key] = value.strip()
    if "status" not in fields:
        raise ValueError("Missing status row")
    return heading[1], title(heading[2]), fields, text[header.end():].lstrip("\n")


def reconcile(repo, rev, orders):
    """Never join on the title, backlog code or the position of a review."""
    head = git(repo, "rev-parse", "--verify", "--end-of-options", rev + "^{commit}").decode().strip()
    trees = {head: files(repo, head)}
    report = dict(head=head, missing=[], extras=sorted(set(trees[head]) - orders.keys()),
                  duplicates=[], mismatches={}, changed_headers={}, empty=[], dependencies={},
                  unresolved={}, review_links={}, formatted_titles=[])
    matched = {}
    for wo, row in orders.items():
        base = row["source_commit"]
        if not re.fullmatch("[0-9a-f]{40,64}", base):
            report["mismatches"][wo] = "No pinned import revision"
            continue
        if base not in trees:
            git(repo, "merge-base", "--is-ancestor", base, head)
            trees[base] = files(repo, base)
        original, current = trees[base].get(wo, []), trees[head].get(wo, [])
        if not original or not current:
            report["missing"].append(wo)
            continue
        if len(original) != 1 or len(current) != 1:
            report["duplicates"].append(wo)
            continue
        path, old = original[0]
        new_path, new = current[0]
        if path != json.loads(row["git_json"]).get("file") or path != new_path:
            report["mismatches"][wo] = "Source path changed"
            continue
        try:
            first, last = split(old), split(new)
        except ValueError as exc:
            report["mismatches"][wo] = str(exc)
            continue
        if any(parts[:2] != (wo, title(row["title"])) for parts in (first, last)):
            report["mismatches"][wo] = "Heading ID or title differs"
            continue
        if last[1] != row["title"]:
            report["formatted_titles"].append(wo)
        fields = last[2]
        delta = sorted(k for k in fields.keys() | first[2].keys() if fields.get(k) != first[2].get(k))
        if first[3] != last[3] or set(delta) - LIVE:
            report["mismatches"][wo] = "Brief or non-operational metadata changed"
            continue
        if old != new:
            report["changed_headers"][wo] = delta
        if fields.get("review"):
            # An old board edit sometimes embedded a duplicate table label inside a URL.
            # Resolve only the literal review ID. Never reassign a review to this WO.
            link = fields["review"].replace("| Review | |review=", "&review=")
            report["review_links"][wo] = production.norm_review(link)
        if not last[3].strip():
            report["empty"].append(wo)
        blocker = fields.get("blocked by")
        if blocker:
            refs = re.findall(r"\bWO-\d+\b", blocker)
            if len(refs) == 1 and refs[0] in orders and refs[0] != wo:
                report["dependencies"][wo] = refs[0]
            else:
                report["unresolved"][wo] = blocker
        matched[wo] = (path, old, new, last[3], blocker)
    report["imports"] = sorted({r["source_commit"] for r in orders.values()})
    report["matched"] = len(matched)
    return report, matched


def stage(c, game, orders, report, matched, now):
    # User 0 denotes a Git import. No historical user is credited.
    author = (0, None, production._stamp(now))
    for wo, (path, old, new, body, blocker) in matched.items():
        row = orders[wo]
        versions = [(row["source_commit"], old)]
        if old != new:
            versions.append((report["head"], new))
        docs = [("work-order-archive", i, raw.decode(), commit) for i, (commit, raw) in enumerate(versions, 1)]
        if body.strip():
            docs.append(("work-order", 1, body, report["head"]))
        for kind, version, text, commit in docs:
            doc = kind + "/" + wo
            key = game, doc, version
            existing = c.execute("""SELECT body_md FROM studio_document_revisions
                                    WHERE project_slug=? AND document_id=? AND revision=?""", key).fetchone()
            digest = hashlib.sha256(text.encode()).hexdigest()
            provenance = (*key, path, commit, digest)
            if existing:
                prior = c.execute("""SELECT * FROM trial_sources WHERE project_slug=? AND document_id=?
                                     AND revision=?""", key).fetchone()
                if not prior or tuple(prior) != provenance or existing[0] != text:
                    raise ValueError(f"{doc} already exists with other content or origin")
                continue
            cmd = roadmap.Document(document_id=doc, kind=kind, title=row["title"], body_md=text,
                                   expected_version=version-1, item_ids=[], work_orders=[wo],
                                   idempotency_key="trial-" + digest)
            roadmap._document(c, game, cmd, author)
            c.execute("INSERT INTO trial_sources VALUES (?,?,?,?,?,?)", provenance)
        if wo in report["dependencies"]:
            # Only propose an explicit reference. Existing roadmap decisions always take precedence.
            c.execute("""INSERT INTO roadmap_dependencies
                      (project_slug,waiting_wo,prerequisite_wo,state,reason_md,version)
                      VALUES (?,?,?,'proposed',?,1)
                      ON CONFLICT(project_slug,waiting_wo,prerequisite_wo) DO NOTHING""",
                      (game, wo, report["dependencies"][wo], blocker))


def activate(c, game, ids):
    c.executemany("INSERT INTO native_work_orders VALUES (?,?,?)",
                  [(game, wo, "work-order/" + wo) for wo in sorted(ids)])


def compare(c, game, now, before, queue):
    after = production.build_snapshot(c, game, include_done=True, now=now)
    changes = defaultdict(list)
    left, right = ({o["wo"]: o for o in s["orders"]} for s in (before, after))
    for wo in sorted(left.keys() | right.keys()):
        if wo not in left or wo not in right:
            changes["membership"].append(wo)
            continue
        for field in left[wo].keys() - {"source", "brief_revision"}:
            if left[wo][field] != right[wo][field]:
                changes[field].append(wo)
    for key in before.keys() - {"orders", "sources"}:
        if before[key] != after[key]:
            changes["snapshot"].append(key)
    new_queue = team.queue(c, game)
    if queue != new_queue:
        changes["merge_queue"] = [q["work_order"] for q in queue if q not in new_queue]
        changes["added_to_queue"] = [q["work_order"] for q in new_queue if q not in queue]
    return dict(changes)


def history(c, game):
    """Compare the underlying history too, including closed checkouts and superseded rounds."""
    digest = hashlib.sha256()
    for table in ("projects", "production_orders", "reviews", "claims", "feedback_entries",
                  "production_dispositions", "roadmap_feature_orders", "studio_decisions"):
        where = "slug=?" if table == "projects" else "project_slug=?"
        if table == "feedback_entries":
            where = "review_id IN (SELECT id FROM reviews WHERE project_slug=?)"
        for row in c.execute(f"SELECT * FROM {table} WHERE {where} ORDER BY rowid", (game,)):
            digest.update(repr((table, tuple(row))).encode())
    return digest.digest()


def rehearse(source, game, repo, rev, now=None):
    now = now if now is not None else time.time()
    with closing(sqlite3.connect(":memory:")) as c:
        with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as original:
            original.backup(c)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        roadmap.init_schema(c)
        c.commit()
        if c.execute("SELECT 1 FROM native_work_orders WHERE project_slug=?", (game,)).fetchone():
            raise ValueError("Use a pre-migration snapshot")
        before = production.build_snapshot(c, game, include_done=True, now=now)
        queue = team.queue(c, game)
        orders = {r["wo"]: r for r in c.execute("SELECT * FROM production_orders WHERE project_slug=?", (game,))}
        if not orders:
            raise ValueError("No production orders to rehearse")
        report, matched = reconcile(repo, rev, orders)
        reviews = {r["id"]: r["work_order"] for r in c.execute(
            "SELECT id,work_order FROM reviews WHERE project_slug=?", (game,))}
        links = report.pop("review_links")
        claims = [o["wo"] for o in before["orders"] if o["claims"]]
        report["review_references"] = len(links)
        report["other_review_owner"] = {wo: reviews[rid] or None for wo, rid in links.items()
                                        if rid in reviews and reviews[rid] != wo}
        report.update(project=game, as_of=datetime.fromtimestamp(now, timezone.utc).isoformat(),
                      production=len(orders), stages=before["counts"], reviews=len(reviews),
                      review_only=sorted(set(reviews.values()) - orders.keys() - {""}),
                      unmatched_links=sorted(wo for wo, rid in links.items() if rid not in reviews),
                      checkouts=claims, queue=[r["work_order"] for r in queue],
                      pending=sum(len(o["pending_replies"]) for o in before["orders"]),
                      feedback=c.execute("""SELECT count(*) FROM feedback_entries f JOIN reviews r
                          ON r.id=f.review_id WHERE r.project_slug=?""", (game,)).fetchone()[0])
        c.execute("""CREATE TABLE trial_sources(project_slug,document_id,revision,path,source_commit,sha256,
                   PRIMARY KEY(project_slug,document_id,revision))""")
        original_history = history(c, game)
        c.execute("SAVEPOINT baseline")
        stage(c, game, orders, report, matched, now)
        written = c.total_changes
        stage(c, game, orders, report, matched, now)
        if c.total_changes != written:
            raise RuntimeError("Retry changed staged records")
        for r in c.execute("""SELECT s.sha256,d.body_md FROM trial_sources s LEFT JOIN studio_document_revisions d
                               USING(project_slug,document_id,revision)"""):
            if hashlib.sha256(r["body_md"].encode()).hexdigest() != r["sha256"]:
                raise RuntimeError("Document readback failed")
        report["documents"] = c.execute("SELECT count(*) FROM trial_sources").fetchone()[0]
        briefs = matched.keys() - set(report["empty"])
        report["briefs"] = len(briefs)
        c.execute("SAVEPOINT staged")
        activate(c, game, briefs)
        report["bulk_changes"] = compare(c, game, now, before, queue)
        c.execute("ROLLBACK TO staged")
        # Never invent a brief pin for an earlier submission. Let every open checkout
        # finish or be released before changing the workflow for its order.
        eligible = briefs - set(claims) - set(report["queue"])
        activate(c, game, eligible)
        report["guarded_count"] = len(eligible)
        report["guarded_changes"] = compare(c, game, now, before, queue)
        if history(c, game) != original_history:
            raise RuntimeError("Existing project records changed during activation")
        c.execute("ROLLBACK TO staged")
        # Exercise a conservative first batch. Leave historical and in-flight workflows intact.
        batch = [o["wo"] for o in before["orders"] if o["wo"] in eligible and o["stage"] == "ready" and not o["merged"]
                 and not o["claims"] and not o["review"]["rounds"] and not o["review"]["linked"]
                 and not o["pending_replies"] and not matched[o["wo"]][4] and o["wo"] not in links]
        activate(c, game, batch)
        report["first_batch"] = batch
        report["batch_changes"] = compare(c, game, now, before, queue)
        if batch:
            c.execute("SAVEPOINT stale")
            payload = production.OrdersImport(format="reviewstudio.work-orders", version=1, idempotency_key="old-import",
                    orders=[dict(id=wo, title="Stale copy", status="done") for wo in batch])
            stale = production.import_orders(c, game, Actor("owner", user_id=0), payload)
            if stale["applied"] or {x["wo"] for x in stale["conflicts"]} != set(batch):
                raise RuntimeError("Stale Git publication was accepted")
            c.execute("ROLLBACK TO stale")
        if c.execute("PRAGMA foreign_key_check").fetchone() or c.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise RuntimeError("Rehearsal database integrity failure")
        if history(c, game) != original_history:
            raise RuntimeError("History changed during the pilot")
        c.execute("ROLLBACK TO baseline")
        if c.execute("SELECT 1 FROM trial_sources").fetchone() or compare(c, game, now, before, queue):
            raise RuntimeError("Rollback failed")
        if history(c, game) != original_history:
            raise RuntimeError("History changed after rollback")
        return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("game")
    parser.add_argument("repository", type=Path)
    parser.add_argument("revision")
    parser.add_argument("--as-of", type=float, help="Snapshot time in Unix seconds for lease checks")
    args = parser.parse_args()
    result = rehearse(args.database, args.game, args.repository, args.revision, args.as_of)
    print(json.dumps(result, indent=2, sort_keys=True))
    if any(result[k] for k in ("missing", "extras", "duplicates", "mismatches", "guarded_changes", "batch_changes")):
        raise SystemExit(1)
