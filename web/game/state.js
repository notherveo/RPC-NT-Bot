/**
 * Bloom — Daylight Greenhouse
 * Isolated per-browser state management, persistence, and offline progression.
 */

import {
  MAX_OFFLINE_SECONDS,
  MAX_PLOTS,
  SAVE_KEY,
  FLOWER_BY_ID,
  generateOrder,
  getAutoMistIntervalSec,
  getGrowRateMultiplier,
  getUnlockedPlots,
} from "./data.js";

export function createDefaultState() {
  const now = Date.now();
  const base = {
    version: 2,
    petals: 0,
    mood: "sunlit",
    soundEnabled: true,
    selectedSeed: "mystery", // "mystery" or a discovered flower id
    plots: Array.from({ length: MAX_PLOTS }, (_, i) => ({
      index: i,
      flowerId: i === 0 ? "chamomile" : null, // Start with one tender sprout in progress
      progress: i === 0 ? 0.36 : 0,           // 0..1
      moisture: i === 0 ? 0.7 : 0,            // 0..1 visual soil dampness
      care: i === 0 ? 1 : 0,                  // mists given -> >=2 grants Happy Bloom (+30%)
      plantedAt: i === 0 ? now : 0,
    })),
    upgrades: {
      can: 0,
      lamp: 0,
      mister: 0,
      spores: 0,
      planter: 0,
    },
    potStyle: "terracotta",
    ownedStyles: ["terracotta"],
    collection: {},   // flowerId -> count harvested
    achievements: [], // array of unlocked achievement ids
    activeOrder: null,
    stats: {
      planted: 1,
      mists: 0,
      harvested: 0,
      happyBlooms: 0,
      ordersCompleted: 0,
      totalPetals: 0,
      startedAt: now,
    },
    rpc: {
      enabled: false,
      mode: "game", // "game" | "manual"
      manualType: "playing",
      manualDetails: "Relaxing in Bloom",
      manualState: "Tending the greenhouse",
      manualElapsed: true,
    },
    lastSavedAt: now,
  };
  base.activeOrder = generateOrder(base);
  return base;
}

function clamp(num, min, max) {
  return Math.max(min, Math.min(max, num));
}

function sanitizeState(raw) {
  const base = createDefaultState();
  if (!raw || typeof raw !== "object") return base;

  const state = {
    ...base,
    petals: Number.isFinite(raw.petals) && raw.petals >= 0 ? Math.floor(raw.petals) : 0,
    mood: ["morning", "sunlit", "golden", "dusk"].includes(raw.mood) ? raw.mood : "sunlit",
    soundEnabled: typeof raw.soundEnabled === "boolean" ? raw.soundEnabled : true,
    selectedSeed: typeof raw.selectedSeed === "string" ? raw.selectedSeed : "mystery",
    upgrades: {
      can: clamp(parseInt(raw.upgrades?.can, 10) || 0, 0, 8),
      lamp: clamp(parseInt(raw.upgrades?.lamp, 10) || 0, 0, 8),
      mister: clamp(parseInt(raw.upgrades?.mister, 10) || 0, 0, 6),
      spores: clamp(parseInt(raw.upgrades?.spores, 10) || 0, 0, 7),
      planter: clamp(parseInt(raw.upgrades?.planter, 10) || 0, 0, 3),
    },
    potStyle: ["terracotta", "celadon", "brass", "porcelain"].includes(raw.potStyle)
      ? raw.potStyle
      : "terracotta",
    ownedStyles: Array.isArray(raw.ownedStyles)
      ? Array.from(new Set(["terracotta", ...raw.ownedStyles.filter((s) => ["terracotta", "celadon", "brass", "porcelain"].includes(s))]))
      : ["terracotta"],
    collection: {},
    achievements: Array.isArray(raw.achievements)
      ? raw.achievements.filter((id) => typeof id === "string")
      : [],
    stats: {
      planted: Math.max(0, parseInt(raw.stats?.planted, 10) || 0),
      mists: Math.max(0, parseInt(raw.stats?.mists, 10) || 0),
      harvested: Math.max(0, parseInt(raw.stats?.harvested, 10) || 0),
      happyBlooms: Math.max(0, parseInt(raw.stats?.happyBlooms, 10) || 0),
      ordersCompleted: Math.max(0, parseInt(raw.stats?.ordersCompleted, 10) || 0),
      totalPetals: Math.max(0, parseInt(raw.stats?.totalPetals, 10) || 0),
      startedAt: Number.isFinite(raw.stats?.startedAt) ? raw.stats.startedAt : Date.now(),
    },
    activeOrder: raw.activeOrder && typeof raw.activeOrder === "object" && raw.activeOrder.needs
      ? raw.activeOrder
      : null,
    rpc: {
      enabled: Boolean(raw.rpc?.enabled),
      mode: raw.rpc?.mode === "manual" ? "manual" : "game",
      manualType: ["playing", "listening", "watching", "competing"].includes(raw.rpc?.manualType)
        ? raw.rpc.manualType
        : "playing",
      manualDetails: typeof raw.rpc?.manualDetails === "string"
        ? raw.rpc.manualDetails.slice(0, 128)
        : "Relaxing in Bloom",
      manualState: typeof raw.rpc?.manualState === "string"
        ? raw.rpc.manualState.slice(0, 128)
        : "Tending the greenhouse",
      manualElapsed: raw.rpc?.manualElapsed !== false,
    },
    lastSavedAt: Number.isFinite(raw.lastSavedAt) ? raw.lastSavedAt : Date.now(),
  };

  if (raw.collection && typeof raw.collection === "object") {
    for (const [key, val] of Object.entries(raw.collection)) {
      if (FLOWER_BY_ID[key] && Number.isFinite(val) && val > 0) {
        state.collection[key] = Math.floor(val);
      }
    }
  }

  if (state.selectedSeed !== "mystery" && !state.collection[state.selectedSeed]) {
    state.selectedSeed = "mystery";
  }

  if (Array.isArray(raw.plots)) {
    state.plots = Array.from({ length: MAX_PLOTS }, (_, i) => {
      const p = raw.plots[i];
      if (!p || typeof p !== "object") {
        return { index: i, flowerId: null, progress: 0, moisture: 0, care: 0, plantedAt: 0 };
      }
      const validFlower = p.flowerId && FLOWER_BY_ID[p.flowerId] ? p.flowerId : null;
      return {
        index: i,
        flowerId: validFlower,
        progress: validFlower ? clamp(Number(p.progress) || 0, 0, 1) : 0,
        moisture: validFlower ? clamp(Number(p.moisture) || 0, 0, 1) : 0,
        care: validFlower ? Math.max(0, parseInt(p.care, 10) || 0) : 0,
        plantedAt: validFlower && Number.isFinite(p.plantedAt) ? p.plantedAt : 0,
      };
    });
  }

  // Ensure returning v1 players seamlessly get their first neighbor bouquet order
  if (!state.activeOrder) {
    state.activeOrder = generateOrder(state);
  }

  return state;
}

