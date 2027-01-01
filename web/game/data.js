/**
 * Bloom — Daylight Greenhouse
 * Botanical definitions, upgrades, milestones, and ambient moods.
 */

export const SAVE_KEY = "bloom_garden_v1";
export const MAX_PLOTS = 6;
export const STARTING_UNLOCKED_PLOTS = 3;
export const MAX_OFFLINE_SECONDS = 24 * 60 * 60; // 24 hours cap

export const MIST_COOLDOWN_MS = 6000;   // 6s cooldown per pot (kills spam-tap exploit)
export const TONIC_COOLDOWN_MS = 30000; // 30s cooldown between tonics

export const RARITY_META = {
  common:   { label: "Common",   color: "#6a8260", bg: "#eaf0e5", weight: 68 },
  uncommon: { label: "Uncommon", color: "#7a6d93", bg: "#eeeaf4", weight: 23 },
  rare:     { label: "Rare",     color: "#9f5f72", bg: "#f6e8ec", weight: 7.5 },
  mythic:   { label: "Mythic",   color: "#52787e", bg: "#e4eff0", weight: 1.5 },
};

export const FLOWERS = [
  {
    id: "chamomile",
    name: "Chamomile",
    latin: "Matricaria recutita",
    rarity: "common",
    petalValue: 6,
    growSec: 90,
    palette: { petal: "#fffaf0", shade: "#e6dcc8", center: "#d8a441", stem: "#5d7b4e", leaf: "#739160" },
    note: "Tiny sun-warmed daisies that smell faintly of orchard apples.",
  },
  {
    id: "clover",
    name: "White Clover",
    latin: "Trifolium repens",
    rarity: "common",
    petalValue: 9,
    growSec: 120,
    palette: { petal: "#eef2e8", shade: "#cbd4be", center: "#9bb086", stem: "#4f6f46", leaf: "#668959" },
    note: "Soft trefoil leaves that fold quietly when the afternoon light fades.",
  },
  {
    id: "marigold",
    name: "Marigold",
    latin: "Calendula officinalis",
    rarity: "common",
    petalValue: 13,
    growSec: 150,
    palette: { petal: "#e9a15a", shade: "#c97a3a", center: "#8a4a24", stem: "#557249", leaf: "#6f8d5e" },
    note: "Bright apricot ruffles that keep the whole windowsill feeling sunny.",
  },
  {
    id: "lavender",
    name: "Lavender",
    latin: "Lavandula angustifolia",
    rarity: "uncommon",
    petalValue: 26,
    growSec: 240,
    palette: { petal: "#9d89ba", shade: "#7b6899", center: "#c4b4da", stem: "#5a7254", leaf: "#7a9372" },
    note: "Silver-green sprigs humming with sleepy afternoon warmth.",
  },
  {
    id: "poppy",
    name: "Field Poppy",
    latin: "Papaver rhoeas",
    rarity: "uncommon",
    petalValue: 34,
    growSec: 300,
    palette: { petal: "#d97762", shade: "#b35542", center: "#3f322a", stem: "#55734b", leaf: "#708e62" },
    note: "Paper-thin crimson cups that tremble at the lightest breeze.",
  },
  {
    id: "bluebell",
    name: "Bluebell",
    latin: "Hyacinthoides non-scripta",
    rarity: "rare",
    petalValue: 65,
    growSec: 480,
    palette: { petal: "#7692c2", shade: "#536e9e", center: "#d4e0f2", stem: "#4c6d49", leaf: "#688961" },
    note: "Nodding lantern bells that glow softly in dappled morning shade.",
  },
  {
    id: "orchid",
    name: "Velvet Orchid",
    latin: "Phalaenopsis rosea",
    rarity: "rare",
    petalValue: 95,
    growSec: 660,
    palette: { petal: "#c47c94", shade: "#9c566e", center: "#e8c48d", stem: "#4b6946", leaf: "#5d7e57" },
    note: "Quietly regal blooms prized by collectors for their velvety blush.",
  },
  {
    id: "moonbloom",
    name: "Moonbloom",
    latin: "Selenicereus alba",
    rarity: "mythic",
    petalValue: 240,
    growSec: 1200,
    palette: { petal: "#e9f2f0", shade: "#a8c7c2", center: "#e6d8a2", stem: "#47665c", leaf: "#618477" },
    note: "A luminous conservatory rarity whose petals shimmer like pale glass.",
  },
];

export const FLOWER_BY_ID = Object.fromEntries(FLOWERS.map((f) => [f.id, f]));

export const MYSTERY_SEED_COST = 8;
export const TONIC_COST = 140;
export const ORDER_SWAP_COST = 45;

