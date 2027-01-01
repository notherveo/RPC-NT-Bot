-- RPC-NT-Bot Supabase Schema
-- Run this in your NEW dedicated Supabase project's SQL Editor.
-- All tables enable RLS with NO anon/authenticated policies so only the
-- backend bot and oauth-callback Edge Function (using service_role) can read/write.

create extension if not exists pgcrypto;

-- 1) Timed user access granted by owners via /access @user <duration>
create table if not exists public.access_grants (
  discord_user_id text primary key,
  granted_by      text not null,
  granted_at      timestamptz not null default now(),
  expires_at      timestamptz,            -- NULL means permanent / lifetime
  max_accounts    integer not null default 5 check (max_accounts > 0),
  note            text not null default ''
);

-- 2) One-time PKCE states created by /link and consumed by oauth-callback Edge Function
create table if not exists public.oauth_states (
  state           text primary key,
  owner_user_id   text not null references public.access_grants(discord_user_id) on delete cascade,
  code_verifier   text not null,
  account_label   text not null default '',
  redirect_uri    text not null,
  client_id       text not null,
  created_at      timestamptz not null default now(),
  expires_at      timestamptz not null,
  used_at         timestamptz
);

create index if not exists oauth_states_expires_idx on public.oauth_states (expires_at);

-- 3) Linked Discord accounts (multiple accounts per access_grant user)
create table if not exists public.linked_accounts (
  id              uuid primary key default gen_random_uuid(),
  owner_user_id   text not null references public.access_grants(discord_user_id) on delete cascade,
  target_user_id  text not null,          -- Discord user ID of the authorized account
  username        text not null default '',
  global_name     text not null default '',
  avatar_url      text not null default '',
  label           text not null default '',
  client_id       text not null,
  access_token    text not null,
  refresh_token   text not null default '',
  token_type      text not null default 'Bearer',
  scope           text not null default 'openid sdk.social_layer_presence',
  token_expires_at bigint not null default 0,  -- unix seconds
  enabled         boolean not null default true,
  online_status   text not null default '' check (online_status in ('', 'online', 'idle', 'dnd', 'invisible')),
  presence        jsonb not null default '{
    "activity_type": "playing",
    "status_display_type": "details",
    "name": "Bloom",
    "details": "Tending the greenhouse",
    "state": "bloom.theveo.wtf",
    "state_url": "https://bloom.theveo.wtf",
    "large_image": "",
    "large_text": "Bloom — Daylight Greenhouse",
    "small_image": "",
    "small_text": "",
    "buttons": [
      { "label": "Play Bloom", "url": "https://bloom.theveo.wtf/" },
      { "label": "Join /blush", "url": "https://discord.gg/bJwEeK4wuZ" }
    ],
    "elapsed": true
  }'::jsonb,
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now(),
  unique (owner_user_id, target_user_id)
);

create index if not exists linked_accounts_owner_idx on public.linked_accounts (owner_user_id);
create index if not exists linked_accounts_enabled_idx on public.linked_accounts (enabled);

-- Keep updated_at fresh automatically
create or replace function public.set_updated_at()
returns trigger
language plpgsql
as $$
begin
  new.updated_at = now();
  return new;
end;
$$;

drop trigger if exists linked_accounts_set_updated_at on public.linked_accounts;
create trigger linked_accounts_set_updated_at
  before update on public.linked_accounts
  for each row execute function public.set_updated_at();

-- Enable RLS on all tables (deny-by-default for anon/authenticated; service_role bypasses RLS)
alter table public.access_grants enable row level security;
alter table public.oauth_states enable row level security;
alter table public.linked_accounts enable row level security;

revoke all on table public.access_grants from anon, authenticated;
revoke all on table public.oauth_states from anon, authenticated;
revoke all on table public.linked_accounts from anon, authenticated;

grant select, insert, update, delete on table public.access_grants to service_role;
grant select, insert, update, delete on table public.oauth_states to service_role;
grant select, insert, update, delete on table public.linked_accounts to service_role;
