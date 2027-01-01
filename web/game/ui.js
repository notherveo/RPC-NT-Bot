/**
 * Bloom — Daylight Greenhouse
 * UI renderer: potting bench, particles, drawers (Shop, Journal, Presence), toasts.
 */

import {
  ACHIEVEMENTS,
  FLOWER_BY_ID,
  FLOWERS,
  MOODS,
  ORDER_SWAP_COST,
  POT_STYLES,
  RARITY_META,
  TONIC_COST,
  UPGRADES,
  getAutoMistIntervalSec,
  getRank,
  getSeedCost,
  getUnlockedPlots,
  upgradeCost,
} from "./data.js";
import { renderJournalThumb, renderPlantSVG, renderPotSVG } from "./flora.js";
import { getActivePresence } from "./rpc.js";
import { sfx } from "./sfx.js";
import { resetState } from "./state.js";

function formatDuration(sec) {
  const s = Math.max(0, Math.floor(sec));
  const m = Math.floor(s / 60);
  const h = Math.floor(m / 60);
  if (h > 0) return `${h}h ${m % 60}m`;
  if (m > 0) return `${m}m ${s % 60}s`;
  return `${s}s`;
}

function formatTimer(sec) {
  const s = Math.max(0, Math.floor(sec));
  const m = Math.floor(s / 60);
  const rem = s % 60;
  return `${String(m).padStart(2, "0")}:${String(rem).padStart(2, "0")} elapsed`;
}

export class BloomUI {
  constructor(engine, offlineSummary, cloud = null) {
    this.engine = engine;
    this.offlineSummary = offlineSummary;
    this.cloud = cloud;
    this.cloudProfile = null;
    this.activeDrawer = null; // null | "shop" | "journal" | "presence"
    this.sessionStartedAt = Date.now();
    this._timerHandle = null;
    this._lastPlotRenderKey = [];

    this._cacheElements();
    this._spawnAmbientMotes();
    this._bindGlobalEvents();
    this.render(this.engine.state);
    this._startPresenceTimer();
  }

  setCloudProfile(profile) {
    this.cloudProfile = profile || null;
    if (this.elPlayerChip) {
      if (this.cloudProfile) {
        this.elPlayerChip.style.display = "inline-flex";
        this.elPlayerName.textContent = this.cloudProfile.display_name || this.cloudProfile.username || "Player";
        if (this.cloudProfile.avatar_url && this.cloudProfile.avatar_url.startsWith("https://")) {
          this.elPlayerAvatar.src = this.cloudProfile.avatar_url;
          this.elPlayerAvatar.style.display = "block";
        } else {
          this.elPlayerAvatar.style.display = "none";
        }
      } else {
        this.elPlayerChip.style.display = "none";
      }
    }
    if (this.activeDrawer === "presence") {
      this._renderPresence(this.engine.state);
    }
  }