export const POT_STYLES = [
  { id: "terracotta", name: "Terracotta",      cost: 0,    desc: "Classic warm kiln-fired clay." },
  { id: "celadon",    name: "Celadon Glaze",   cost: 450,  desc: "Soft sage stoneware with glossy rim." },
  { id: "brass",      name: "Antique Brass",   cost: 1200, desc: "Warm brushed brass conservatory pots." },
  { id: "porcelain",  name: "Delft Porcelain", cost: 2500, desc: "Heirloom ivory glazed ceramic with cobalt band." },
];

export function getSeedCost(seedId) {
  if (!seedId || seedId === "mystery") return MYSTERY_SEED_COST;
  const f = FLOWER_BY_ID[seedId];
  if (!f) return MYSTERY_SEED_COST;
  return Math.max(2, Math.round(f.petalValue * 0.32));
}

export const UPGRADES = [
  {
    id: "can",
    name: "Copper Watering Can",
    description: "Each gentle mist adds a bit more growth.",
    maxLevel: 8,
    baseCost: 45,
    costMult: 2.35,
    effectLabel: (lvl) => `+${(5 + lvl)}% growth per mist`,
  },
  {
    id: "lamp",
    name: "Full-Spectrum Glasshouse",
    description: "Cleaner panes & soft warmth speed up passive growth.",
    maxLevel: 8,
    baseCost: 75,
    costMult: 2.45,
    effectLabel: (lvl) => `${(1 + lvl * 0.14).toFixed(2)}× passive growth`,
  },
  {
    id: "mister",
    name: "Brass Auto-Mister",
    description: "Gently mists every growing pot on a timer.",
    maxLevel: 6,
    baseCost: 160,
    costMult: 2.6,
    effectLabel: (lvl) => (lvl === 0 ? "Not installed" : `Every ${Math.max(10, 24 - lvl * 2)}s`),
  },
  {
    id: "spores",
    name: "Heirloom Seed Mix",
    description: "Raises the chance of discovering rare & mythic flowers.",
    maxLevel: 7,
    baseCost: 120,
    costMult: 2.5,
    effectLabel: (lvl) => `+${lvl * 12}% rare luck`,
  },
  {
    id: "planter",
    name: "Terracotta Planter",
    description: "Opens another sunlit spot on the potting bench.",
    maxLevel: MAX_PLOTS - STARTING_UNLOCKED_PLOTS,
    baseCost: 110,
    costMult: 2.9,
    effectLabel: (lvl) => `${STARTING_UNLOCKED_PLOTS + lvl} / ${MAX_PLOTS} pots`,
  },
];

export const ACHIEVEMENTS = [
  {
    id: "first_plant",
    title: "First Seed",
    desc: "Tuck a seed into warm soil.",
    check: (s) => s.stats.planted >= 1,
  },
  {
    id: "gentle_hands",
    title: "Gentle Hands",
    desc: "Mist your plants 15 times.",
    check: (s) => s.stats.mists >= 15,
  },
  {
    id: "first_harvest",
    title: "First Harvest",
    desc: "Gather your first full bloom.",
    check: (s) => s.stats.harvested >= 1,
  },
  {
    id: "first_order",
    title: "First Bouquet",
    desc: "Fulfill a village neighbor's order.",
    check: (s) => (s.stats.ordersCompleted || 0) >= 1,
  },
  {
    id: "petal_keeper",
    title: "Petal Keeper",
    desc: "Collect 1,000 total petals.",
    check: (s) => s.stats.totalPetals >= 1000,
  },
  {
    id: "botanist",
    title: "Small Botanist",
    desc: "Discover 4 distinct species.",
    check: (s) => Object.keys(s.collection).length >= 4,
  },
  {
    id: "rare_find",
    title: "Rare Discovery",
    desc: "Harvest a Rare or Mythic flower.",
    check: (s) =>
      Object.keys(s.collection).some((id) => {
        const f = FLOWER_BY_ID[id];
        return f && (f.rarity === "rare" || f.rarity === "mythic");
      }),
  },
  {
    id: "full_bench",
    title: "Full Conservatory",
    desc: "Unlock all 6 terracotta planters.",
    check: (s) => s.upgrades.planter >= MAX_PLOTS - STARTING_UNLOCKED_PLOTS,
  },
  {
    id: "moonlit",
    title: "Moonlit Conservatory",
    desc: "Discover the mythic Moonbloom.",
    check: (s) => Boolean(s.collection.moonbloom),
  },
];

export const RANKS = [
  { minOrders: 0,  title: "Seedling Keeper" },
  { minOrders: 1,  title: "Morning Gardener" },
  { minOrders: 3,  title: "Cottage Florist" },
  { minOrders: 6,  title: "Herbarium Botanist" },
  { minOrders: 10, title: "Glasshouse Curator" },
  { minOrders: 15, title: "Master of Bloom" },
];

export function getRank(ordersCompleted = 0) {
  let current = RANKS[0];
  let next = null;
  for (let i = 0; i < RANKS.length; i++) {
    if (ordersCompleted >= RANKS[i].minOrders) {
      current = RANKS[i];
      next = RANKS[i + 1] || null;
    }
  }
  return { current: current.title, next, ordersCompleted };
}

