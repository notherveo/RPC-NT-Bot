// Supabase Edge Function: oauth-callback
// Deploy with: Verify JWT = OFF (--no-verify-jwt)
//
// NOTE: Supabase serves *.supabase.co Edge Function responses as text/plain
// (never rendered HTML) to prevent phishing.
// - By default, this returns a clean plain-text confirmation (no raw HTML tags).
// - Optional: set Edge Function secret `SUCCESS_REDIRECT_URL` (e.g.
//   https://theveo.wtf/linked) to 302-redirect users to web/linked.html on
//   your own domain for the full dark glassmorphism page!

import { createClient } from "https://esm.sh/@supabase/supabase-js@2.49.1";

const TOKEN_URL = "https://discord.com/api/v10/oauth2/token";
const ME_URL = "https://discord.com/api/v10/users/@me";

async function sha256Hex(input: string): Promise<string> {
  const bytes = new TextEncoder().encode(input);
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(digest))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

function randomHexToken(): string {
  const bytes = new Uint8Array(32);
  crypto.getRandomValues(bytes);
  return Array.from(bytes)
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

function respond(
  ok: boolean,
  title: string,
  subtitle: string,
  detail?: string,
  userMeta?: { name?: string; handle?: string; avatar?: string },
  gameLinkToken?: string,
): Response {
  const redirectBase = Deno.env.get("SUCCESS_REDIRECT_URL")?.trim();
  if (redirectBase) {
    const dest = new URL(redirectBase);
    dest.searchParams.set("status", ok ? "ok" : "error");
    dest.searchParams.set("title", title);
    dest.searchParams.set("message", subtitle);
    if (detail) dest.searchParams.set("detail", detail);
    if (userMeta?.name) dest.searchParams.set("name", userMeta.name);
    if (userMeta?.handle) dest.searchParams.set("handle", userMeta.handle);
    if (userMeta?.avatar) dest.searchParams.set("avatar", userMeta.avatar);
    if (gameLinkToken) dest.searchParams.set("link", gameLinkToken);
    return Response.redirect(dest.toString(), 302);
  }

  const lines = [
    ok ? "[LINKED] " + title : "[ERROR] " + title,
    "",
    subtitle,
  ];
  if (detail) {
    lines.push("", detail);
  }
  lines.push("", "You can close this tab and return to Discord.");

  return new Response(lines.join("\n"), {
    status: ok ? 200 : 400,
    headers: {
      "content-type": "text/plain; charset=utf-8",
      "cache-control": "no-store",
    },
  });
}

function avatarUrl(user: { id: string; avatar?: string | null }): string {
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
    return respond(false, "Authorization cancelled", "Discord did not complete authorization.", desc);
  }

  const code = url.searchParams.get("code")?.trim();
  const state = url.searchParams.get("state")?.trim();
  if (!code || !state) {
    return respond(false, "Invalid link", "Missing code or state parameter. Run /link again in Discord.");
  }

  const supabaseUrl = Deno.env.get("SUPABASE_URL");
  const serviceKey = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY");
  if (!supabaseUrl || !serviceKey) {
    return respond(false, "Server misconfigured", "Missing Supabase environment variables.");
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
    return respond(false, "Link expired or invalid", "Run /link in Discord to generate a fresh link.");
  }
  if (stateRow.used_at) {
    return respond(false, "Link already used", "This authorization link was already redeemed. Run /link for a new one.");
  }
  if (new Date(stateRow.expires_at).getTime() < Date.now()) {
    return respond(false, "Link expired", "This /link URL timed out. Run /link again in Discord.");
  }

  // Mark state used immediately to prevent replay
  await supabase
    .from("oauth_states")
    .update({ used_at: new Date().toISOString() })
    .eq("state", state);

  // 2) Exchange code via PKCE (Public Client)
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
    return respond(false, "Token exchange failed", "Discord rejected the authorization code.", String(msg));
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
    return respond(false, "Profile lookup failed", "Could not read your Discord account info.");
  }

  const expiresIn = Number(tokenJson.expires_in ?? 0);
  const tokenExpiresAt = expiresIn > 0 ? Math.floor(Date.now() / 1000) + expiresIn : 0;
  const displayName = String(meJson.global_name || meJson.username || meJson.id);
  const avatar = avatarUrl(meJson);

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
        avatar_url: avatar,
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
      return respond(false, "Save failed", "Could not update the linked account.", updErr.message);
    }
  } else {
    const { data: grant } = await supabase
      .from("access_grants")
      .select("max_accounts, expires_at")
      .eq("discord_user_id", stateRow.owner_user_id)
      .maybeSingle();

    if (!grant || (grant.expires_at && new Date(grant.expires_at).getTime() < Date.now())) {
      return respond(false, "Access expired", "Your bot access is no longer active. Contact the owner.");
    }

    const { count } = await supabase
      .from("linked_accounts")
      .select("id", { count: "exact", head: true })
      .eq("owner_user_id", stateRow.owner_user_id);

    if ((count ?? 0) >= grant.max_accounts) {
      return respond(
        false,
        "Account limit reached",
        `You already have ${count}/${grant.max_accounts} linked accounts. Unlink one in /panel first.`,
      );
    }

    const { error: insErr } = await supabase.from("linked_accounts").insert({
      owner_user_id: stateRow.owner_user_id,
      target_user_id: String(meJson.id),
      username: String(meJson.username ?? ""),
      global_name: String(meJson.global_name ?? ""),
      avatar_url: avatar,
      label: stateRow.account_label || displayName,
      client_id: stateRow.client_id,
      access_token: String(tokenJson.access_token),
      refresh_token: String(tokenJson.refresh_token ?? ""),
      token_type: String(tokenJson.token_type ?? "Bearer"),
      scope: String(tokenJson.scope ?? "openid sdk.social_layer_presence"),
      token_expires_at: tokenExpiresAt,
      enabled: true,
      presence: {
        activity_type: "playing",
        status_display_type: "details",
        name: "Bloom",
        details: "Tending the greenhouse",
        state: "bloom.theveo.wtf",
        state_url: "https://bloom.theveo.wtf",
        large_image: "",
        large_text: "Bloom — Daylight Greenhouse",
        small_image: "",
        small_text: "",
        buttons: [
          { label: "Play Bloom", url: "https://bloom.theveo.wtf/" },
          { label: "Join /blush", url: "https://discord.gg/bJwEeK4wuZ" },
        ],
        elapsed: true,
      },
    });

    if (insErr) {
      return respond(false, "Save failed", "Could not store the linked account.", insErr.message);
    }
  }

  // 5) Automatically create a one-time Bloom game link so linked.html signs them in seamlessly!
  // Safe no-op if supabase/game_schema.sql hasn't been executed yet.
  let gameLinkToken = "";
  try {
    const rawToken = randomHexToken();
    const tokenHash = await sha256Hex(rawToken);
    const linkExpires = new Date(Date.now() + 10 * 60 * 1000).toISOString();
    const { error: linkErr } = await supabase.from("game_magic_links").insert({
      token_hash: tokenHash,
      discord_user_id: stateRow.owner_user_id,
      username: String(meJson.username ?? ""),
      display_name: displayName,
      avatar_url: avatar,
      expires_at: linkExpires,
    });
    if (!linkErr) {
      gameLinkToken = rawToken;
    }
  } catch {
    // Ignore so Discord account linking never fails
  }

  return respond(
    true,
    "All connected",
    "Your Discord account and Bloom greenhouse are now linked. Open Bloom below or return to /panel in Discord.",
    `${displayName} (@${meJson.username})`,
    { name: displayName, handle: String(meJson.username ?? ""), avatar },
    gameLinkToken || undefined,
  );
});
