"""Observed handoff transitions in diagnostics.sqlite. Never write into the game database."""
from dataclasses import dataclass, field
import json
import re
import time

from auth import USERNAME_RE

SCHEMA = """
CREATE TABLE IF NOT EXISTS log_context (
    log_id INTEGER PRIMARY KEY REFERENCES logs(id) ON DELETE CASCADE,
    username TEXT, harness TEXT, previous_flag TEXT, current_flag TEXT
);
CREATE TABLE IF NOT EXISTS handoff_observations (
    project TEXT NOT NULL, wo TEXT NOT NULL, observed_ns INTEGER NOT NULL, flags TEXT NOT NULL,
    PRIMARY KEY(project,wo)
);
CREATE INDEX IF NOT EXISTS handoff_time ON handoff_observations(observed_ns);
"""
WO = re.compile(r"WO-[0-9]{1,12}")


def username(value):
    return value if isinstance(value, str) and USERNAME_RE.fullmatch(value) else None


@dataclass
class Scan:
    """Only fully observed orders can close flags. None means project-wide coverage."""
    observed_ns: int = field(default_factory=time.time_ns)
    scope: set | None = None
    holders: dict = field(default_factory=dict)
    flags: list = field(default_factory=list)


def facts(flag, holders):
    """Whitelist stable evidence. Observer, prose, age and incidental version changes are excluded."""
    details = {"kind": flag["kind"], "code": flag["code"]}
    for key in ("claim_id", "worker_run_id", "checkpoint_id"):
        if type(flag.get(key)) is int:
            details[key] = flag[key]
    holder = holders.get(details.get("claim_id"))
    if holder:
        details.update(holder_user_id=holder[0], holder_key_id=holder[1], holder_username=username(holder[2]))
    if "feedback_ids" in flag:
        details["feedback_ids"] = sorted(i for i in flag["feedback_ids"] if type(i) is int)
    if "prerequisites" in flag:
        details["prerequisites"] = sorted(wo for wo in flag["prerequisites"] if WO.fullmatch(wo))
    return details


def transitions(conn, project, scan):
    """Compare inside the diagnostics writer transaction, after it acquired the write lock."""
    previous = {r["wo"]: r for r in conn.execute(
        "SELECT wo,observed_ns,flags FROM handoff_observations WHERE project=?", (project,))}
    # A slow response can finish after a newer scan. A full scan covers even absent orders.
    full = previous.pop("", None)
    if full and full["observed_ns"] >= scan.observed_ns:
        return
    observed = {}
    for flag in scan.flags:
        wo = flag["wo"]
        if not WO.fullmatch(wo):
            continue
        details = facts(flag, scan.holders)
        # Parallel worker runs and a dependency check can coexist on one order.
        slot = (details["kind"], details.get("worker_run_id"))
        observed.setdefault(wo, {})[slot] = details
    if scan.scope is None:
        covered = previous.keys() | observed.keys()
        conn.execute("""INSERT OR REPLACE INTO handoff_observations VALUES(?,'',?,'[]')""",
                     (project, scan.observed_ns))
    else:
        covered = scan.scope | observed.keys()
    for wo in sorted(covered):
        if not WO.fullmatch(wo):
            continue
        prior = previous.get(wo)
        if prior and prior["observed_ns"] >= scan.observed_ns:
            continue
        old = {(f["kind"], f.get("worker_run_id")): f for f in json.loads(prior["flags"])} if prior else {}
        new = observed.get(wo, {})
        if scan.scope is not None and wo not in scan.scope:
            # A partial view can discover a problem but cannot prove one disappeared.
            for slot, earlier in old.items():
                if slot not in new:
                    new[slot] = earlier
                    continue
                for key in ("prerequisites", "feedback_ids"):
                    if key in earlier and key in new[slot]:
                        new[slot][key] = sorted(set(earlier[key]).union(new[slot][key]))
        for slot in dict.fromkeys([*old, *new]):
            before, after = old.get(slot), new.get(slot)
            if before == after:
                continue
            action = "raised" if not before else "resolved" if not after else "changed"
            yield wo, action, before, after
        if new or scan.scope is not None:
            conn.execute("INSERT OR REPLACE INTO handoff_observations VALUES(?,?,?,?)",
                         (project, wo, scan.observed_ns, json.dumps(list(new.values()))))
        else:
            conn.execute("DELETE FROM handoff_observations WHERE project=? AND wo=?", (project, wo))
