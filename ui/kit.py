"""Swiss-editorial minimal UI kit (blush Components V2 + embed helpers).

Single invisible accent color (0x2B2D31) matching /blush/docs/UI.md.
Card anatomy:
  -# context · Command
  # Hero  (or ### Compact headline)
  -# subtext
  ────────────────────────────   (real Separator in Components V2)
  Label **Value** · Label **Value**
  -# Muted footer hint (no divider above)
"""

from __future__ import annotations

from typing import Sequence

import discord

from ui.emojis import emoji

INVISIBLE_COLOR = 0x2B2D31
DIVIDER = "────────────────────────────"


def stat(label: str, value: object) -> str:
    """Plain label, bold value. No code pills around stats/numbers."""
    return f"{label} **{value}**"


def mid(*parts: object) -> str:
    """Join non-empty parts with a mid-dot."""
    return " · ".join(str(p) for p in parts if p not in (None, ""))


# ---------------------------------------------------------------------------
# Components V2 builders (exact /blush look — discord.py >= 2.6.0)
# ---------------------------------------------------------------------------
def v2_card(
    *,
    context: str,
    headline: str,
    subtext: str | None = None,
    lines: Sequence[str] = (),
    footer: str | None = None,
    thumbnail: str | None = None,
    compact: bool = True,
    timeout: float = 600.0,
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


# ---------------------------------------------------------------------------
# Classic Embed helpers (used by DMs & welcome/ticket cogs with persistent Views)
# ---------------------------------------------------------------------------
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
    parts = [f"### {headline}"]
    if hint:
        parts.append(f"-# {hint}")
    if footer:
        parts.append(f"\n-# {footer}")
    return discord.Embed(description="\n".join(parts), color=INVISIBLE_COLOR)
