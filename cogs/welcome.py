"""Private-bot guild lock, auto-welcome DM, and 'Ask Access' ticket channels (Components V2)."""

from __future__ import annotations

import logging
import re

import discord
from discord import app_commands
from discord.ext import commands

from ui.emojis import emoji
from ui.kit import INVISIBLE_COLOR, mid, stat, v2_card, v2_error, v2_success

log = logging.getLogger("rpc-bot.welcome")


def _slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9-]+", "-", name.lower()).strip("-")
    return (s[:24] or "user")


def build_welcome_view(
    *,
    context: str,
    thumbnail: str | None = None,
) -> discord.ui.LayoutView:
    """Real /blush Components V2 welcome card with Ask Access button nested inside."""
    view, container = v2_card(
        context=context,
        headline=f"{emoji('gem')} Hey, I'm bloom",
        subtext="A cozy daylight greenhouse that keeps blooming even when Discord is closed.",
        lines=[
            "Tend blooms at **bloom.theveo.wtf**. Members with access can also keep a custom vibe glowing on their profile from `/panel`.",
            mid(stat("Game", "bloom.theveo.wtf"), stat("Panel", "/panel"), stat("Access", "Invite-only")),
        ],
        thumbnail=thumbnail,
        footer="Tap Ask Access to open a private ticket with the owners",
        compact=True,
        timeout=None,
    )
    row = discord.ui.ActionRow()
    row.add_item(
        discord.ui.Button(
            label="Ask Access",
            style=discord.ButtonStyle.primary,
            custom_id="bloom:ask_access",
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
    return view


def build_ticket_view(
    *,
    user: discord.abc.User,
    owner_mentions: list[str],
) -> discord.ui.LayoutView:
    view, container = v2_card(
        context=f"{user.name} · Access Request",
        headline=f"{emoji('red_tick')} Request opened",
        subtext=f"{user.mention} is asking for bloom hosting access.",
        lines=[
            stat("Status", "Pending"),
            f"Owners: {' '.join(owner_mentions) or 'Not configured'}",
        ],
        thumbnail=user.display_avatar.url,
        footer="Review Terms before activating · /access @user time to grant · Close Ticket when done",
        compact=True,
        timeout=None,
    )
    row = discord.ui.ActionRow()
    row.add_item(
        discord.ui.Button(
            label="Close Ticket",
            style=discord.ButtonStyle.danger,
            custom_id="bloom:close_ticket",
        )
    )
    row.add_item(
        discord.ui.Button(
            label="Terms",
            style=discord.ButtonStyle.link,
            url="https://bloom.theveo.wtf/terms",
        )
    )
    container.add_item(row)
    return view


class WelcomeCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    async def _enforce_guild(self, guild: discord.Guild) -> bool:
        if guild.id == self.bot.settings.allowed_guild_id:
            return True
        log.warning("Unauthorized guild %s (%s) — leaving immediately.", guild.name, guild.id)
        try:
            await guild.leave()
        except Exception as exc:
            log.warning("Failed to leave guild %s: %s", guild.id, exc)
        view, _ = v2_card(
            context="bloom · Security",
            headline=f"{emoji('warning')} Left unauthorized server",
            subtext=f"Someone added the private bot to **{guild.name}**.",
            lines=[mid(stat("Guild ID", guild.id), stat("Members", guild.member_count or "?"))],
            footer="Only /blush is allowed to host this bot",
            compact=True,
        )
        for oid in self.bot.settings.owner_ids:
            await self.bot._send_dm_view(oid, view)
        return False

    async def _handle_ask_access(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        guild_id = self.bot.settings.allowed_guild_id
        cat_id = self.bot.settings.ticket_category_id

        guild = self.bot.get_guild(guild_id)
        if guild is None:
            try:
                guild = await self.bot.fetch_guild(guild_id)
            except Exception:
                await interaction.followup.send(
                    view=v2_error("Server unavailable", hint="Could not reach /blush right now."),
                    ephemeral=True,
                )
                return

        category = guild.get_channel(cat_id)
        if category is None:
            try:
                fetched = await guild.fetch_channel(cat_id)
                if isinstance(fetched, discord.CategoryChannel):
                    category = fetched
            except Exception:
                category = None

        if not isinstance(category, discord.CategoryChannel):
            await interaction.followup.send(
                view=v2_error("Ticket category missing", hint="Please notify a bot owner."),
                ephemeral=True,
            )
            return

        topic_marker = f"bloom-ticket:{interaction.user.id}"
        for existing in category.text_channels:
            if existing.topic == topic_marker:
                view, _ = v2_card(
                    context="bloom · Access",
                    headline="Ticket already open",
                    subtext=f"Head to {existing.mention} to continue your request.",
                    compact=True,
                )
                await interaction.followup.send(view=view, ephemeral=True)
                return

        overwrites: dict[discord.abc.Snowflake, discord.PermissionOverwrite] = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
        }
        if guild.me is not None:
            overwrites[guild.me] = discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                manage_channels=True,
                read_message_history=True,
                embed_links=True,
            )

        try:
            requester = guild.get_member(interaction.user.id) or await guild.fetch_member(interaction.user.id)
            overwrites[requester] = discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                read_message_history=True,
            )
        except Exception:
            await interaction.followup.send(
                view=v2_error("Join /blush first", hint="You must be in /blush to open an access request."),
                ephemeral=True,
            )
            return

        owner_mentions: list[str] = []
        for oid in self.bot.settings.owner_ids:
            owner_mentions.append(f"<@{oid}>")
            try:
                owner_member = guild.get_member(oid) or await guild.fetch_member(oid)
                overwrites[owner_member] = discord.PermissionOverwrite(
                    view_channel=True,
                    send_messages=True,
                    read_message_history=True,
                    manage_messages=True,
                )
            except Exception:
                continue

        channel_name = f"access-{_slug(interaction.user.name)}"
        try:
            channel = await guild.create_text_channel(
                name=channel_name,
                category=category,
                topic=topic_marker,
                overwrites=overwrites,
                reason=f"bloom access request by {interaction.user}",
            )
        except Exception as exc:
            log.warning("Could not create ticket channel: %s", exc)
            await interaction.followup.send(
                view=v2_error("Could not create channel", hint="Bot needs Manage Channels permission in that category."),
                ephemeral=True,
            )
            return

        await channel.send(view=build_ticket_view(user=interaction.user, owner_mentions=owner_mentions))
        await interaction.followup.send(
            view=v2_success("Request created", detail=f"Opened {channel.mention} with the owners."),
            ephemeral=True,
        )

    async def _handle_close_ticket(self, interaction: discord.Interaction) -> None:
        ch = interaction.channel
        if not isinstance(ch, discord.TextChannel):
            return
        topic = ch.topic or ""
        is_owner = interaction.user.id in self.bot.settings.owner_ids
        is_opener = topic == f"bloom-ticket:{interaction.user.id}"
        if not (is_owner or is_opener):
            await interaction.response.send_message(
                view=v2_error("Cannot close", hint="Only the ticket opener or bot owners can close this."),
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            view=v2_success("Closing ticket", detail="Deleting this channel...")
        )
        try:
            await ch.delete(reason=f"Closed by {interaction.user}")
        except Exception as exc:
            log.warning("Failed to delete ticket channel %s: %s", ch.id, exc)

    @commands.Cog.listener()
    async def on_interaction(self, interaction: discord.Interaction) -> None:
        if interaction.type != discord.InteractionType.component:
            return
        cid = (interaction.data or {}).get("custom_id")
        if cid == "bloom:ask_access":
            await self._handle_ask_access(interaction)
        elif cid == "bloom:close_ticket":
            await self._handle_close_ticket(interaction)

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        for guild in list(self.bot.guilds):
            await self._enforce_guild(guild)

    @commands.Cog.listener()
    async def on_guild_join(self, guild: discord.Guild) -> None:
        await self._enforce_guild(guild)

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        if member.bot or member.guild.id != self.bot.settings.allowed_guild_id:
            return
        try:
            await member.send(
                view=build_welcome_view(
                    context=f"{member.name} · Welcome",
                    thumbnail=member.display_avatar.url,
                )
            )
            log.info("Sent welcome DM to %s (%s)", member, member.id)
        except Exception as exc:
            log.debug("Could not welcome-DM %s: %s", member.id, exc)

    @app_commands.command(name="setup-welcome", description="Post the bloom welcome + Ask Access panel here (owner only).")
    async def setup_welcome(self, interaction: discord.Interaction) -> None:
        if interaction.user.id not in self.bot.settings.owner_ids:
            await interaction.response.send_message(
                view=v2_error("Owner only", hint="Only bot owners can run this command."),
                ephemeral=True,
            )
            return
        await interaction.response.defer(ephemeral=True)
        await interaction.channel.send(
            view=build_welcome_view(context="/blush · Bloom")
        )
        await interaction.followup.send(
            view=v2_success("Welcome card posted"),
            ephemeral=True,
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(WelcomeCog(bot))
