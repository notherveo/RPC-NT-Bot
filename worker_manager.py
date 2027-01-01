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


_ALLOWED_ACTIVITY_TYPES = {"playing", "listening", "watching", "competing"}
_ALLOWED_DISPLAY_TYPES = {"name", "state", "details"}
_ALLOWED_PRESENCE_KEYS = {
    "activity_type",
    "status_display_type",
    "name",
    "details",
    "details_url",
    "state",
    "state_url",
    "large_image",
    "large_text",
    "large_url",
    "small_image",
    "small_text",
    "small_url",
    "buttons",
    "party_size",
    "elapsed",
}


def _clean_str(value: Any, max_len: int) -> str | None:
    if not isinstance(value, str):
        return None
    s = value.strip()
    if len(s) < 2:
        return None
    return s[:max_len]


def _clean_url(value: Any, max_len: int) -> str | None:
    if not isinstance(value, str):
        return None
    s = value.strip()
    if not s.startswith(("https://", "http://")):
        return None
    return s[:max_len]


def _build_presence_payload(account: dict[str, Any]) -> dict[str, Any]:
    """Build a strictly valid presence.json accepted by rpc-cloud."""
    raw = account.get("presence") or {}
    if not isinstance(raw, dict):
        raw = {}

    payload: dict[str, Any] = {"client_id": str(account["client_id"])}

    act = str(raw.get("activity_type") or "playing").strip().lower()
    payload["activity_type"] = act if act in _ALLOWED_ACTIVITY_TYPES else "playing"

    disp = str(raw.get("status_display_type") or "details").strip().lower()
    if disp in _ALLOWED_DISPLAY_TYPES:
        payload["status_display_type"] = disp

    name = _clean_str(raw.get("name"), 256)
    if name:
        payload["name"] = name

    details = _clean_str(raw.get("details"), 128)
    if details:
        payload["details"] = details
        details_url = _clean_url(raw.get("details_url"), 256)
        if details_url:
            payload["details_url"] = details_url

    state = _clean_str(raw.get("state"), 128)
    if state:
        payload["state"] = state
        state_url = _clean_url(raw.get("state_url"), 256)
        if state_url:
            payload["state_url"] = state_url

    large_image = raw.get("large_image")
    if isinstance(large_image, str) and large_image.strip():
        payload["large_image"] = large_image.strip()[:256]
        large_text = _clean_str(raw.get("large_text"), 128)
        if large_text:
            payload["large_text"] = large_text
        large_url = _clean_url(raw.get("large_url"), 256)
        if large_url:
            payload["large_url"] = large_url

    small_image = raw.get("small_image")
    if isinstance(small_image, str) and small_image.strip():
        payload["small_image"] = small_image.strip()[:256]
        small_text = _clean_str(raw.get("small_text"), 128)
        if small_text:
            payload["small_text"] = small_text
        small_url = _clean_url(raw.get("small_url"), 256)
        if small_url:
            payload["small_url"] = small_url

    raw_btns = raw.get("buttons")
    if isinstance(raw_btns, list):
        btns: list[dict[str, str]] = []
        for item in raw_btns[:2]:
            if not isinstance(item, dict):
                continue
            label = _clean_str(item.get("label"), 31)
            url = _clean_url(item.get("url"), 512)
            if label and url:
                btns.append({"label": label, "url": url})
        payload["buttons"] = btns

    # party_size must be [current, max] and only for "playing"
    if payload["activity_type"] == "playing":
        ps = raw.get("party_size")
        pm = raw.get("party_max")
        if isinstance(ps, list) and len(ps) == 2 and all(isinstance(x, int) for x in ps):
            if 1 <= ps[0] <= ps[1]:
                payload["party_size"] = ps
        elif isinstance(ps, int) and isinstance(pm, int) and 1 <= ps <= pm:
            payload["party_size"] = [ps, pm]

    if "elapsed" in raw and raw["elapsed"] is not None:
        payload["elapsed"] = bool(raw["elapsed"])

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

    async def reconcile(self, *, role_check=None, on_event=None) -> None:
        """Align running rpc-cloud processes with Supabase state.

        Optional callbacks:
          - role_check(owner_id: str) -> Awaitable[bool]: returns False to suspend workers
          - on_event(owner_id: str, event: str, grant: dict | None) -> Awaitable[None]
            where event is one of: 'expiry_24h', 'expired', 'role_suspended', 'role_resumed'
        """
        await self._push_refreshed_tokens()

        grants = await self.db.list_access_grants()
        grants_by_owner: dict[str, dict[str, Any]] = {
            str(g["discord_user_id"]): g for g in grants
        }
        active_owners: set[str] = {str(uid) for uid in self.owner_ids}
        suspended_owners: set[str] = set()
        now_ts = time.time()

        for owner_id, g in grants_by_owner.items():
            if owner_id in {str(uid) for uid in self.owner_ids}:
                continue
            expires_at = g.get("expires_at")
            if is_expired(expires_at):
                if on_event is not None:
                    await on_event(owner_id, "expired", g)
                continue

            if expires_at and on_event is not None:
                try:
                    from db import parse_iso
                    dt = parse_iso(expires_at)
                    if dt is not None:
                        remaining = dt.timestamp() - now_ts
                        if 0 < remaining <= 86400:
                            await on_event(owner_id, "expiry_24h", g)
                except Exception:
                    pass

            if role_check is not None:
                has_role = await role_check(owner_id)
                if not has_role:
                    suspended_owners.add(owner_id)
                    if on_event is not None:
                        await on_event(owner_id, "role_suspended", g)
                    continue
                elif on_event is not None:
                    await on_event(owner_id, "role_resumed", g)

            active_owners.add(owner_id)

        accounts = await self.db.list_all_accounts()
        # Optional Bloom game sync overlay (safe no-op if game_profiles table doesn't exist yet)
        game_sync: dict[str, dict[str, Any]] = {}
        try:
            game_sync = await self.db.list_game_profiles_syncing()
        except Exception:
            game_sync = {}

        desired_ids: set[str] = set()

        for account in accounts:
            account_id = str(account["id"])
            owner_id = str(account["owner_user_id"])
            enabled = bool(account.get("enabled", False))
            has_access = owner_id in active_owners

            # Overlay live Bloom greenhouse snapshot when user opted into sync_rpc
            gp = game_sync.get(owner_id)
            if gp and isinstance(gp.get("rpc_snapshot"), dict) and gp["rpc_snapshot"]:
                snap = gp["rpc_snapshot"]
                merged = dict(account.get("presence") or {})
                merged["name"] = snap.get("name") or "Bloom"
                merged["activity_type"] = snap.get("activity_type") or "playing"
                if snap.get("details"):
                    merged["details"] = snap["details"]
                if snap.get("state"):
                    merged["state"] = snap["state"]
                account = {**account, "presence": merged}

            if not enabled or not has_access or not account.get("access_token"):
                if account_id in self.workers:
                    # Keep account files when suspended/expired so resume is instant
                    await self.stop_worker(account_id, remove_files=False)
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
