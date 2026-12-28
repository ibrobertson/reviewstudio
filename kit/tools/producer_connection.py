"""Local producer credentials for the ReviewStudio kit. Standard library only."""
import argparse
import json
import os
from pathlib import Path
import re
import socket
import tempfile
import urllib.parse
import urllib.request

HARNESSES = ("Codex", "Claude", "Agy", "OpenCode")


def harness_name():
    explicit = os.getenv("REVIEW_STUDIO_HARNESS", "")
    if explicit:
        return next((h for h in HARNESSES if h.lower() == explicit.lower()), "")
    markers = {"Codex": ("CODEX_",), "Claude": ("CLAUDECODE", "CLAUDE_CODE_"),
               "Agy": ("AGY_", "ANTIGRAVITY_"), "OpenCode": ("OPENCODE",)}
    matches = [h for h, prefixes in markers.items() if any(k.startswith(prefixes) for k in os.environ)]
    if matches:
        return matches[0] if len(matches) == 1 else ""
    # Some Linux harnesses strip their environment when spawning a shell.
    pid = os.getppid()
    for _ in range(6):
        try:
            proc = Path("/proc") / str(pid)
            name = (proc / "comm").read_text().strip().lower()
            for harness in HARNESSES:
                if name == harness.lower():
                    return harness
            pid = int((proc / "stat").read_text().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            break
    return ""


def directory():
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "reviewstudio" / "producers"


def computer():
    return socket.gethostname().lower()


def profile_path(project, harness):
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", project) or harness not in HARNESSES:
        raise ValueError("Invalid game or harness")
    return directory() / f"{project}.{computer()}.{harness}.json"


def hold(path):
    """Lock a file until the process exits. Returns None if another process has it."""
    handle = path.open("a")
    try:
        import fcntl
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except ImportError:
        pass  # Windows has no flock. Callers still get a handle.
    except BlockingIOError:
        handle.close()
        return None
    return handle


def held(project, harness, suffix):
    """Is a supervisor (.watch) or listener (.listen) running for this pairing?
    Read the kernel's list. Trying the lock could make a starting supervisor fail."""
    try:
        inode = str(profile_path(project, harness).with_suffix(suffix).stat().st_ino)
        rows = [line.split() for line in Path("/proc/locks").read_text().splitlines()]
    except OSError:
        return False
    return any("FLOCK" in row and any(field.count(":") == 2 and field.rsplit(":", 1)[1] == inode for field in row)
               for row in rows)


def profile(project="", harness="", discovery=False):
    harness = harness or harness_name()
    project = project or os.getenv("REVIEW_STUDIO_PROJECT", "")
    project = re.sub("[^a-z0-9_-]+", "-", project.lower()).strip("-")
    if not directory().is_dir():
        return None
    profiles = sorted(directory().glob(f"*.{computer()}.*.json"))
    if project:
        profiles = [p for p in profiles if p.name.startswith(project + ".")]
    if not profiles:
        return None
    if not harness:
        raise ValueError("Set REVIEW_STUDIO_HARNESS to Codex, Claude, Agy or OpenCode.")
    matches = [p for p in profiles if p.name.endswith(f".{harness}.json")]
    if not matches:
        raise ValueError(f"Connect {harness} in Game Setup → Producers.")
    if len(matches) > 1 and not discovery:
        raise ValueError("Select a game with REVIEW_STUDIO_PROJECT.")
    saved = json.loads(matches[0].read_text(encoding="utf-8"))
    if (profile_path(saved["project"], harness) != matches[0] or saved["harness"] != harness
            or saved["computer"].lower() != computer()):
        raise ValueError("Producer identity mismatch. Repair the connection.")
    return saved


def credentials(project="", harness="", discovery=False):
    saved = profile(project, harness, discovery)
    if saved:
        return saved["url"], saved["key"]
    if os.getenv("REVIEW_STUDIO_REQUIRE_PROFILE") == "1":
        raise ValueError("Connect this producer in Game Setup → Producers before using ReviewStudio.")
    return None


def connect(args):
    from reviewstudio_mcp import _post_remote_mcp
    url = args.url.rstrip("/")
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in ("https", "http") or not parsed.hostname or parsed.username or parsed.query or parsed.fragment:
        raise ValueError("Invalid server address")
    if args.computer.lower() != computer():
        raise ValueError(f"Run this on {args.computer}. This computer is {computer()}.")
    path = profile_path(args.project, args.harness)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    body = dict(token=args.token, harness=args.harness, computer=args.computer)
    request = urllib.request.Request(url + f"/api/projects/{args.project}/game-setup/pairings/redeem",
                                     json.dumps(body).encode(), {"Content-Type": "application/json"})
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8") as out:
        tmp = Path(out.name)
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                issued = json.load(response)
            call = dict(name="get_game_setup", arguments=dict(project=args.project, expected_key_id=issued["key_id"]))
            result = _post_remote_mcp(url, issued["key"], "tools/call", call)["result"]
            setup = result.get("structuredContent") or json.loads(result["content"][0]["text"])
            agent = setup["agent"]
            profile = agent["profile"]
            if (setup["project"] != args.project or agent["key_id"] != issued["key_id"]
                    or profile["harness"] != args.harness or profile["computer"].lower() != computer()):
                raise ValueError("Producer identity mismatch")
            json.dump(dict(issued, url=url, project=args.project, harness=args.harness, computer=computer()), out)
            out.close()
            os.replace(tmp, path)
        finally:
            out.close()
            tmp.unlink(missing_ok=True)
    print(f"Verified {args.harness} on {args.computer} for {args.project}. Production permissions are unchanged.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for field in ("url", "project", "harness", "computer", "token"):
        parser.add_argument(field)
    try:
        connect(parser.parse_args())
    except (ValueError, OSError, KeyError, TypeError, IndexError) as error:
        raise SystemExit(f"Connection failed ({type(error).__name__}). Check the computer name and server, then generate a new command or repair the producer.")