  _cacheElements() {
    this.elPetals = document.getElementById("petalValue");
    this.elMoodBtn = document.getElementById("moodBtn");
    this.elMoodLabel = document.getElementById("moodLabel");
    this.elSoundBtn = document.getElementById("soundBtn");
    this.elWhisper = document.getElementById("stageWhisper");
    this.elRankLine = document.getElementById("rankLine");
    this.elOrderNote = document.getElementById("orderNote");
    this.elSpeciesStat = document.getElementById("speciesStat");
    this.elBenchMeta = document.getElementById("benchMeta");
    this.elHangingLamp = document.getElementById("hangingLamp");
    this.elPotsRow = document.getElementById("potsRow");
    this.elSeedTray = document.getElementById("seedTray");
    this.elFxLayer = document.getElementById("fxLayer");
    this.elAwayBanner = document.getElementById("awayBanner");
    this.elAwayText = document.getElementById("awayText");
    this.elToastStack = document.getElementById("toastStack");
    this.elBackdrop = document.getElementById("drawerBackdrop");
    this.elPresenceDot = document.getElementById("presenceDot");
    this.elPlayerChip = document.getElementById("playerChip");
    this.elPlayerAvatar = document.getElementById("playerAvatar");
    this.elPlayerName = document.getElementById("playerName");

    this.drawers = {
      shop: document.getElementById("drawerShop"),
      journal: document.getElementById("drawerJournal"),
      presence: document.getElementById("drawerPresence"),
    };

    this.navBtns = {
      shop: document.getElementById("btnShop"),
      journal: document.getElementById("btnJournal"),
      presence: document.getElementById("btnPresence"),
    };

    this.elShopBody = document.getElementById("shopBody");
    this.elJournalBody = document.getElementById("journalBody");
    this.elPresenceBody = document.getElementById("presenceBody");
    this.elJournalSub = document.getElementById("journalSub");

    // Pre-build 6 reusable pot buttons
    this.plotEls = [];
    this.elPotsRow.innerHTML = "";
    for (let i = 0; i < 6; i++) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "plot-card";
      btn.dataset.index = String(i);
      btn.innerHTML = `
        <span class="plot-hint"></span>
        <span class="ready-badge" style="display:none"></span>
        <span class="thirsty-dot" style="display:none" title="Soil is dry — mist for Happy Bloom bonus!"></span>
        <div class="pot-slot">
          <div class="plant-layer"></div>
          <div class="pot-layer"></div>
        </div>
        <div class="pot-progress" style="display:none"><div class="pot-progress-fill"></div></div>
      `;
      btn.addEventListener("click", () => this.engine.interactPlot(i));
      this.elPotsRow.appendChild(btn);
      this.plotEls.push(btn);
    }
  }

  _spawnAmbientMotes() {
    const host = document.getElementById("motes");
    if (!host) return;
    for (let i = 0; i < 14; i++) {
      const m = document.createElement("span");
      m.className = "mote";
      const size = 2 + Math.random() * 3.5;
      m.style.width = `${size}px`;
      m.style.height = `${size}px`;
      m.style.left = `${8 + Math.random() * 84}%`;
      m.style.top = `${10 + Math.random() * 62}%`;
      m.style.setProperty("--dur", `${9 + Math.random() * 9}s`);
      m.style.setProperty("--delay", `${-Math.random() * 12}s`);
      host.appendChild(m);
    }
  }

  _bindGlobalEvents() {
    this.elMoodBtn.addEventListener("click", () => {
      const ids = MOODS.map((m) => m.id);
      const next = ids[(ids.indexOf(this.engine.state.mood) + 1) % ids.length];
      this.engine.setMood(next);
    });

    this.elSoundBtn.addEventListener("click", () => {
      this.engine.toggleSound();
      this.showToast(this.engine.state.soundEnabled ? "Sound on" : "Sound muted");
    });

    for (const [name, btn] of Object.entries(this.navBtns)) {
      btn.addEventListener("click", () => {
        this.openDrawer(this.activeDrawer === name ? null : name);
      });
    }

    document.querySelectorAll("[data-close-drawer]").forEach((btn) => {
      btn.addEventListener("click", () => this.openDrawer(null));
    });

    this.elBackdrop.addEventListener("click", () => this.openDrawer(null));

    window.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && this.activeDrawer) {
        this.openDrawer(null);
      }
    });

    document.getElementById("awayDismiss").addEventListener("click", () => {
      this.elAwayBanner.style.display = "none";
    });

    if (this.offlineSummary) {
      const { elapsedSec, maturedCount, progressedCount } = this.offlineSummary;
      const parts = [];
      if (maturedCount > 0) parts.push(`${maturedCount} flower${maturedCount > 1 ? "s" : ""} bloomed`);
      else if (progressedCount > 0) parts.push(`${progressedCount} plant${progressedCount > 1 ? "s" : ""} grew`);
      this.elAwayText.textContent = `While you were away (${formatDuration(elapsedSec)}), ${parts.join(" and ")}.`;
      this.elAwayBanner.style.display = "flex";
    }
  }

  openDrawer(name) {
    this.activeDrawer = name;
    const anyOpen = Boolean(name);
    this.elBackdrop.classList.toggle("open", anyOpen);
    for (const [key, drawer] of Object.entries(this.drawers)) {
      drawer.classList.toggle("open", key === name);
    }
    for (const [key, btn] of Object.entries(this.navBtns)) {
      btn.classList.toggle("active", key === name);
    }
    if (name === "shop") this._renderShop(this.engine.state);
    if (name === "journal") this._renderJournal(this.engine.state);
    if (name === "presence") this._renderPresence(this.engine.state);
  }

  handleEvent(evt) {
    const sound = this.engine.state.soundEnabled;

    switch (evt.type) {
      case "plant": {
        sfx.plant(sound);
        this._bouncePlot(evt.index);
        const label = evt.freeFallback
          ? "Sprout (free)"
          : evt.cost > 0
            ? `−${evt.cost}`
            : "Planted";
        this._spawnFloat(evt.index, evt.crossPollinated ? `${label} ✦` : label);
        if (evt.freeFallback) {
          this.showToast("Low petals — planted a free starter sprout");
        } else if (evt.crossPollinated) {
          this.showToast("Neighbor bloom boosted rare seed luck!");
        }
        break;
      }

      case "cooldown":
        this._spawnFloat(evt.index, `Damp · ${evt.remainingSec}s`);
        break;

      case "tonic":
        sfx.bloom(sound);
        for (const idx of evt.indices) {
          this._bouncePlot(idx);
          this._spawnDroplets(idx, 8);
        }
        this.showToast("Sunburst Tonic nudged all growing plants (+20%)", true);
        break;

      case "order_swap":
        sfx.buy(sound);
        this.showToast(`New request from ${evt.order.neighbor}`);
        break;

      case "style":
        sfx.buy(sound);
        this.showToast(`Unlocked ${evt.style.name} planters!`, true);
        break;

      case "mist":
        sfx.mist(sound);
        this._bouncePlot(evt.index);
        this._spawnDroplets(evt.index, evt.wasThirsty ? 9 : 6);
        if (!evt.bloomed) {
          this._spawnFloat(evt.index, evt.wasThirsty ? "Happy +2!" : "Mist");
        }
        break;

      case "automist":
        for (const idx of evt.indices) {
          this._spawnDroplets(idx, 5);
        }
        break;

      case "bloom":
        sfx.bloom(sound);
        this._spawnFloat(evt.index, `${evt.flower.name}!`);
        break;

      case "harvest": {
        const isRare = evt.flower.rarity === "rare" || evt.flower.rarity === "mythic";
        sfx.harvest(sound, isRare);
        this._bouncePlot(evt.index);
        this._spawnPetals(evt.index, evt.flower.palette.petal, evt.flower.palette.shade);
        this._spawnFloat(evt.index, evt.isHappy ? `+${evt.gained} ★` : `+${evt.gained} petals`);
        break;
      }

      case "order_complete":
        sfx.harvest(sound, true);
        this.showToast(`Bouquet delivered to ${evt.order.neighbor}! +${evt.order.reward} bonus petals`, true);
        break;

      case "discover":
        this.showToast(`New species discovered: ${evt.flower.name}`, true);
        break;

      case "achievement":
        this.showToast(`Milestone reached: ${evt.achievement.title}`, true);
        break;

      case "upgrade":
        sfx.buy(sound);
        this.showToast(`${evt.upgrade.name} upgraded`);
        break;

      case "locked":
        this.openDrawer("shop");
        break;
    }
  }

  render(state) {
    document.documentElement.dataset.mood = state.mood;
    const moodObj = MOODS.find((m) => m.id === state.mood) || MOODS[1];
    this.elMoodLabel.textContent = moodObj.label;
    this.elPetals.textContent = String(state.petals);

    // Sound icon state
    this.elSoundBtn.innerHTML = state.soundEnabled
      ? `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M15.54 8.46a5 5 0 0 1 0 7.07"/><path d="M19.07 4.93a10 10 0 0 1 0 14.14"/></svg>`
      : `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><line x1="23" y1="9" x2="17" y2="15"/><line x1="17" y1="9" x2="23" y2="15"/></svg>`;
    this.elSoundBtn.setAttribute("aria-label", state.soundEnabled ? "Mute sound" : "Enable sound");

    // Hanging lamp visual glow
    this.elHangingLamp.classList.toggle("lit", (state.upgrades.lamp || 0) > 0 || state.mood === "dusk");

    // Presence status indicator dot
    this.elPresenceDot.style.background = state.rpc.enabled ? "#4d6b47" : "#c7beab";

    // Conservatory caption
    // Conservatory rank & active village order
    const rank = getRank(state.stats.ordersCompleted || 0);
    const ordCount = state.stats.ordersCompleted || 0;
    this.elRankLine.textContent = rank.next
      ? `${rank.current} · ${ordCount}/${rank.next.minOrders} orders to next rank`
      : `${rank.current} · ${ordCount} orders fulfilled`;
    this._renderOrderNote(state);

    const foundCount = Object.keys(state.collection).length;
    this.elSpeciesStat.textContent = `${foundCount}/${FLOWERS.length} species`;
    const unlocked = getUnlockedPlots(state);
    const readyCount = state.plots.slice(0, unlocked).filter((p) => p.flowerId && p.progress >= 1).length;
    const growingCount = state.plots.slice(0, unlocked).filter((p) => p.flowerId && p.progress < 1).length;

    if (readyCount > 0) {
      this.elWhisper.textContent = readyCount === 1
        ? "One flower is ready to harvest."
        : `${readyCount} blooms are ready on the bench.`;
    } else if (growingCount > 0) {
      this.elWhisper.textContent = "Tap a growing plant to mist it softly.";
    } else {
      this.elWhisper.textContent = "Tap an empty pot to tuck in a seed.";
    }

    const autoSec = getAutoMistIntervalSec(state);
    this.elBenchMeta.textContent = autoSec
      ? `Auto-mister · ${autoSec}s`
      : `${unlocked}/6 planters open`;

    // Pots
    const style = state.potStyle || "terracotta";
    for (let i = 0; i < this.plotEls.length; i++) {
      this._renderPlot(this.plotEls[i], state.plots[i], i >= unlocked, style);
    }

    // Seed tray
    this._renderSeedTray(state);

    // Refresh open drawer
    if (this.activeDrawer === "shop") this._renderShop(state);
    if (this.activeDrawer === "journal") this._renderJournal(state);
    if (this.activeDrawer === "presence") this._updatePresencePreview(state);
  }

  _renderPlot(el, plot, locked, potStyle = "terracotta") {
    const idx = plot.index;
    const stage = !plot.flowerId ? "empty" : plot.progress >= 1 ? "bloom" : plot.progress >= 0.36 ? "bud" : "sprout";
    const moistureBucket = Math.round(plot.moisture * 3);
    const renderKey = `${locked ? 1 : 0}:${plot.flowerId || ""}:${stage}:${moistureBucket}:${potStyle}`;

    el.classList.toggle("is-locked", locked);
    el.classList.toggle("is-bloom", !locked && stage === "bloom");

    const hintEl = el.querySelector(".plot-hint");
    const readyBadge = el.querySelector(".ready-badge");
    const thirstyDot = el.querySelector(".thirsty-dot");
    const progWrap = el.querySelector(".pot-progress");
    const progFill = el.querySelector(".pot-progress-fill");

    if (locked) {
      hintEl.textContent = "Unlock in Shop";
      readyBadge.style.display = "none";
      thirstyDot.style.display = "none";
      el.setAttribute("aria-label", `Planter ${idx + 1}, locked. Open Shop to unlock.`);
      progWrap.style.display = "none";
    } else if (!plot.flowerId) {
      hintEl.textContent = "Plant seed";
      readyBadge.style.display = "none";
      thirstyDot.style.display = "none";
      el.setAttribute("aria-label", `Planter ${idx + 1}, empty. Click to plant a seed.`);
      progWrap.style.display = "none";
    } else {
      const f = FLOWER_BY_ID[plot.flowerId];
      if (stage === "bloom") {
        const isHappy = (plot.care || 0) >= 2;
        const val = isHappy ? Math.round(f.petalValue * 1.3) : f.petalValue;
        hintEl.textContent = isHappy
          ? `Happy ${f.name} (+${val})`
          : `Harvest ${f.name} (+${val})`;
        readyBadge.textContent = isHappy ? `+${val} ★` : `+${val}`;
        readyBadge.classList.toggle("happy", isHappy);
        readyBadge.style.display = "inline-block";
        thirstyDot.style.display = "none";
        el.setAttribute("aria-label", `Planter ${idx + 1}, ${f.name} in full bloom. Click to harvest ${val} petals.`);
        progWrap.style.display = "none";
      } else {
        const isThirsty = plot.moisture < 0.4;
        const cdLeft = this.engine.getMistCooldownLeft(idx);
        hintEl.textContent = cdLeft > 0
          ? `Damp · ${Math.ceil(cdLeft / 1000)}s`
          : isThirsty
            ? `Water ${f.name} (+30% care)`
            : `Mist ${f.name}`;
        readyBadge.style.display = "none";
        thirstyDot.style.display = isThirsty ? "block" : "none";
        el.setAttribute("aria-label", `Planter ${idx + 1}, growing ${f.name}. Click to mist.`);
        progWrap.style.display = "block";
        progFill.style.width = `${Math.max(6, Math.round(plot.progress * 100))}%`;
      }
    }

    // Only replace SVG DOM when visual stage/species/moisture bucket changes (preserves smooth sway!)
    if (this._lastPlotRenderKey[idx] !== renderKey) {
      this._lastPlotRenderKey[idx] = renderKey;
      const plantLayer = el.querySelector(".plant-layer");
      const potLayer = el.querySelector(".pot-layer");
      potLayer.innerHTML = renderPotSVG(plot.moisture, locked, idx, potStyle);
      plantLayer.innerHTML = locked || !plot.flowerId ? "" : renderPlantSVG(FLOWER_BY_ID[plot.flowerId], plot.progress);
    }
  }

  _renderOrderNote(state) {
    const order = state.activeOrder;
    if (!order || !this.elOrderNote) {
      if (this.elOrderNote) this.elOrderNote.style.display = "none";
      return;
    }
    const key = JSON.stringify(order);
    if (this._lastOrderKey === key) return;
    this._lastOrderKey = key;

    this.elOrderNote.style.display = "block";
    const chips = Object.entries(order.needs).map(([fid, goal]) => {
      const f = FLOWER_BY_ID[fid];
      const cur = order.progress?.[fid] || 0;
      const done = cur >= goal;
      return `<span class="order-chip ${done ? "done" : ""}">
        <span class="seed-swatch" style="background:${f?.palette?.petal || "#fff"}"></span>
        ${cur}/${goal} ${f?.name || fid}
      </span>`;
    }).join("");

    this.elOrderNote.innerHTML = `
      <div class="order-note-head">
        <span class="order-who">${order.neighbor} · ${order.place}</span>
        <span class="order-reward">+${order.reward}</span>
      </div>
      <div class="order-reason">“${order.reason}”</div>
      <div class="order-needs">${chips}</div>
    `;
  }

  _renderSeedTray(state) {
    const discovered = FLOWERS.filter((f) => Boolean(state.collection[f.id]));
    const key = `${state.selectedSeed}:${discovered.map((f) => f.id).join(",")}`;
    if (this._lastSeedKey === key) return;
    this._lastSeedKey = key;

    const chips = [
      `<span class="seed-label">Seeds</span>`,
      `<button type="button" class="seed-chip ${state.selectedSeed === "mystery" ? "active" : ""}" data-seed="mystery">
        <span class="seed-swatch" style="background:linear-gradient(135deg,#e6ede2,#9d89ba)"></span>
        Heirloom <span class="seed-cost">${getSeedCost("mystery")}</span>
      </button>`,
      ...discovered.map(
        (f) => `<button type="button" class="seed-chip ${state.selectedSeed === f.id ? "active" : ""}" data-seed="${f.id}">
          <span class="seed-swatch" style="background:${f.palette.petal}"></span>
          ${f.name} <span class="seed-cost">${getSeedCost(f.id)}</span>
        </button>`
      ),
    ];

    this.elSeedTray.innerHTML = chips.join("");
    this.elSeedTray.querySelectorAll("[data-seed]").forEach((btn) => {
      btn.addEventListener("click", () => this.engine.setSelectedSeed(btn.dataset.seed));
    });
  }

  _renderShop(state) {
    const unlocked = getUnlockedPlots(state);
    const hasGrowing = state.plots.slice(0, unlocked).some((p) => p.flowerId && p.progress < 1);
    const tonicCd = this.engine.getTonicCooldownLeft();
    const canTonic = hasGrowing && tonicCd <= 0 && state.petals >= TONIC_COST;
    const canSwap = state.petals >= ORDER_SWAP_COST;
    const ownedStyles = state.ownedStyles || ["terracotta"];

    const styleSwatches = {
      terracotta: "linear-gradient(135deg,#d29270,#96563b)",
      celadon: "linear-gradient(135deg,#c3d7c8,#73907c)",
      brass: "linear-gradient(135deg,#e6c98e,#8f6d34)",
      porcelain: "linear-gradient(135deg,#fbf9f4,#5a769c)",
    };

    const upgradesHtml = UPGRADES.map((u) => {
      const lvl = state.upgrades[u.id] || 0;
      const maxed = lvl >= u.maxLevel;
      const cost = maxed ? 0 : upgradeCost(u, lvl);
      const canBuy = !maxed && state.petals >= cost;
      return `
        <div class="upgrade-card">
          <div class="upgrade-info">
            <h3>${u.name}</h3>
            <p>${u.description}</p>
            <div class="upgrade-meta">Lv ${lvl}/${u.maxLevel} · ${u.effectLabel(lvl)}</div>
          </div>
          <button type="button" class="btn-buy" data-upgrade="${u.id}" ${canBuy ? "" : "disabled"}>
            ${maxed ? "Maxed" : `${cost} petals`}
          </button>
        </div>
      `;
    }).join("");

    const stylesHtml = POT_STYLES.map((st) => {
      const owned = ownedStyles.includes(st.id);
      const equipped = state.potStyle === st.id;
      const canBuy = owned ? !equipped : state.petals >= st.cost;
      return `
        <div class="upgrade-card">
          <div style="display:flex;align-items:center;gap:12px;min-width:0;">
            <span class="style-swatch" style="background:${styleSwatches[st.id]}"></span>
            <div class="upgrade-info">
              <h3>${st.name}</h3>
              <p>${st.desc}</p>
            </div>
          </div>
          <button type="button" class="btn-buy" data-style="${st.id}" ${canBuy ? "" : "disabled"}>
            ${equipped ? "Equipped" : owned ? "Use" : `${st.cost} petals`}
          </button>
        </div>
      `;
    }).join("");

    this.elShopBody.innerHTML = `
      <div class="section-label">Quick Care</div>
      <div class="upgrade-card">
        <div class="upgrade-info">
          <h3>Sunburst Tonic</h3>
          <p>Gently boosts every growing plant by +20% and adds care.</p>
          <div class="upgrade-meta">${tonicCd > 0 ? `Cooling (${Math.ceil(tonicCd / 1000)}s)` : hasGrowing ? "Ready to pour" : "No growing plants"}</div>
        </div>
        <button type="button" class="btn-buy" id="btnUseTonic" ${canTonic ? "" : "disabled"}>${TONIC_COST} petals</button>
      </div>
      <div class="upgrade-card">
        <div class="upgrade-info">
          <h3>Carrier Bird</h3>
          <p>Swap your active bouquet order for a new neighbor request.</p>
          <div class="upgrade-meta">Current: ${state.activeOrder?.neighbor || "—"}</div>
        </div>
        <button type="button" class="btn-buy" id="btnSwapOrder" ${canSwap ? "" : "disabled"}>${ORDER_SWAP_COST} petals</button>
      </div>

      <div class="section-label">Tools & Glasshouse</div>
      ${upgradesHtml}

      <div class="section-label">Planter Styles</div>
      ${stylesHtml}
    `;

    const tonicBtn = document.getElementById("btnUseTonic");
    if (tonicBtn) tonicBtn.addEventListener("click", () => this.engine.useSunburstTonic());

    const swapBtn = document.getElementById("btnSwapOrder");
    if (swapBtn) swapBtn.addEventListener("click", () => this.engine.swapOrder());

    this.elShopBody.querySelectorAll("[data-upgrade]").forEach((btn) => {
      btn.addEventListener("click", () => this.engine.buyUpgrade(btn.dataset.upgrade));
    });
    this.elShopBody.querySelectorAll("[data-style]").forEach((btn) => {
      btn.addEventListener("click", () => this.engine.buyOrSelectStyle(btn.dataset.style));
    });
  }

  _renderJournal(state) {
    const found = Object.keys(state.collection).length;
    const doneAch = state.achievements.length;
    const rank = getRank(state.stats.ordersCompleted || 0);
    this.elJournalSub.textContent = `${rank.current} · ${found}/${FLOWERS.length} species · ${doneAch}/${ACHIEVEMENTS.length}`;

    const flowerCards = FLOWERS.map((f) => {
      const count = state.collection[f.id] || 0;
      const discovered = count > 0;
      const r = RARITY_META[f.rarity];
      return `
        <div class="journal-card">
          <div class="journal-card-top">
            ${renderJournalThumb(f, discovered)}
            <div>
              <div class="journal-name">${discovered ? f.name : "???"}</div>
              <div class="journal-latin">${discovered ? f.latin : "Undiscovered"}</div>
            </div>
          </div>
          <span class="rarity-pill" style="background:${r.bg};color:${r.color}">${r.label}</span>
          <div class="journal-note">${discovered ? f.note : "Keep tending heirloom mixes to discover this bloom."}</div>
          <div class="journal-count">${discovered ? `${count}× harvested · +${f.petalValue}` : "Not yet harvested"}</div>
        </div>
      `;
    }).join("");

    const achRows = ACHIEVEMENTS.map((a) => {
      const done = state.achievements.includes(a.id);
      return `
        <div class="ach-item ${done ? "done" : ""}">
          <div class="ach-dot" aria-hidden="true">${done ? "✓" : ""}</div>
          <div>
            <div class="ach-title">${a.title}</div>
            <div class="ach-desc">${a.desc}</div>
          </div>
        </div>
      `;
    }).join("");

    this.elJournalBody.innerHTML = `
      <div class="section-label">Conservatory Index</div>
      <div class="journal-grid">${flowerCards}</div>
      <div class="section-label">Milestones</div>
      <div class="ach-list">${achRows}</div>
      <div class="danger-row">
        <span style="font-size:12px;color:var(--ink-soft);">Saved locally in this browser.</span>
        <button type="button" class="btn-reset" id="resetGardenBtn">Reset Garden</button>
      </div>
    `;

    const resetBtn = document.getElementById("resetGardenBtn");
    if (resetBtn) {
      resetBtn.addEventListener("click", () => {
        if (window.confirm("Start a fresh greenhouse? Your local progress will be cleared.")) {
          this._lastPlotRenderKey = [];
          this._lastSeedKey = "";
          this._lastOrderKey = "";
          this.engine.replaceState(resetState());
          this.showToast("Fresh greenhouse prepared");
          this.openDrawer(null);
        }
      });
    }
  }

  _renderPresence(state) {
    const rpc = state.rpc;
    const p = this.cloudProfile;
    const syncActive = p ? Boolean(p.sync_rpc) : Boolean(rpc.enabled);
    const linkedHtml = p
      ? `<div class="linked-card">
          <div class="linked-meta">
            ${p.avatar_url && p.avatar_url.startsWith("https://") ? `<img src="${this._escapeAttr(p.avatar_url)}" alt="" />` : ""}
            <div style="min-width:0;">
              <div class="linked-name">${this._escapeAttr(p.display_name || p.username)}</div>
              <div class="linked-sub">Cloud save active · @${this._escapeAttr(p.username)}</div>
            </div>
          </div>
          <button type="button" class="btn-unlink" id="cloudLogoutBtn">Unlink</button>
        </div>`
      : `<div class="info-note">
          <strong>Want cloud save + Discord sync?</strong> Run <strong>/panel</strong> inside <strong>/blush</strong> and connect your account once.
        </div>`;

    this.elPresenceBody.innerHTML = `
      ${linkedHtml}

      <div class="toggle-row">
        <div>
          <div class="toggle-label">${p ? "Sync Bloom vibe to Discord" : "Presence Preview"}</div>
          <div class="toggle-desc">${p ? "Paused automatically if you edit manually in /panel." : "Optional. Bloom works 100% without it."}</div>
        </div>
        <label class="switch">
          <input type="checkbox" id="rpcEnabledToggle" aria-label="Enable Presence Sync" ${syncActive ? "checked" : ""} />
          <span class="switch-track"></span>
        </label>
      </div>

      <div class="section-label">Activity Source</div>
      <div class="segmented" role="tablist">
        <button type="button" class="${rpc.mode === "game" ? "active" : ""}" data-rpc-mode="game">Game Activity</button>
        <button type="button" class="${rpc.mode === "manual" ? "active" : ""}" data-rpc-mode="manual">Manual Activity</button>
      </div>

      <div id="rpcManualFields" style="display:${rpc.mode === "manual" ? "flex" : "none"};flex-direction:column;gap:10px;">
        <div class="field-group">
          <label for="rpcType">Activity Type</label>
          <select id="rpcType">
            <option value="playing" ${rpc.manualType === "playing" ? "selected" : ""}>Playing</option>
            <option value="listening" ${rpc.manualType === "listening" ? "selected" : ""}>Listening to</option>
            <option value="watching" ${rpc.manualType === "watching" ? "selected" : ""}>Watching</option>
            <option value="competing" ${rpc.manualType === "competing" ? "selected" : ""}>Competing in</option>
          </select>
        </div>
        <div class="field-group">
          <label for="rpcDetails">Details</label>
          <input id="rpcDetails" type="text" maxlength="128" value="${this._escapeAttr(rpc.manualDetails)}" placeholder="Relaxing in Bloom" />
        </div>
        <div class="field-group">
          <label for="rpcState">State</label>
          <input id="rpcState" type="text" maxlength="128" value="${this._escapeAttr(rpc.manualState)}" placeholder="Tending the greenhouse" />
        </div>
        <div class="toggle-row" style="padding:10px 12px;">
          <span style="font-size:12.5px;font-weight:500;">Show elapsed timer</span>
          <label class="switch">
            <input type="checkbox" id="rpcElapsedToggle" ${rpc.manualElapsed ? "checked" : ""} />
            <span class="switch-track"></span>
          </label>
        </div>
      </div>

      <div class="section-label">Preview</div>
      <div class="rpc-preview">
        <div class="rpc-preview-head" id="rpcPreviewHead"></div>
        <div class="rpc-preview-row">
          <div class="rpc-preview-art">b.</div>
          <div>
            <div class="rpc-preview-title" id="rpcPreviewTitle"></div>
            <div class="rpc-preview-sub" id="rpcPreviewSub"></div>
            <div class="rpc-preview-time" id="rpcPreviewTime"></div>
          </div>
        </div>
      </div>

      <div class="rpc-actions">
        <a class="btn-outline" href="/presence">Try the vibe guide →</a>
      </div>

      <div class="info-note">
        Bloom runs completely in your browser. Custom Discord profile vibes are <strong>access-only</strong> inside <strong>/blush</strong> — once granted, edit anytime in <strong>/panel</strong>.
      </div>
    `;

    const logoutBtn = document.getElementById("cloudLogoutBtn");
    if (logoutBtn && this.cloud) {
      logoutBtn.addEventListener("click", async () => {
        await this.cloud.logout();
        this.showToast("Disconnected from Discord cloud save");
      });
    }

    document.getElementById("rpcEnabledToggle").addEventListener("change", async (e) => {
      const checked = e.target.checked;
      this.engine.updateRpcConfig({ enabled: checked });
      if (this.cloud && this.cloud.isLinked) {
        const { payload } = getActivePresence(this.engine.state);
        const ok = await this.cloud.setSyncRpc(checked, payload, this.engine.state);
        if (ok) {
          this.showToast(checked ? "Syncing Bloom vibe to Discord!" : "Discord sync paused — /panel manual mode");
        }
      }
    });

    this.elPresenceBody.querySelectorAll("[data-rpc-mode]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const mode = btn.dataset.rpcMode;
        this.engine.updateRpcConfig({ mode });
        this._renderPresence(this.engine.state);
      });
    });

    const manualType = document.getElementById("rpcType");
    const manualDetails = document.getElementById("rpcDetails");
    const manualState = document.getElementById("rpcState");
    const manualElapsed = document.getElementById("rpcElapsedToggle");

    if (manualType) {
      manualType.addEventListener("change", (e) => this.engine.updateRpcConfig({ manualType: e.target.value }));
      manualDetails.addEventListener("input", (e) => this.engine.updateRpcConfig({ manualDetails: e.target.value }));
      manualState.addEventListener("input", (e) => this.engine.updateRpcConfig({ manualState: e.target.value }));
      manualElapsed.addEventListener("change", (e) => this.engine.updateRpcConfig({ manualElapsed: e.target.checked }));
    }

    const copyBtn = document.getElementById("copyPresenceBtn");
    if (copyBtn) {
      copyBtn.addEventListener("click", async () => {
        const { payload } = getActivePresence(this.engine.state);
        try {
          await navigator.clipboard.writeText(JSON.stringify(payload, null, 2));
          this.showToast("Copied vibe config");
        } catch {
          this.showToast("Copy blocked by browser");
        }
      });
    }

    this._updatePresencePreview(state);
  }

  _updatePresencePreview(state) {
    const head = document.getElementById("rpcPreviewHead");
    if (!head) return;
    const { payload, heading, enabled } = getActivePresence(state);
    head.textContent = enabled ? heading : `${heading} (Off)`;
    document.getElementById("rpcPreviewTitle").textContent = payload.details;
    document.getElementById("rpcPreviewSub").textContent = payload.state;
    const timeEl = document.getElementById("rpcPreviewTime");
    if (payload.elapsed) {
      timeEl.style.display = "block";
      timeEl.textContent = formatTimer((Date.now() - this.sessionStartedAt) / 1000);
    } else {
      timeEl.style.display = "none";
    }
  }

  _startPresenceTimer() {
    this._timerHandle = window.setInterval(() => {
      if (this.activeDrawer === "presence") {
        this._updatePresencePreview(this.engine.state);
      }
    }, 1000);
  }

  _escapeAttr(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/"/g, "&quot;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;");
  }

  // --------------------------------------------------------------------------
  // Tactile visual FX helpers
  // --------------------------------------------------------------------------
  _plotCenter(index) {
    const el = this.plotEls[index];
    const hostRect = this.elFxLayer.getBoundingClientRect();
    const rect = el.getBoundingClientRect();
    return {
      x: rect.left - hostRect.left + rect.width / 2,
      y: rect.top - hostRect.top + rect.height * 0.42,
    };
  }

  _bouncePlot(index) {
    const el = this.plotEls[index];
    if (!el) return;
    el.classList.remove("bounce");
    // Trigger reflow to replay animation cleanly
    void el.offsetWidth;
    el.classList.add("bounce");
  }

  _spawnFloat(index, text) {
    const { x, y } = this._plotCenter(index);
    const span = document.createElement("span");
    span.className = "fx-float";
    span.textContent = text;
    span.style.left = `${x}px`;
    span.style.top = `${y - 14}px`;
    this.elFxLayer.appendChild(span);
    window.setTimeout(() => span.remove(), 1100);
  }

  _spawnDroplets(index, count) {
    const { x, y } = this._plotCenter(index);
    for (let i = 0; i < count; i++) {
      const drop = document.createElement("span");
      drop.className = "fx-drop";
      const angle = (-Math.PI * 0.85) + Math.random() * (Math.PI * 0.7);
      const dist = 24 + Math.random() * 28;
      drop.style.left = `${x + (Math.random() * 24 - 12)}px`;
      drop.style.top = `${y - 18}px`;
      drop.style.setProperty("--dx", `${Math.cos(angle) * dist}px`);
      drop.style.setProperty("--dy", `${Math.sin(angle) * dist + 28}px`);
      this.elFxLayer.appendChild(drop);
      window.setTimeout(() => drop.remove(), 700);
    }
  }

  _spawnPetals(index, colorA, colorB) {
    const { x, y } = this._plotCenter(index);
    for (let i = 0; i < 10; i++) {
      const petal = document.createElement("span");
      petal.className = "fx-petal";
      const angle = (Math.PI * 2 * i) / 10 + (Math.random() * 0.4 - 0.2);
      const dist = 36 + Math.random() * 44;
      petal.style.background = i % 2 === 0 ? colorA : colorB;
      petal.style.left = `${x}px`;
      petal.style.top = `${y}px`;
      petal.style.setProperty("--dx", `${Math.cos(angle) * dist}px`);
      petal.style.setProperty("--dy", `${Math.sin(angle) * dist - 18}px`);
      petal.style.setProperty("--rot", `${Math.round(Math.random() * 220 - 110)}deg`);
      this.elFxLayer.appendChild(petal);
      window.setTimeout(() => petal.remove(), 950);
    }
  }

  showToast(message, isDiscovery = false) {
    const toast = document.createElement("div");
    toast.className = `toast ${isDiscovery ? "discovery" : ""}`;
    toast.textContent = message;
    this.elToastStack.appendChild(toast);
    window.setTimeout(() => toast.remove(), 3000);
  }
}
