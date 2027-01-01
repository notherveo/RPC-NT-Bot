/**
 * Bloom — Daylight Greenhouse
 * Headless simulation engine (idle loop, interactions, upgrades, achievements).
 */

import {
  ACHIEVEMENTS,
  FLOWER_BY_ID,
  MIST_COOLDOWN_MS,
  ORDER_SWAP_COST,
  POT_STYLES,
  TONIC_COOLDOWN_MS,
  TONIC_COST,
  generateOrder,
  getAutoMistIntervalSec,
  getGrowRateMultiplier,
  getMistBoost,
  getSeedCost,
  getUnlockedPlots,
  rollFlower,
  upgradeCost,
  UPGRADES,
} from "./data.js";
import { saveState } from "./state.js";

export class BloomEngine {
  constructor(initialState, { onChange, onEvent }) {
    this.state = initialState;
    this.onChange = onChange;
    this.onEvent = onEvent; // { type: 'plant'|'mist'|'harvest'|'bloom'|'discover'|'achievement'|'upgrade'|'automist', ... }
    this._tickHandle = null;
    this._lastTick = Date.now();
    this._autoMistAcc = 0;
    this._saveAcc = 0;
    this._lastMistAt = {}; // plotIndex -> timestamp ms
    this._lastTonicAt = 0;
  }

  getMistCooldownLeft(index) {
    const last = this._lastMistAt[index] || 0;
    return Math.max(0, MIST_COOLDOWN_MS - (Date.now() - last));
  }

  getTonicCooldownLeft() {
    return Math.max(0, TONIC_COOLDOWN_MS - (Date.now() - this._lastTonicAt));
  }

  start() {
    if (this._tickHandle) return;
    this._lastTick = Date.now();
    this._tickHandle = window.setInterval(() => this._tick(), 250);
  }

  stop() {
    if (this._tickHandle) {
      window.clearInterval(this._tickHandle);
      this._tickHandle = null;
    }
    saveState(this.state);
  }

  _tick() {
    const now = Date.now();
    const dt = Math.min(2, (now - this._lastTick) / 1000);
    this._lastTick = now;

    const growMult = getGrowRateMultiplier(this.state);
    const unlocked = getUnlockedPlots(this.state);
    let dirty = false;

    for (let i = 0; i < unlocked; i++) {
      const plot = this.state.plots[i];
      if (!plot.flowerId) continue;

      // Soil gently dries over time
      if (plot.moisture > 0.14) {
        plot.moisture = Math.max(0.14, plot.moisture - dt / 80);
      }

      if (plot.progress >= 1) continue;
      const flower = FLOWER_BY_ID[plot.flowerId];
      if (!flower) continue;

      const moistureBonus = 0.85 + plot.moisture * 0.35;
      const next = Math.min(1, plot.progress + (dt / flower.growSec) * growMult * moistureBonus);
      const justBloomed = plot.progress < 1 && next >= 1;
      plot.progress = next;
      dirty = true;

      if (justBloomed) {
        this.onEvent({ type: "bloom", index: i, flower });
      }
    }

    // Brass Auto-Mister timer
    const autoInterval = getAutoMistIntervalSec(this.state);
    if (autoInterval) {
      this._autoMistAcc += dt;
      if (this._autoMistAcc >= autoInterval) {
        this._autoMistAcc = 0;
        const misted = [];
        for (let i = 0; i < unlocked; i++) {
          const plot = this.state.plots[i];
          if (!plot.flowerId || plot.progress >= 1) continue;
          const flower = FLOWER_BY_ID[plot.flowerId];
          if (!flower) continue;
          const wasBloom = plot.progress >= 1;
          plot.progress = Math.min(1, plot.progress + 0.04);
          plot.moisture = 1;
          misted.push(i);
          dirty = true;
          if (!wasBloom && plot.progress >= 1) {
            this.onEvent({ type: "bloom", index: i, flower });
          }
        }
        if (misted.length > 0) {
          this.onEvent({ type: "automist", indices: misted });
        }
      }
    }

    this._saveAcc += dt;
    if (this._saveAcc >= 5) {
      this._saveAcc = 0;
      saveState(this.state);
    }

    if (dirty) this.onChange(this.state);
  }