export function loadState() {
  try {
    const raw = window.localStorage.getItem(SAVE_KEY);
    if (!raw) {
      return { state: createDefaultState(), offline: null };
    }
    const parsed = JSON.parse(raw);
    const state = sanitizeState(parsed);
    const offline = applyOfflineProgress(state);
    return { state, offline };
  } catch {
    return { state: createDefaultState(), offline: null };
  }
}

export function saveState(state) {
  try {
    state.lastSavedAt = Date.now();
    window.localStorage.setItem(SAVE_KEY, JSON.stringify(state));
  } catch {
    // Ignore storage quota or private browsing failures silently
  }
}

export function resetState() {
  const fresh = createDefaultState();
  saveState(fresh);
  return fresh;
}

/**
 * Advances planted plots for elapsed time while the tab was closed.
 * Returns a summary object if meaningful progress occurred, else null.
 */
export function applyOfflineProgress(state, now = Date.now()) {
  const elapsedSec = clamp((now - state.lastSavedAt) / 1000, 0, MAX_OFFLINE_SECONDS);
  if (elapsedSec < 15) return null;

  const growMult = getGrowRateMultiplier(state);
  const autoInterval = getAutoMistIntervalSec(state);
  const autoMists = autoInterval ? Math.floor(elapsedSec / autoInterval) : 0;
  const unlocked = getUnlockedPlots(state);

  let maturedCount = 0;
  let progressedCount = 0;

  for (let i = 0; i < unlocked; i++) {
    const plot = state.plots[i];
    if (!plot.flowerId || plot.progress >= 1) continue;
    const flower = FLOWER_BY_ID[plot.flowerId];
    if (!flower) continue;

    const wasBloom = plot.progress >= 1;
    // Passive growth + modest benefit from auto-mister
    const passiveGain = (elapsedSec / flower.growSec) * growMult;
    const misterGain = autoMists > 0 ? autoMists * 0.14 : 0;
    const next = Math.min(1, plot.progress + passiveGain + misterGain);

    if (next > plot.progress + 0.01) {
      progressedCount += 1;
    }
    plot.progress = next;
    plot.moisture = clamp(plot.moisture - elapsedSec / 90 + (autoMists > 0 ? 0.35 : 0), 0.1, 1);

    if (!wasBloom && plot.progress >= 1) {
      maturedCount += 1;
    }
  }

  state.lastSavedAt = now;
  if (maturedCount === 0 && progressedCount === 0) return null;
  return { elapsedSec, maturedCount, progressedCount };
}
