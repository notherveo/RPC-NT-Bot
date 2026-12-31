"""Minimal custom emoji registry (blush-style) with safe unicode fallbacks."""

from __future__ import annotations

ANIMATED: set[str] = {"red_tick", "error"}

# Uses the shared /blush custom emoji IDs for status icons; unicode fallback if 0.
EMOJI_IDS: dict[str, int] = {
    "red_tick": 1587008868175577252,
    "warning": 1587008871136894986,
    "error": 1587008874223902751,
}

FALLBACKS: dict[str, str] = {
    "red_tick": "✓",
    "warning": "!",
    "error": "×",
    "sparkle": "✦",
    "dot_on": "●",
    "dot_off": "○",
    "ticket": "✉",
}


def emoji(name: str) -> str:
    eid = EMOJI_IDS.get(name, 0)
    if eid:
        prefix = "a" if name in ANIMATED else ""
        return f"<{prefix}:{name}:{eid}>"
    return FALLBACKS.get(name, "")
