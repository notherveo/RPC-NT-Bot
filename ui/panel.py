"""Blush-style Components V2 /panel — clean, minimal, instant defer().

Home screen: 1 crisp Container card + max 4 obvious buttons inside the card:
  Turn On/Off  |  Edit  |  Status  |  More
Sub-screens:
  - Edit    -> Text | Images | Buttons | Timer | Back
  - Status  -> Online | Idle | DND | Invisible | Back
  - More    -> Presets | Refresh | Unlink | Back
  - Presets -> dropdown + Back
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import discord

from db import SupabaseDB
from presets import PRESETS
from ui.emojis import emoji, partial
from ui.kit import INVISIBLE_COLOR, mid, stat, v2_error
from worker_manager import WorkerManager

VALID_ACTIVITY_TYPES = {"playing", "listening", "watching", "competing"}
STATUS_LABELS = {
    "": "Default",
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
# Modals (zero DB calls before send_modal -> instant popup)
# ---------------------------------------------------------------------------
class TextModal(discord.ui.Modal, title="Edit Activity"):
    name = discord.ui.TextInput(
        label="Title / App Name (overrides bloom)",
        max_length=128,
        required=False,
        placeholder="e.g. /blush",
    )
    details = discord.ui.TextInput(label="Line 1 (Details)", max_length=128, required=False)
    state = discord.ui.TextInput(label="Line 2 (State)", max_length=128, required=False)
    activity_type = discord.ui.TextInput(
        label="Type (playing/listening/watching/competing)",
        max_length=20,
        required=False,
        placeholder="listening",
    )
    state_url = discord.ui.TextInput(
        label="Line 2 URL (optional, underlines text)",
        max_length=256,
        required=False,
        placeholder="https://bloom.theveo.wtf",
    )

    def __init__(self, view: PanelView, presence: dict[str, Any]) -> None:
        super().__init__()
        self.panel_view = view
        self.name.default = str(presence.get("name") or "")
        self.details.default = str(presence.get("details") or "")
        self.state.default = str(presence.get("state") or "")
        self.activity_type.default = str(presence.get("activity_type") or "playing")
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


class ImagesModal(discord.ui.Modal, title="Edit Images"):
    large_image = discord.ui.TextInput(
        label="Large Image (direct i.ibb.co URL or key)",
        max_length=256,
        required=False,
        placeholder="https://i.ibb.co/xxxxx/image.png",
    )
    large_text = discord.ui.TextInput(label="Large Image Tooltip", max_length=128, required=False)
    small_image = discord.ui.TextInput(
        label="Small Image (direct i.ibb.co URL or key)",
        max_length=256,
        required=False,
        placeholder="https://i.ibb.co/xxxxx/icon.png",
    )
    small_text = discord.ui.TextInput(label="Small Image Tooltip", max_length=128, required=False)

    def __init__(self, view: PanelView, presence: dict[str, Any]) -> None:
        super().__init__()
        self.panel_view = view
        self.large_image.default = str(presence.get("large_image") or "")
        self.large_text.default = str(presence.get("large_text") or "")
        self.small_image.default = str(presence.get("small_image") or "")
        self.small_text.default = str(presence.get("small_text") or "")

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        await self.panel_view.patch_presence(
            interaction,
            {
                "large_image": self.large_image.value.strip(),
                "large_text": self.large_text.value.strip(),
                "small_image": self.small_image.value.strip(),
                "small_text": self.small_text.value.strip(),
            },
        )


class ButtonsModal(discord.ui.Modal, title="Edit Buttons (up to 2)"):
    btn1_label = discord.ui.TextInput(label="Button 1 Label (2-31 chars)", max_length=31, required=False)
    btn1_url = discord.ui.TextInput(label="Button 1 URL (https://...)", max_length=256, required=False)
    btn2_label = discord.ui.TextInput(label="Button 2 Label (2-31 chars)", max_length=31, required=False)
    btn2_url = discord.ui.TextInput(label="Button 2 URL (https://...)", max_length=256, required=False)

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
                        view=v2_error("Invalid URL", hint="Button URLs must start with https:// or http://."),
                        ephemeral=True,
                    )
                    return
                buttons.append({"label": label_in, "url": url_in})
        await interaction.response.defer()
        await self.panel_view.patch_presence(interaction, {"buttons": buttons})


class ExtrasModal(discord.ui.Modal, title="Timer & Party"):
    elapsed = discord.ui.TextInput(
        label="Elapsed Timer (true / false)",
        max_length=10,
        required=False,
        placeholder="true",
    )
    party_size = discord.ui.TextInput(label="Party Size (blank to hide)", max_length=10, required=False)
    party_max = discord.ui.TextInput(label="Party Max (blank to hide)", max_length=10, required=False)

    def __init__(self, view: PanelView, presence: dict[str, Any]) -> None:
        super().__init__()
        self.panel_view = view
        self.elapsed.default = "true" if presence.get("elapsed", True) else "false"
        ps = presence.get("party_size")
        if isinstance(ps, list) and len(ps) == 2:
            self.party_size.default = str(ps[0])
            self.party_max.default = str(ps[1])
        else:
            self.party_size.default = str(ps or "")
            self.party_max.default = str(presence.get("party_max") or "")

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        elapsed_val = self.elapsed.value.strip().lower() not in {"false", "0", "no", "off"}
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
# Components V2 PanelView (exact /blush Container + Section + Separator look)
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
    ) -> None:
        super().__init__(timeout=600.0)
        self.owner_id = owner_id
        self.db = db
        self.workers = workers
        self.accounts = accounts
        self.grant = grant
        self.is_owner = is_owner
        self.selected_id = selected_id or (str(accounts[0]["id"]) if accounts else None)
        self.screen = "home"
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
                f"-# bloom · Panel\n"
                f"### {emoji('warning')} No accounts linked\n"
                f"-# Run /link to connect your first account."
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
            container.add_item(discord.ui.TextDisplay("-# Official OAuth2 · no password or user token"))
            return

        presence = acct.get("presence") or {}
        enabled = bool(acct.get("enabled", False))
        running = self.workers.is_running(str(acct["id"]))
        online_status = str(acct.get("online_status") or "")
        label = str(acct.get("label") or acct.get("global_name") or acct.get("username") or "Account")
        handle = f"@{acct.get('username')}" if acct.get("username") else str(acct.get("target_user_id", ""))
        state_label = "Running" if (enabled and running) else ("Starting" if enabled else "Stopped")
        dot = emoji("dot_on") if (enabled and running) else emoji("dot_off")
        idx = next((i + 1 for i, a in enumerate(self.accounts) if str(a["id"]) == str(acct["id"])), 1)
        thumb = acct.get("avatar_url") or None

        act_type = str(presence.get("activity_type") or "playing").title()
        details = str(presence.get("details") or "—")
        state = str(presence.get("state") or "—")
        btns = [b for b in (presence.get("buttons") or [])[:2] if b.get("label") and b.get("url")]
        has_img = "Set" if presence.get("large_image") else "None"

        if self.screen == "status":
            head = f"-# {handle} · Status\n### {dot} {label}\n-# Currently {STATUS_LABELS.get(online_status, 'Default')}"
            body = "Pick the status dot shown on your profile."
            footer = "Applies in ~5 seconds"
        elif self.screen == "edit":
            head = f"-# {handle} · Edit Activity\n### {dot} {label}\n-# Choose what you want to update."
            body = (
                f"**{act_type}** · {details}\n"
                f"{state}\n"
                f"{mid(stat('Image', has_img), stat('Buttons', len(btns)), stat('Timer', 'On' if presence.get('elapsed', True) else 'Off'))}"
            )
            footer = "Changes go live in ~15 seconds"
        elif self.screen == "more":
            head = f"-# {handle} · More\n### {dot} {label}\n-# {state_label} · Access {_fmt_access_remaining(self.grant, self.is_owner)}"
            body = "**Presets** · quick templates   **Refresh** · sync status   **Unlink** · remove account"
            footer = "Play the greenhouse game anytime at bloom.theveo.wtf"
        elif self.screen == "presets":
            head = f"-# {handle} · Presets\n### {emoji('gift')} {label}\n-# Choose a template to apply immediately."
            body = "\n".join(f"**{p['label']}** · {p['description']}" for p in PRESETS.values())
            footer = "Changes go live in ~15 seconds"
        else:
            head = (
                f"-# {handle} · {idx}/{len(self.accounts)}\n"
                f"### {dot} {label}\n"
                f"-# {state_label} · {STATUS_LABELS.get(online_status, 'Default')} · Access {_fmt_access_remaining(self.grant, self.is_owner)}"
            )
            body = f"**{act_type}** · {details}\n{state}"
            footer = "Tap Edit to change text, images, or buttons"

        # 1 · Header beside avatar (Section)
        if thumb:
            container.add_item(discord.ui.Section(head, accessory=discord.ui.Thumbnail(thumb)))
        else:
            container.add_item(discord.ui.TextDisplay(head))

        # 2 · Single clean divider
        container.add_item(discord.ui.Separator(spacing=discord.SeparatorSpacing.small))

        # 3 · Body lines
        container.add_item(discord.ui.TextDisplay(body))

        # 4 · Controls (inside the same container — pure /blush feel)
        if self.screen == "status":
            row = discord.ui.ActionRow()
            cur_status = online_status
            for value, s_label in STATUS_BUTTONS:
                row.add_item(
                    self._btn(
                        s_label,
                        discord.ButtonStyle.primary if cur_status == value else discord.ButtonStyle.secondary,
                        self._make_status_cb(value),
                        emoji_name=value,
                    )
                )
            container.add_item(row)
            back_row = discord.ui.ActionRow()
            back_row.add_item(self._btn("Back", discord.ButtonStyle.secondary, self._go("home")))
            container.add_item(back_row)
        elif self.screen == "edit":
            row = discord.ui.ActionRow()
            row.add_item(self._btn("Text", discord.ButtonStyle.primary, self._on_edit_text))
            row.add_item(self._btn("Images", discord.ButtonStyle.secondary, self._on_edit_images))
            row.add_item(self._btn("Buttons", discord.ButtonStyle.secondary, self._on_edit_buttons))
            row.add_item(self._btn("Timer", discord.ButtonStyle.secondary, self._on_edit_extras))
            container.add_item(row)
            back_row = discord.ui.ActionRow()
            back_row.add_item(self._btn("Back", discord.ButtonStyle.secondary, self._go("home")))
            container.add_item(back_row)
        elif self.screen == "more":
            row = discord.ui.ActionRow()
            row.add_item(self._btn("Presets", discord.ButtonStyle.primary, self._go("presets"), emoji_name="gift"))
            row.add_item(self._btn("Refresh", discord.ButtonStyle.secondary, self._on_refresh))
            row.add_item(self._btn("Unlink", discord.ButtonStyle.danger, self._on_unlink))
            container.add_item(row)
            back_row = discord.ui.ActionRow()
            back_row.add_item(self._btn("Back", discord.ButtonStyle.secondary, self._go("home")))
            back_row.add_item(
                discord.ui.Button(label="Play Bloom", style=discord.ButtonStyle.link, url="https://bloom.theveo.wtf/")
            )
            container.add_item(back_row)
        elif self.screen == "presets":
            preset_opts = [
                discord.SelectOption(label=p["label"], value=key, description=p["description"])
                for key, p in PRESETS.items()
            ]
            select = discord.ui.Select(placeholder="Choose a preset...", options=preset_opts)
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
                    "Turn Off" if enabled else "Turn On",
                    discord.ButtonStyle.danger if enabled else discord.ButtonStyle.success,
                    self._on_toggle,
                )
            )
            row.add_item(self._btn("Edit", discord.ButtonStyle.primary, self._go("edit")))
            row.add_item(self._btn("Status", discord.ButtonStyle.secondary, self._go("status")))
            row.add_item(self._btn("More", discord.ButtonStyle.secondary, self._go("more")))
            container.add_item(row)

        # 5 · Muted footer (no divider above)
        container.add_item(discord.ui.TextDisplay(f"-# {footer}"))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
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
