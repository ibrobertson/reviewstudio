#!/usr/bin/env python3
"""Replay the production dashboard for a past Git snapshot (docs/production-sessions.md, phase 1 exit test).

    python scripts/replay_production.py --game my-game --dump game.json \
        --orders orders-OLD.json [--orders orders-NEW.json] [--explain "in review"] [--json out.json]

--orders  files from `board.py --export-orders`, run in a checkout of each commit.
--dump    the game's reviews, answers and checkouts as JSON (keys: project, reviews, feedback, claims).

Everything happens in a throwaway database. Each export is replayed twice:
"as of" its commit time (rounds, answers and checkouts that existed then, with each
round's status rebuilt from the answers given by then), and "now" (all recorded
data, which surfaces answers that arrived after the snapshot). Rows whose Git
status in the first export matches --explain are explained one by one.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

DECISION_STATUS = {"approved": "approved", "changes_requested": "changes_requested", "pow_wow": "pow_wow",
                   "answered": "answered"}


def epoch(ts: str) -> float:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()


def iso(ts: str) -> str:
    return datetime.fromtimestamp(epoch(ts), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_backend(data_dir: Path):
    os.environ["REVIEW_STUDIO_DATA"] = str(data_dir)
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
    import db
    db.init_db()
    import production
    from auth import Actor
    return db, production, Actor


def rebuild(db, dump: dict, game: str, as_of: str | None) -> None:
    """Load the dump, optionally rolled back to as_of. Never edits the caller's dump."""
    dump = copy.deepcopy(dump)
    with db.get_conn() as conn:
        for t in ("feedback_entries", "claims", "reviews", "production_orders", "production_events",
                  "production_idempotency", "production_conflicts"):
            conn.execute(f"DELETE FROM {t}")
        conn.execute("DELETE FROM projects")
        p = dump["project"]
        conn.execute("""INSERT INTO projects(slug,name,description,departments_json,board_json,board_updated_at,created_at)
                        VALUES (?,?,'','[]','{}','',?)""", (game, p.get("name") or game, db.utc_now()))
        reviews = [r for r in dump["reviews"] if not as_of or r["created_at"] <= as_of]
        feedback = [f for f in dump["feedback"] if not as_of or f["created_at"] <= as_of]
        if as_of:
            latest: dict[str, dict] = {}
            for f in sorted(feedback, key=lambda f: (f["created_at"], f["id"])):
                if not f.get("advisory") or f.get("forwarded_at"):
                    latest[f["review_id"]] = f
            newest_in_thread: dict[str, str] = {}
            for r in sorted(reviews, key=lambda r: r["created_at"]):
                newest_in_thread[r["thread_key"] or r["id"]] = r["id"]
            for r in reviews:
                f = latest.get(r["id"])
                if f:
                    status = DECISION_STATUS.get(f["decision"], "answered")
                elif r["status"] not in ("needs_review", "superseded") and r["updated_at"] <= as_of:
                    status = r["status"]      # settled without a recorded answer (legacy board resolution)
                else:
                    status = "needs_review"
                if r["status"] == "superseded" and newest_in_thread[r["thread_key"] or r["id"]] != r["id"]:
                    status = "superseded"
                r["status"] = status
            for f in feedback:
                if f.get("collected_at") and f["collected_at"] > as_of:
                    f["collected_at"], f["collected_by"] = None, ""
        for r in reviews:
            conn.execute("""INSERT INTO reviews(id,project_slug,thread_key,round_label,title,dept,agent,work_order,note,
                status,questions_json,created_at,updated_at,branch,commit_sha) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (r["id"], game, r["thread_key"], r["round_label"], r["title"], r["dept"], r["agent"], r["work_order"],
                 r["note"], r["status"], r["questions_json"], r["created_at"], r["updated_at"], r["branch"] or "",
                 r["commit_sha"] or ""))
        for f in feedback:
            conn.execute("""INSERT INTO feedback_entries(id,review_id,answers_json,general_comment,decision,collected_at,
                collected_by,created_at,author_name,advisory,forwarded_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (f["id"], f["review_id"], f["answers_json"], f["general_comment"], f["decision"], f["collected_at"],
                 f["collected_by"], f["created_at"], f["author_name"], f["advisory"] or 0, f["forwarded_at"]))
        conn.execute("INSERT OR IGNORE INTO users(id,username,display_name,password_hash,role,created_at) "
                     "VALUES (1,'replay','Replay','!','owner',?)", (db.utc_now(),))
        for c in dump["claims"]:
            if as_of:
                if c["claimed_at"] > as_of or (c["closed_at"] and c["closed_at"] <= as_of):
                    continue
                state = "active" if c["state"] in ("active", "expired", "completed", "released") else c["state"]
            else:
                state = c["state"]
            conn.execute("""INSERT INTO claims(id,project_slug,target_type,target_id,work_order,dept,claimed_by_user_id,
                claimed_by_name,agent_name,branch,paths_json,state,claimed_at,heartbeat_at,expires_at,closed_at)
                VALUES (?,?,?,?,?,?,1,?,?,?,?,?,?,?,?,?)""",
                (c["id"], game, c["target_type"], c["target_id"], c["work_order"], c["dept"], c["claimed_by_name"],
                 c["agent_name"], c["branch"], c["paths_json"], state, c["claimed_at"], c["heartbeat_at"],
                 c["expires_at"], None if as_of else c["closed_at"]))


def snapshot(db, production, Actor, dump, game, export, as_of):
    rebuild(db, dump, game, as_of)
    actor = Actor(kind="owner", user_id=1, display_name="replay")
    body = production.OrdersImport(**{**export, "idempotency_key": export.get("idempotency_key") or "replay-import"})
    with db.get_conn(immediate=True) as conn:
        production.import_orders(conn, game, actor, body)
    now = epoch(as_of) if as_of else None
    with production.read_only_conn() as conn:
        return production.build_snapshot(conn, game, None, include_done=True, now=now)


def short(text: str, n: int = 90) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


def answer_text(f: dict) -> str:
    parts = [a.get("answer", "") for a in f.get("answers") or [] if a.get("answer")]
    return short("; ".join(parts + ([f["comment"]] if f.get("comment") else [])) or "(no text)")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--game", required=True)
    ap.add_argument("--dump", required=True)
    ap.add_argument("--orders", action="append", required=True)
    ap.add_argument("--explain", default="in review", help="Git status (in the first export) of rows to explain")
    ap.add_argument("--json", help="also write the snapshots here")
    a = ap.parse_args()
    dump = json.loads(Path(a.dump).read_text(encoding="utf-8"))
    exports = [json.loads(Path(p).read_text(encoding="utf-8")) for p in a.orders]
    with tempfile.TemporaryDirectory() as td:
        db, production, Actor = load_backend(Path(td))
        snaps = []
        for export in exports:
            as_of = iso(export["source"]["committed_at"])
            snaps.append({"commit": export["source"]["commit"][:8], "as_of": as_of,
                          "then": snapshot(db, production, Actor, dump, a.game, export, as_of),
                          "now": snapshot(db, production, Actor, dump, a.game, export, None)})
    first = snaps[0]
    explain = [o["wo"] for o in first["then"]["orders"]
               if production._status_n(o["git_status"]) == a.explain.lower()]
    print(f"# Production replay: {a.game}\n")
    for s in snaps:
        then, now = s["then"], s["now"]
        cats = {}
        for o in then["orders"]:
            cats[o["category"]] = cats.get(o["category"], 0) + 1
        print(f"## {s['commit']} as of {s['as_of']}")
        print(f"- Orders: {len(then['orders'])}; by category {cats}")
        print(f"- Director queue then: {len(then['director_queue'])} live round(s); now: {len(now['director_queue'])}")
        print(f"- Git status {a.explain!r} rows: "
              f"{sum(production._status_n(o['git_status']) == a.explain.lower() for o in then['orders'])}\n")
    print(f"## The {len(explain)} {a.explain!r} rows at {first['commit']}\n")
    by = [{o["wo"]: o for o in s["then"]["orders"]} for s in snaps]
    now_by = [{o["wo"]: o for o in s["now"]["orders"]} for s in snaps]
    report = []
    for wo in explain:
        o = by[0][wo]
        line = (f"### {wo} {short(o['title'], 60)}\n"
                f"- Then ({first['commit']}): **{o['stage']}** · next: {o['next_actor']} · {o['next_step']}\n"
                f"- Worker: {o['worker_state']}" + (f" ({o['worker_note']})" if o["worker_note"] else "") + "\n")
        if o["review"]["linked"] or o["review"]["live"]:
            line += (f"- Review: linked {o['review']['linked'] or '—'}; live rounds "
                     + (", ".join(f"{x['id']} [{x['status']}]" for x in o["review"]["live"]) or "none") + "\n")
        for f in o["findings"]:
            line += f"- Finding: {f}\n"
        later = now_by[0][wo]["later_answers"]
        for f in later:
            line += f"- Later answer {f['created_at']} on {f['review_id']}: {f['decision']} — {answer_text(f)}\n"
        if not later:
            line += "- Later answers: none\n"
        for s, b in zip(snaps[1:], by[1:]):
            if wo in b:
                n = b[wo]
                line += f"- At {s['commit']}: Git {n['git_status'] or '—'!r} → **{n['stage']}** · next: {n['next_actor']} · {n['next_step']}\n"
        print(line)
        report.append(o)
    last = snaps[-1]
    late = [(o, f) for o in last["now"]["orders"] for f in o["later_answers"]]
    print(f"## Answers recorded after {last['commit']} ({len(late)})\n")
    for o, f in sorted(late, key=lambda x: x[1]["created_at"]):
        state = "uncollected" if not f["collected_at"] else "collected"
        print(f"- {f['created_at']} {o['wo']} ({o['source']}): {f['decision']}, {state} → **{o['stage']}** · "
              f"next: {o['next_actor']} · {short(o['next_step'], 120)}")
    print()
    director_wos = [o["wo"] for o in report if o["category"] == "director"]
    print(f"## Summary\n- Explained: {len(report)}; director questions among them: {len(director_wos)} {director_wos}")
    print(f"- Internal follow-ups: {sum(o['category'] == 'internal' for o in report)}")
    print(f"- Rows with later answers: {sum(bool(now_by[0][o['wo']]['later_answers']) for o in report)}")
    if a.json:
        Path(a.json).write_text(json.dumps(snaps, indent=1, default=str), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
