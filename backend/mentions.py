"""Match @names against the audience of a reply or Community Hub item."""
import re
from typing import Any

from fastapi import HTTPException

from auth import Actor

MENTION_RE = re.compile(r"(?<![\w@.])@([a-z0-9][a-z0-9._-]{1,31})", re.IGNORECASE)


def match(text: str, people: dict[str, Any]) -> list[str]:
    found = {}
    for m in MENTION_RE.finditer(text):
        raw = m.group(1).lower()
        name = raw if raw in people else raw.rstrip(".-")
        if name in people:
            found[name] = None
    return list(found)


def suggestions(actor: Actor, people: dict[str, Any]) -> dict[str, list]:
    if actor.kind not in ("owner", "friend"):
        raise HTTPException(403, "Sign in to see mention suggestions.")
    return {"users": [
        {"username": name, "display_name": people[name]["display_name"]}
        for name in sorted(people) if people[name]["id"] != actor.user_id
    ]}
