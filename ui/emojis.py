"""Custom emoji registry (blush-style) with safe unicode fallbacks.

Reuses uploaded custom emojis from /blush (same server, so bloom renders them
immediately). Drop in any emoji.gg IDs you upload under EMOJI_IDS anytime.
"""

from __future__ import annotations

import discord

ANIMATED: set[str] = {"red_tick", "error", "gem", "gift"}

EMOJI_IDS: dict[str, int] = {
    # Uploaded in /blush — works immediately
    "red_tick": 1587008868175577252,
    "warning": 1587008871136894986,
    "error": 1587008874223902751,
    "gem": 1587007318589972571,
    "gift": 1542550005368356914,
    "trophy": 1587372688077496350,
    # Optional emoji.gg status dots (0 = clean unicode fallback until uploaded)
    "online": 0,
    "idle": 0,
    "dnd": 0,
    "invisible": 0,
    "sparkle": 0,
}

FALLBACKS: dict[str, str] = {
    "red_tick": "✓",
    "warning": "!",
    "error": "×",
    "gem": "◆",
    "gift": "✦",
    "trophy": "★",
    "online": "🟢",
    "idle": "🌙",
    "dnd": "⛔",
    "invisible": "⚪",
    "sparkle": "✦",
    "dot_on": "●",
    "dot_off": "○",
}


def emoji(name: str) -> str:
    eid = EMOJI_IDS.get(name, 0)
    if eid:
        prefix = "a" if name in ANIMATED else ""
        return f"<{prefix}:{name}:{eid}>"
    return FALLBACKS.get(name, "")


def partial(name: str) -> discord.PartialEmoji | str | None:
    eid = EMOJI_IDS.get(name, 0)
    if eid:
        return discord.PartialEmoji(name=name, id=eid, animated=(name in ANIMATED))
    fb = FALLBACKS.get(name)
    return fb or None
