// Supabase Edge Function: bloom-sync
// Deploy with: Verify JWT = OFF (--no-verify-jwt)
//
// Handles:
//   POST { action: "claim", token }                           -> exchange /play magic link for 90d session token
//   POST { action: "load" }                  + Bearer session -> return player profile & cloud save
//   POST { action: "save", game_state, sync_rpc, rpc_snapshot } + Bearer session -> save & sanitize snapshot
//   POST { action: "logout" }                + Bearer session -> revoke session token
//
// Security:
//   - Only stores SHA-256 hashes of magic link & session tokens in DB.
//   - Never touches linked_accounts, access_grants, or oauth_states.
//   - Strictly sanitizes rpc_snapshot before saving.

import { createClient } from "https://esm.sh/@supabase/supabase-js@2.49.1";

const ALLOWED_ORIGINS = new Set([
  "https://bloom.theveo.wtf",
  "http://localhost:3000",
  "http://localhost:5173",
  "http://localhost:8000",
  "http://127.0.0.1:8000",
]);

const ALLOWED_ACTIVITY_TYPES = new Set(["playing", "listening", "watching", "competing"]);
const SESSION_TTL_MS = 90 * 24 * 60 * 60 * 1000; // 90 days
const MAX_STATE_BYTES = 64 * 1024; // 64 KB safety cap

function corsHeaders(req: Request): Record<string, string> {
  const origin = req.headers.get("origin") ?? "";
  const allow = ALLOWED_ORIGINS.has(origin) ? origin : "https://bloom.theveo.wtf";
  return {
    "access-control-allow-origin": allow,
    "access-control-allow-methods": "POST, OPTIONS",
    "access-control-allow-headers": "authorization, content-type",
    "access-control-max-age": "86400",
    "vary": "origin",
  };
}

function json(req: Request, status: number, body: Record<string, unknown>): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      ...corsHeaders(req),
      "content-type": "application/json; charset=utf-8",
      "cache-control": "no-store",
    },
  });
}

async function sha256Hex(input: string): Promise<string> {
  const bytes = new TextEncoder().encode(input);
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(digest))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

