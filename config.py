"""Configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


def _parse_int_set(raw: str) -> set[int]:
    out: set[int] = set()
    for part in raw.split(","):
        s = part.strip()
        if s.isdigit():
            out.add(int(s))
    return out


@dataclass(frozen=True)
class Settings:
    bot_token: str
    owner_ids: set[int]
    dev_guild_id: int | None
    client_id: str
    oauth_redirect_uri: str
    oauth_scopes: str
    supabase_url: str
    supabase_service_role_key: str
    rpc_cloud_bin: Path
    data_dir: Path
    default_max_accounts: int
    sync_interval_sec: int
    token_sync_interval_sec: int
    required_guild_id: int | None
    required_role_ids: set[int]
    allowed_guild_id: int
    ticket_category_id: int


def load_settings() -> Settings:
    bot_token = os.getenv("DISCORD_BOT_TOKEN", "").strip()
    supabase_url = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    supabase_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    client_id = os.getenv("DISCORD_CLIENT_ID", "").strip()
    redirect_uri = os.getenv("OAUTH_REDIRECT_URI", "").strip()

    missing = []
    if not bot_token:
        missing.append("DISCORD_BOT_TOKEN")
    if not supabase_url:
        missing.append("SUPABASE_URL")
    if not supabase_key:
        missing.append("SUPABASE_SERVICE_ROLE_KEY")
    if not client_id:
        missing.append("DISCORD_CLIENT_ID")
    if not redirect_uri:
        missing.append("OAUTH_REDIRECT_URI")
    if missing:
        raise RuntimeError(f"Missing required environment variables: {', '.join(missing)}")

    raw_guild = os.getenv("DEV_GUILD_ID", "").strip()
    dev_guild_id = int(raw_guild) if raw_guild.isdigit() else None

    raw_req_guild = os.getenv("REQUIRED_GUILD_ID", "").strip()
    required_guild_id = int(raw_req_guild) if raw_req_guild.isdigit() else dev_guild_id

    raw_req_roles = os.getenv("REQUIRED_ROLE_IDS") or os.getenv("REQUIRED_ROLE_ID") or "1542474257966301244,1586975263089103012"
    required_role_ids = _parse_int_set(raw_req_roles)

    raw_allowed_guild = os.getenv("ALLOWED_GUILD_ID", "1541828100457894002").strip()
    allowed_guild_id = int(raw_allowed_guild) if raw_allowed_guild.isdigit() else 1541828100457894002

    raw_ticket_cat = os.getenv("TICKET_CATEGORY_ID", "1588109110312702123").strip()
    ticket_category_id = int(raw_ticket_cat) if raw_ticket_cat.isdigit() else 1588109110312702123

    return Settings(
        bot_token=bot_token,
        owner_ids=_parse_int_set(os.getenv("OWNER_IDS", "")),
        dev_guild_id=dev_guild_id,
        client_id=client_id,
        oauth_redirect_uri=redirect_uri,
        oauth_scopes=os.getenv("OAUTH_SCOPES", "openid sdk.social_layer_presence").strip(),
        supabase_url=supabase_url,
        supabase_service_role_key=supabase_key,
        rpc_cloud_bin=Path(os.getenv("RPC_CLOUD_BIN", "/opt/RPC-NT/cloud/build/rpc-cloud")).expanduser(),
        data_dir=Path(os.getenv("DATA_DIR", "./data")).expanduser().resolve(),
        default_max_accounts=max(1, int(os.getenv("DEFAULT_MAX_ACCOUNTS", "5"))),
        sync_interval_sec=max(2, int(os.getenv("SYNC_INTERVAL_SEC", "5"))),
        token_sync_interval_sec=max(15, int(os.getenv("TOKEN_SYNC_INTERVAL_SEC", "60"))),
        required_guild_id=required_guild_id,
        required_role_ids=required_role_ids,
        allowed_guild_id=allowed_guild_id,
        ticket_category_id=ticket_category_id,
    )
