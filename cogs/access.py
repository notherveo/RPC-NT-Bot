"""Owner-only access management commands (/access, /revoke, /users, /workers)."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

import discord
from discord import app_commands
from discord.ext import commands

DURATION_RE = re.compile(r"^\s*(\d+)\s*([mhdw])\s*$", re.IGNORECASE)
LIFETIME_WORDS = {"perm", "permanent", "lifetime", "forever", "inf", "unlimited"}


def parse_duration(raw: str) -> datetime | None:
    """Return UTC expiry datetime, or None for lifetime/permanent. Raises ValueError if invalid."""
    text = raw.strip().lower()
    if text in LIFETIME_WORDS:
        return None
    m = DURATION_RE.match(text)
    if not m:
        raise ValueError("Use a duration like `30m`, `6h`, `7d`, `30d`, `4w`, or `perm`.")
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
            await interaction.response.send_message("Only bot owners can use this command.", ephemeral=True)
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
        if not await self._require_owner(interaction):
            return
        try:
            expires_at = parse_duration(time)
        except ValueError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return

        limit = max_accounts or self.bot.settings.default_max_accounts
        await self.bot.db.upsert_access_grant(
            discord_user_id=user.id,
            granted_by=interaction.user.id,
            expires_at=expires_at,
            max_accounts=limit,
        )

        exp_text = f"<t:{int(expires_at.timestamp())}:F> (<t:{int(expires_at.timestamp())}:R>)" if expires_at else "**Lifetime**"
        embed = discord.Embed(
            title="Access Granted",
            description=f"{user.mention} can now run **`/link`** and **`/panel`**.",
            color=0x57F287,
        )
        embed.add_field(name="Expires", value=exp_text, inline=True)
        embed.add_field(name="Max Accounts", value=str(limit), inline=True)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name="revoke", description="Revoke a user's access and stop their workers (owner only).")
    async def revoke(self, interaction: discord.Interaction, user: discord.User) -> None:
        if not await self._require_owner(interaction):
            return
        accounts = await self.bot.db.list_user_accounts(user.id)
        for acct in accounts:
            await self.bot.workers.stop_worker(str(acct["id"]), remove_files=True)
        await self.bot.db.delete_access_grant(user.id)
        await interaction.response.send_message(
            f"Revoked access for {user.mention} and stopped **{len(accounts)}** worker(s).",
            ephemeral=True,
        )

    @app_commands.command(name="users", description="List users with granted access (owner only).")
    async def users(self, interaction: discord.Interaction) -> None:
        if not await self._require_owner(interaction):
            return
        grants = await self.bot.db.list_access_grants()
        all_accounts = await self.bot.db.list_all_accounts()
        counts: dict[str, int] = {}
        for a in all_accounts:
            oid = str(a["owner_user_id"])
            counts[oid] = counts.get(oid, 0) + 1

        if not grants:
            await interaction.response.send_message("No access grants yet.", ephemeral=True)
            return

        lines = []
        for g in grants[:25]:
            uid = str(g["discord_user_id"])
            exp = g.get("expires_at")
            if exp:
                dt = datetime.fromisoformat(str(exp).replace("Z", "+00:00"))
                exp_txt = f"<t:{int(dt.timestamp())}:R>"
            else:
                exp_txt = "Lifetime"
            lines.append(f"• <@{uid}> — `{counts.get(uid, 0)}/{g['max_accounts']}` accts — {exp_txt}")

        embed = discord.Embed(title=f"Access Grants ({len(grants)})", description="\n".join(lines), color=0x5865F2)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name="workers", description="View live rpc-cloud worker processes (owner only).")
    async def workers(self, interaction: discord.Interaction) -> None:
        if not await self._require_owner(interaction):
            return
        summary = self.bot.workers.worker_summary()
        if not summary:
            await interaction.response.send_message("No `rpc-cloud` workers are currently running.", ephemeral=True)
            return

        lines = []
        for w in summary[:25]:
            state = "🟢" if w["running"] else f"🔴({w['returncode']})"
            lines.append(
                f"{state} **{w['label']}** (`pid {w['pid']}`) — <@{w['owner_user_id']}> "
                f"• status `{w['online_status']}` • up `{w['uptime_sec']}s`"
            )
        embed = discord.Embed(
            title=f"Active Workers ({len(summary)})",
            description="\n".join(lines),
            color=0x5865F2,
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(AccessCog(bot))