function randomToken(): string {
  const bytes = new Uint8Array(32);
  crypto.getRandomValues(bytes);
  return Array.from(bytes)
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

function cleanStr(value: unknown, maxLen: number): string {
  if (typeof value !== "string") return "";
  return value.replace(/[\u0000-\u001f\u007f<>]/g, "").trim().slice(0, maxLen);
}

function sanitizeRpcSnapshot(raw: unknown): Record<string, unknown> {
  if (!raw || typeof raw !== "object") return {};
  const obj = raw as Record<string, unknown>;
  const act = String(obj.activity_type ?? "playing").toLowerCase();
  const details = cleanStr(obj.details, 128);
  const state = cleanStr(obj.state, 128);
  const out: Record<string, unknown> = {
    activity_type: ALLOWED_ACTIVITY_TYPES.has(act) ? act : "playing",
    name: cleanStr(obj.name, 64) || "Bloom",
    elapsed: obj.elapsed !== false,
  };
  if (details.length >= 2) out.details = details;
  if (state.length >= 2) out.state = state;
  return out;
}

function bearerToken(req: Request): string {
  const auth = req.headers.get("authorization") ?? "";
  if (!auth.toLowerCase().startsWith("bearer ")) return "";
  return auth.slice(7).trim();
}

Deno.serve(async (req: Request) => {
  if (req.method === "OPTIONS") {
    return new Response(null, { status: 204, headers: corsHeaders(req) });
  }
  if (req.method !== "POST") {
    return json(req, 405, { error: "Method not allowed" });
  }

  const supabaseUrl = Deno.env.get("SUPABASE_URL");
  const serviceKey = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY");
  if (!supabaseUrl || !serviceKey) {
    return json(req, 500, { error: "Server misconfigured" });
  }

  const supabase = createClient(supabaseUrl, serviceKey, {
    auth: { persistSession: false, autoRefreshToken: false },
  });

  let body: Record<string, unknown>;
  try {
    body = await req.json();
  } catch {
    return json(req, 400, { error: "Invalid JSON body" });
  }

  const action = String(body.action ?? "").trim();

  // -------------------------------------------------------------------------
  // 1) claim: exchange one-time /play magic link for a 90d browser session
  // -------------------------------------------------------------------------
  if (action === "claim") {
    const rawLink = typeof body.token === "string" ? body.token.trim() : "";
    if (rawLink.length < 16 || rawLink.length > 200) {
      return json(req, 400, { error: "Invalid link token" });
    }

    const hash = await sha256Hex(rawLink);
    const { data: linkRow, error: linkErr } = await supabase
      .from("game_magic_links")
      .select("*")
      .eq("token_hash", hash)
      .maybeSingle();

    if (linkErr || !linkRow) {
      return json(req, 401, { error: "Link invalid or expired. Run /play in Discord for a fresh link." });
    }
    if (linkRow.used_at) {
      return json(req, 401, { error: "This link was already used. Run /play again for a new one." });
    }
    if (new Date(linkRow.expires_at).getTime() < Date.now()) {
      return json(req, 401, { error: "This link expired. Run /play again in Discord." });
    }

    // Mark used immediately (atomic check on used_at IS NULL prevents replay races)
    const { data: claimed, error: claimErr } = await supabase
      .from("game_magic_links")
      .update({ used_at: new Date().toISOString() })
      .eq("token_hash", hash)
      .is("used_at", null)
      .select("discord_user_id")
      .maybeSingle();

    if (claimErr || !claimed) {
      return json(req, 401, { error: "This link was already used." });
    }

    // Upsert player profile preserving existing game_state / sync_rpc
    const { data: existingProfile } = await supabase
      .from("game_profiles")
      .select("*")
      .eq("discord_user_id", linkRow.discord_user_id)
      .maybeSingle();

    let profile = existingProfile;
    if (existingProfile) {
      const { data: updated, error: updErr } = await supabase
        .from("game_profiles")
        .update({
          username: linkRow.username,
          display_name: linkRow.display_name,
          avatar_url: linkRow.avatar_url,
        })
        .eq("discord_user_id", linkRow.discord_user_id)
        .select("discord_user_id, username, display_name, avatar_url, game_state, sync_rpc, rpc_snapshot, updated_at")
        .single();
      if (updErr) return json(req, 500, { error: "Could not update profile" });
      profile = updated;
    } else {
      const { data: inserted, error: insErr } = await supabase
        .from("game_profiles")
        .insert({
          discord_user_id: linkRow.discord_user_id,
          username: linkRow.username,
          display_name: linkRow.display_name,
          avatar_url: linkRow.avatar_url,
        })
        .select("discord_user_id, username, display_name, avatar_url, game_state, sync_rpc, rpc_snapshot, updated_at")
        .single();
      if (insErr) return json(req, 500, { error: "Could not create profile" });
      profile = inserted;
    }

    // Issue browser session token (store only hash)
    const sessionToken = randomToken();
    const sessionHash = await sha256Hex(sessionToken);
    const expiresAt = new Date(Date.now() + SESSION_TTL_MS).toISOString();

    const { error: sessErr } = await supabase.from("game_sessions").insert({
      token_hash: sessionHash,
      discord_user_id: linkRow.discord_user_id,
      expires_at: expiresAt,
    });
    if (sessErr) return json(req, 500, { error: "Could not create session" });

    return json(req, 200, { sessionToken, profile });
  }

  // All remaining actions require a valid Bearer session token
  const rawSession = bearerToken(req);
  if (rawSession.length < 16) {
    return json(req, 401, { error: "Not signed in" });
  }
  const sessionHash = await sha256Hex(rawSession);
  const { data: sessRow } = await supabase
    .from("game_sessions")
    .select("discord_user_id, expires_at")
    .eq("token_hash", sessionHash)
    .maybeSingle();

  if (!sessRow || new Date(sessRow.expires_at).getTime() < Date.now()) {
    return json(req, 401, { error: "Session expired. Run /play in Discord to reconnect." });
  }

  const uid = sessRow.discord_user_id;

  // -------------------------------------------------------------------------
  // 2) logout
  // -------------------------------------------------------------------------
  if (action === "logout") {
    await supabase.from("game_sessions").delete().eq("token_hash", sessionHash);
    return json(req, 200, { ok: true });
  }

  // Touch last_seen_at softly
  await supabase
    .from("game_sessions")
    .update({ last_seen_at: new Date().toISOString() })
    .eq("token_hash", sessionHash);

  // -------------------------------------------------------------------------
  // 3) load
  // -------------------------------------------------------------------------
  if (action === "load") {
    const { data: profile, error } = await supabase
      .from("game_profiles")
      .select("discord_user_id, username, display_name, avatar_url, game_state, sync_rpc, rpc_snapshot, updated_at")
      .eq("discord_user_id", uid)
      .maybeSingle();
    if (error || !profile) {
      return json(req, 404, { error: "Profile not found" });
    }
    return json(req, 200, { profile });
  }

  // -------------------------------------------------------------------------
  // 4) save
  // -------------------------------------------------------------------------
  if (action === "save") {
    const patch: Record<string, unknown> = {};

    if (body.game_state && typeof body.game_state === "object") {
      const encoded = JSON.stringify(body.game_state);
      if (encoded.length > MAX_STATE_BYTES) {
        return json(req, 413, { error: "Save payload too large" });
      }
      patch.game_state = body.game_state;
    }

    if (typeof body.sync_rpc === "boolean") {
      patch.sync_rpc = body.sync_rpc;
    }

    if (body.rpc_snapshot && typeof body.rpc_snapshot === "object") {
      patch.rpc_snapshot = sanitizeRpcSnapshot(body.rpc_snapshot);
    }

    if (Object.keys(patch).length === 0) {
      return json(req, 400, { error: "Nothing to save" });
    }

    const { data: updated, error } = await supabase
      .from("game_profiles")
      .update(patch)
      .eq("discord_user_id", uid)
      .select("updated_at, sync_rpc")
      .single();

    if (error) {
      return json(req, 500, { error: "Failed to save" });
    }

    return json(req, 200, { ok: true, updated_at: updated.updated_at, sync_rpc: updated.sync_rpc });
  }

  return json(req, 400, { error: "Unknown action" });
});
