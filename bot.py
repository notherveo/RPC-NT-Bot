#!/usr/bin/env python3
"""Private RPC-NT-Bot entrypoint."""

from __future__ import annotations

import logging

import discord
from discord.ext import commands, tasks

from config import Settings, load_settings
from db import SupabaseDB
from worker_manager import WorkerManager

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("rpc-bot")


class RPCBot(commands.Bot):
    def __init__(self, settings: Settings) -> None:
        intents = discord.Intents.default()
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

    async def setup_hook(self) -> None:
        await self.db.start()
        await self.load_extension("cogs.access")
        await self.load_extension("cogs.accounts")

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
            await self.workers.reconcile()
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
