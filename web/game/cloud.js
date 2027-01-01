/**
 * Bloom — Daylight Greenhouse
 * Optional Discord cloud-sync client talking ONLY to the bloom-sync Edge Function.
 * Zero secrets or Supabase keys in the browser.
 */

const SYNC_ENDPOINT = "https://msjttzxjhkscvjvgztge.supabase.co/functions/v1/bloom-sync";
const SESSION_KEY = "bloom_session_v1";

export class BloomCloud {
  constructor({ onProfile, onError }) {
    this.onProfile = onProfile;
    this.onError = onError;
    this.sessionToken = this._readSession();
    this.profile = null;
    this._saveTimer = null;
    this._pendingPayload = null;
  }

  _readSession() {
    try {
      return window.localStorage.getItem(SESSION_KEY) || "";
    } catch {
      return "";
    }
  }

  _writeSession(token) {
    this.sessionToken = token || "";
    try {
      if (token) window.localStorage.setItem(SESSION_KEY, token);
      else window.localStorage.removeItem(SESSION_KEY);
    } catch {
      // ignore
    }
  }

  get isLinked() {
    return Boolean(this.sessionToken && this.profile);
  }

  async _call(body, withAuth = false) {
    const headers = { "content-type": "application/json" };
    if (withAuth && this.sessionToken) {
      headers.authorization = `Bearer ${this.sessionToken}`;
    }
    const resp = await fetch(SYNC_ENDPOINT, {
      method: "POST",
      headers,
      body: JSON.stringify(body),
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      const err = new Error(data.error || `HTTP ${resp.status}`);
      err.status = resp.status;
      throw err;
    }
    return data;
  }

  /**
   * Checks URL for ?link=<magic-token> from Discord /play, or restores existing session.
   * Returns { linked: boolean, profile: object|null, claimedNow: boolean }.
   */
  async init() {
    const url = new URL(window.location.href);
    const linkToken = url.searchParams.get("link")?.trim();

    if (linkToken) {
      // Strip one-time token from address bar immediately so it's never bookmarked or shared
      url.searchParams.delete("link");
      window.history.replaceState({}, "", url.pathname + (url.search || "") + url.hash);

      try {
        const res = await this._call({ action: "claim", token: linkToken }, false);
        this._writeSession(res.sessionToken);
        this.profile = res.profile;
        if (this.onProfile) this.onProfile(this.profile, true);
        return { linked: true, profile: this.profile, claimedNow: true };
      } catch (err) {
        if (this.onError) this.onError(err.message || "Could not claim /play link");
        return { linked: false, profile: null, claimedNow: false };
      }
    }

    if (!this.sessionToken) {
      return { linked: false, profile: null, claimedNow: false };
    }

    try {
      const res = await this._call({ action: "load" }, true);
      this.profile = res.profile;
      if (this.onProfile) this.onProfile(this.profile, false);
      return { linked: true, profile: this.profile, claimedNow: false };
    } catch (err) {
      if (err.status === 401 || err.status === 404) {
        this._writeSession("");
        this.profile = null;
      }
      return { linked: false, profile: null, claimedNow: false };
    }
  }

  /**
   * Debounced background cloud save (4s) — safe no-op when playing as guest.
   */
  scheduleSave({ gameState, syncRpc, rpcSnapshot }) {
    if (!this.isLinked) return;
    this._pendingPayload = {
      action: "save",
      game_state: gameState,
      sync_rpc: Boolean(syncRpc),
      rpc_snapshot: rpcSnapshot,
    };
    if (this._saveTimer) window.clearTimeout(this._saveTimer);
    this._saveTimer = window.setTimeout(() => this.flush(), 4000);
  }

  async flush() {
    if (this._saveTimer) {
      window.clearTimeout(this._saveTimer);
      this._saveTimer = null;
    }
    if (!this.isLinked || !this._pendingPayload) return;
    const payload = this._pendingPayload;
    this._pendingPayload = null;
    try {
      const res = await this._call(payload, true);
      if (this.profile) {
        this.profile.sync_rpc = Boolean(res.sync_rpc);
        this.profile.updated_at = res.updated_at;
      }
    } catch {
      // Keep local save safe; silently ignore transient network errors
    }
  }

  async setSyncRpc(enabled, rpcSnapshot, gameState) {
    if (!this.isLinked) return false;
    try {
      const res = await this._call(
        {
          action: "save",
          sync_rpc: Boolean(enabled),
          rpc_snapshot: rpcSnapshot,
          game_state: gameState,
        },
        true,
      );
      if (this.profile) {
        this.profile.sync_rpc = Boolean(res.sync_rpc);
      }
      return true;
    } catch (err) {
      if (this.onError) this.onError(err.message || "Could not update Discord sync");
      return false;
    }
  }

  async logout() {
    if (this.sessionToken) {
      try {
        await this._call({ action: "logout" }, true);
      } catch {
        // ignore
      }
    }
    this._writeSession("");
    this.profile = null;
    if (this.onProfile) this.onProfile(null, false);
  }
}

/**
 * Picks whichever save has more real progress so linking never wipes a player's garden.
 */
export function pickNewerState(localState, cloudRaw) {
  if (!cloudRaw || typeof cloudRaw !== "object" || !cloudRaw.stats) return localState;
  const localScore = (localState.stats?.totalPetals || 0) + (localState.stats?.ordersCompleted || 0) * 50;
  const cloudScore = (cloudRaw.stats?.totalPetals || 0) + (cloudRaw.stats?.ordersCompleted || 0) * 50;
  if (cloudScore > localScore) return cloudRaw;
  if (cloudScore === localScore && (cloudRaw.lastSavedAt || 0) > (localState.lastSavedAt || 0)) {
    return cloudRaw;
  }
  return localState;
}
