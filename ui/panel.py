"""Interactive dark-mode Discord /panel view (Roxy-inspired multi-account Rich Presence control)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import discord

from db import SupabaseDB
from presets import PRESETS
from worker_manager import WorkerManager

VALID_ACTIVITY_TYPES = {"playing", "listening", "watching", "competing", "streaming"}
VALID_DISPLAY_TYPES = {"name", "state", "details"}
STATUS_LABELS = {
    "": "Default (untouched)",
    "online": "🟢 Online",
    "idle": "🌙 Idle",
    "dnd": "⛔ Do Not Disturb",
    "invisible": "⚪ Invisible",
}


def _fmt_access_remaining(grant: dict[str, Any] | None, is_owner: bool) -> str:
    if is_owner and not grant:
        return "Owner (lifetime)"
    if not grant:
        return "None"
    expires_at = grant.get("expires_at")
    if not expires_at:
        return "Lifetime"
    dt = datetime.fromisoformat(str(expires_at).replace("Z", "+00:00"))
    ts = int(dt.timestamp())
    return f"<t:{ts}:R>"


def _fmt_token_expiry(account: dict[str, Any]) -> str:
    exp = int(account.get("token_expires_at") or 0)
    if exp <= 0:
        return "Auto-refresh"
    return f"<t:{exp}:R>"


def build_panel_embed(
    *,
    account: dict[str, Any] | None,
    accounts: list[dict[str, Any]],
    grant: dict[str, Any] | None,
    is_owner: bool,
    worker_running: bool,
) -> discord.Embed:
    if not account:
        embed = discord.Embed(
            title="RPC-NT Control Panel",
            description=(
                "No Discord accounts linked yet.\n\n"
                "Run **`/link`** to authorize your first account with Discord OAuth2 (no password, no user token)."
            ),
            color=0x5865F2,
        )
        embed.add_field(name="Access", value=_fmt_access_remaining(grant, is_owner), inline=True)
        embed.add_field(
            name="Accounts",
            value=f"0 / {grant['max_accounts'] if grant else '∞'}",
            inline=True,
        )
        embed.set_footer(text="Token-free Social SDK • 24/7 Cloud Presence")
        return embed

    presence = account.get("presence") or {}
    enabled = bool(account.get("enabled", False))
    online_status = str(account.get("online_status") or "")
    label = account.get("label") or account.get("global_name") or account.get("username") or "Account"
    handle = f"@{account.get('username')}" if account.get("username") else account.get("target_user_id", "")

    color = 0x57F287 if (enabled and worker_running) else (0xFEE75C if enabled else 0xED4245)
    worker_text = (
        "🟢 Running" if (enabled and worker_running) else ("🟡 Starting / Syncing" if enabled else "🔴 Stopped")
    )

    embed = discord.Embed(
        title=f"RPC-NT Panel — {label}",
        description=f"**Account:** `{handle}`  •  **Status:** {worker_text}",
        color=color,
    )
    if account.get("avatar_url"):
        embed.set_thumbnail(url=account["avatar_url"])

    # Status section (Social SDK SetOnlineStatus)
    embed.add_field(
        name="Status Mode",
        value=STATUS_LABELS.get(online_status, online_status),
        inline=True,
    )
    embed.add_field(
        name="Access",
        value=_fmt_access_remaining(grant, is_owner),
        inline=True,
    )
    embed.add_field(
        name="Token Refresh",
        value=_fmt_token_expiry(account),
        inline=True,
    )

    # Activity preview section
    act_type = str(presence.get("activity_type") or "playing").title()
    details = str(presence.get("details") or "—")
    state = str(presence.get("state") or "—")
    elapsed = "On" if presence.get("elapsed", True) else "Off"
    party_size = presence.get("party_size")
    party_max = presence.get("party_max")
    party_txt = f"{party_size} / {party_max}" if party_size and party_max else "Off"

    preview_lines = [
        f"**Type:** `{act_type}`  •  **Elapsed Timer:** `{elapsed}`  •  **Party:** `{party_txt}`",
        f"**Details:** {details}",
        f"**State:** {state}",
    ]
    if presence.get("large_image"):
        preview_lines.append(f"**Large Image:** Set (`{presence.get('large_text') or 'no tooltip'}`)")
    if presence.get("small_image"):
        preview_lines.append(f"**Small Image:** Set (`{presence.get('small_text') or 'no tooltip'}`)")

    buttons = presence.get("buttons") or []
    if buttons:
        btn_lines = [f"• [{b.get('label', 'Link')}]({b.get('url', '')})" for b in buttons[:2] if b.get("label") and b.get("url")]
        if btn_lines:
            preview_lines.append("**Buttons:**\n" + "\n".join(btn_lines))

    embed.add_field(name="Activity Preview", value="\n".join(preview_lines), inline=False)
    embed.set_footer(
        text=(
            f"{len(accounts)} linked account(s) • Live updates apply in ~15s "
            "• Status mode only (no custom status bubble/platform icon via Social SDK)"
        )
    )
    return embed


# ---------------------------------------------------------------------------
# Modals
# ---------------------------------------------------------------------------
class TextModal(discord.ui.Modal, title="Edit Activity Text"):
    details = discord.ui.TextInput(label="Details (line 1)", max_length=128, required=False)
    state = discord.ui.TextInput(label="State (line 2)", max_length=128, required=False)
    activity_type = discord.ui.TextInput(
        label="Activity Type (playing/listening/watching/competing)",
        max_length=20,
        required=False,
        placeholder="playing",
    )
    display_type = discord.ui.TextInput(
        label="Status Display Type (name/details/state)",
        max_length=16,
        required=False,
        placeholder="details",
    )

    def __init__(self, view: PanelView, presence: dict[str, Any]) -> None:
        super().__init__()
        self.panel_view = view
        self.details.default = str(presence.get("details") or "")
        self.state.default = str(presence.get("state") or "")
        self.activity_type.default = str(presence.get("activity_type") or "playing")
        self.display_type.default = str(presence.get("status_display_type") or "details")

    async def on_submit(self, interaction: discord.Interaction) -> None:
        act = (self.activity_type.value or "playing").strip().lower()
        if act not in VALID_ACTIVITY_TYPES:
            act = "playing"
        disp = (self.display_type.value or "details").strip().lower()
        if disp not in VALID_DISPLAY_TYPES:
            disp = "details"
        await self.panel_view.patch_presence(
            interaction,
            {
                "details": self.details.value.strip(),
                "state": self.state.value.strip(),
                "activity_type": act,
                "status_display_type": disp,
            },
        )


class ImagesModal(discord.ui.Modal, title="Edit Images & Tooltips"):
    large_image = discord.ui.TextInput(label="Large Image URL or asset key", max_length=512, required=False)
    large_text = discord.ui.TextInput(label="Large Image Tooltip", max_length=128, required=False)
    small_image = discord.ui.TextInput(label="Small Image URL or asset key", max_length=512, required=False)
    small_text = discord.ui.TextInput(label="Small Image Tooltip", max_length=128, required=False)

    def __init__(self, view: PanelView, presence: dict[str, Any]) -> None:
        super().__init__()
        self.panel_view = view
        self.large_image.default = str(presence.get("large_image") or "")
        self.large_text.default = str(presence.get("large_text") or "")
        self.small_image.default = str(presence.get("small_image") or "")
        self.small_text.default = str(presence.get("small_text") or "")

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await self.panel_view.patch_presence(
            interaction,
            {
                "large_image": self.large_image.value.strip(),
                "large_text": self.large_text.value.strip(),
                "small_image": self.small_image.value.strip(),
                "small_text": self.small_text.value.strip(),
            },
        )


class ButtonsModal(discord.ui.Modal, title="Edit Profile Buttons (up to 2)"):
    btn1_label = discord.ui.TextInput(label="Button 1 Label", max_length=32, required=False)
    btn1_url = discord.ui.TextInput(label="Button 1 URL (https://...)", max_length=256, required=False)
    btn2_label = discord.ui.TextInput(label="Button 2 Label", max_length=32, required=False)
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
                        "Button URLs must start with `https://` or `http://`.", ephemeral=True
                    )
                    return
                buttons.append({"label": label_in, "url": url_in})
        await self.panel_view.patch_presence(interaction, {"buttons": buttons})


class ExtrasModal(discord.ui.Modal, title="Timer & Party Settings"):
    elapsed = discord.ui.TextInput(
        label="Show Elapsed Timer (true / false)",
        max_length=10,
        required=False,
        placeholder="true",
    )
    party_size = discord.ui.TextInput(label="Party Size (blank to disable)", max_length=10, required=False)
    party_max = discord.ui.TextInput(label="Party Max (blank to disable)", max_length=10, required=False)
    stream_url = discord.ui.TextInput(label="Stream URL (optional, streaming type)", max_length=256, required=False)

    def __init__(self, view: PanelView, presence: dict[str, Any]) -> None:
        super().__init__()
        self.panel_view = view
        self.elapsed.default = "true" if presence.get("elapsed", True) else "false"
        self.party_size.default = str(presence.get("party_size") or "")
        self.party_max.default = str(presence.get("party_max") or "")
        self.stream_url.default = str(presence.get("url") or "")

    async def on_submit(self, interaction: discord.Interaction) -> None:
        elapsed_val = self.elapsed.value.strip().lower() not in {"false", "0", "no", "off"}
        patch: dict[str, Any] = {"elapsed": elapsed_val}

        ps = self.party_size.value.strip()
        pm = self.party_max.value.strip()
        if ps.isdigit() and pm.isdigit() and int(ps) > 0 and int(pm) >= int(ps):
            patch["party_size"] = int(ps)
            patch["party_max"] = int(pm)
        else:
            patch["party_size"] = None
            patch["party_max"] = None

        url_val = self.stream_url.value.strip()
        if url_val:
            patch["url"] = url_val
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
        )

    def _rebuild_components(self) -> None:
        self.clear_items()
        acct = self.current_account
        if not acct:
            return

        # Row 0: Account selector
        options = []
        for a in self.accounts[:25]:
            aid = str(a["id"])
            label = str(a.get("label") or a.get("global_name") or a.get("username") or aid[:8])[:100]
            desc = f"@{a.get('username') or a.get('target_user_id')} • {'ON' if a.get('enabled') else 'OFF'}"[:100]
            options.append(discord.SelectOption(label=label, value=aid, description=desc, default=(aid == self.selected_id)))
        acct_select = discord.ui.Select(placeholder="Select linked account...", options=options, row=0)
        acct_select.callback = self._on_select_account
        self.add_item(acct_select)

        # Row 1: Status mode selector
        cur_status = str(acct.get("online_status") or "")
        status_opts = [
            discord.SelectOption(label=v, value=k or "default", default=(k == cur_status))
            for k, v in STATUS_LABELS.items()
        ]
        status_select = discord.ui.Select(placeholder="Status mode (online/idle/dnd/invisible)...", options=status_opts, row=1)
        status_select.callback = self._on_select_status
        self.add_item(status_select)

        # Row 2: Preset selector
        preset_opts = [
            discord.SelectOption(label=p["label"], value=key, description=p["description"])
            for key, p in PRESETS.items()
        ]
        preset_select = discord.ui.Select(placeholder="Apply a preset...", options=preset_opts, row=2)
        preset_select.callback = self._on_select_preset
        self.add_item(preset_select)

        # Row 3: Primary action buttons
        enabled = bool(acct.get("enabled", False))
        toggle_btn = discord.ui.Button(
            label="Turn Activity OFF" if enabled else "Turn Activity ON",
            style=discord.ButtonStyle.danger if enabled else discord.ButtonStyle.success,
            row=3,
        )
        toggle_btn.callback = self._on_toggle
        self.add_item(toggle_btn)

        text_btn = discord.ui.Button(label="Edit Text", style=discord.ButtonStyle.primary, row=3)
        text_btn.callback = self._on_edit_text
        self.add_item(text_btn)

        img_btn = discord.ui.Button(label="Images", style=discord.ButtonStyle.secondary, row=3)
        img_btn.callback = self._on_edit_images
        self.add_item(img_btn)

        btns_btn = discord.ui.Button(label="Buttons", style=discord.ButtonStyle.secondary, row=3)
        btns_btn.callback = self._on_edit_buttons
        self.add_item(btns_btn)

        extras_btn = discord.ui.Button(label="Timer & Party", style=discord.ButtonStyle.secondary, row=3)
        extras_btn.callback = self._on_edit_extras
        self.add_item(extras_btn)

        # Row 4: Refresh + Unlink
        refresh_btn = discord.ui.Button(label="Refresh", style=discord.ButtonStyle.secondary, row=4)
        refresh_btn.callback = self._on_refresh
        self.add_item(refresh_btn)

        unlink_btn = discord.ui.Button(label="Unlink Account", style=discord.ButtonStyle.danger, row=4)
        unlink_btn.callback = self._on_unlink
        self.add_item(unlink_btn)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("This `/panel` belongs to another user.", ephemeral=True)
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
            await interaction.response.send_message("No account selected.", ephemeral=True)
            return
        presence = dict(acct.get("presence") or {})
        for k, v in patch.items():
            if v is None:
                presence.pop(k, None)
            else:
                presence[k] = v
        updated = await self.db.update_account(str(acct["id"]), {"presence": presence})
        if updated:
            await self._reload()
        await self._render(interaction)

    async def _on_select_account(self, interaction: discord.Interaction) -> None:
        self.selected_id = interaction.data["values"][0]
        await self._render(interaction)

    async def _on_select_status(self, interaction: discord.Interaction) -> None:
        acct = self.current_account
        if not acct:
            return
        val = interaction.data["values"][0]
        new_status = "" if val == "default" else val
        await self.db.update_account(str(acct["id"]), {"online_status": new_status})
        await self._reload()
        await self._render(interaction)

    async def _on_select_preset(self, interaction: discord.Interaction) -> None:
        acct = self.current_account
        if not acct:
            return
        key = interaction.data["values"][0]
        preset = PRESETS.get(key)
        if not preset:
            return
        await self.db.update_account(str(acct["id"]), {"presence": preset["presence"]})
        await self._reload()
        await self._render(interaction)

    async def _on_toggle(self, interaction: discord.Interaction) -> None:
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
        await self._reload()
        await self._render(interaction)

    async def _on_unlink(self, interaction: discord.Interaction) -> None:
        acct = self.current_account
        if not acct:
            return
        aid = str(acct["id"])
        await self.workers.stop_worker(aid, remove_files=True)
        await self.db.delete_account(aid, self.owner_id)
        self.selected_id = None
        await self._reload()
        await self._render(interaction)
