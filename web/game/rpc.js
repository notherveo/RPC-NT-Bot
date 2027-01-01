/**
 * Bloom — Daylight Greenhouse
 * Optional Discord Rich Presence bridge.
 *
 * Design rules:
 * - Zero separate RPC daemon or secret handling in the browser.
 * - Produces a strictly sanitized payload matching worker_manager.py::_build_presence_payload
 *   so players who also use /blush's existing 24/7 bot (/panel) stay 100% compatible.
 * - Clearly separates automatic "Game Activity" from optional user-controlled "Manual Activity".
 */

import { FLOWER_BY_ID, FLOWERS, MOODS, getRank, getUnlockedPlots } from "./data.js";

const ALLOWED_TYPES = new Set(["playing", "listening", "watching", "competing"]);

const ACTIVITY_VERBS = {
  playing: "Playing",
  listening: "Listening to",
  watching: "Watching",
  competing: "Competing in",
};

/**
 * Strip control chars & cap length to avoid malformed or unsafe RPC strings.
 */
export function sanitizeText(value, fallback, maxLen = 128) {
  if (typeof value !== "string") return fallback;
  const cleaned = value.replace(/[\u0000-\u001f\u007f<>]/g, "").trim();
  if (cleaned.length < 2) return fallback;
  return cleaned.slice(0, maxLen);
}

/**
 * Derives a genuine, read-only activity snapshot from the live greenhouse state.
 */
export function buildGameActivity(state) {
  const unlocked = getUnlockedPlots(state);
  const blooming = [];
  const growing = [];

  for (let i = 0; i < unlocked; i++) {
    const plot = state.plots[i];
    if (!plot.flowerId) continue;
    const f = FLOWER_BY_ID[plot.flowerId];
    if (!f) continue;
    if (plot.progress >= 1) blooming.push(f);
    else growing.push(f);
  }

  const moodObj = MOODS.find((m) => m.id === state.mood) || MOODS[1];
  const foundCount = Object.keys(state.collection).length;
  const rank = getRank(state.stats.ordersCompleted || 0);

  let details = "Tending the greenhouse";
  if (state.activeOrder) {
    details = `Bouquet for ${state.activeOrder.neighbor}`;
  } else if (blooming.length === 1) {
    details = `${blooming[0].name} is in bloom`;
  } else if (blooming.length > 1) {
    details = `${blooming.length} flowers in full bloom`;
  } else if (growing.length > 0) {
    details = `Growing ${growing[0].name}`;
  } else {
    details = "Choosing seeds for the bench";
  }

  const stateLine = `${rank.current} · ${foundCount}/${FLOWERS.length} · ${moodObj.short}`;

  return {
    activity_type: "playing",
    status_display_type: "details",
    name: "Bloom",
    details: sanitizeText(details, "Tending the greenhouse", 128),
    state: sanitizeText(stateLine, "Daylight Greenhouse", 128),
    large_image: "",
    large_text: "Bloom — Daylight Greenhouse",
    buttons: [
      { label: "Play Bloom", url: "https://bloom.theveo.wtf/" },
      { label: "Join /blush", url: "https://discord.gg/bJwEeK4wuZ" },
    ],
    elapsed: true,
  };
}

/**
 * Builds the sanitized manual presence payload controlled by the user.
 */
export function buildManualActivity(rpcConfig) {
  const type = ALLOWED_TYPES.has(rpcConfig.manualType) ? rpcConfig.manualType : "playing";
  return {
    activity_type: type,
    status_display_type: "details",
    name: "Bloom",
    details: sanitizeText(rpcConfig.manualDetails, "Relaxing in Bloom", 128),
    state: sanitizeText(rpcConfig.manualState, "bloom.theveo.wtf", 128),
    large_image: "",
    large_text: "Bloom",
    buttons: [
      { label: "Play Bloom", url: "https://bloom.theveo.wtf/" },
    ],
    elapsed: Boolean(rpcConfig.manualElapsed),
  };
}

/**
 * Returns the active presence payload + human-readable heading.
 */
export function getActivePresence(state) {
  const payload =
    state.rpc.mode === "manual"
      ? buildManualActivity(state.rpc)
      : buildGameActivity(state);

  const verb = ACTIVITY_VERBS[payload.activity_type] || "Playing";
  return {
    payload,
    heading: `${verb} ${payload.name}`,
    mode: state.rpc.mode,
    enabled: Boolean(state.rpc.enabled),
  };
}