  interactPlot(index) {
    const unlocked = getUnlockedPlots(this.state);
    if (index < 0 || index >= unlocked) {
      // Clicking a locked pot opens the shop hint
      this.onEvent({ type: "locked", index });
      return;
    }

    const plot = this.state.plots[index];

    // 1. Empty -> plant (uses seed packet cost with safe free fallback if broke)
    if (!plot.flowerId) {
      let preferred =
        this.state.selectedSeed !== "mystery" && this.state.collection[this.state.selectedSeed]
          ? this.state.selectedSeed
          : null;

      let cost = getSeedCost(preferred || "mystery");
      let freeFallback = false;
      if (this.state.petals < cost) {
        // Never soft-lock: free fallback always gives a humble Chamomile starter sprout
        preferred = "chamomile";
        cost = 0;
        freeFallback = true;
      } else {
        this.state.petals -= cost;
      }

      let hasBloomNeighbor = false;
      for (const offset of [-1, 1]) {
        const nbIdx = index + offset;
        if (nbIdx >= 0 && nbIdx < unlocked) {
          const nb = this.state.plots[nbIdx];
          if (nb && nb.flowerId && nb.progress >= 1) {
            hasBloomNeighbor = true;
            break;
          }
        }
      }
      const synergy = !preferred && hasBloomNeighbor ? 0.35 : 0;
      const flower = rollFlower(this.state, preferred, synergy);
      plot.flowerId = flower.id;
      plot.progress = 0.08;
      plot.moisture = 0.85;
      plot.care = 0;
      plot.plantedAt = Date.now();
      this.state.stats.planted += 1;
      this.onEvent({ type: "plant", index, flower, cost, freeFallback, crossPollinated: synergy > 0 });
      this._checkAchievements();
      saveState(this.state);
      this.onChange(this.state);
      return;
    }

    const flower = FLOWER_BY_ID[plot.flowerId];
    if (!flower) return;

    // 2. Growing -> gentle mist (enforces cooldown so spam-clicking can't print petals)
    if (plot.progress < 1) {
      const cdLeft = this.getMistCooldownLeft(index);
      if (cdLeft > 0) {
        this.onEvent({ type: "cooldown", index, remainingSec: Math.ceil(cdLeft / 1000) });
        return;
      }
      this._lastMistAt[index] = Date.now();
      const boost = getMistBoost(this.state);
      const wasThirsty = plot.moisture < 0.4;
      plot.progress = Math.min(1, plot.progress + boost);
      plot.moisture = 1;
      plot.care = (plot.care || 0) + (wasThirsty ? 2 : 1);
      this.state.stats.mists += 1;
      this.onEvent({
        type: "mist",
        index,
        flower,
        bloomed: plot.progress >= 1,
        wasThirsty,
        happyReady: plot.care >= 2,
      });
      if (plot.progress >= 1) {
        this.onEvent({ type: "bloom", index, flower });
      }
      this._checkAchievements();
      saveState(this.state);
      this.onChange(this.state);
      return;
    }

    // 3. Full bloom -> harvest! (Happy Bloom gives +30% petals)
    const isNew = !this.state.collection[flower.id];
    const isHappy = (plot.care || 0) >= 2;
    const gained = isHappy ? Math.round(flower.petalValue * 1.3) : flower.petalValue;
    this.state.petals += gained;
    this.state.stats.totalPetals += gained;
    this.state.stats.harvested += 1;
    if (isHappy) this.state.stats.happyBlooms = (this.state.stats.happyBlooms || 0) + 1;
    this.state.collection[flower.id] = (this.state.collection[flower.id] || 0) + 1;

    plot.flowerId = null;
    plot.progress = 0;
    plot.moisture = 0.25;
    plot.care = 0;
    plot.plantedAt = 0;

    this.onEvent({ type: "harvest", index, flower, gained, isNew, isHappy });
    if (isNew) {
      this.onEvent({ type: "discover", flower });
    }

    // Advance active village bouquet order if this flower is needed!
    const order = this.state.activeOrder;
    if (order && order.needs && order.needs[flower.id] !== undefined) {
      const cur = order.progress[flower.id] || 0;
      const goal = order.needs[flower.id];
      if (cur < goal) {
        order.progress[flower.id] = cur + 1;
        const done = Object.entries(order.needs).every(([fid, qty]) => (order.progress[fid] || 0) >= qty);
        if (done) {
          this.state.petals += order.reward;
          this.state.stats.totalPetals += order.reward;
          this.state.stats.ordersCompleted = (this.state.stats.ordersCompleted || 0) + 1;
          this.onEvent({ type: "order_complete", order });
          this.state.activeOrder = generateOrder(this.state);
        }
      }
    }

    this._checkAchievements();
    saveState(this.state);
    this.onChange(this.state);
  }

