# RPC-NT-Bot (Private)

Dedicated Discord bot for managing **multiple Discord accounts** running `rpc-cloud` (from `RPC-NT`) with timed owner access (`/access`) and an interactive `/panel` UI — **backed by your own Supabase project** and **no public IP required on the VPS**.

## How `/link` works with no public IP on the VPS

1. User runs `/link` in Discord.
2. Bot creates a one-time PKCE `state` in Supabase (`oauth_states`) and replies with an **Authorize with Discord** link button.
3. Discord redirects straight to the **Supabase Edge Function** `oauth-callback` (`https://<YOUR_PROJECT_REF>.supabase.co/functions/v1/oauth-callback`).
4. The Edge Function exchanges the code via PKCE, fetches the user's profile, saves the account to `linked_accounts`, and shows a clean dark-mode confirmation page.
5. The bot running on your VPS automatically detects the new row within ~5 seconds and spawns its `rpc-cloud` worker!

> **Note on the Roxy panel:**
> - **Supported via Social SDK:** Activity ON/OFF, status mode (`online`, `idle`, `dnd`, `invisible`), activity type, details, state, images & tooltips, up to 2 buttons, elapsed timer, party size, presets, and multi-account switching.
> - **Not supported by Social SDK:** Custom status message bubble, platform icons (mobile/desktop/web/console/VR), or Xbox/PS badges (those require a raw user token / Gateway self-bot).

---

## 1. Set up your new Supabase project

1. Create a new Supabase project (separate from `blush`).
2. Open **SQL Editor** and run [`supabase/schema.sql`](supabase/schema.sql).
3. Deploy the Edge Function:
   ```bash
   supabase login
   supabase link --project-ref YOUR_PROJECT_REF
   supabase functions deploy oauth-callback --no-verify-jwt
   ```
   Your callback URL is:
   ```text
   https://YOUR_PROJECT_REF.supabase.co/functions/v1/oauth-callback
   ```

## 2. Configure the Discord Developer Portal

- **Your OAuth2 / Social SDK App:**
  - Enable **Public Client** on the **OAuth2** page.
  - Add the exact Redirect URI:
    `https://YOUR_PROJECT_REF.supabase.co/functions/v1/oauth-callback`
- **Your Dedicated Bot App** (can be a separate app from the Social SDK app — **not** `blush`):
  - Copy its Bot Token into `DISCORD_BOT_TOKEN`.
  - Invite the bot to your server with `bot` + `applications.commands` scopes.

## 3. Configure and run on the VPS

```bash
cd /opt/RPC-NT-Bot
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
nano .env   # fill in DISCORD_BOT_TOKEN, OWNER_IDS, DISCORD_CLIENT_ID, OAUTH_REDIRECT_URI, SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, RPC_CLOUD_BIN
.venv/bin/python bot.py
```

### Run 24/7 with systemd

```bash
sudo cp deploy/rpc-nt-bot.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now rpc-nt-bot
sudo journalctl -u rpc-nt-bot -f
```

---

## Commands

| Command | Who | Description |
| --- | --- | --- |
| `/access @user <time> [max_accounts]` | Owner | Grant timed access (e.g. `30m`, `12h`, `7d`, `30d`, `perm`) |
| `/revoke @user` | Owner | Revoke access and stop all of that user's workers |
| `/users` | Owner | List all users with granted access and account counts |
| `/workers` | Owner | View all running `rpc-cloud` worker processes |
| `/link [label]` | Authorized | Link a Discord account via one-click OAuth2 PKCE |
| `/accounts` | Authorized | List your linked accounts and live worker status |
| `/panel` | Authorized | Open the interactive multi-account Rich Presence panel |
