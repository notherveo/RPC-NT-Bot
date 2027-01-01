"""Owner-only access management commands (/access, /revoke, /users, /workers) — Components V2."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

import discord
from discord import app_commands
from discord.ext import commands

from ui.emojis import emoji
from ui.kit import mid, stat, v2_card, v2_error, v2_success

DURATION_RE = re.compile(r"^\s*(\d+)\s*([mhdw])\s*$", re.IGNORECASE)
LIFETIME_WORDS = {"perm", "permanent", "lifetime", "forever", "inf", "unlimited"}


def parse_duration(raw: str) -> datetime | None:
    text = raw.strip().lower()
    if text in LIFETIME_WORDS:
        return None
    m = DURATION_RE.match(text)
    if not m:
        raise ValueError("Use a duration like 30m, 6h, 7d, 30d, 4w, or perm.")
    amount = int(m.group(1))
    unit = m.group(2).lower()
    if amount <= 0:
        raise ValueError("Duration must be greater than 0.")
    delta_map = {
        "m": timedelta(minutes=amount),
        "h": timedelta(hours=amount),
        "d": timedelta(days=amount),
        "w": timedelta(weeks=amount),
    }
    return datetime.now(timezone.utc) + delta_map[unit]


class AccessCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    def _is_owner(self, user_id: int) -> bool:
        return user_id in self.bot.settings.owner_ids

    async def _require_owner(self, interaction: discord.Interaction) -> bool:
        if not self._is_owner(interaction.user.id):
            await interaction.followup.send(
                view=v2_error("Owner only", hint="You don't have permission to run this command."),
                ephemeral=True,
            )
            return False
        return True

    @app_commands.command(name="access", description="Grant timed access to /link and /panel (owner only).")
    @app_commands.describe(
        user="Discord user to grant access",
        time="Duration: e.g. 30m, 12h, 7d, 30d, 4w, or perm",
        max_accounts="Maximum accounts this user can link (optional)",
    )
    async def access(
        self,
        interaction: discord.Interaction,
        user: discord.User,
        time: str,
        max_accounts: app_commands.Range[int, 1, 25] | None = None,
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        if not await self._require_owner(interaction):
            return
        try:
            expires_at = parse_duration(time)
        except ValueError as exc:
            await interaction.followup.send(
                view=v2_error("Invalid duration", hint=str(exc)),
                ephemeral=True,
            )
            return

        limit = max_accounts or self.bot.settings.default_max_accounts
        await self.bot.db.upsert_access_grant(
            discord_user_id=user.id,
            granted_by=interaction.user.id,
            expires_at=expires_at,
            max_accounts=limit,
        )

        exp_text = f"<t:{int(expires_at.timestamp())}:R>" if expires_at else "Lifetime"
        view, _ = v2_card(
            context=f"{user.name} · Access",
            headline=f"{emoji('red_tick')} Access granted",
            subtext=f"{user.mention} can now run `/panel` to connect and customize.",
            lines=[mid(stat("Expires", exp_text), stat("Max accounts", limit))],
            thumbnail=user.display_avatar.url,
            footer="Use /revoke @user to remove access early",
            compact=True,
        )
        await interaction.followup.send(view=view, ephemeral=True)

    @app_commands.command(name="revoke", description="Revoke a user's access and stop their workers (owner only).")
    async def revoke(self, interaction: discord.Interaction, user: discord.User) -> None:
        await interaction.response.defer(ephemeral=True)
        if not await self._require_owner(interaction):
            return
        accounts = await self.bot.db.list_user_accounts(user.id)
        for acct in accounts:
            await self.bot.workers.stop_worker(str(acct["id"]), remove_files=True)
        await self.bot.db.delete_access_grant(user.id)
        await interaction.followup.send(
            view=v2_success(
                f"Access revoked · {user.name}",
                detail=f"Stopped {len(accounts)} active worker(s).",
            ),
            ephemeral=True,
        )

    @app_commands.command(name="users", description="List users with granted access (owner only).")
    async def users(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        if not await self._require_owner(interaction):
            return
        grants = await self.bot.db.list_access_grants()
        all_accounts = await self.bot.db.list_all_accounts()
        counts: dict[str, int] = {}
        for a in all_accounts:
            oid = str(a["owner_user_id"])
            counts[oid] = counts.get(oid, 0) + 1

        if not grants:
            view, _ = v2_card(
                context="Owner · Users",
                headline="No access grants",
                subtext="Use /access @user time to grant access.",
                compact=True,
            )
            await interaction.followup.send(view=view, ephemeral=True)
            return

        lines = []
        for g in grants[:15]:
            uid = str(g["discord_user_id"])
            exp = g.get("expires_at")
            exp_txt = f"<t:{int(datetime.fromisoformat(str(exp).replace('Z', '+00:00')).timestamp())}:R>" if exp else "Lifetime"
            lines.append(mid(f"<@{uid}>", stat("Accounts", f"{counts.get(uid, 0)}/{g['max_accounts']}"), exp_txt))

        view, _ = v2_card(
            context="Owner · Users",
            headline=f"{emoji('trophy')} {len(grants)} granted",
            lines=lines,
            footer="Use /access @user time to add or extend",
            compact=True,
        )
        await interaction.followup.send(view=view, ephemeral=True)

    @app_commands.command(name="workers", description="View live rpc-cloud worker processes (owner only).")
    async def workers(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        if not await self._require_owner(interaction):
            return
        summary = self.bot.workers.worker_summary()
        if not summary:
            view, _ = v2_card(
                context="Owner · Workers",
                headline="No active workers",
                subtext="Workers spawn automatically when an authorized account is enabled.",
                compact=True,
            )
            await interaction.followup.send(view=view, ephemeral=True)
            return

        lines = []
        for w in summary[:15]:
            dot = emoji("dot_on") if w["running"] else emoji("dot_off")
            lines.append(
                mid(
                    f"{dot} **{w['label']}**",
                    f"<@{w['owner_user_id']}>",
                    stat("Status", w["online_status"]),
                    stat("Up", f"{w['uptime_sec']}s"),
                )
            )
        view, _ = v2_card(
            context="Owner · Workers",
            headline=f"{len(summary)} running",
            lines=lines,
            footer="Managed automatically by bloom",
            compact=True,
        )
        await interaction.followup.send(view=view, ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(AccessCog(bot))
