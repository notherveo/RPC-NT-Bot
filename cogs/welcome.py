"""Private-bot guild lock, auto-welcome DM, and 'Ask Access' ticket channels."""

from __future__ import annotations

import logging
import re

import discord
from discord import app_commands
from discord.ext import commands

from ui.emojis import emoji
from ui.kit import build_card, build_error, build_success, mid, stat

log = logging.getLogger("rpc-bot.welcome")


def _slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9-]+", "-", name.lower()).strip("-")
    return (s[:24] or "user")


class CloseTicketView(discord.ui.View):
    def __init__(self, bot: commands.Bot) -> None:
        super().__init__(timeout=None)
        self.bot = bot

    @discord.ui.button(
        label="Close Ticket",
        style=discord.ButtonStyle.danger,
        custom_id="bloom:close_ticket",
    )
    async def close_ticket(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        ch = interaction.channel
        if not isinstance(ch, discord.TextChannel):
            return
        topic = ch.topic or ""
        is_owner = interaction.user.id in self.bot.settings.owner_ids
        is_opener = topic == f"bloom-ticket:{interaction.user.id}"
        if not (is_owner or is_opener):
            await interaction.response.send_message(
                embed=build_error("Cannot close", hint="Only the ticket opener or bot owners can close this."),
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            embed=build_success("Closing ticket...", detail="This channel will be deleted in a few seconds.")
        )
        try:
            await ch.delete(reason=f"Closed by {interaction.user}")
        except Exception as exc:
            log.warning("Failed to delete ticket channel %s: %s", ch.id, exc)


class AskAccessView(discord.ui.View):
    def __init__(self, bot: commands.Bot) -> None:
        super().__init__(timeout=None)
        self.bot = bot

    @discord.ui.button(
        label="Ask Access",
        style=discord.ButtonStyle.primary,
        custom_id="bloom:ask_access",
    )
    async def ask_access(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await interaction.response.defer(ephemeral=True)
        guild_id = self.bot.settings.allowed_guild_id
        cat_id = self.bot.settings.ticket_category_id

        guild = self.bot.get_guild(guild_id)
        if guild is None:
            try:
                guild = await self.bot.fetch_guild(guild_id)
            except Exception:
                await interaction.followup.send(
                    embed=build_error("Server unavailable", hint="Could not reach /blush right now."),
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
                embed=build_error("Ticket category missing", hint="Please notify a bot owner."),
                ephemeral=True,
            )
            return

        # Prevent duplicate open ticket for the same user
        topic_marker = f"bloom-ticket:{interaction.user.id}"
        for existing in category.text_channels:
            if existing.topic == topic_marker:
                await interaction.followup.send(
                    embed=build_card(
                        context="bloom · Access",
                        headline="Ticket already open",
                        subtext=f"Head to {existing.mention} to continue your request.",
                        compact=True,
                    ),
                    ephemeral=True,
                )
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

        # Add requester
        try:
            requester = guild.get_member(interaction.user.id) or await guild.fetch_member(interaction.user.id)
            overwrites[requester] = discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                read_message_history=True,
            )
        except Exception:
            await interaction.followup.send(
                embed=build_error("Join /blush first", hint="You must be in /blush to open an access request."),
                ephemeral=True,
            )
            return

        # Add all bot owners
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
                embed=build_error("Could not create channel", hint="Bot needs Manage Channels permission in that category."),
                ephemeral=True,
            )
            return

        embed = build_card(
            context=f"{interaction.user.name} · Access Request",
            headline=f"{emoji('red_tick')} Request opened",
            subtext=f"{interaction.user.mention} is asking for bloom hosting access.",
            lines=[
                mid(stat("User ID", interaction.user.id), stat("Status", "Pending")),
                f"Owners: {' '.join(owner_mentions) or 'Not configured'}",
            ],
            thumbnail=interaction.user.display_avatar.url,
            footer="Use /access @user time to grant access · tap Close Ticket when done",
            compact=True,
        )
        await channel.send(
            content=" ".join(owner_mentions) or None,
            embed=embed,
            view=CloseTicketView(self.bot),
        )
        await interaction.followup.send(
            embed=build_success(
                f"{emoji('red_tick')} Request created",
                detail=f"Opened {channel.mention} with the owners.",
            ),
            ephemeral=True,
        )


def build_welcome_embed(member: discord.abc.User) -> discord.Embed:
    return build_card(
        context=f"{member.name} · Welcome",
        headline=f"{emoji('sparkle')} Hey, I'm bloom",
        subtext="24/7 Discord Rich Presence hosting — zero user token needed.",
        lines=[
            "Keep your custom presence live even with Discord closed.",
            mid(stat("Auth", "OAuth2 PKCE"), stat("Control", "/panel"), stat("Site", "bloom.theveo.wtf")),
        ],
        thumbnail=member.display_avatar.url,
        footer="Tap Ask Access below to open a private ticket with the owners",
        compact=True,
    )


class WelcomeCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    async def _enforce_guild(self, guild: discord.Guild) -> bool:
        """Returns True if allowed, False if left."""
        if guild.id == self.bot.settings.allowed_guild_id:
            return True
        log.warning("Unauthorized guild %s (%s) — leaving immediately.", guild.name, guild.id)
        try:
            await guild.leave()
        except Exception as exc:
            log.warning("Failed to leave guild %s: %s", guild.id, exc)
        embed = build_card(
            context="bloom · Security",
            headline=f"{emoji('warning')} Left unauthorized server",
            subtext=f"Someone added the private bot to **{guild.name}**.",
            lines=[
                mid(stat("Guild ID", guild.id), stat("Members", guild.member_count or "?")),
            ],
            footer="Only /blush is allowed to host this bot",
            compact=True,
        )
        for oid in self.bot.settings.owner_ids:
            await self.bot._send_dm(oid, embed)
        return False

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
            await member.send(embed=build_welcome_embed(member), view=AskAccessView(self.bot))
            log.info("Sent welcome DM to %s (%s)", member, member.id)
        except Exception as exc:
            log.debug("Could not welcome-DM %s: %s", member.id, exc)

    @app_commands.command(name="setup-welcome", description="Post the bloom welcome + Ask Access panel here (owner only).")
    async def setup_welcome(self, interaction: discord.Interaction) -> None:
        if interaction.user.id not in self.bot.settings.owner_ids:
            await interaction.response.send_message(
                embed=build_error("Owner only", hint="Only bot owners can run this command."),
                ephemeral=True,
            )
            return
        await interaction.response.defer(ephemeral=True)
        embed = build_card(
            context="/blush · Free Cloud RPC",
            headline=f"{emoji('sparkle')} Hey, I'm bloom",
            subtext="24/7 Discord Rich Presence hosting — no password, no user token.",
            lines=[
                "Keep your status live even when Discord is closed.",
                mid(stat("Auth", "OAuth2 PKCE"), stat("Control", "/panel"), stat("Web", "bloom.theveo.wtf")),
            ],
            footer="Tap Ask Access below to open a private ticket with the owners",
            compact=True,
        )
        await interaction.channel.send(embed=embed, view=AskAccessView(self.bot))
        await interaction.followup.send(
            embed=build_success(f"{emoji('red_tick')} Welcome card posted"),
            ephemeral=True,
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(WelcomeCog(bot))
