-- Bloom Game Cloud Sync Schema
-- Run this in your existing RPC-NT-Bot Supabase project's SQL Editor.
-- All tables enable RLS with NO anon/authenticated policies so only the
-- backend bot and bloom-sync Edge Function (using service_role) can read/write.
-- Safe to run multiple times (idempotent).

-- 1) Player profiles & cloud saves (linked via Discord /play magic link)
-- Deliberately NOT foreign-keyed to access_grants so ANY member can play & cloud-save.
create table if not exists public.game_profiles (
  discord_user_id text primary key,
  username        text not null default '',
  display_name    text not null default '',
  avatar_url      text not null default '',
  game_state      jsonb not null default '{}'::jsonb,
  sync_rpc        boolean not null default false,
  rpc_snapshot    jsonb not null default '{}'::jsonb,
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now()
);

create index if not exists game_profiles_sync_rpc_idx
  on public.game_profiles (discord_user_id)
  where sync_rpc = true;

-- 2) One-time magic link tokens issued by /play (stored ONLY as SHA-256 hash)
create table if not exists public.game_magic_links (
  token_hash      text primary key,
  discord_user_id text not null,
  username        text not null default '',
  display_name    text not null default '',
  avatar_url      text not null default '',
  created_at      timestamptz not null default now(),
  expires_at      timestamptz not null,
  used_at         timestamptz
);

create index if not exists game_magic_links_expires_idx
  on public.game_magic_links (expires_at);

-- 3) Revocable browser session tokens issued after claiming a magic link (SHA-256 hash)
create table if not exists public.game_sessions (
  token_hash      text primary key,
  discord_user_id text not null references public.game_profiles(discord_user_id) on delete cascade,
  created_at      timestamptz not null default now(),
  last_seen_at    timestamptz not null default now(),
  expires_at      timestamptz not null
);

create index if not exists game_sessions_owner_idx
  on public.game_sessions (discord_user_id);

-- Reuse updated_at trigger helper if present
create or replace function public.set_updated_at()
returns trigger
language plpgsql
as $$
begin
  new.updated_at = now();
  return new;
end;
$$;

drop trigger if exists game_profiles_set_updated_at on public.game_profiles;
create trigger game_profiles_set_updated_at
  before update on public.game_profiles
  for each row execute function public.set_updated_at();

-- Enable RLS & restrict strictly to service_role
alter table public.game_profiles enable row level security;
alter table public.game_magic_links enable row level security;
alter table public.game_sessions enable row level security;

revoke all on table public.game_profiles from anon, authenticated;
revoke all on table public.game_magic_links from anon, authenticated;
revoke all on table public.game_sessions from anon, authenticated;

grant select, insert, update, delete on table public.game_profiles to service_role;
grant select, insert, update, delete on table public.game_magic_links to service_role;
grant select, insert, update, delete on table public.game_sessions to service_role;
