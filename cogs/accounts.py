"""User commands: /play, /panel (blush Components V2 + instant defer).

Redundant /link and /accounts commands were removed — connecting, switching,
and adding alt accounts all live right inside /panel.
"""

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

    async def _build_connect_url(self, user_id: int, grant: dict | None, *, label: str = "") -> tuple[str | None, str | None]:
        """Create a 10-minute PKCE OAuth2 URL if user is below max_accounts."""
        if grant is None and user_id in self.bot.settings.owner_ids:
            grant = await self.bot.db.upsert_access_grant(
                discord_user_id=user_id,
                granted_by=user_id,
                expires_at=None,
                max_accounts=25,
                note="Auto-created owner grant",
            )
        accounts = await self.bot.db.list_user_accounts(user_id)
        max_accounts = int(grant["max_accounts"]) if grant else self.bot.settings.default_max_accounts
        if len(accounts) >= max_accounts:
            return None, f"You have {len(accounts)}/{max_accounts} linked accounts. Remove one in /panel first."

        verifier, challenge = make_pkce()
        state = make_state()
        expires_at = datetime.now(timezone.utc) + timedelta(minutes=10)
        await self.bot.db.create_oauth_state(
            state=state,
            owner_user_id=user_id,
            code_verifier=verifier,
            account_label=label.strip()[:40],
            redirect_uri=self.bot.settings.oauth_redirect_uri,
            client_id=self.bot.settings.client_id,
            expires_at=expires_at,
        )
        url = build_authorize_url(
            client_id=self.bot.settings.client_id,
            redirect_uri=self.bot.settings.oauth_redirect_uri,
            scopes=self.bot.settings.oauth_scopes,
            state=state,
            code_challenge=challenge,
        )
        return url, None

    @app_commands.command(name="panel", description="Open your Bloom profile & status panel.")
    async def panel(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        allowed, grant = await self._ensure_access(interaction)
        if not allowed:
            return
        accts = await self.bot.db.list_user_accounts(interaction.user.id)

        connect_url: str | None = None
        if not accts:
            connect_url, _ = await self._build_connect_url(interaction.user.id, grant)

        async def add_account_cb(uid: int) -> tuple[str | None, str | None]:
            g = await self.bot.db.get_access_grant(uid)
            return await self._build_connect_url(uid, g)

        view = PanelView(
            owner_id=interaction.user.id,
            db=self.bot.db,
            workers=self.bot.workers,
            accounts=accts,
            grant=grant,
            is_owner=interaction.user.id in self.bot.settings.owner_ids,
            connect_url=connect_url,
            add_account_cb=add_account_cb,
        )
        await interaction.followup.send(view=view, ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(AccountsCog(bot))
