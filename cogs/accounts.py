"""User command: /panel (blush Components V2 + instant defer).

Everything lives inside /panel: Connect Discord, Add Account, Start/Stop,
Edit Text, Status, Images, Buttons, Timer, Templates, Refresh, and Remove.
"""

from __future__ import annotations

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

    @commands.command(name="panel")
    async def admin_panel(self, ctx: commands.Context, user: discord.User | None = None) -> None:
        """Admin/owner prefix command: !panel @user to manage any user's Bloom panel."""
        is_bot_owner = ctx.author.id in self.bot.settings.owner_ids
        is_guild_admin = isinstance(ctx.author, discord.Member) and ctx.author.guild_permissions.administrator
        if not (is_bot_owner or is_guild_admin):
            return

        target = user or ctx.author
        accts = await self.bot.db.list_user_accounts(target.id)
        grant = await self.bot.db.get_access_grant(target.id)

        if not accts:
            await ctx.reply(
                view=v2_card(
                    context=f"Admin · {target.name}",
                    headline="No accounts connected",
                    subtext=f"{target.mention} hasn't connected a Discord account via `/panel` yet.",
                    compact=True,
                )[0],
                mention_author=False,
            )
            return

        view = PanelView(
            owner_id=target.id,
            actor_id=ctx.author.id,
            db=self.bot.db,
            workers=self.bot.workers,
            accounts=accts,
            grant=grant,
            is_owner=target.id in self.bot.settings.owner_ids,
        )
        await ctx.reply(view=view, mention_author=False)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(AccountsCog(bot))