  buyUpgrade(upgradeId) {
    const def = UPGRADES.find((u) => u.id === upgradeId);
    if (!def) return false;
    const current = this.state.upgrades[upgradeId] || 0;
    if (current >= def.maxLevel) return false;
    const cost = upgradeCost(def, current);
    if (this.state.petals < cost) return false;

    this.state.petals -= cost;
    this.state.upgrades[upgradeId] = current + 1;
    this.onEvent({ type: "upgrade", upgrade: def, level: current + 1 });
    this._checkAchievements();
    saveState(this.state);
    this.onChange(this.state);
    return true;
  }

  useSunburstTonic() {
    if (this.state.petals < TONIC_COST) return false;
    if (this.getTonicCooldownLeft() > 0) return false;
    const unlocked = getUnlockedPlots(this.state);
    const targets = [];
    for (let i = 0; i < unlocked; i++) {
      const plot = this.state.plots[i];
      if (plot.flowerId && plot.progress < 1) {
        targets.push(i);
      }
    }
    if (targets.length === 0) return false;

    this._lastTonicAt = Date.now();
    this.state.petals -= TONIC_COST;
    for (const idx of targets) {
      const plot = this.state.plots[idx];
      const flower = FLOWER_BY_ID[plot.flowerId];
      if (!flower) continue;
      plot.progress = Math.min(1, plot.progress + 0.2);
      plot.moisture = 1;
      plot.care = (plot.care || 0) + 1;
      if (plot.progress >= 1) {
        this.onEvent({ type: "bloom", index: idx, flower });
      }
    }
    this.onEvent({ type: "tonic", indices: targets, cost: TONIC_COST });
    saveState(this.state);
    this.onChange(this.state);
    return true;
  }

  swapOrder() {
    if (this.state.petals < ORDER_SWAP_COST) return false;
    this.state.petals -= ORDER_SWAP_COST;
    this.state.activeOrder = generateOrder(this.state);
    this.onEvent({ type: "order_swap", order: this.state.activeOrder });
    saveState(this.state);
    this.onChange(this.state);
    return true;
  }

  buyOrSelectStyle(styleId) {
    const def = POT_STYLES.find((s) => s.id === styleId);
    if (!def) return false;
    const owned = this.state.ownedStyles || ["terracotta"];
    if (owned.includes(styleId)) {
      this.state.potStyle = styleId;
      saveState(this.state);
      this.onChange(this.state);
      return true;
    }
    if (this.state.petals < def.cost) return false;
    this.state.petals -= def.cost;
    this.state.ownedStyles = [...owned, styleId];
    this.state.potStyle = styleId;
    this.onEvent({ type: "style", style: def });
    saveState(this.state);
    this.onChange(this.state);
    return true;
  }

  setMood(moodId) {
    if (!["morning", "sunlit", "golden", "dusk"].includes(moodId)) return;
    this.state.mood = moodId;
    saveState(this.state);
    this.onChange(this.state);
  }

  setSelectedSeed(seedId) {
    if (seedId !== "mystery" && !this.state.collection[seedId]) return;
    this.state.selectedSeed = seedId;
    saveState(this.state);
    this.onChange(this.state);
  }

  toggleSound() {
    this.state.soundEnabled = !this.state.soundEnabled;
    saveState(this.state);
    this.onChange(this.state);
  }

  updateRpcConfig(patch) {
    const next = { ...this.state.rpc, ...patch };
    next.enabled = Boolean(next.enabled);
    next.mode = next.mode === "manual" ? "manual" : "game";
    next.manualType = ["playing", "listening", "watching", "competing"].includes(next.manualType)
      ? next.manualType
      : "playing";
    next.manualDetails = String(next.manualDetails ?? "").slice(0, 128);
    next.manualState = String(next.manualState ?? "").slice(0, 128);
    next.manualElapsed = Boolean(next.manualElapsed);
    this.state.rpc = next;
    saveState(this.state);
    this.onChange(this.state);
  }

  replaceState(newState) {
    this.state = newState;
    this._autoMistAcc = 0;
    this.onChange(this.state);
  }

  _checkAchievements() {
    for (const ach of ACHIEVEMENTS) {
      if (this.state.achievements.includes(ach.id)) continue;
      if (ach.check(this.state)) {
        this.state.achievements.push(ach.id);
        this.onEvent({ type: "achievement", achievement: ach });
      }
    }
  }
}
