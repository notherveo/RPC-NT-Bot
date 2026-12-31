"""Subprocess manager that runs one rpc-cloud worker per enabled linked account."""

from __future__ import annotations

import asyncio
import json
import logging
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from db import SupabaseDB, is_expired

log = logging.getLogger("rpc-bot.workers")


@dataclass
class ManagedWorker:
    account_id: str
    owner_user_id: str
    label: str
    proc: asyncio.subprocess.Process
    online_status: str
    account_dir: Path
    started_at: float
    last_token_hash: str


def _build_presence_payload(account: dict[str, Any]) -> dict[str, Any]:
    raw = account.get("presence") or {}
    payload = dict(raw) if isinstance(raw, dict) else {}
    payload["client_id"] = str(account["client_id"])
    return payload


def _build_tokens_payload(account: dict[str, Any]) -> dict[str, Any]:
    return {
        "access_token": str(account.get("access_token", "")),
        "refresh_token": str(account.get("refresh_token", "")),
        "token_type": str(account.get("token_type", "Bearer") or "Bearer"),
        "scope": str(account.get("scope", "openid sdk.social_layer_presence")),
        "expires_at": int(account.get("token_expires_at") or 0),
        "client_id": str(account["client_id"]),
    }


def _atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp.replace(path)


class WorkerManager:
    def __init__(
        self,
        *,
        db: SupabaseDB,
        rpc_cloud_bin: Path,
        data_dir: Path,
        owner_ids: set[int],
        token_sync_interval_sec: int = 60,
    ) -> None:
        self.db = db
        self.rpc_cloud_bin = rpc_cloud_bin
        self.data_dir = data_dir
        self.accounts_dir = data_dir / "accounts"
        self.accounts_dir.mkdir(parents=True, exist_ok=True)
        self.owner_ids = owner_ids
        self.token_sync_interval_sec = token_sync_interval_sec
        self.workers: dict[str, ManagedWorker] = {}
        self._last_token_sync: float = 0.0
        self._warned_missing_bin = False

    def is_running(self, account_id: str) -> bool:
        w = self.workers.get(account_id)
        return w is not None and w.proc.returncode is None

    def worker_summary(self) -> list[dict[str, Any]]:
        items = []
        now = time.time()
        for w in self.workers.values():
            items.append(
                {
                    "account_id": w.account_id,
                    "owner_user_id": w.owner_user_id,
                    "label": w.label,
                    "pid": w.proc.pid,
                    "running": w.proc.returncode is None,
                    "returncode": w.proc.returncode,
                    "online_status": w.online_status or "default",
                    "uptime_sec": int(now - w.started_at),
                }
            )
        return items

    def _dir_for(self, account_id: str) -> Path:
        d = self.accounts_dir / account_id
        d.mkdir(parents=True, exist_ok=True)
        return d

    async def _start_worker(self, account: dict[str, Any]) -> None:
        if not self.rpc_cloud_bin.exists():
            if not self._warned_missing_bin:
                log.warning(
                    "rpc-cloud binary not found at %s — workers will not spawn until built.",
                    self.rpc_cloud_bin,
                )
                self._warned_missing_bin = True
            return

        account_id = str(account["id"])
        acct_dir = self._dir_for(account_id)
        tokens_path = acct_dir / "tokens.json"
        config_path = acct_dir / "presence.json"

        tokens_payload = _build_tokens_payload(account)
        presence_payload = _build_presence_payload(account)
        _atomic_write_json(tokens_path, tokens_payload)
        _atomic_write_json(config_path, presence_payload)

        online_status = str(account.get("online_status") or "").strip().lower()
        cmd = [
            str(self.rpc_cloud_bin),
            "--config",
            str(config_path),
            "--tokens",
            str(tokens_path),
        ]
        if online_status in {"online", "idle", "dnd", "invisible"}:
            cmd.extend(["--status", online_status])

        log_path = acct_dir / "worker.log"
        log_file = log_path.open("ab")
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=log_file,
                stderr=asyncio.subprocess.STDOUT,
                cwd=str(acct_dir),
            )
        finally:
            log_file.close()

        self.workers[account_id] = ManagedWorker(
            account_id=account_id,
            owner_user_id=str(account["owner_user_id"]),
            label=str(account.get("label") or account.get("username") or account_id[:8]),
            proc=proc,
            online_status=online_status,
            account_dir=acct_dir,
            started_at=time.time(),
            last_token_hash=json.dumps(tokens_payload, sort_keys=True),
        )
        log.info("Started rpc-cloud worker for %s (pid=%s)", account_id[:8], proc.pid)

    async def stop_worker(self, account_id: str, *, remove_files: bool = False) -> None:
        w = self.workers.pop(account_id, None)
        if w is not None and w.proc.returncode is None:
            w.proc.terminate()
            try:
                await asyncio.wait_for(w.proc.wait(), timeout=5.0)
            except asyncio.TimeoutError:
                w.proc.kill()
                await w.proc.wait()
            log.info("Stopped rpc-cloud worker for %s", account_id[:8])
        if remove_files:
            d = self.accounts_dir / account_id
            if d.exists():
                shutil.rmtree(d, ignore_errors=True)

    async def stop_all(self) -> None:
        ids = list(self.workers.keys())
        for account_id in ids:
            await self.stop_worker(account_id)

    async def _push_refreshed_tokens(self) -> None:
        now = time.time()
        if now - self._last_token_sync < self.token_sync_interval_sec:
            return
        self._last_token_sync = now

        for account_id, w in list(self.workers.items()):
            tokens_path = w.account_dir / "tokens.json"
            if not tokens_path.exists():
                continue
            try:
                data = json.loads(tokens_path.read_text(encoding="utf-8"))
            except Exception:
                continue
            current_hash = json.dumps(data, sort_keys=True)
            if current_hash == w.last_token_hash:
                continue
            if not data.get("access_token"):
                continue
            try:
                await self.db.update_account(
                    account_id,
                    {
                        "access_token": str(data["access_token"]),
                        "refresh_token": str(data.get("refresh_token", "")),
                        "token_type": str(data.get("token_type", "Bearer")),
                        "scope": str(data.get("scope", "openid sdk.social_layer_presence")),
                        "token_expires_at": int(data.get("expires_at") or 0),
                    },
                )
                w.last_token_hash = current_hash
                log.info("Synced refreshed OAuth tokens to Supabase for %s", account_id[:8])
            except Exception as exc:
                log.warning("Failed to sync refreshed tokens for %s: %s", account_id[:8], exc)

    async def reconcile(self) -> None:
        """Align running rpc-cloud processes with Supabase state."""
        await self._push_refreshed_tokens()

        grants = await self.db.list_access_grants()
        active_owners: set[str] = {str(uid) for uid in self.owner_ids}
        for g in grants:
            if not is_expired(g.get("expires_at")):
                active_owners.add(str(g["discord_user_id"]))

        accounts = await self.db.list_all_accounts()
        desired_ids: set[str] = set()

        for account in accounts:
            account_id = str(account["id"])
            owner_id = str(account["owner_user_id"])
            enabled = bool(account.get("enabled", False))
            has_access = owner_id in active_owners

            if not enabled or not has_access or not account.get("access_token"):
                if account_id in self.workers:
                    await self.stop_worker(account_id)
                continue

            desired_ids.add(account_id)
            online_status = str(account.get("online_status") or "").strip().lower()
            w = self.workers.get(account_id)

            if w is None or w.proc.returncode is not None:
                if w is not None:
                    log.warning(
                        "Worker for %s exited (code=%s); restarting.",
                        account_id[:8],
                        w.proc.returncode,
                    )
                    self.workers.pop(account_id, None)
                await self._start_worker(account)
                continue

            # Restart only if --status flag changed (presence JSON hot-reloads live)
            if w.online_status != online_status:
                log.info("Status mode changed for %s (%s -> %s); restarting.", account_id[:8], w.online_status, online_status)
                await self.stop_worker(account_id)
                await self._start_worker(account)
                continue

            # Live hot-reload presence.json
            config_path = w.account_dir / "presence.json"
            new_presence = json.dumps(_build_presence_payload(account), indent=2)
            try:
                old_presence = config_path.read_text(encoding="utf-8") if config_path.exists() else ""
            except Exception:
                old_presence = ""
            if new_presence != old_presence:
                _atomic_write_json(config_path, _build_presence_payload(account))
                log.info("Hot-reloaded presence.json for %s", account_id[:8])

        # Stop workers for deleted accounts
        for account_id in list(self.workers.keys()):
            if account_id not in desired_ids:
                await self.stop_worker(account_id, remove_files=True)
