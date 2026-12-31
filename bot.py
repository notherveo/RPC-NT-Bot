#!/usr/bin/env python3
"""Private RPC-NT-Bot entrypoint."""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Any

import discord
from discord.ext import commands, tasks

from config import Settings, load_settings
from db import SupabaseDB
from ui.kit import build_card
from worker_manager import WorkerManager

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("rpc-bot")


class RPCBot(commands.Bot):
    def __init__(self, settings: Settings) -> None:
        intents = discord.Intents.default()
        intents.members = True
        super().__init__(command_prefix="!", intents=intents)
        self.settings = settings
        self.db = SupabaseDB(settings.supabase_url, settings.supabase_service_role_key)
        self.workers = WorkerManager(
            db=self.db,
            rpc_cloud_bin=settings.rpc_cloud_bin,
            data_dir=settings.data_dir,
            owner_ids=settings.owner_ids,
            token_sync_interval_sec=settings.token_sync_interval_sec,
        )
        self._cleanup_counter = 0
        self._blink_on = True
        self._role_cache: dict[str, tuple[float, bool]] = {}
        self._notif_path: Path = settings.data_dir / "notifications.json"
        self._notif_state: dict[str, Any] = self._load_notif_state()

    def _load_notif_state(self) -> dict[str, Any]:
        try:
            if self._notif_path.exists():
                return json.loads(self._notif_path.read_text(encoding="utf-8"))
        except Exception:
            pass
        return {"events": {}, "suspended": {}}

    def _save_notif_state(self) -> None:
        try:
            self._notif_path.parent.mkdir(parents=True, exist_ok=True)
            self._notif_path.write_text(json.dumps(self._notif_state, indent=2), encoding="utf-8")
        except Exception as exc:
            log.debug("Failed saving notifications.json: %s", exc)

    async def has_required_role(self, user_id: int | str) -> bool:
        """Check whether user has REQUIRED_ROLE_ID in REQUIRED_GUILD_ID (cached 60s).

        Owners and deployments without REQUIRED_ROLE_ID / REQUIRED_GUILD_ID always pass.
        """
        uid = int(user_id)
        if uid in self.settings.owner_ids:
            return True
        role_ids = self.settings.required_role_ids
        guild_id = self.settings.required_guild_id
        if not role_ids or not guild_id:
            return True

        key = str(uid)
        now = time.time()
        cached = self._role_cache.get(key)
        if cached and now - cached[0] < 60:
            return cached[1]

        guild = self.get_guild(guild_id)
        if guild is None:
            try:
                guild = await self.fetch_guild(guild_id)
            except Exception as exc:
                log.warning("Could not fetch required guild %s: %s", guild_id, exc)
                return cached[1] if cached else True

        try:
            member = await guild.fetch_member(uid)
            ok = any(r.id in role_ids for r in member.roles)
        except discord.NotFound:
            ok = False
        except Exception as exc:
            log.warning("Could not fetch member %s for role check: %s", uid, exc)
            return cached[1] if cached else True

        self._role_cache[key] = (now, ok)
        return ok

    async def _send_dm(self, user_id: int, embed: discord.Embed) -> None:
        try:
            user = self.get_user(user_id) or await self.fetch_user(user_id)
            await user.send(embed=embed)
        except Exception as exc:
            log.debug("Could not DM user %s: %s", user_id, exc)

    async def _handle_access_event(self, owner_id: str, event: str, grant: dict[str, Any] | None) -> None:
        uid = int(owner_id)
        events = self._notif_state.setdefault("events", {})
        suspended = self._notif_state.setdefault("suspended", {})
        expires_key = str((grant or {}).get("expires_at") or "perm")

        if event == "expiry_24h":
            dedup = f"{owner_id}:24h:{expires_key}"
            if events.get(dedup):
                return
            events[dedup] = int(time.time())
            self._save_notif_state()
            await self._send_dm(
                uid,
                build_card(
                    context="bloom · Reminder",
                    headline="Access expiring soon",
                    subtext="Less than 24 hours left on your /panel access.",
                    footer="Renew in /blush to keep your Rich Presence running 24/7",
                    compact=True,
                ),
            )
        elif event == "expired":
            dedup = f"{owner_id}:expired:{expires_key}"
            if events.get(dedup):
                return
            events[dedup] = int(time.time())
            self._save_notif_state()
            await self._send_dm(
                uid,
                build_card(
                    context="bloom · Access",
                    headline="Access expired",
                    subtext="Your Rich Presence worker(s) have been stopped.",
                    footer="Your settings are saved — renew in /blush to resume anytime",
                    compact=True,
                ),
            )
        elif event == "role_suspended":
            if suspended.get(owner_id):
                return
            suspended[owner_id] = int(time.time())
            self._save_notif_state()
            log.info("Suspended user %s (missing required roles %s)", owner_id, self.settings.required_role_ids)
            await self._send_dm(
                uid,
                build_card(
                    context="bloom · Suspended",
                    headline="Access suspended",
                    subtext="The required role was removed from your account.",
                    lines=["Your worker(s) have been paused and your config is saved."],
                    footer="Re-claim the role in /blush to resume automatically",
                    compact=True,
                ),
            )
        elif event == "role_resumed":
            if not suspended.pop(owner_id, None):
                return
            self._save_notif_state()
            log.info("Resumed user %s (required role restored)", owner_id)
            await self._send_dm(
                uid,
                build_card(
                    context="bloom · Resumed",
                    headline="Access resumed",
                    subtext="Your required role is back — worker(s) are starting again.",
                    compact=True,
                ),
            )

    async def setup_hook(self) -> None:
        await self.db.start()
        await self.load_extension("cogs.access")
        await self.load_extension("cogs.accounts")
        await self.load_extension("cogs.welcome")

        from cogs.welcome import AskAccessView, CloseTicketView
        self.add_view(AskAccessView(self))
        self.add_view(CloseTicketView(self))

        if self.settings.dev_guild_id:
            guild = discord.Object(id=self.settings.dev_guild_id)
            self.tree.copy_global_to(guild=guild)
            synced = await self.tree.sync(guild=guild)
            log.info("Synced %d slash commands to dev guild %s", len(synced), self.settings.dev_guild_id)
        else:
            synced = await self.tree.sync()
            log.info("Synced %d global slash commands", len(synced))

        self.sync_workers_loop.change_interval(seconds=self.settings.sync_interval_sec)
        self.sync_workers_loop.start()
        self.blink_status_loop.start()

    async def on_ready(self) -> None:
        log.info("Logged in as %s (%s)", self.user, self.user.id if self.user else "?")
        await self.change_presence(
            status=discord.Status.dnd,
            activity=discord.CustomActivity(name="● booming 24/7"),
        )

    @tasks.loop(seconds=5)
    async def blink_status_loop(self) -> None:
        self._blink_on = not self._blink_on
        label = "● booming 24/7" if self._blink_on else "○ booming 24/7"
        try:
            await self.change_presence(
                status=discord.Status.dnd,
                activity=discord.CustomActivity(name=label),
            )
        except Exception as exc:
            log.debug("Presence blink skipped: %s", exc)

    @blink_status_loop.before_loop
    async def before_blink(self) -> None:
        await self.wait_until_ready()

    @tasks.loop(seconds=5)
    async def sync_workers_loop(self) -> None:
        try:
            await self.workers.reconcile(
                role_check=self.has_required_role,
                on_event=self._handle_access_event,
            )
            self._cleanup_counter += 1
            if self._cleanup_counter % 60 == 0:
                await self.db.cleanup_expired_states()
        except Exception as exc:
            log.warning("Worker reconcile loop error: %s", exc)

    @sync_workers_loop.before_loop
    async def before_sync(self) -> None:
        await self.wait_until_ready()

    async def close(self) -> None:
        self.sync_workers_loop.cancel()
        self.blink_status_loop.cancel()
        await self.workers.stop_all()
        await self.db.close()
        await super().close()


def main() -> None:
    settings = load_settings()
    bot = RPCBot(settings)
    bot.run(settings.bot_token, log_handler=None)


if __name__ == "__main__":
    main()
