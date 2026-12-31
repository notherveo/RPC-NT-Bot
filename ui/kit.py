"""Swiss-editorial minimal UI kit — 100% Components V2 (blush-style).

Single invisible accent color (0x2B2D31) matching /blush/docs/UI.md.
Card anatomy:
  -# context · Command
  # Hero  (or ### Compact headline)
  -# subtext
  [real Discord Separator]
  Label **Value** · Label **Value**
  -# Muted footer hint (no divider above)
"""

from __future__ import annotations

from typing import Sequence

import discord

from ui.emojis import emoji

INVISIBLE_COLOR = 0x2B2D31


def stat(label: str, value: object) -> str:
    """Plain label, bold value. No code pills around stats/numbers."""
    return f"{label} **{value}**"


def mid(*parts: object) -> str:
    """Join non-empty parts with a mid-dot."""
    return " · ".join(str(p) for p in parts if p not in (None, ""))


def v2_card(
    *,
    context: str,
    headline: str,
    subtext: str | None = None,
    lines: Sequence[str] = (),
    footer: str | None = None,
    thumbnail: str | None = None,
    compact: bool = True,
    timeout: float | None = 600.0,
) -> tuple[discord.ui.LayoutView, discord.ui.Container]:
    """Build a Components V2 LayoutView card with single invisible-accent Container."""
    view = discord.ui.LayoutView(timeout=timeout)
    container = discord.ui.Container(accent_color=INVISIBLE_COLOR)
    view.add_item(container)

    prefix = "###" if compact else "#"
    head_lines = [f"-# {context}", f"{prefix} {headline}"]
    if subtext:
        head_lines.append(f"-# {subtext}")
    head = "\n".join(head_lines)

    if thumbnail:
        container.add_item(discord.ui.Section(head, accessory=discord.ui.Thumbnail(thumbnail)))
    else:
        container.add_item(discord.ui.TextDisplay(head))

    body_lines = [line for line in lines if line]
    if body_lines:
        container.add_item(discord.ui.Separator(spacing=discord.SeparatorSpacing.small))
        container.add_item(discord.ui.TextDisplay("\n".join(body_lines)))

    if footer:
        container.add_item(discord.ui.TextDisplay(f"-# {footer}"))

    return view, container


def v2_success(
    headline: str,
    *,
    detail: str | None = None,
    footer: str | None = None,
) -> discord.ui.LayoutView:
    view = discord.ui.LayoutView(timeout=120.0)
    container = discord.ui.Container(accent_color=INVISIBLE_COLOR)
    container.add_item(discord.ui.TextDisplay(f"### {emoji('red_tick')} {headline}"))
    if detail:
        container.add_item(discord.ui.TextDisplay(f"-# {detail}"))
    if footer:
        container.add_item(discord.ui.TextDisplay(f"-# {footer}"))
    view.add_item(container)
    return view


def v2_error(
    headline: str,
    *,
    hint: str | None = None,
    footer: str | None = None,
) -> discord.ui.LayoutView:
    view = discord.ui.LayoutView(timeout=120.0)
    container = discord.ui.Container(accent_color=INVISIBLE_COLOR)
    container.add_item(discord.ui.TextDisplay(f"### {emoji('error')} {headline}"))
    if hint:
        container.add_item(discord.ui.TextDisplay(f"-# {hint}"))
    if footer:
        container.add_item(discord.ui.TextDisplay(f"-# {footer}"))
    view.add_item(container)
    return view
