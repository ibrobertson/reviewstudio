"""Local, bounded usage checks. Only a confirmed block and its reset leave this host."""
from datetime import datetime
import json
import os
import subprocess
import time
import threading


def future(value, now):
    try:
        if isinstance(value, str):
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if not dt.tzinfo:
                return 0
            value = dt.timestamp()
        return int(value) if now < value <= now + 7 * 86400 + 60 else 0
    except (TypeError, ValueError, OverflowError, OSError):
        return 0


def agy_until(data, now, group="", rejected_until=0):
    groups = data["command"]["data"]["groups"]
    # An unlabelled account-wide log cannot identify the blocked model. Compare
    # its reset to the selected group's window. Never round small balances to zero.
    if group:
        groups = [g for g in groups if g["name"].casefold() == group.casefold()]
    blocked = []
    for entry in groups:
        resets = []
        for bucket in entry["buckets"]:
            until = future(bucket.get("reset_time"), now)
            fraction = bucket.get("remaining_fraction")
            if until and type(fraction) in (int, float) and (fraction == 0 or
                    (0 < fraction < 1 and abs(until - rejected_until) <= 15)):
                resets.append(until)
        if not resets:
            return 0
        blocked.append(max(resets))
    return min(blocked, default=0)


def codex_until(data, now):
    limits = (data.get("rateLimitsByLimitId") or {}).get("codex") or data["rateLimits"]
    # A rounded percentage alone is insufficient. Credits can keep usage open.
    allowed = data.get("ordinaryUsageAllowed")
    if allowed is True or (allowed is not False and not limits.get("rateLimitReachedType")):
        return 0
    wins = [limits.get(k) or {} for k in ("primary", "secondary")]
    return max((future(w.get("resetsAt"), now) for w in wins if w.get("usedPercent") == 100), default=0)


def claude_until(stream, now):
    """Read SDK envelopes only. Ignore text, nested tool results and ordinary 429s."""
    until = 0
    for line in stream:
        try:
            event = json.loads(line)
            if event.get("type") == "rate_limit_event":
                info = event["rate_limit_info"]
                if info.get("status") == "rejected":
                    until = future(info.get("resetsAt"), now)
                elif info.get("status") in ("allowed", "allowed_warning"):
                    until = 0
        except (ValueError, KeyError, AttributeError):
            continue
    return until


def probe(client, group="", rejected_until=0):
    now = time.time()
    if client not in ("agy", "codex"):
        return 0
    env = {k: v for k, v in os.environ.items() if k not in ("REVIEW_STUDIO_API_KEY", "REVIEW_HUB_API_KEY",
                                                            "REVIEW_STUDIO_SESSION")}
    try:
        if client == "agy":
            raw = subprocess.check_output(["agy", "usage", "--json"], env=env, timeout=8,
                                          stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return agy_until(json.loads(raw), now, group, rejected_until)
        messages = [
            dict(id=1, method="initialize", params=dict(clientInfo=dict(name="reviewstudio", version="1.0"))),
            dict(method="initialized"), dict(id=2, method="account/rateLimits/read"),
        ]
        # Keep stdin open until the reply. Closing it early cancels in-flight RPCs.
        with subprocess.Popen(["codex", "app-server", "--listen", "stdio://"], env=env, text=True,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
            timer = threading.Timer(8, proc.kill)
            timer.start()
            try:
                for message in messages:
                    proc.stdin.write(json.dumps(message)+"\n")
                    proc.stdin.flush()
                    if "id" not in message:
                        continue
                    for line in proc.stdout:
                        reply = json.loads(line)
                        if reply.get("id") == message["id"]:
                            if message["id"] == 2:
                                return codex_until(reply["result"], now)
                            break
            finally:
                try:
                    proc.stdin.close()
                    proc.wait(1)
                except (BrokenPipeError, subprocess.TimeoutExpired):
                    proc.kill()
                finally:
                    timer.cancel()
    except (OSError, subprocess.SubprocessError, KeyError, ValueError, TypeError, AttributeError):
        # Older Agy builds only have a log. Do not attribute it to a named group.
        if client == "agy" and not group:
            return future(rejected_until, now)
    return 0


class Monitor:
    def __init__(self, client):
        self.client = client.lower()
        self.next_check = self.until = 0

    def check(self, *, force=False):
        now = time.time()
        if self.until > now:
            return self.until
        if self.client not in ("agy", "codex") or (not force and now < self.next_check):
            return 0
        log_reset = 0
        if self.client == "agy":
            from review_listener import agy_quota_until
            log_reset = agy_quota_until()
        self.until = probe(self.client, os.getenv("REVIEW_STUDIO_AGY_GROUP", ""), log_reset)
        self.next_check = self.until or now + 300
        return self.until
