"""DELMIA V5 object-name helpers."""

from __future__ import annotations

import re
from collections.abc import Iterable

_INVALID = re.compile(r"[^A-Za-z0-9_.-]+")
_REPEAT_UNDERSCORE = re.compile(r"_+")


def v5_name(text: str, *, fallback: str = "Item") -> str:
    """Return a V5-safe name: starts with a letter, no spaces or odd punctuation."""
    cleaned = _INVALID.sub("_", (text or "").strip())
    cleaned = _REPEAT_UNDERSCORE.sub("_", cleaned).strip("._-")
    if not cleaned:
        cleaned = fallback
    if not cleaned[0].isalpha():
        prefix = fallback if fallback and fallback[0].isalpha() else "N"
        cleaned = f"{prefix}_{cleaned}"
    return cleaned


def unique_v5_name(
    candidates: Iterable[str | None],
    used: set[str],
    *,
    fallback: str = "Item",
) -> str:
    """First unused V5-safe name from ``candidates``, then ``fallback`` with a suffix."""
    for raw in candidates:
        if raw is None:
            continue
        text = str(raw).strip()
        if not text:
            continue
        name = v5_name(text, fallback=fallback)
        if name not in used:
            used.add(name)
            return name
    base = v5_name(fallback, fallback="Item")
    name = base
    index = 2
    while name in used:
        name = f"{base}_{index}"
        index += 1
    used.add(name)
    return name
