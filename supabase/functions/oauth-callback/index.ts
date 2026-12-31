// Supabase Edge Function: oauth-callback
// Deploy with: supabase functions deploy oauth-callback --no-verify-jwt
//
// Discord redirects the user's browser here after clicking Authorize in /link.
// No public IP or open port is required on the VPS!
//
// Required Edge Function secrets (auto-provided by Supabase):
//   SUPABASE_URL
//   SUPABASE_SERVICE_ROLE_KEY

import { createClient } from "https://esm.sh/@supabase/supabase-js@2.49.1";

const TOKEN_URL = "https://discord.com/api/v10/oauth2/token";
const ME_URL = "https://discord.com/api/v10/users/@me";

function escapeHtml(value: string): string {
  return value
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function renderPage(title: string, subtitle: string, ok: boolean, detail?: string): Response {
  const accent = ok ? "#5865F2" : "#ED4245";
  const badge = ok ? "LINKED" : "ERROR";
  const icon = ok ? "✓" : "!";
  const html = `<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>${escapeHtml(title)}</title>
  <style>
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      min-height: 100vh;
      display: grid;
      place-items: center;
      padding: 24px;
      background: #0d0e12;
      color: #f2f3f5;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Inter, Roboto, sans-serif;
    }
    .card {
      width: 100%;
      max-width: 440px;
      background: #161820;
      border: 1px solid #262936;
      border-radius: 18px;
      padding: 32px 28px;
      text-align: center;
      box-shadow: 0 24px 64px rgba(0,0,0,0.45);
    }
    .icon {
      width: 56px;
      height: 56px;
      border-radius: 16px;
      margin: 0 auto 18px;
      display: grid;
      place-items: center;
      font-size: 26px;
      font-weight: 700;
      background: ${accent}22;
      color: ${accent};
      border: 1px solid ${accent}55;
    }
    .badge {
      display: inline-block;
      font-size: 11px;
      font-weight: 700;
      letter-spacing: 0.08em;
      padding: 4px 10px;
      border-radius: 999px;
      background: ${accent}22;
      color: ${accent};
      margin-bottom: 12px;
    }
    h1 { font-size: 22px; font-weight: 700; margin-bottom: 10px; }
    p { font-size: 14px; color: #a7adbd; line-height: 1.55; }
    .detail {
      margin-top: 16px;
      padding: 12px 14px;
      border-radius: 12px;
      background: #101218;
      border: 1px solid #232633;
      color: #d7dbe6;
      font-size: 13px;
      word-break: break-word;
    }
    .hint { margin-top: 22px; font-size: 12px; color: #6e7487; }
  </style>
</head>
<body>
  <main class="card">
    <div class="icon">${icon}</div>
    <div class="badge">${badge}</div>
    <h1>${escapeHtml(title)}</h1>
    <p>${escapeHtml(subtitle)}</p>
    ${detail ? `<div class="detail">${escapeHtml(detail)}</div>` : ""}
    <div class="hint">You can close this tab and return to Discord.</div>
  </main>
</body>
</html>`;
  return new Response(html, {
    status: ok ? 200 : 400,
    headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store" },
  });
}

function avatarUrl(user: { id: string; avatar?: string | null; discriminator?: string }): string {
  if (user.avatar) {
    const ext = user.avatar.startsWith("a_") ? "gif" : "png";
    return `https://cdn.discordapp.com/avatars/${user.id}/${user.avatar}.${ext}?size=128`;
  }
  const idx = Number((BigInt(user.id) >> 22n) % 6n);
  return `https://cdn.discordapp.com/embed/avatars/${idx}.png`;
}

Deno.serve(async (req: Request) => {
  const url = new URL(req.url);
  const error = url.searchParams.get("error");
  if (error) {
    const desc = url.searchParams.get("error_description") ?? error;
    return renderPage("Authorization cancelled", "Discord did not complete authorization.", false, desc);
  }

  const code = url.searchParams.get("code")?.trim();
  const state = url.searchParams.get("state")?.trim();
  if (!code || !state) {
    return renderPage("Invalid link", "Missing code or state parameter. Run /link again in Discord.", false);
  }

  const supabaseUrl = Deno.env.get("SUPABASE_URL");
  const serviceKey = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY");
  if (!supabaseUrl || !serviceKey) {
    return renderPage("Server misconfigured", "Missing Supabase environment variables.", false);
  }

  const supabase = createClient(supabaseUrl, serviceKey, {
    auth: { persistSession: false, autoRefreshToken: false },
  });

  // 1) Look up and validate state
  const { data: stateRow, error: stateErr } = await supabase
    .from("oauth_states")
    .select("*")
    .eq("state", state)
    .maybeSingle();

  if (stateErr || !stateRow) {
    return renderPage("Link expired or invalid", "Run /link in Discord to generate a fresh authorization link.", false);
  }
  if (stateRow.used_at) {
    return renderPage("Link already used", "This authorization link was already redeemed. Run /link for a new one.", false);
  }
  if (new Date(stateRow.expires_at).getTime() < Date.now()) {
    return renderPage("Link expired", "This /link URL timed out. Run /link again in Discord.", false);
  }

  // Mark state as used immediately (prevents replay)
  await supabase
    .from("oauth_states")
    .update({ used_at: new Date().toISOString() })
    .eq("state", state);

  // 2) Exchange code via PKCE (Public Client — no client secret needed)
  const form = new URLSearchParams({
    client_id: stateRow.client_id,
    grant_type: "authorization_code",
    code,
    redirect_uri: stateRow.redirect_uri,
    code_verifier: stateRow.code_verifier,
  });

  const tokenResp = await fetch(TOKEN_URL, {
    method: "POST",
    headers: {
      "content-type": "application/x-www-form-urlencoded",
      accept: "application/json",
      "user-agent": "RPC-NT-Bot/1.0",
    },
    body: form.toString(),
  });

  const tokenJson = await tokenResp.json().catch(() => ({}));
  if (!tokenResp.ok || !tokenJson.access_token) {
    const msg = tokenJson.error_description || tokenJson.error || `HTTP ${tokenResp.status}`;
    return renderPage("Token exchange failed", "Discord rejected the authorization code.", false, String(msg));
  }

  // 3) Fetch authorized Discord account profile
  const meResp = await fetch(ME_URL, {
    headers: {
      authorization: `Bearer ${tokenJson.access_token}`,
      accept: "application/json",
      "user-agent": "RPC-NT-Bot/1.0",
    },
  });
  const meJson = await meResp.json().catch(() => ({}));
  if (!meResp.ok || !meJson.id) {
    return renderPage("Profile lookup failed", "Could not read your Discord account info.", false);
  }

  const expiresIn = Number(tokenJson.expires_in ?? 0);
  const tokenExpiresAt = expiresIn > 0 ? Math.floor(Date.now() / 1000) + expiresIn : 0;
  const displayName = meJson.global_name || meJson.username || meJson.id;

  // 4) Upsert linked account row (preserves existing presence config if re-linking)
  const { data: existing } = await supabase
    .from("linked_accounts")
    .select("id")
    .eq("owner_user_id", stateRow.owner_user_id)
    .eq("target_user_id", String(meJson.id))
    .maybeSingle();

  if (existing?.id) {
    const { error: updErr } = await supabase
      .from("linked_accounts")
      .update({
        username: String(meJson.username ?? ""),
        global_name: String(meJson.global_name ?? ""),
        avatar_url: avatarUrl(meJson),
        label: stateRow.account_label || undefined,
        client_id: stateRow.client_id,
        access_token: String(tokenJson.access_token),
        refresh_token: String(tokenJson.refresh_token ?? ""),
        token_type: String(tokenJson.token_type ?? "Bearer"),
        scope: String(tokenJson.scope ?? "openid sdk.social_layer_presence"),
        token_expires_at: tokenExpiresAt,
        enabled: true,
      })
      .eq("id", existing.id);

    if (updErr) {
      return renderPage("Save failed", "Could not update the linked account.", false, updErr.message);
    }
  } else {
    // Enforce max_accounts limit
    const { data: grant } = await supabase
      .from("access_grants")
      .select("max_accounts, expires_at")
      .eq("discord_user_id", stateRow.owner_user_id)
      .maybeSingle();

    if (!grant || (grant.expires_at && new Date(grant.expires_at).getTime() < Date.now())) {
      return renderPage("Access expired", "Your bot access is no longer active. Contact the owner.", false);
    }

    const { count } = await supabase
      .from("linked_accounts")
      .select("id", { count: "exact", head: true })
      .eq("owner_user_id", stateRow.owner_user_id);

    if ((count ?? 0) >= grant.max_accounts) {
      return renderPage(
        "Account limit reached",
        `You already have ${count}/${grant.max_accounts} linked accounts. Unlink one first in /panel.`,
        false,
      );
    }

    const { error: insErr } = await supabase.from("linked_accounts").insert({
      owner_user_id: stateRow.owner_user_id,
      target_user_id: String(meJson.id),
      username: String(meJson.username ?? ""),
      global_name: String(meJson.global_name ?? ""),
      avatar_url: avatarUrl(meJson),
      label: stateRow.account_label || displayName,
      client_id: stateRow.client_id,
      access_token: String(tokenJson.access_token),
      refresh_token: String(tokenJson.refresh_token ?? ""),
      token_type: String(tokenJson.token_type ?? "Bearer"),
      scope: String(tokenJson.scope ?? "openid sdk.social_layer_presence"),
      token_expires_at: tokenExpiresAt,
      enabled: true,
    });

    if (insErr) {
      return renderPage("Save failed", "Could not store the linked account.", false, insErr.message);
    }
  }

  return renderPage(
    "Account linked!",
    "Your Rich Presence worker will start automatically within a few seconds. Run /panel in Discord to customize it.",
    true,
    `${displayName} (@${meJson.username})`,
  );
});
