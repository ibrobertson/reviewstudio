"""Per-game temporary storage for the ReviewStudio kit. See docs/DEVELOPMENT-STORAGE.md."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time

MIB = 1024**2
DEFAULT_MB = 8192
QUIET = 3600
INTERVAL = 300
WO = re.compile(r"WO-[0-9]{3,}")
IMPORT = re.compile(r".+-[0-9a-f]{32}\.(?:ctex|scn|md5|fontdata|oggvorbisstr|sample|translation)")
FRAME = re.compile(r"[A-Za-z_-]*[0-9]+\.(?:png|jpg|jpeg|exr|rgb)", re.I)


def private(path):
    if path.resolve() != path:
        raise ValueError("Linked development directory")
    path.mkdir(parents=True, mode=0o700, exist_ok=True)
    if path.resolve() != path or (hasattr(os, "getuid") and
            (path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o022)):
        raise ValueError("Unsafe development directory")
    return path


def root(project):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", project):
        raise ValueError("Invalid project")
    return private(Path.home().resolve() / ".cache/reviewstudio/development" / project)


def order_dir(project, wo):
    if not wo or not WO.fullmatch(wo):
        raise ValueError("Invalid work order")
    return private(root(project) / wo)


def write(path, value):
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as f:
        json.dump(value, f, sort_keys=True)
    os.replace(f.name, path)


def read(path):
    if path.is_symlink() or path.resolve() != path:
        raise ValueError("Linked record")
    return json.loads(path.read_text())


def git(tree, *args):
    return subprocess.check_output(["git", "-C", str(tree), *args], timeout=10,
                                   stderr=subprocess.DEVNULL).decode().strip()


def checkout(tree):
    """Only linked, non-primary checkouts registered by the local producer."""
    path = Path(tree)
    if not path.is_absolute() or path.resolve() != path or not (path / ".git").is_file():
        raise ValueError("Expected a linked checkout")
    branch = git(path, "branch", "--show-current")
    if not branch or branch in ("main", "master"):
        raise ValueError("Protected checkout")
    gitdir = Path(git(path, "rev-parse", "--absolute-git-dir"))
    if gitdir.parent.name != "worktrees":
        raise ValueError("Expected Git worktree metadata")
    return dict(path=str(path), branch=branch, gitdir=str(gitdir), inode=path.stat().st_ino,
                device=path.stat().st_dev)


def environment(project, wo, tree):
    """Never put a storage/configuration failure in the way of a producer."""
    try:
        folder = order_dir(project, wo)
        env = dict(REVIEW_STUDIO_PROJECT=project, REVIEW_STUDIO_WORK_ORDER=wo,
                   REVIEW_STUDIO_SCRATCH=str(folder))
        if (Path(tree) / ".git").is_file():
            write(folder / ".checkout.json", checkout(Path(tree).resolve()))
        return env
    except (ValueError, OSError, subprocess.SubprocessError):
        return {}


def current():
    project, wo = os.getenv("REVIEW_STUDIO_PROJECT"), os.getenv("REVIEW_STUDIO_WORK_ORDER")
    return order_dir(project, wo) if project and wo else None


def identity(f):
    s = f.lstat()
    if not stat.S_ISREG(s.st_mode) or s.st_nlink != 1 or f.resolve() != f:
        raise ValueError("Expected a regular, unlinked file")
    return (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)


def checksum(f):
    before = identity(f)
    h = hashlib.sha256()
    with f.open("rb") as stream:
        for block in iter(lambda: stream.read(1024**2), b""):
            h.update(block)
    if identity(f) != before:
        raise ValueError("File changed during verification")
    return h.hexdigest()


def frames(folder):
    # Only explicit, per-take input directories. Final deliverables stay outside.
    if folder.resolve() != folder or not re.fullmatch(r"[A-Za-z0-9_-]+", folder.name):
        raise ValueError("Unsafe frame directory")
    images = [f for f in sorted(folder.iterdir()) if f.suffix.lower() in {".png", ".jpg", ".jpeg", ".exr", ".rgb"}]
    if not all(FRAME.fullmatch(f.name) for f in images):
        raise ValueError("Unnumbered frames")
    return {f.name: checksum(f) for f in images}


def verify_video(movie, hashes):
    """Reject decode errors. A raw RGB run needs a byte-exact lossless video."""
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(movie), "-map", "0:v:0"]
    if any(k.lower().endswith(".rgb") for k in hashes):
        if not all(k.lower().endswith(".rgb") for k in hashes):
            raise ValueError("Mixed frame types")
        size = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height", "-of", "csv=p=0", str(movie)], timeout=30)
        width, height = map(int, size.strip().split(b","))
        length = width * height * 3
        if not 0 < length <= 128 * MIB:
            raise ValueError("Unexpected raw frame size")
        with subprocess.Popen(cmd + ["-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"],
                              stdout=subprocess.PIPE) as proc:
            try:
                for name in sorted(hashes):
                    data = proc.stdout.read(length)
                    if len(data) != length or hashlib.sha256(data).hexdigest() != hashes[name]:
                        raise ValueError("Lossless RGB replay mismatch")
                if proc.stdout.read(1) or proc.wait():
                    raise ValueError("Unexpected frame count or decode error")
            finally:
                if proc.poll() is None:
                    proc.kill()
        return
    subprocess.run(cmd + ["-f", "null", "-"], check=True, timeout=180, stderr=subprocess.DEVNULL)
    if decoded_count(movie) != len(hashes):
        raise ValueError("Frame count mismatch")


def decoded_count(movie):
    result = subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0", "-count_frames",
        "-show_entries", "stream=nb_read_frames", "-of", "csv=p=0", str(movie)],
        stderr=subprocess.STDOUT, timeout=120)
    return int(result.strip())


def seal(order, folder, movie, hashes):
    """Remember the exact input and finished output only after successful decoding."""
    if (folder.parent != order / "frames" or not hashes or movie.is_relative_to(folder)
            or movie.suffix.lower() not in {".mp4", ".mkv", ".mov"}):
        raise ValueError("Expected managed frames and separate video")
    video = checksum(movie)
    verify_video(movie, hashes)
    if frames(folder) != hashes or checksum(movie) != video:
        raise ValueError("Need an intact movie with one decoded frame per original")
    write(order / (".verified-" + folder.name + ".json"),
          dict(movie=str(movie), sha256=video, frames=hashes))


def candidates(order):
    """Godot import products and dedicated scratch caches only. Never walk arbitrary checkouts."""
    cache = order / "cache"
    if cache.is_dir() and cache.resolve() == cache:
        for f in cache.rglob("*"):
            if (f.is_file() and not f.is_symlink() and f.resolve() == f and
                    (("shader_cache" in f.parts and f.suffix == ".cache") or
                     (f.parent.name == "__pycache__" and f.suffix == ".pyc") or
                     (f.parent.name == "imported" and IMPORT.fullmatch(f.name)))):
                yield f
    marker = order / ".checkout.json"
    if marker.exists():
        reg = read(marker)
        path = Path(reg["path"])
        folder = path / ".godot/imported"
        if not folder.is_dir() or folder.resolve() != folder or checkout(path) != reg:
            return
        # Include only ignored, untracked, generated names. Never remove the .godot directory.
        ignored = git(path, "ls-files", "--others", "--ignored", "--exclude-standard",
                      "-z", "--", ".godot/imported/").split("\0")
        for k in ignored:
            f = path / k
            if f.parent == folder and IMPORT.fullmatch(f.name) and not f.is_symlink():
                yield f


def safe_orders(snapshot, project):
    if snapshot["project"] != project:
        raise ValueError("Wrong project")
    blocked = {c["wo"] for c in snapshot["conflicts"]}
    orders = snapshot["orders"]
    counts = Counter(row["wo"] for row in orders)
    return {r["wo"] for r in orders if r["stage"] == "done" and counts[r["wo"]] == 1
            and r["claims"] == [] and r["worker_state"] == "none" and r["wo"] not in blocked
            and not r.get("integration_holds")}


def open_paths():
    """Do not delete on platforms where this listener cannot check local activity."""
    paths = set()
    for p in Path("/proc").glob("[0-9]*"):
        try:
            if p.stat().st_uid != os.getuid():
                continue
            for entry in [p / "cwd", *(p / "fd").iterdir()]:
                try:
                    paths.add(Path(os.readlink(entry)))
                except FileNotFoundError:
                    pass
            with (p / "maps").open(errors="replace") as maps:
                for line in maps:
                    if "/" in line:
                        paths.add(Path("/" + line.split("/", 1)[1].rstrip()))
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            pass
    return paths


def budget(base):
    config = base / "budget.json"
    value = read(config)["limit_mb"] if config.exists() else DEFAULT_MB
    if type(value) is not int or value < 1:
        raise ValueError("Invalid budget")
    return value * MIB


def measure(base):
    sizes, imports = {}, {}
    for order in base.iterdir():
        if not WO.fullmatch(order.name) or not order.is_dir() or order.resolve() != order:
            continue
        try:
            paths = set(candidates(order))
        except (OSError, ValueError, KeyError, subprocess.SubprocessError):
            # A retired checkout cannot authorize deletion in a replacement tree.
            paths = set()
        imports[order] = paths
        paths = paths | {p for p in order.rglob("*") if p.is_file() and not p.is_symlink()}
        sizes[order] = sum(p.stat().st_size for p in paths)
    return sizes, imports


def capture_room(order, estimate):
    sizes, _ = measure(order.parent)
    return sum(sizes.values()) + estimate <= budget(order.parent)


def retire(path, old):
    """Kernel exclusion also covers open files in processes hidden from /proc."""
    import fcntl
    import signal
    if not hasattr(fcntl, "F_SETLEASE") or not hasattr(fcntl, "F_SETSIG"):
        return 0
    try:
        fd = os.open(path, os.O_WRONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        try:
            # Default SIGURG is ignored. A conflicting open must not interrupt dispatch.
            fcntl.fcntl(fd, fcntl.F_SETSIG, signal.SIGURG)
            fcntl.fcntl(fd, fcntl.F_SETLEASE, fcntl.F_WRLCK)
            st = os.fstat(fd)
            if ((st.st_dev, st.st_ino) == old[:2] and identity(path) == old
                    and fcntl.fcntl(fd, fcntl.F_GETLEASE) == fcntl.F_WRLCK):
                path.unlink()
                return old[2]
        finally:
            os.close(fd)
    except OSError:
        pass  # Open elsewhere, read-only, gone, or on a filesystem without leases.
    return 0


def clean(order, generated, opened, now):
    cutoff = now - QUIET
    def eligible(f):
        ident = identity(f)
        if f in opened or max(ident[3:]) / 1e9 > cutoff:
            return None
        return ident

    pending = {}
    for f in generated:
        if item := eligible(f):
            pending[f] = item
    for receipt in order.glob(".verified-*.json"):
        take = receipt.name[len(".verified-"):-5]
        folder = order / "frames" / take
        if not folder.is_dir() or not eligible(receipt) or folder.resolve() != folder:
            continue
        proof = read(receipt)
        movie = Path(proof["movie"])
        if (not movie.is_file() or movie in opened or movie.is_relative_to(folder)
                or not proof["frames"] or checksum(movie) != proof["sha256"]):
            continue
        files = {f: eligible(f) for f in folder.iterdir() if FRAME.fullmatch(f.name)}
        if not files or not all(files.values()):
            continue
        # A previous pass can leave some frames behind if an application opens one.
        actual = frames(folder)
        if not all(proof["frames"].get(name) == value for name, value in actual.items()):
            continue
        if checksum(movie) != proof["sha256"]:
            continue
        pending.update(files)
    return sum(retire(f, old) for f, old in pending.items())


def sweep(project, call=None):
    base = root(project)
    cap = budget(base)
    used, generated = measure(base)
    freed = 0
    pending = {p for p in used if generated[p] or any(
        (p / (".verified-" + take.name + ".json")).is_file() and
        any(FRAME.fullmatch(f.name) for f in take.iterdir())
        for take in (p / "frames").glob("*") if take.is_dir() and take.resolve() == take)}
    state = "idle"
    if pending and call and sys.platform.startswith("linux") and Path("/proc/self/fd").is_dir():
        # Fresh authoritative state only. No cached completion, checkout or writer guesses.
        state = "deferred"
        try:
            snap = call("get_production_snapshot", project=project, include_done=True)
            done = safe_orders(snap, project)
            if not done.intersection(p.name for p in pending):
                pending = set()
            opened = open_paths() if pending else set()
            for order in pending:
                if order.name not in done:
                    continue
                reg = order / ".checkout.json"
                work = Path(read(reg)["path"]) if reg.exists() else order
                if (any(p.is_relative_to(order) or p.is_relative_to(work) for p in opened)
                        or any(f.stat().st_mtime > time.time() - QUIET for f in generated[order])):
                    continue
                    continue
                freed += clean(order, generated[order], opened, time.time())
            state = "checked"
        except Exception as exc:
            # An unavailable studio, locked file or bad local record must never stop dispatch.
            print("Temporary storage check deferred", type(exc).__name__, flush=True)
    total = sum(used.values()) - freed
    free = shutil.disk_usage(base).free
    return dict(project=project, checked_at=int(time.time()), limit_bytes=cap, used_bytes=total,
                freed_bytes=freed, disk_free_bytes=free, cleanup=state, over_budget=total >= cap,
                warning=total >= cap * .8 or free < 10 * 1024 * MIB)


def monitor(project, call):
    try:
        base = root(project)
        if not sys.platform.startswith("linux"):
            result = sweep(project)
        else:
            import fcntl
            fd = os.open(base / ".monitor.lock", os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "w") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                result = sweep(project, call)
        write(base / "status.json", result)
        if result["warning"] or result["freed_bytes"]:
            print("Temporary storage", json.dumps(result), flush=True)
    except BlockingIOError:
        return
    except Exception as exc:
        print("Temporary storage check deferred", type(exc).__name__, flush=True)


def idle(args, call):
    if getattr(args, "once", False):
        return
    if time.monotonic() < getattr(args, "storage_after", 0):
        return
    args.storage_after = time.monotonic() + INTERVAL
    threading.Thread(target=monitor, args=(args.project, call), daemon=True).start()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True)
    parser.add_argument("--budget-mb", type=int, help="Set this game's local scratch budget in MiB")
    parser.add_argument("--order", help="Create and print a managed scratch directory")
    parser.add_argument("--seal", nargs=2, metavar=("TAKE", "MOVIE"),
                        help="Verify a complete frame sequence and its separate final video")
    args = parser.parse_args()
    base = root(args.project)
    if args.budget_mb is not None:
        if args.budget_mb < 1:
            parser.error("Budget must be positive")
        write(base / "budget.json", {"limit_mb": args.budget_mb})
    if args.seal and not args.order:
        parser.error("--seal needs --order")
    if args.order:
        order = order_dir(args.project, args.order)
        if args.seal:
            take, video = args.seal
            if not re.fullmatch(r"[A-Za-z0-9_-]+", take):
                parser.error("Invalid take name")
            folder = order / "frames" / take
            seal(order, folder, Path(video).resolve(), frames(folder))
        print(order)
    else:
        print(json.dumps(sweep(args.project), indent=2))


if __name__ == "__main__":
    main()
