"""Simple, plain-English Components V2 /panel — clean, fast, instant defer().

Home screen (flat & obvious):
  Start/Stop  |  Edit Text  |  Status  |  More
Sub-screens (1 click away — no deep nesting):
  - Status  -> Online | Idle | DND | Invisible | Back
  - More    -> Images | Buttons | Timer | Presets (row 1)
               Refresh | Unlink | Play Bloom | Back (row 2)
  - Presets -> dropdown + Back
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from urllib.parse import urlparse

import discord
import httpx

from db import SupabaseDB
from presets import PRESETS
from ui.emojis import emoji, partial
from ui.kit import INVISIBLE_COLOR, mid, stat, v2_error
from worker_manager import WorkerManager

VALID_ACTIVITY_TYPES = {"playing", "listening", "watching", "competing"}
STATUS_LABELS = {
    "": "Auto",
    "online": "Online",
    "idle": "Idle",
    "dnd": "Do Not Disturb",
    "invisible": "Invisible",
}
STATUS_BUTTONS = [
    ("online", "Online"),
    ("idle", "Idle"),
    ("dnd", "DND"),
    ("invisible", "Invisible"),
]


def _fmt_access_remaining(grant: dict[str, Any] | None, is_owner: bool) -> str:
    if is_owner and not grant:
        return "Lifetime"
    if not grant:
        return "None"
    expires_at = grant.get("expires_at")
    if not expires_at:
        return "Lifetime"
    dt = datetime.fromisoformat(str(expires_at).replace("Z", "+00:00"))
    return f"<t:{int(dt.timestamp())}:R>"


# ---------------------------------------------------------------------------
# Modals (plain-English labels, instant popup)
# ---------------------------------------------------------------------------
class TextModal(discord.ui.Modal, title="Edit What Shows on Your Profile"):
    activity_type = discord.ui.TextInput(
        label="Style (playing / listening / watching)",
        max_length=20,
        required=False,
        placeholder="playing",
    )
    name = discord.ui.TextInput(
        label="Header Name (optional)",
        max_length=128,
        required=False,
        placeholder="e.g. Bloom or /blush",
    )
    details = discord.ui.TextInput(
        label="Top Line (bold text)",
        max_length=128,
        required=False,
        placeholder="e.g. Tending the greenhouse",
    )
    state = discord.ui.TextInput(
        label="Bottom Line (smaller text)",
        max_length=128,
        required=False,
        placeholder="e.g. bloom.theveo.wtf",
    )
    state_url = discord.ui.TextInput(
        label="Bottom Line Link (optional)",
        max_length=256,
        required=False,
        placeholder="https://bloom.theveo.wtf",
    )

    def __init__(self, view: PanelView, presence: dict[str, Any]) -> None:
        super().__init__()
        self.panel_view = view
        self.activity_type.default = str(presence.get("activity_type") or "playing")
        self.name.default = str(presence.get("name") or "")
        self.details.default = str(presence.get("details") or "")
        self.state.default = str(presence.get("state") or "")
        self.state_url.default = str(presence.get("state_url") or "")

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        act = (self.activity_type.value or "playing").strip().lower()
        if act not in VALID_ACTIVITY_TYPES:
            act = "playing"
        patch: dict[str, Any] = {
            "name": self.name.value.strip() or None,
            "details": self.details.value.strip(),
            "state": self.state.value.strip(),
            "activity_type": act,
        }
        s_url = self.state_url.value.strip()
        patch["state_url"] = s_url if s_url.startswith(("https://", "http://")) else None
        await self.panel_view.patch_presence(interaction, patch)


_IMGBB_PATH_RE = re.compile(r"^/[A-Za-z0-9_-]{3,32}/?$")
_OG_IMAGE_RE = re.compile(
    r'<meta[^>]+(?:property=["\']og:image["\'][^>]+content=["\'](https://i\.ibb\.co/[^"\']+)["\']|content=["\'](https://i\.ibb\.co/[^"\']+)["\'][^>]+property=["\']og:image["\'])',
    re.IGNORECASE,
)


async def resolve_image_url(raw: str) -> tuple[str, str | None]:
    """Resolve an ibb.co viewer link to its direct https://i.ibb.co/... image URL.

    Leaves direct URLs, asset keys, and empty strings untouched. Strictly
    allowlists https://ibb.co/<code> paths to avoid SSRF.
    """
    url = raw.strip()
    if not url:
        return "", None
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if host not in {"ibb.co", "www.ibb.co"}:
        return url, None
    if parsed.scheme != "https" or not _IMGBB_PATH_RE.match(parsed.path):
        return "", "Invalid ibb.co link — paste a valid https://ibb.co/... or https://i.ibb.co/... URL."

    try:
        async with httpx.AsyncClient(timeout=6.0, follow_redirects=False) as client:
            resp = await client.get(
                f"https://ibb.co{parsed.path.rstrip('/')}",
                headers={"User-Agent": "BloomBot/1.0"},
            )
    except Exception:
        return "", "Could not reach ibb.co right now — paste the direct https://i.ibb.co/... link instead."

    if resp.status_code != 200:
        return "", f"Could not load that ibb.co link (HTTP {resp.status_code}). Use the direct https://i.ibb.co/... link."

    match = _OG_IMAGE_RE.search(resp.text)
    if not match:
        return "", "Couldn't find the image on that ibb.co page — copy the 'Direct link' (https://i.ibb.co/...)."

    direct = (match.group(1) or match.group(2) or "").strip()
    if not direct.startswith("https://i.ibb.co/"):
        return "", "Could not extract a direct i.ibb.co image link."
    return direct[:256], None


class ImagesModal(discord.ui.Modal, title="Edit Images"):
    large_image = discord.ui.TextInput(
        label="Main Image (ibb.co or direct URL)",
        max_length=256,
        required=False,
        placeholder="https://ibb.co/xxxxx or https://i.ibb.co/...",
    )
    large_text = discord.ui.TextInput(label="Main Image Hover Text", max_length=128, required=False)
    small_image = discord.ui.TextInput(
        label="Corner Icon (ibb.co or direct URL)",
        max_length=256,
        required=False,
        placeholder="https://ibb.co/xxxxx or https://i.ibb.co/...",
    )
    small_text = discord.ui.TextInput(label="Corner Icon Hover Text", max_length=128, required=False)

    def __init__(self, view: PanelView, presence: dict[str, Any]) -> None:
        super().__init__()
        self.panel_view = view
        self.large_image.default = str(presence.get("large_image") or "")
        self.large_text.default = str(presence.get("large_text") or "")
        self.small_image.default = str(presence.get("small_image") or "")
        self.small_text.default = str(presence.get("small_text") or "")

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        large_url, large_err = await resolve_image_url(self.large_image.value)
        if large_err:
            await interaction.followup.send(
                view=v2_error("Main image link failed", hint=large_err),
                ephemeral=True,
            )
            return
        small_url, small_err = await resolve_image_url(self.small_image.value)
        if small_err:
            await interaction.followup.send(
                view=v2_error("Corner icon link failed", hint=small_err),
                ephemeral=True,
            )
            return
        await self.panel_view.patch_presence(
            interaction,
            {
                "large_image": large_url,
                "large_text": self.large_text.value.strip(),
                "small_image": small_url,
                "small_text": self.small_text.value.strip(),
            },
        )


class ButtonsModal(discord.ui.Modal, title="Edit Profile Buttons (up to 2)"):
    btn1_label = discord.ui.TextInput(label="Button 1 Name (2-31 chars)", max_length=31, required=False)
    btn1_url = discord.ui.TextInput(label="Button 1 Link (https://...)", max_length=256, required=False)
    btn2_label = discord.ui.TextInput(label="Button 2 Name (2-31 chars)", max_length=31, required=False)
    btn2_url = discord.ui.TextInput(label="Button 2 Link (https://...)", max_length=256, required=False)

    def __init__(self, view: PanelView, presence: dict[str, Any]) -> None:
        super().__init__()
        self.panel_view = view
        btns = presence.get("buttons") or []
        if len(btns) >= 1:
            self.btn1_label.default = str(btns[0].get("label") or "")
            self.btn1_url.default = str(btns[0].get("url") or "")
        if len(btns) >= 2:
            self.btn2_label.default = str(btns[1].get("label") or "")
            self.btn2_url.default = str(btns[1].get("url") or "")

    async def on_submit(self, interaction: discord.Interaction) -> None:
        buttons: list[dict[str, str]] = []
        for label_in, url_in in (
            (self.btn1_label.value.strip(), self.btn1_url.value.strip()),
            (self.btn2_label.value.strip(), self.btn2_url.value.strip()),
        ):
            if label_in and url_in:
                if not url_in.startswith(("https://", "http://")):
                    await interaction.response.send_message(
                        view=v2_error("Invalid link", hint="Button links must start with https:// or http://."),
                        ephemeral=True,
                    )
                    return
                buttons.append({"label": label_in, "url": url_in})
        await interaction.response.defer()
        await self.panel_view.patch_presence(interaction, {"buttons": buttons})


class ExtrasModal(discord.ui.Modal, title="Timer & Group Size"):
    elapsed = discord.ui.TextInput(
        label="Show Elapsed Timer (yes / no)",
        max_length=10,
        required=False,
        placeholder="yes",
    )
    party_size = discord.ui.TextInput(label="Group Current (optional)", max_length=10, required=False)
    party_max = discord.ui.TextInput(label="Group Max (optional)", max_length=10, required=False)

    def __init__(self, view: PanelView, presence: dict[str, Any]) -> None:
        super().__init__()
        self.panel_view = view
        self.elapsed.default = "yes" if presence.get("elapsed", True) else "no"
        ps = presence.get("party_size")
        if isinstance(ps, list) and len(ps) == 2:
            self.party_size.default = str(ps[0])
            self.party_max.default = str(ps[1])
        else:
            self.party_size.default = str(ps or "")
            self.party_max.default = str(presence.get("party_max") or "")

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        elapsed_val = self.elapsed.value.strip().lower() not in {"no", "false", "0", "off"}
        patch: dict[str, Any] = {"elapsed": elapsed_val}
        ps = self.party_size.value.strip()
        pm = self.party_max.value.strip()
        if ps.isdigit() and pm.isdigit() and int(ps) > 0 and int(pm) >= int(ps):
            patch["party_size"] = [int(ps), int(pm)]
            patch["party_max"] = None
        else:
            patch["party_size"] = None
            patch["party_max"] = None
        await self.panel_view.patch_presence(interaction, patch)


# ---------------------------------------------------------------------------
# Components V2 PanelView — simple, readable, zero guesswork
# ---------------------------------------------------------------------------
class PanelView(discord.ui.LayoutView):
    def __init__(
        self,
        *,
        owner_id: int,
        db: SupabaseDB,
        workers: WorkerManager,
        accounts: list[dict[str, Any]],
        grant: dict[str, Any] | None,
        is_owner: bool,
        selected_id: str | None = None,
        connect_url: str | None = None,
        add_account_cb=None,
        actor_id: int | None = None,
    ) -> None:
        super().__init__(timeout=600.0)
        self.owner_id = owner_id
        self.actor_id = actor_id if actor_id is not None else owner_id
        self.db = db
        self.workers = workers
        self.accounts = accounts
        self.grant = grant
        self.is_owner = is_owner
        self.selected_id = selected_id or (str(accounts[0]["id"]) if accounts else None)
        self.connect_url = connect_url
        self.add_account_cb = add_account_cb
        self.screen = "home"  # home | status | more | presets
        self.rebuild()

    @property
    def current_account(self) -> dict[str, Any] | None:
        if not self.accounts:
            return None
        for a in self.accounts:
            if str(a["id"]) == self.selected_id:
                return a
        self.selected_id = str(self.accounts[0]["id"])
        return self.accounts[0]

    def _btn(
        self,
        label: str,
        style: discord.ButtonStyle,
        cb,
        *,
        emoji_name: str | None = None,
    ) -> discord.ui.Button:
        kwargs: dict[str, Any] = {"label": label, "style": style}
        if emoji_name:
            em = partial(emoji_name)
            if em is not None:
                kwargs["emoji"] = em
        b = discord.ui.Button(**kwargs)
        b.callback = cb
        return b

    def _make_status_cb(self, value: str):
        async def _cb(interaction: discord.Interaction) -> None:
            await interaction.response.defer()
            acct = self.current_account
            if not acct:
                return
            await self.db.update_account(str(acct["id"]), {"online_status": value})
            self.screen = "home"
            await self._reload()
            await self._render(interaction)
        return _cb

    def _go(self, target: str):
        async def _cb(interaction: discord.Interaction) -> None:
            self.screen = target
            await self._render(interaction)
        return _cb

    def rebuild(self) -> None:
        self.clear_items()
        container = discord.ui.Container(accent_color=INVISIBLE_COLOR)
        self.add_item(container)

        acct = self.current_account
        if not acct:
            max_accts = self.grant["max_accounts"] if self.grant else "∞"
            head = (
                f"-# bloom · Step 1 of 2\n"
                f"### {emoji('gem')} Connect your Discord account\n"
                f"-# Tap the button below — once authorized, run `/panel` again to edit your vibe."
            )
            container.add_item(discord.ui.TextDisplay(head))
            container.add_item(discord.ui.Separator(spacing=discord.SeparatorSpacing.small))
            container.add_item(
                discord.ui.TextDisplay(
                    mid(
                        stat("Accounts", f"0/{max_accts}"),
                        stat("Access", _fmt_access_remaining(self.grant, self.is_owner)),
                    )
                )
            )
            row = discord.ui.ActionRow()
            if self.connect_url:
                row.add_item(
                    discord.ui.Button(
                        label="Connect Discord",
                        style=discord.ButtonStyle.link,
                        url=self.connect_url,
                    )
                )
            row.add_item(
                discord.ui.Button(
                    label="Play Bloom",
                    style=discord.ButtonStyle.link,
                    url="https://bloom.theveo.wtf/",
                )
            )
            container.add_item(row)
            container.add_item(discord.ui.TextDisplay("-# No password or token · link expires in 10 minutes"))
            return

        presence = acct.get("presence") or {}
        enabled = bool(acct.get("enabled", False))
        running = self.workers.is_running(str(acct["id"]))
        online_status = str(acct.get("online_status") or "")
        label = str(acct.get("label") or acct.get("global_name") or acct.get("username") or "Account")
        handle = f"@{acct.get('username')}" if acct.get("username") else str(acct.get("target_user_id", ""))
        on_off = "On" if (enabled and running) else ("Starting..." if enabled else "Off")
        dot = emoji("dot_on") if (enabled and running) else emoji("dot_off")
        idx = next((i + 1 for i, a in enumerate(self.accounts) if str(a["id"]) == str(acct["id"])), 1)
        thumb = acct.get("avatar_url") or None

        act_type = str(presence.get("activity_type") or "playing").title()
        app_name = str(presence.get("name") or "Bloom")
        details = str(presence.get("details") or "Not set")
        state = str(presence.get("state") or "Not set")
        btns = [b for b in (presence.get("buttons") or [])[:2] if b.get("label") and b.get("url")]
        img_txt = "Set" if presence.get("large_image") else "None"
        timer_txt = "On" if presence.get("elapsed", True) else "Off"

        if self.screen == "status":
            head = f"-# {handle} · Status Dot\n### {dot} {label}\n-# Currently: **{STATUS_LABELS.get(online_status, 'Auto')}**"
            body = "Pick the colored dot shown on your Discord profile."
            footer = "Updates in a few seconds"
        elif self.screen == "more":
            head = f"-# {handle} · Customize\n### {dot} {label}\n-# {on_off} · Access {_fmt_access_remaining(self.grant, self.is_owner)}"
            body = (
                f"{mid(stat('Image', img_txt), stat('Buttons', len(btns)), stat('Timer', timer_txt))}\n"
                f"Pick anything below to change it."
            )
            footer = "Add another account or customize details below"
        elif self.screen == "presets":
            head = f"-# {handle} · Templates\n### {emoji('gift')} Quick Templates\n-# Pick one to apply right away."
            body = "\n".join(f"**{p['label']}** — {p['description']}" for p in PRESETS.values())
            footer = "Updates in a few seconds"
        else:
            head = (
                f"-# {handle} · Account {idx}/{len(self.accounts)}\n"
                f"### {dot} {label}\n"
                f"-# {mid(stat('Power', on_off), stat('Dot', STATUS_LABELS.get(online_status, 'Auto')), stat('Access', _fmt_access_remaining(self.grant, self.is_owner)))}"
            )
            body = (
                f"**{act_type} {app_name}**\n"
                f"{details}\n"
                f"-# {state}\n"
                f"{mid(stat('Image', img_txt), stat('Buttons', len(btns)), stat('Timer', timer_txt))}"
            )
            footer = "Tap Edit Text to change lines · More for images, buttons & templates"

        if thumb:
            container.add_item(discord.ui.Section(head, accessory=discord.ui.Thumbnail(thumb)))
        else:
            container.add_item(discord.ui.TextDisplay(head))

        container.add_item(discord.ui.Separator(spacing=discord.SeparatorSpacing.small))
        container.add_item(discord.ui.TextDisplay(body))

        if self.screen == "status":
            row = discord.ui.ActionRow()
            for value, s_label in STATUS_BUTTONS:
                row.add_item(
                    self._btn(
                        s_label,
                        discord.ButtonStyle.primary if online_status == value else discord.ButtonStyle.secondary,
                        self._make_status_cb(value),
                        emoji_name=value,
                    )
                )
            container.add_item(row)
            back_row = discord.ui.ActionRow()
            back_row.add_item(self._btn("Back", discord.ButtonStyle.secondary, self._go("home")))
            container.add_item(back_row)
        elif self.screen == "more":
            row1 = discord.ui.ActionRow()
            row1.add_item(self._btn("Images", discord.ButtonStyle.secondary, self._on_edit_images))
            row1.add_item(self._btn("Buttons", discord.ButtonStyle.secondary, self._on_edit_buttons))
            row1.add_item(self._btn("Timer", discord.ButtonStyle.secondary, self._on_edit_extras))
            row1.add_item(self._btn("Templates", discord.ButtonStyle.primary, self._go("presets"), emoji_name="gift"))
            container.add_item(row1)

            row2 = discord.ui.ActionRow()
            row2.add_item(self._btn("Back", discord.ButtonStyle.secondary, self._go("home")))
            if self.add_account_cb is not None:
                row2.add_item(self._btn("Add Account", discord.ButtonStyle.secondary, self._on_add_account))
            row2.add_item(self._btn("Refresh", discord.ButtonStyle.secondary, self._on_refresh))
            row2.add_item(self._btn("Remove", discord.ButtonStyle.danger, self._on_unlink))
            container.add_item(row2)
        elif self.screen == "presets":
            preset_opts = [
                discord.SelectOption(label=p["label"], value=key, description=p["description"])
                for key, p in PRESETS.items()
            ]
            select = discord.ui.Select(placeholder="Pick a template...", options=preset_opts)
            select.callback = self._on_select_preset
            srow = discord.ui.ActionRow()
            srow.add_item(select)
            container.add_item(srow)
            back_row = discord.ui.ActionRow()
            back_row.add_item(self._btn("Back", discord.ButtonStyle.secondary, self._go("more")))
            container.add_item(back_row)
        else:
            if len(self.accounts) > 1:
                options = []
                for a in self.accounts[:25]:
                    aid = str(a["id"])
                    a_label = str(a.get("label") or a.get("global_name") or a.get("username") or aid[:8])[:100]
                    desc = f"@{a.get('username') or a.get('target_user_id')} · {'On' if a.get('enabled') else 'Off'}"[:100]
                    options.append(discord.SelectOption(label=a_label, value=aid, description=desc, default=(aid == self.selected_id)))
                sel = discord.ui.Select(placeholder="Switch account...", options=options)
                sel.callback = self._on_select_account
                srow = discord.ui.ActionRow()
                srow.add_item(sel)
                container.add_item(srow)

            row = discord.ui.ActionRow()
            row.add_item(
                self._btn(
                    "Stop" if enabled else "Start",
                    discord.ButtonStyle.danger if enabled else discord.ButtonStyle.success,
                    self._on_toggle,
                )
            )
            row.add_item(self._btn("Edit Text", discord.ButtonStyle.primary, self._on_edit_text))
            row.add_item(self._btn("Status", discord.ButtonStyle.secondary, self._go("status")))
            row.add_item(self._btn("More", discord.ButtonStyle.secondary, self._go("more")))
            container.add_item(row)

        container.add_item(discord.ui.TextDisplay(f"-# {footer}"))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.actor_id:
            await interaction.response.send_message(
                view=v2_error("Not your panel", hint="Run /panel to open your own."),
                ephemeral=True,
            )
            return False
        return True

    async def _reload(self) -> None:
        self.accounts = await self.db.list_user_accounts(self.owner_id)
        self.grant = await self.db.get_access_grant(self.owner_id)
        self.rebuild()

    async def _render(self, interaction: discord.Interaction) -> None:
        self.rebuild()
        if interaction.response.is_done():
            await interaction.edit_original_response(view=self)
        else:
            await interaction.response.edit_message(view=self)

    async def patch_presence(self, interaction: discord.Interaction, patch: dict[str, Any]) -> None:
        acct = self.current_account
        if not acct:
            return
        presence = dict(acct.get("presence") or {})
        for k, v in patch.items():
            if v is None:
                presence.pop(k, None)
            else:
                presence[k] = v
        await self.db.update_account(str(acct["id"]), {"presence": presence})
        # Manual edits in /panel always take priority over live Bloom game sync
        try:
            await self.db.set_game_sync_rpc(self.owner_id, False)
        except Exception:
            pass
        await self._reload()
        await self._render(interaction)

    async def _on_select_account(self, interaction: discord.Interaction) -> None:
        self.selected_id = interaction.data["values"][0]
        await self._render(interaction)

    async def _on_select_preset(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        acct = self.current_account
        if not acct:
            return
        key = interaction.data["values"][0]
        preset = PRESETS.get(key)
        if not preset:
            return
        await self.db.update_account(str(acct["id"]), {"presence": preset["presence"]})
        try:
            await self.db.set_game_sync_rpc(self.owner_id, False)
        except Exception:
            pass
        self.screen = "home"
        await self._reload()
        await self._render(interaction)

    async def _on_toggle(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        acct = self.current_account
        if not acct:
            return
        new_enabled = not bool(acct.get("enabled", False))
        await self.db.update_account(str(acct["id"]), {"enabled": new_enabled})
        await self._reload()
        await self._render(interaction)

    async def _on_edit_text(self, interaction: discord.Interaction) -> None:
        acct = self.current_account
        if not acct:
            return
        await interaction.response.send_modal(TextModal(self, acct.get("presence") or {}))

    async def _on_edit_images(self, interaction: discord.Interaction) -> None:
        acct = self.current_account
        if not acct:
            return
        await interaction.response.send_modal(ImagesModal(self, acct.get("presence") or {}))

    async def _on_edit_buttons(self, interaction: discord.Interaction) -> None:
        acct = self.current_account
        if not acct:
            return
        await interaction.response.send_modal(ButtonsModal(self, acct.get("presence") or {}))

    async def _on_edit_extras(self, interaction: discord.Interaction) -> None:
        acct = self.current_account
        if not acct:
            return
        await interaction.response.send_modal(ExtrasModal(self, acct.get("presence") or {}))

    async def _on_add_account(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        if self.add_account_cb is None:
            return
        url, err = await self.add_account_cb(self.owner_id)
        if err or not url:
            await interaction.followup.send(
                view=v2_error("Cannot add account", hint=err or "Try again shortly."),
                ephemeral=True,
            )
            return
        view = discord.ui.LayoutView(timeout=600.0)
        container = discord.ui.Container(accent_color=INVISIBLE_COLOR)
        container.add_item(
            discord.ui.TextDisplay(
                f"-# bloom · Add Account\n### {emoji('gem')} Connect another Discord account\n-# Link expires in 10 minutes · no password or token needed."
            )
        )
        row = discord.ui.ActionRow()
        row.add_item(discord.ui.Button(label="Connect Discord", style=discord.ButtonStyle.link, url=url))
        container.add_item(row)
        view.add_item(container)
        await interaction.followup.send(view=view, ephemeral=True)

    async def _on_refresh(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        self.screen = "home"
        await self._reload()
        await self._render(interaction)

    async def _on_unlink(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        acct = self.current_account
        if not acct:
            return
        aid = str(acct["id"])
        await self.workers.stop_worker(aid, remove_files=True)
        await self.db.delete_account(aid, self.owner_id)
        self.selected_id = None
        self.screen = "home"
        await self._reload()
        await self._render(interaction)
