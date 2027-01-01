"""User commands: /play, /link, /accounts, /panel (blush Components V2 + instant defer)."""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

import discord
from discord import app_commands
from discord.ext import commands

from oauth import build_authorize_url, make_pkce, make_state
from ui.emojis import emoji
from ui.kit import mid, stat, v2_card, v2_error
from ui.panel import PanelView


class AccountsCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    async def _ensure_access(self, interaction: discord.Interaction) -> tuple[bool, dict | None]:
        allowed, grant = await self.bot.db.has_active_access(interaction.user.id, self.bot.settings.owner_ids)
        if not allowed:
            await interaction.followup.send(
                view=v2_error(
                    "No active access",
                    hint="Ask the bot owner to run /access for you.",
                ),
                ephemeral=True,
            )
            return False, None
        if not await self.bot.has_required_role(interaction.user.id):
            await interaction.followup.send(
                view=v2_error(
                    "Access suspended",
                    hint="You are missing the required role in /blush.",
                    footer="Get the role back to resume automatically",
                ),
                ephemeral=True,
            )
            return False, None
        return True, grant

    @app_commands.command(name="play", description="Open Bloom linked to your Discord account with cloud save.")
    async def play(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        raw_token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(raw_token.encode("ascii")).hexdigest()
        expires_at = datetime.now(timezone.utc) + timedelta(minutes=10)
        display_name = getattr(interaction.user, "display_name", None) or interaction.user.name

        try:
            await self.bot.db.create_game_magic_link(
                token_hash=token_hash,
                discord_user_id=interaction.user.id,
                username=interaction.user.name,
                display_name=display_name,
                avatar_url=interaction.user.display_avatar.url,
                expires_at=expires_at,
            )
        except Exception:
            await interaction.followup.send(
                view=v2_error(
                    "Cloud link not ready yet",
                    hint="Run supabase/game_schema.sql and deploy bloom-sync first.",
                ),
                ephemeral=True,
            )
            return

        play_url = f"https://bloom.theveo.wtf/?link={raw_token}"
        view, container = v2_card(
            context=f"{interaction.user.name} · Greenhouse",
            headline=f"{emoji('gem')} Open your greenhouse",
            subtext="One-click link — syncs your petals, planters, and cozy vibe across devices.",
            lines=[
                mid(
                    stat("Link expires", f"<t:{int(expires_at.timestamp())}:R>"),
                    stat("Control", "/panel"),
                )
            ],
            thumbnail=interaction.user.display_avatar.url,
            footer="One-time link · profile syncing requires active /blush access",
            compact=True,
        )
        row = discord.ui.ActionRow()
        row.add_item(discord.ui.Button(label="Open My Greenhouse", style=discord.ButtonStyle.link, url=play_url))
        container.add_item(row)
        await interaction.followup.send(view=view, ephemeral=True)

    @app_commands.command(name="link", description="Link a Discord account using OAuth2 (no password or user token).")
    @app_commands.describe(label="Optional nickname for this account inside /panel (e.g. Main, Alt)")
    async def link(self, interaction: discord.Interaction, label: str | None = None) -> None:
        await interaction.response.defer(ephemeral=True)
        allowed, grant = await self._ensure_access(interaction)
        if not allowed:
            return

        if grant is None and interaction.user.id in self.bot.settings.owner_ids:
            grant = await self.bot.db.upsert_access_grant(
                discord_user_id=interaction.user.id,
                granted_by=interaction.user.id,
                expires_at=None,
                max_accounts=25,
                note="Auto-created owner grant",
            )

        accounts = await self.bot.db.list_user_accounts(interaction.user.id)
        max_accounts = int(grant["max_accounts"]) if grant else self.bot.settings.default_max_accounts
        if len(accounts) >= max_accounts:
            await interaction.followup.send(
                view=v2_error(
                    "Account limit reached",
                    hint=f"You have {len(accounts)}/{max_accounts} linked accounts.",
                    footer="Unlink one inside /panel to add another",
                ),
                ephemeral=True,
            )
            return

        verifier, challenge = make_pkce()
        state = make_state()
        expires_at = datetime.now(timezone.utc) + timedelta(minutes=10)

        await self.bot.db.create_oauth_state(
            state=state,
            owner_user_id=interaction.user.id,
            code_verifier=verifier,
            account_label=(label or "").strip()[:40],
            redirect_uri=self.bot.settings.oauth_redirect_uri,
            client_id=self.bot.settings.client_id,
            expires_at=expires_at,
        )

        auth_url = build_authorize_url(
            client_id=self.bot.settings.client_id,
            redirect_uri=self.bot.settings.oauth_redirect_uri,
            scopes=self.bot.settings.oauth_scopes,
            state=state,
            code_challenge=challenge,
        )

        view, container = v2_card(
            context=f"{interaction.user.name} · Link",
            headline=f"{emoji('gem')} Authorize account",
            subtext="Official OAuth2 PKCE · no password or user token.",
            lines=[
                mid(
                    stat("Accounts", f"{len(accounts)}/{max_accounts}"),
                    stat("Expires", f"<t:{int(expires_at.timestamp())}:R>"),
                )
            ],
            thumbnail=interaction.user.display_avatar.url,
            footer="One-time link · run /panel after authorizing",
            compact=True,
        )
        row = discord.ui.ActionRow()
        row.add_item(discord.ui.Button(label="Authorize with Discord", style=discord.ButtonStyle.link, url=auth_url))
        container.add_item(row)
        await interaction.followup.send(view=view, ephemeral=True)

    @app_commands.command(name="accounts", description="List your linked Discord accounts and their status.")
    async def accounts(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        allowed, grant = await self._ensure_access(interaction)
        if not allowed:
            return
        accts = await self.bot.db.list_user_accounts(interaction.user.id)
        if not accts:
            view, _ = v2_card(
                context=f"{interaction.user.name} · Accounts",
                headline="No accounts linked",
                subtext="Run /link to add your first account.",
                compact=True,
            )
            await interaction.followup.send(view=view, ephemeral=True)
            return

        lines = []
        for a in accts:
            aid = str(a["id"])
            running = self.bot.workers.is_running(aid)
            enabled = bool(a.get("enabled", False))
            dot = emoji("dot_on") if (enabled and running) else emoji("dot_off")
            label = a.get("label") or a.get("global_name") or a.get("username") or aid[:8]
            handle = f"@{a.get('username')}" if a.get("username") else a.get("target_user_id", "")
            status = a.get("online_status") or "default"
            lines.append(mid(f"{dot} **{label}**", handle, stat("Status", status)))

        limit = grant["max_accounts"] if grant else "∞"
        view, _ = v2_card(
            context=f"{interaction.user.name} · Accounts",
            headline=f"{len(accts)}/{limit} linked",
            lines=lines,
            thumbnail=interaction.user.display_avatar.url,
            footer="Open /panel to edit or toggle any account",
            compact=True,
        )
        await interaction.followup.send(view=view, ephemeral=True)

    @app_commands.command(name="panel", description="Open your Bloom profile & status panel.")
    async def panel(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        allowed, grant = await self._ensure_access(interaction)
        if not allowed:
            return
        accts = await self.bot.db.list_user_accounts(interaction.user.id)

        # One-command onboarding: if no account is linked yet, build a 1-click Connect URL right inside /panel
        connect_url: str | None = None
        if not accts:
            if grant is None and interaction.user.id in self.bot.settings.owner_ids:
                grant = await self.bot.db.upsert_access_grant(
                    discord_user_id=interaction.user.id,
                    granted_by=interaction.user.id,
                    expires_at=None,
                    max_accounts=25,
                    note="Auto-created owner grant",
                )
            verifier, challenge = make_pkce()
            state = make_state()
            expires_at = datetime.now(timezone.utc) + timedelta(minutes=10)
            await self.bot.db.create_oauth_state(
                state=state,
                owner_user_id=interaction.user.id,
                code_verifier=verifier,
                account_label="",
                redirect_uri=self.bot.settings.oauth_redirect_uri,
                client_id=self.bot.settings.client_id,
                expires_at=expires_at,
            )
            connect_url = build_authorize_url(
                client_id=self.bot.settings.client_id,
                redirect_uri=self.bot.settings.oauth_redirect_uri,
                scopes=self.bot.settings.oauth_scopes,
                state=state,
                code_challenge=challenge,
            )

        view = PanelView(
            owner_id=interaction.user.id,
            db=self.bot.db,
            workers=self.bot.workers,
            accounts=accts,
            grant=grant,
            is_owner=interaction.user.id in self.bot.settings.owner_ids,
            connect_url=connect_url,
        )
        await interaction.followup.send(view=view, ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(AccountsCog(bot))
