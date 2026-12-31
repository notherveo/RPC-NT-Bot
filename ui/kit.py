"""Swiss-editorial minimal UI kit (blush-inspired) for RPC-NT-Bot.

Single invisible accent color (0x2B2D31) that blends into Discord's dark UI.
Card anatomy:
  -# context · Command
  # Hero  (or ### Compact headline)
  -# subtext
  ────────────────────────────
  Label **Value** · Label **Value**
  -# Muted footer hint (no divider above)
"""

from __future__ import annotations

from typing import Sequence

import discord

INVISIBLE_COLOR = 0x2B2D31
DIVIDER = "────────────────────────────"


def stat(label: str, value: object) -> str:
    """Plain label, bold value. No code pills around stats/numbers."""
    return f"{label} **{value}**"


def mid(*parts: object) -> str:
    """Join non-empty parts with a mid-dot."""
    return " · ".join(str(p) for p in parts if p not in (None, ""))


def build_card(
    *,
    context: str,
    headline: str,
    subtext: str | None = None,
    lines: Sequence[str] = (),
    footer: str | None = None,
    thumbnail: str | None = None,
    compact: bool = False,
) -> discord.Embed:
    """Build a blush-style minimal dark card using a standard Embed."""
    prefix = "###" if compact else "#"
    header = [f"-# {context}", f"{prefix} {headline}"]
    if subtext:
        header.append(f"-# {subtext}")

    blocks = ["\n".join(header)]
    body_lines = [line for line in lines if line]
    if body_lines:
        blocks.append(DIVIDER + "\n" + "\n".join(body_lines))
    if footer:
        blocks.append(f"-# {footer}")

    embed = discord.Embed(description="\n".join(blocks), color=INVISIBLE_COLOR)
    if thumbnail:
        embed.set_thumbnail(url=thumbnail)
    return embed


def build_success(
    headline: str,
    *,
    detail: str | None = None,
    footer: str | None = None,
) -> discord.Embed:
    """Compact success notice."""
    parts = [f"### {headline}"]
    if detail:
        parts.append(f"-# {detail}")
    if footer:
        parts.append(f"\n-# {footer}")
    return discord.Embed(description="\n".join(parts), color=INVISIBLE_COLOR)


def build_error(
    headline: str,
    *,
    hint: str | None = None,
    footer: str | None = None,
) -> discord.Embed:
    """Compact error notice."""
    parts = [f"### {headline}"]
    if hint:
        parts.append(f"-# {hint}")
    if footer:
        parts.append(f"\n-# {footer}")
    return discord.Embed(description="\n".join(parts), color=INVISIBLE_COLOR)
