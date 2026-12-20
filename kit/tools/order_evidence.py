"""Resolve work-order copies and verify report references without changing Git."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
import re
import subprocess


def _git(root, *args):
    try:
        result = subprocess.run(["git", "-C", str(root), *args], capture_output=True,
                                encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return result.stdout if not result.returncode else ""


@lru_cache(maxsize=4)
def _refs(root):
    def heads(*options):
        return dict(line.split(" ", 1) for line in _git(
            root, "for-each-ref", "--format=%(refname:short) %(objectname)",
            *options, "refs/heads").splitlines())

    local = heads()
    base = next((b for b in ("main", "master") if b in local), "HEAD")
    merged = heads("--merged=" + base)
    subjects = _git(root, "log", "--merges", "--format=%s", base)
    deleted = {name.lower() for name in re.findall(
        r"(?im)^merge (?:branch )?['\"]?(wo-\d+)(?=['\" :]|$)", subjects)}
    return local, merged, deleted


def clear_cache():
    """Refresh branch ancestry once per board scan."""
    _refs.cache_clear()


def _field(text, key):
    m = re.search(r"(?im)^\|\s*" + key + r"\s*\|([^|\n]*)\|", text.split("\n## ", 1)[0])
    return m[1].strip(" `*") if m else ""


def _reports(root, f, text, commit):
    text = re.sub(r"<!--.*?-->|(?m:^\x60{3}.*?^\x60{3}[^\n]*)", "", text, flags=re.S)
    ids = set(re.findall(r"^WO-\d+", f.stem.upper()))
    ids.update(re.findall(r"[A-Z]+-\d+", _field(text, "Backlog")))
    found = False
    errors = []
    sections = re.split(r"(?m)^##[ \t]+", text)[1:]
    for index, section in enumerate(sections):
        title, _, body = section.partition("\n")
        if not re.match(r"(?i)^reports?\b", title):
            continue
        # Older embedded reports begin with a peer-level heading such as Method or Verdict.
        if index + 1 < len(sections) and re.match(r"(?i)^(method|scenario|verdict|results)\n", sections[index + 1]):
            body += sections[index + 1].partition("\n")[2]
        if re.match(r"(?i)^report\b", title) and re.search(
                r"\w", re.sub(r"\[[^\]]*\]\([^)]+\)", "", body)):
            found = True
        for match in re.finditer(r"\[([^\]\n]*)\]\(((?:\./)?reports/[^)#]+?\.md)(?:#[^)]*)?\)", body, re.I):
            label, link = match.groups()
            target = f.parent / link
            name = re.match(r"([A-Z]+-\d+)\b", link.removeprefix("./").split("/")[1], re.I)
            if ".." in link.split("/") or "\\" in link or ":" in link:
                errors.append("unsafe report path " + link)
                continue
            if not name or name[1].upper() not in ids:
                # A named citation inside a sentence is supporting evidence.
                line = body[:match.start()].rsplit("\n", 1)[-1].strip()
                if name and label.upper() == name[1].upper() and re.search(r"\w", line):
                    continue
                errors.append("report ID mismatch " + link)
                continue
            try:
                if commit:
                    path = target.relative_to(root).as_posix()
                    contents = _git(root, "show", commit + ":" + path)
                else:
                    target.resolve().relative_to((f.parent / "reports").resolve())
                    target.resolve().relative_to(root.resolve())
                    contents = target.read_text(encoding="utf-8")
            except (OSError, ValueError, RuntimeError):
                contents = ""
            if contents.strip():
                found = True
            else:
                errors.append("missing or empty report " + link)
    return found, errors


def evidence(root: Path, f: Path, local_text: str) -> dict:
    """Use the live branch only while unmerged. Resolve links on the same tree."""
    local, ancestors, deleted = _refs(root)
    m = re.search(r"\(branch\s+([\w./-]+)\)", local_text.split("\n## ", 1)[0])
    branch = m[1] if m else ""
    name = re.match(r"wo-\d+", f.name, re.I)
    fallback = name[0].lower() if name else ""
    merged = branch in ancestors or (branch not in local and (branch or fallback).lower() in deleted)
    commit = local.get(branch)
    other = _git(root, "show", commit + ":" + f.relative_to(root).as_posix()) if commit else ""
    stale = bool(merged and other and _field(other, "Status") != _field(local_text, "Status"))
    live = bool(not merged and other.strip())
    text = other if live else local_text
    reported, errors = _reports(root, f, text, commit if live else None)
    return dict(text=text, branch=branch, merged=merged, stale=stale, live=live,
                reported=reported, report_errors=errors)
