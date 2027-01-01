"""Async Supabase REST helper (PostgREST) using service_role."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import httpx


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    s = value.replace("Z", "+00:00")
    return datetime.fromisoformat(s)


def is_expired(expires_at: str | None) -> bool:
    dt = parse_iso(expires_at)
    if dt is None:
        return False
    return dt <= datetime.now(timezone.utc)


class SupabaseDB:
    def __init__(self, url: str, service_role_key: str) -> None:
        self.base_url = f"{url.rstrip('/')}/rest/v1"
        self.headers = {
            "apikey": service_role_key,
            "Authorization": f"Bearer {service_role_key}",
            "Content-Type": "application/json",
        }
        self._client: httpx.AsyncClient | None = None

    async def start(self) -> None:
        if self._client is None:
            self._client = httpx.AsyncClient(headers=self.headers, timeout=20.0)

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    @property
    def client(self) -> httpx.AsyncClient:
        if self._client is None:
            raise RuntimeError("SupabaseDB.start() was not called")
        return self._client

    async def _req(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, str] | None = None,
        json_body: Any = None,
        prefer: str | None = None,
    ) -> Any:
        headers = {}
        if prefer:
            headers["Prefer"] = prefer
        resp = await self.client.request(
            method,
            f"{self.base_url}/{path}",
            params=params,
            json=json_body,
            headers=headers,
        )
        if resp.status_code >= 400:
            raise RuntimeError(f"Supabase {method} {path} failed ({resp.status_code}): {resp.text}")
        if not resp.text:
            return None
        return resp.json()

    # ------------------------------------------------------------------
    # access_grants
    # ------------------------------------------------------------------
    async def get_access_grant(self, discord_user_id: int) -> dict[str, Any] | None:
        rows = await self._req(
            "GET",
            "access_grants",
            params={"discord_user_id": f"eq.{discord_user_id}", "limit": "1"},
        )
        return rows[0] if rows else None

    async def has_active_access(self, discord_user_id: int, owner_ids: set[int]) -> tuple[bool, dict[str, Any] | None]:
        grant = await self.get_access_grant(discord_user_id)
        if grant and not is_expired(grant.get("expires_at")):
            return True, grant
        if discord_user_id in owner_ids:
            return True, grant
        return False, grant

    async def upsert_access_grant(
        self,
        *,
        discord_user_id: int,
        granted_by: int,
        expires_at: datetime | None,
        max_accounts: int,
        note: str = "",
    ) -> dict[str, Any]:
        payload = {
            "discord_user_id": str(discord_user_id),
            "granted_by": str(granted_by),
            "granted_at": datetime.now(timezone.utc).isoformat(),
            "expires_at": expires_at.isoformat() if expires_at else None,
            "max_accounts": max_accounts,
            "note": note,
        }
        rows = await self._req(
            "POST",
            "access_grants",
            params={"on_conflict": "discord_user_id"},
            json_body=payload,
            prefer="resolution=merge-duplicates,return=representation",
        )
        return rows[0]

    async def delete_access_grant(self, discord_user_id: int) -> None:
        await self._req(
            "DELETE",
            "access_grants",
            params={"discord_user_id": f"eq.{discord_user_id}"},
        )

    async def list_access_grants(self) -> list[dict[str, Any]]:
        return await self._req(
            "GET",
            "access_grants",
            params={"order": "granted_at.desc"},
        )

    # ------------------------------------------------------------------
    # oauth_states
    # ------------------------------------------------------------------
    async def create_oauth_state(
        self,
        *,
        state: str,
        owner_user_id: int,
        code_verifier: str,
        account_label: str,
        redirect_uri: str,
        client_id: str,
        expires_at: datetime,
    ) -> None:
        await self._req(
            "POST",
            "oauth_states",
            json_body={
                "state": state,
                "owner_user_id": str(owner_user_id),
                "code_verifier": code_verifier,
                "account_label": account_label,
                "redirect_uri": redirect_uri,
                "client_id": client_id,
                "expires_at": expires_at.isoformat(),
            },
        )

    async def cleanup_expired_states(self) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        await self._req("DELETE", "oauth_states", params={"expires_at": f"lt.{now_iso}"})

    # ------------------------------------------------------------------
    # linked_accounts
    # ------------------------------------------------------------------
    async def list_user_accounts(self, owner_user_id: int) -> list[dict[str, Any]]:
        return await self._req(
            "GET",
            "linked_accounts",
            params={
                "owner_user_id": f"eq.{owner_user_id}",
                "order": "created_at.asc",
            },
        )

    async def list_all_accounts(self) -> list[dict[str, Any]]:
        return await self._req(
            "GET",
            "linked_accounts",
            params={"order": "created_at.asc"},
        )

    async def get_account(self, account_id: str) -> dict[str, Any] | None:
        rows = await self._req(
            "GET",
            "linked_accounts",
            params={"id": f"eq.{account_id}", "limit": "1"},
        )
        return rows[0] if rows else None

    async def update_account(self, account_id: str, patch: dict[str, Any]) -> dict[str, Any] | None:
        rows = await self._req(
            "PATCH",
            "linked_accounts",
            params={"id": f"eq.{account_id}"},
            json_body=patch,
            prefer="return=representation",
        )
        return rows[0] if rows else None

    async def delete_account(self, account_id: str, owner_user_id: int) -> None:
        await self._req(
            "DELETE",
            "linked_accounts",
            params={
                "id": f"eq.{account_id}",
                "owner_user_id": f"eq.{owner_user_id}",
            },
        )

    # ------------------------------------------------------------------
    # Bloom game cloud sync (optional — gracefully ignored until SQL runs)
    # ------------------------------------------------------------------
    async def create_game_magic_link(
        self,
        *,
        token_hash: str,
        discord_user_id: int,
        username: str,
        display_name: str,
        avatar_url: str,
        expires_at: datetime,
    ) -> None:
        await self._req(
            "POST",
            "game_magic_links",
            json_body={
                "token_hash": token_hash,
                "discord_user_id": str(discord_user_id),
                "username": username,
                "display_name": display_name,
                "avatar_url": avatar_url,
                "expires_at": expires_at.isoformat(),
            },
        )

    async def list_game_profiles_syncing(self) -> dict[str, dict[str, Any]]:
        rows = await self._req(
            "GET",
            "game_profiles",
            params={
                "select": "discord_user_id,sync_rpc,rpc_snapshot",
                "sync_rpc": "eq.true",
            },
        )
        return {str(r["discord_user_id"]): r for r in (rows or [])}

    async def set_game_sync_rpc(self, discord_user_id: int | str, enabled: bool) -> None:
        await self._req(
            "PATCH",
            "game_profiles",
            params={"discord_user_id": f"eq.{discord_user_id}"},
            json_body={"sync_rpc": bool(enabled)},
        )

    async def cleanup_expired_game_links(self) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        await self._req("DELETE", "game_magic_links", params={"expires_at": f"lt.{now_iso}"})