export const NEIGHBORS = [
  { name: "Mina",  place: "Corner Bakery", lines: ["for the morning pastry counter", "to brighten the window table", "to tie around fresh tea tins"] },
  { name: "Theo",  place: "Old Bookshop",  lines: ["to press between poetry pages", "for the reading desk vase", "as a thank-you bookmark sprig"] },
  { name: "Iris",  place: "Rainy Café",    lines: ["for the espresso bar jar", "to match the warm linen napkins", "for a quiet Sunday bouquet"] },
  { name: "Sora",  place: "Attic Studio",  lines: ["to sketch in soft daylight", "for the north windowsill", "to paint with watercolors"] },
  { name: "Noah",  place: "Paper Mill",    lines: ["to dry above the workbench", "for a handwritten letter bundle", "to scent the stationery shelf"] },
];

/**
 * Generates a gentle, achievable bouquet order based on what the player can grow.
 */
export function generateOrder(state) {
  const neighbor = NEIGHBORS[Math.floor(Math.random() * NEIGHBORS.length)];
  const reason = neighbor.lines[Math.floor(Math.random() * neighbor.lines.length)];
  const discoveredIds = FLOWERS.filter((f) => Boolean(state.collection[f.id])).map((f) => f.id);

  // Pool favors already-discovered flowers so players deliberately use the seed tray;
  // falls back to starter common blooms before first harvest.
  const pool = discoveredIds.length > 0 ? discoveredIds : ["chamomile", "clover", "marigold"];
  const pick = () => pool[Math.floor(Math.random() * pool.length)];

  const reqs = {};
  const wantTwoTypes = pool.length >= 2 && (state.stats.ordersCompleted || 0) >= 1 && Math.random() < 0.55;

  if (wantTwoTypes) {
    const a = pick();
    const others = pool.filter((id) => id !== a);
    const b = others[Math.floor(Math.random() * others.length)];
    reqs[a] = 1;
    reqs[b] = 1;
  } else {
    const a = pick();
    reqs[a] = Math.random() < 0.5 && discoveredIds.length > 0 ? 2 : 1;
    if (discoveredIds.length === 0) reqs[a] = 2;
  }

  let baseSum = 0;
  for (const [fid, qty] of Object.entries(reqs)) {
    baseSum += (FLOWER_BY_ID[fid]?.petalValue || 10) * qty;
  }
  const bonus = Math.max(12, Math.round(baseSum * 0.45));

  return {
    id: `ord_${Date.now()}_${Math.floor(Math.random() * 999)}`,
    neighbor: neighbor.name,
    place: neighbor.place,
    reason,
    needs: reqs,      // { flowerId: requiredQty }
    progress: Object.fromEntries(Object.keys(reqs).map((k) => [k, 0])),
    reward: bonus,
  };
}

export const MOODS = [
  { id: "morning", label: "Morning Dew", short: "Morning" },
  { id: "sunlit",  label: "Sunlit Noon", short: "Sunlit"  },
  { id: "golden",  label: "Golden Hour", short: "Golden"  },
  { id: "dusk",    label: "Quiet Dusk",  short: "Dusk"    },
];

export function upgradeCost(upgrade, currentLevel) {
  return Math.round(upgrade.baseCost * Math.pow(upgrade.costMult, currentLevel));
}

export function getGrowRateMultiplier(state) {
  return 1 + (state.upgrades.lamp || 0) * 0.14;
}

export function getMistBoost(state) {
  return 0.05 + (state.upgrades.can || 0) * 0.01;
}

export function getAutoMistIntervalSec(state) {
  const lvl = state.upgrades.mister || 0;
  if (lvl <= 0) return null;
  return Math.max(10, 24 - lvl * 2);
}

export function getUnlockedPlots(state) {
  return Math.min(MAX_PLOTS, STARTING_UNLOCKED_PLOTS + (state.upgrades.planter || 0));
}

export function rollFlower(state, preferredId = null, synergyBonus = 0) {
  if (preferredId && FLOWER_BY_ID[preferredId]) {
    // Players can intentionally plant any discovered species,
    // or use "mystery" for a weighted rare roll.
    return FLOWER_BY_ID[preferredId];
  }
  const luck = (state.upgrades.spores || 0) * 0.18 + synergyBonus;
  const weighted = FLOWERS.map((f) => {
    let w = RARITY_META[f.rarity].weight;
    if (f.rarity === "uncommon") w *= 1 + luck * 0.7;
    if (f.rarity === "rare") w *= 1 + luck * 1.45;
    if (f.rarity === "mythic") w *= 1 + luck * 2.3;
    return { flower: f, weight: w };
  });
  const total = weighted.reduce((acc, item) => acc + item.weight, 0);
  let r = Math.random() * total;
  for (const item of weighted) {
    r -= item.weight;
    if (r <= 0) return item.flower;
  }
  return FLOWERS[0];
}
