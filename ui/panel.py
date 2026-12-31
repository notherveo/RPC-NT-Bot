"""Ultra-clean, beginner-friendly /panel with instant defer() (zero timeouts).

Home screen has at most 4 obvious buttons:
  Turn On/Off  |  Edit  |  Status  |  More
Sub-screens keep every menu calm and readable:
  - Edit   -> Text | Images | Buttons | Timer | Back
  - Status -> Online | Idle | DND | Invisible | Back
  - More   -> Presets | Refresh | Unlink | Back
  - Presets -> dropdown + Back
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import discord

from db import SupabaseDB
from presets import PRESETS
from ui.kit import build_card, build_error, mid, stat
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
    ("online", "Online", "🟢"),
    ("idle", "Idle", "🌙"),
    ("dnd", "DND", "⛔"),
    ("invisible", "Invisible", "⚪"),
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


def build_panel_embed(
    *,
    account: dict[str, Any] | None,
    accounts: list[dict[str, Any]],
    grant: dict[str, Any] | None,
    is_owner: bool,
    worker_running: bool,
    screen: str = "home",
) -> discord.Embed:
    if not account:
        max_accts = grant["max_accounts"] if grant else "∞"
        return build_card(
            context="RPC-NT · Panel",
            headline="No accounts linked",
            subtext="Run /link to connect your first account.",
            lines=[mid(stat("Accounts", f"0/{max_accts}"), stat("Access", _fmt_access_remaining(grant, is_owner)))],
            footer="No password or user token required",
            compact=True,
        )

    presence = account.get("presence") or {}
    enabled = bool(account.get("enabled", False))
    online_status = str(account.get("online_status") or "")
    label = str(account.get("label") or account.get("global_name") or account.get("username") or "Account")
    handle = f"@{account.get('username')}" if account.get("username") else str(account.get("target_user_id", ""))
    state_label = "Running" if (enabled and worker_running) else ("Starting" if enabled else "Stopped")
    dot = "●" if (enabled and worker_running) else ("◐" if enabled else "○")
    idx = next((i + 1 for i, a in enumerate(accounts) if str(a["id"]) == str(account["id"])), 1)
    thumb = account.get("avatar_url") or None

    if screen == "status":
        return build_card(
            context=f"{handle} · Status",
            headline=f"{dot} {label}",
            subtext=f"Currently {STATUS_LABELS.get(online_status, 'Default')}",
            lines=["Pick the status dot shown on your profile."],
            thumbnail=thumb,
            footer="Takes ~5s to apply",
            compact=True,
        )

    if screen == "edit":
        act_type = str(presence.get("activity_type") or "playing").title()
        details = str(presence.get("details") or "—")
        state = str(presence.get("state") or "—")
        btns = [b for b in (presence.get("buttons") or [])[:2] if b.get("label") and b.get("url")]
        has_img = "Set" if presence.get("large_image") else "None"
        return build_card(
            context=f"{handle} · Edit Activity",
            headline=f"{dot} {label}",
            subtext="Choose what you want to change.",
            lines=[
                f"**{act_type}** · {details}",
                state,
                mid(stat("Image", has_img), stat("Buttons", len(btns)), stat("Timer", "On" if presence.get("elapsed", True) else "Off")),
            ],
            thumbnail=thumb,
            footer="Changes go live in ~15s",
            compact=True,
        )

    if screen == "more":
        return build_card(
            context=f"{handle} · More",
            headline=f"{dot} {label}",
            subtext=f"{state_label} · Access {_fmt_access_remaining(grant, is_owner)}",
            lines=["**Presets** — quick templates", "**Refresh** — update live status", "**Unlink** — remove this account"],
            thumbnail=thumb,
            footer="Use /link to add another account",
            compact=True,
        )

    if screen == "presets":
        return build_card(
            context=f"{handle} · Presets",
            headline=f"{dot} {label}",
            subtext="Pick a preset below to apply instantly.",
            lines=[f"**{p['label']}** — {p['description']}" for p in PRESETS.values()][:5],
            thumbnail=thumb,
            footer="Changes go live in ~15s",
            compact=True,
        )

    # Default: clean, calm home screen
    act_type = str(presence.get("activity_type") or "playing").title()
    details = str(presence.get("details") or "—")
    state = str(presence.get("state") or "—")
    return build_card(
        context=f"{handle} · {idx}/{len(accounts)}",
        headline=f"{dot} {label}",
        subtext=f"{state_label} · {STATUS_LABELS.get(online_status, 'Default')} · Access {_fmt_access_remaining(grant, is_owner)}",
        lines=[
            f"**{act_type}** · {details}",
            state,
        ],
        thumbnail=thumb,
        footer="Tap Edit to change text, images, or buttons",
        compact=True,
    )


# ---------------------------------------------------------------------------
# Modals (zero DB calls before send_modal -> instant popup)
# ---------------------------------------------------------------------------
class TextModal(discord.ui.Modal, title="Edit Activity"):
    name = discord.ui.TextInput(
        label="Title / App Name (overrides bloom)",
        max_length=128,
        required=False,
        placeholder="e.g. Hxmcord",
    )
    details = discord.ui.TextInput(label="Line 1 (Details)", max_length=128, required=False)
    state = discord.ui.TextInput(label="Line 2 (State)", max_length=128, required=False)
    activity_type = discord.ui.TextInput(
        label="Type (playing/listening/watching/competing)",
        max_length=20,
        required=False,
        placeholder="playing",
    )
    state_url = discord.ui.TextInput(
        label="Line 2 URL (optional, underlines text)",
        max_length=256,
        required=False,
        placeholder="https://...",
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
                        embed=build_error("Invalid URL", hint="Button URLs must start with https:// or http://."),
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
        self.party_size.default = str(presence.get("party_size") or "")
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
# Main Panel View
# ---------------------------------------------------------------------------
class PanelView(discord.ui.View):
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
        super().__init__(timeout=600)
        self.owner_id = owner_id
        self.db = db
        self.workers = workers
        self.accounts = accounts
        self.grant = grant
        self.is_owner = is_owner
        self.selected_id = selected_id or (str(accounts[0]["id"]) if accounts else None)
        self.screen = "home"
        self._rebuild_components()

    @property
    def current_account(self) -> dict[str, Any] | None:
        if not self.accounts:
            return None
        for a in self.accounts:
            if str(a["id"]) == self.selected_id:
                return a
        self.selected_id = str(self.accounts[0]["id"])
        return self.accounts[0]

    def build_embed(self) -> discord.Embed:
        acct = self.current_account
        running = self.workers.is_running(str(acct["id"])) if acct else False
        return build_panel_embed(
            account=acct,
            accounts=self.accounts,
            grant=self.grant,
            is_owner=self.is_owner,
            worker_running=running,
            screen=self.screen,
        )

    def _btn(self, label: str, style: discord.ButtonStyle, cb, *, row: int = 0, emoji: str | None = None) -> None:
        b = discord.ui.Button(label=label, style=style, row=row, emoji=emoji)
        b.callback = cb
        self.add_item(b)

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

    def _rebuild_components(self) -> None:
        self.clear_items()
        acct = self.current_account
        if not acct:
            return

        if self.screen == "status":
            cur_status = str(acct.get("online_status") or "")
            for value, label, emoji in STATUS_BUTTONS:
                self._btn(
                    label,
                    discord.ButtonStyle.primary if cur_status == value else discord.ButtonStyle.secondary,
                    self._make_status_cb(value),
                    row=0,
                    emoji=emoji,
                )
            self._btn("Back", discord.ButtonStyle.secondary, self._go("home"), row=1)
            return

        if self.screen == "edit":
            self._btn("Text", discord.ButtonStyle.primary, self._on_edit_text, row=0)
            self._btn("Images", discord.ButtonStyle.secondary, self._on_edit_images, row=0)
            self._btn("Buttons", discord.ButtonStyle.secondary, self._on_edit_buttons, row=0)
            self._btn("Timer", discord.ButtonStyle.secondary, self._on_edit_extras, row=0)
            self._btn("Back", discord.ButtonStyle.secondary, self._go("home"), row=1)
            return

        if self.screen == "more":
            self._btn("Presets", discord.ButtonStyle.primary, self._go("presets"), row=0)
            self._btn("Refresh", discord.ButtonStyle.secondary, self._on_refresh, row=0)
            self._btn("Unlink", discord.ButtonStyle.danger, self._on_unlink, row=0)
            self._btn("Back", discord.ButtonStyle.secondary, self._go("home"), row=1)
            return

        if self.screen == "presets":
            preset_opts = [
                discord.SelectOption(label=p["label"], value=key, description=p["description"])
                for key, p in PRESETS.items()
            ]
            preset_select = discord.ui.Select(placeholder="Choose a preset...", options=preset_opts, row=0)
            preset_select.callback = self._on_select_preset
            self.add_item(preset_select)
            self._btn("Back", discord.ButtonStyle.secondary, self._go("more"), row=1)
            return

        # HOME: max 1 account switcher (only if 2+ accounts) + 4 obvious buttons
        if len(self.accounts) > 1:
            options = []
            for a in self.accounts[:25]:
                aid = str(a["id"])
                label = str(a.get("label") or a.get("global_name") or a.get("username") or aid[:8])[:100]
                desc = f"@{a.get('username') or a.get('target_user_id')} · {'On' if a.get('enabled') else 'Off'}"[:100]
                options.append(discord.SelectOption(label=label, value=aid, description=desc, default=(aid == self.selected_id)))
            acct_select = discord.ui.Select(placeholder="Switch account...", options=options, row=0)
            acct_select.callback = self._on_select_account
            self.add_item(acct_select)

        enabled = bool(acct.get("enabled", False))
        self._btn(
            "Turn Off" if enabled else "Turn On",
            discord.ButtonStyle.danger if enabled else discord.ButtonStyle.success,
            self._on_toggle,
            row=1,
        )
        self._btn("Edit", discord.ButtonStyle.primary, self._go("edit"), row=1)
        self._btn("Status", discord.ButtonStyle.secondary, self._go("status"), row=1)
        self._btn("More", discord.ButtonStyle.secondary, self._go("more"), row=1)

    def _go(self, target: str):
        async def _cb(interaction: discord.Interaction) -> None:
            self.screen = target
            await self._render(interaction)
        return _cb

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message(
                embed=build_error("Not your panel", hint="Run /panel to open your own."),
                ephemeral=True,
            )
            return False
        return True

    async def _reload(self) -> None:
        self.accounts = await self.db.list_user_accounts(self.owner_id)
        self.grant = await self.db.get_access_grant(self.owner_id)
        self._rebuild_components()

    async def _render(self, interaction: discord.Interaction) -> None:
        self._rebuild_components()
        embed = self.build_embed()
        if interaction.response.is_done():
            await interaction.edit_original_response(embed=embed, view=self)
        else:
            await interaction.response.edit_message(embed=embed, view=self)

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
