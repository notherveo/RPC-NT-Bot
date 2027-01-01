/**
 * Bloom — Daylight Greenhouse
 * Hand-crafted organic SVG botanical illustrations for every stage & species.
 */

function renderBloomHead(flower) {
  const { petal, shade, center } = flower.palette;

  switch (flower.id) {
    case "chamomile": {
      const petals = Array.from({ length: 10 }, (_, i) => {
        const a = i * 36;
        return `<ellipse cx="60" cy="40" rx="6.2" ry="13.5" fill="${petal}" stroke="${shade}" stroke-width="0.9" transform="rotate(${a} 60 54)" />`;
      }).join("");
      return `
        <g class="bloom-head">
          ${petals}
          <circle cx="60" cy="54" r="9" fill="${center}" />
          <circle cx="57.5" cy="51.5" r="2.2" fill="#f3d07a" opacity="0.7" />
        </g>`;
    }

    case "clover": {
      const lobes = Array.from({ length: 12 }, (_, i) => {
        const a = i * 30;
        const dist = i % 2 === 0 ? 11 : 7;
        const cy = 54 - dist;
        return `<ellipse cx="60" cy="${cy}" rx="5" ry="7.5" fill="${i % 3 === 0 ? shade : petal}" stroke="#c2cbb5" stroke-width="0.6" transform="rotate(${a} 60 54)" />`;
      }).join("");
      return `
        <g class="bloom-head">
          <circle cx="60" cy="55" r="14" fill="${shade}" opacity="0.45" />
          ${lobes}
          <circle cx="60" cy="53" r="4.8" fill="${center}" opacity="0.65" />
        </g>`;
    }

    case "marigold": {
      const outer = Array.from({ length: 10 }, (_, i) => {
        const a = i * 36;
        return `<path d="M60 54 C52 44, 52 33, 60 32 C68 33, 68 44, 60 54 Z" fill="${shade}" transform="rotate(${a} 60 54)" />`;
      }).join("");
      const inner = Array.from({ length: 8 }, (_, i) => {
        const a = i * 45 + 20;
        return `<path d="M60 54 C54 45, 55 37, 60 36 C65 37, 66 45, 60 54 Z" fill="${petal}" transform="rotate(${a} 60 54)" />`;
      }).join("");
      return `
        <g class="bloom-head">
          ${outer}
          ${inner}
          <circle cx="60" cy="54" r="6.5" fill="${center}" />
          <circle cx="58.5" cy="52" r="2" fill="#e8a75d" opacity="0.7" />
        </g>`;
    }

    case "lavender": {
      const spire = (x, topY, scale = 1) => {
        const buds = [];
        for (let i = 0; i < 6; i++) {
          const y = topY + i * 6 * scale;
          const r = (3.4 + (i % 2) * 0.6) * scale;
          buds.push(`<ellipse cx="${x - 3.6 * scale}" cy="${y}" rx="${r}" ry="${r * 0.72}" fill="${shade}" transform="rotate(-22 ${x - 3.6 * scale} ${y})" />`);
          buds.push(`<ellipse cx="${x + 3.6 * scale}" cy="${y + 1.5}" rx="${r}" ry="${r * 0.72}" fill="${petal}" transform="rotate(22 ${x + 3.6 * scale} ${y + 1.5})" />`);
        }
        buds.push(`<ellipse cx="${x}" cy="${topY - 3.5 * scale}" rx="${2.8 * scale}" ry="${4.8 * scale}" fill="${center}" />`);
        return buds.join("");
      };
      return `
        <g class="bloom-head">
          <path d="M46 92 Q45 68 42 52" stroke="${flower.palette.stem}" stroke-width="2.4" fill="none" stroke-linecap="round"/>
          <path d="M74 92 Q75 68 78 52" stroke="${flower.palette.stem}" stroke-width="2.4" fill="none" stroke-linecap="round"/>
          ${spire(42, 42, 0.8)}
          ${spire(78, 42, 0.8)}
          ${spire(60, 28, 1.05)}
        </g>`;
    }

    case "poppy": {
      const cup = (rot) =>
        `<path d="M60 56 C44 50, 40 31, 60 28 C80 31, 76 50, 60 56 Z" fill="${petal}" stroke="${shade}" stroke-width="1" transform="rotate(${rot} 60 56)" opacity="0.96" />`;
      return `
        <g class="bloom-head">
          ${cup(-38)}
          ${cup(38)}
          ${cup(0)}
          <circle cx="60" cy="52" r="7.5" fill="${center}" />
          <circle cx="60" cy="52" r="3" fill="#80735b" />
          <circle cx="53" cy="48" r="1.1" fill="#e9d29d" />
          <circle cx="67" cy="48" r="1.1" fill="#e9d29d" />
          <circle cx="60" cy="43" r="1.1" fill="#e9d29d" />
        </g>`;
    }

    case "bluebell": {
      const bell = (cx, cy, rot) => `
        <g transform="rotate(${rot} ${cx} ${cy})">
          <path d="M${cx} ${cy - 8} C${cx - 8} ${cy - 5}, ${cx - 8} ${cy + 7}, ${cx - 11} ${cy + 13} Q${cx} ${cy + 10} ${cx + 11} ${cy + 13} C${cx + 8} ${cy + 7}, ${cx + 8} ${cy - 5}, ${cx} ${cy - 8} Z" fill="${petal}" stroke="${shade}" stroke-width="0.9" />
          <circle cx="${cx}" cy="${cy + 9}" r="2.2" fill="${center}" />
        </g>`;
      return `
        <g class="bloom-head">
          <path d="M60 92 C60 66, 56 42, 42 36" stroke="${flower.palette.stem}" stroke-width="2.5" fill="none" stroke-linecap="round" />
          ${bell(41, 46, 18)}
          ${bell(55, 36, 12)}
          ${bell(72, 46, -14)}
        </g>`;
    }

    case "orchid": {
      return `
        <g class="bloom-head">
          <ellipse cx="42" cy="46" rx="16" ry="12" fill="${shade}" transform="rotate(-18 42 46)" />
          <ellipse cx="78" cy="46" rx="16" ry="12" fill="${shade}" transform="rotate(18 78 46)" />
          <ellipse cx="60" cy="34" rx="11" ry="15" fill="${petal}" />
          <ellipse cx="48" cy="60" rx="12" ry="9" fill="${petal}" transform="rotate(28 48 60)" />
          <ellipse cx="72" cy="60" rx="12" ry="9" fill="${petal}" transform="rotate(-28 72 60)" />
          <path d="M52 50 C52 44, 68 44, 68 50 C68 60, 62 66, 60 68 C58 66, 52 60, 52 50 Z" fill="#8b3f5b" />
          <circle cx="60" cy="52" r="4.2" fill="${center}" />
        </g>`;
    }

    case "moonbloom": {
      const outer = Array.from({ length: 8 }, (_, i) => {
        const a = i * 45;
        return `<path d="M60 54 C51 42, 51 24, 60 20 C69 24, 69 42, 60 54 Z" fill="${shade}" opacity="0.88" transform="rotate(${a} 60 54)" />`;
      }).join("");
      const inner = Array.from({ length: 8 }, (_, i) => {
        const a = i * 45 + 22.5;
        return `<path d="M60 54 C53 43, 54 30, 60 27 C66 30, 67 43, 60 54 Z" fill="${petal}" transform="rotate(${a} 60 54)" />`;
      }).join("");
      return `
        <g class="bloom-head moon-glow">
          <circle cx="60" cy="54" r="28" fill="#e6f2ef" opacity="0.55" />
          ${outer}
          ${inner}
          <circle cx="60" cy="54" r="8" fill="${center}" />
          <circle cx="60" cy="54" r="3.6" fill="#ffffff" opacity="0.85" />
        </g>`;
    }

    default:
      return `<circle cx="60" cy="52" r="14" fill="${petal}" />`;
  }
}

/**
 * Returns an SVG string representing the plant at its current growth progress (0..1).
 * Stage 0: empty
 * Stage 1 (0 < p < 0.36): seedling sprout
 * Stage 2 (0.36 <= p < 1): leafy bud
 * Stage 3 (p >= 1): full bloom
 */
export function renderPlantSVG(flower, progress) {
  if (!flower) return "";

  const { stem, leaf, petal, shade } = flower.palette;

  if (progress < 0.36) {
    // Stage 1: Tender seedling
    const lift = 0.65 + (progress / 0.36) * 0.35;
    return `
      <svg class="plant-svg stage-sprout" viewBox="0 0 120 120" aria-hidden="true">
        <g transform="translate(60 112) scale(${lift}) translate(-60 -112)">
          <path d="M60 112 C60 98, 59 90, 60 80" stroke="${stem}" stroke-width="3.2" fill="none" stroke-linecap="round"/>
          <path d="M60 87 C50 86, 44 78, 46 70 C54 71, 60 79, 60 87 Z" fill="${leaf}" />
          <path d="M60 84 C69 82, 76 74, 74 66 C66 68, 60 76, 60 84 Z" fill="${stem}" />
        </g>
      </svg>`;
  }

  if (progress < 1) {
    // Stage 2: Leafy stem with tinted closed bud
    const grow = 0.8 + ((progress - 0.36) / 0.64) * 0.2;
    return `
      <svg class="plant-svg stage-bud" viewBox="0 0 120 120" aria-hidden="true">
        <g transform="translate(60 112) scale(${grow}) translate(-60 -112)">
          <path d="M60 112 C59 90, 61 72, 60 56" stroke="${stem}" stroke-width="3.6" fill="none" stroke-linecap="round" />
          <path d="M60 95 C44 93, 35 80, 38 69 C49 71, 58 83, 60 95 Z" fill="${leaf}" />
          <path d="M60 87 C76 85, 86 72, 82 61 C71 63, 62 75, 60 87 Z" fill="${stem}" />
          <path d="M60 59 C49 54, 49 38, 60 33 C71 38, 71 54, 60 59 Z" fill="${petal}" stroke="${shade}" stroke-width="1.2" />
          <path d="M51 57 C55 62, 65 62, 69 57" stroke="${stem}" stroke-width="3" fill="none" stroke-linecap="round" />
        </g>
      </svg>`;
  }

  // Stage 3: Full bloom
  return `
    <svg class="plant-svg stage-bloom" viewBox="0 0 120 120" aria-hidden="true">
      <g>
        <path d="M60 114 C59 92, 61 72, 60 54" stroke="${stem}" stroke-width="3.8" fill="none" stroke-linecap="round" />
        <path d="M60 98 C42 96, 31 82, 34 70 C47 72, 57 85, 60 98 Z" fill="${leaf}" />
        <path d="M60 92 C78 90, 89 76, 86 64 C73 66, 63 79, 60 92 Z" fill="${stem}" />
        ${renderBloomHead(flower)}
      </g>
    </svg>`;
}

/**
 * Miniature specimen illustration for the Botanical Journal.
 */
export function renderJournalThumb(flower, discovered) {
  if (!discovered) {
    return `
      <svg class="journal-thumb undiscovered" viewBox="0 0 120 120" aria-hidden="true">
        <path d="M60 102 C59 86, 61 70, 60 56" stroke="#b6afa0" stroke-width="3.6" fill="none" stroke-linecap="round" />
        <path d="M60 88 C45 86, 36 74, 38 64 C49 66, 58 76, 60 88 Z" fill="#cec7b8" />
        <path d="M60 82 C75 80, 84 68, 82 58 C71 60, 62 70, 60 82 Z" fill="#c2baa9" />
        <circle cx="60" cy="48" r="18" fill="#d5cebe" />
      </svg>`;
  }
  return renderPlantSVG(flower, 1).replace('class="plant-svg stage-bloom"', 'class="journal-thumb"');
}

/**
 * Terracotta planter SVG with moisture-responsive soil.
 */
export function renderPotSVG(moisture = 0.35, locked = false, uid = 0, style = "terracotta") {
  if (locked) {
    return `
      <svg class="pot-svg locked" viewBox="0 0 120 74" aria-hidden="true">
        <path d="M22 22 L98 22 L89 66 Q88 70 84 70 L36 70 Q32 70 31 66 Z" fill="#dcd5c6" stroke="#bfb6a4" stroke-width="1.5" stroke-dasharray="4 4" />
        <rect x="16" y="13" width="88" height="12" rx="4" fill="#e5dfd1" stroke="#bfb6a4" stroke-width="1.5" stroke-dasharray="4 4" />
        <path d="M60 36 L60 54 M51 45 L69 45" stroke="#9b9280" stroke-width="2.2" stroke-linecap="round" />
      </svg>`;
  }

  // Soil darkens softly with moisture
  const soilTop = moisture > 0.65 ? "#4a382c" : moisture > 0.3 ? "#624b3c" : "#7a614e";
  const soilRim = moisture > 0.65 ? "#3b2c22" : "#513d30";

  const PALETTES = {
    terracotta: { b1: "#c98664", b2: "#b87152", b3: "#96563b", r1: "#d29270", r2: "#be7757", r3: "#9b5c40", hi: "#e4b092", shade: "#7c422a", band: null },
    celadon:    { b1: "#b2c8b8", b2: "#95b29e", b3: "#73907c", r1: "#c3d7c8", r2: "#9cb9a5", r3: "#779581", hi: "#e3eee6", shade: "#4e6957", band: "#dce8df" },
    brass:      { b1: "#d9ba7b", b2: "#be9957", b3: "#8f6d34", r1: "#e6c98e", r2: "#c6a05d", r3: "#957238", hi: "#f5e3b8", shade: "#644b22", band: "#e8cf97" },
    porcelain:  { b1: "#f4f1ea", b2: "#e8e3d8", b3: "#d2cbc0", r1: "#fbf9f4", r2: "#ece7dd", r3: "#d5cec2", hi: "#ffffff", shade: "#8c9eb4", band: "#5a769c" },
  };
  const pal = PALETTES[style] || PALETTES.terracotta;
  const bodyId = `potBody-${style}-${uid}`;
  const rimId = `potRim-${style}-${uid}`;

  const bandSvg = pal.band
    ? `<path d="M25 41 L95 41 L93.5 47 L26.5 47 Z" fill="${pal.band}" opacity="${style === "porcelain" ? "0.78" : "0.42"}" />`
    : "";

  return `
    <svg class="pot-svg" viewBox="0 0 120 74" aria-hidden="true">
      <defs>
        <linearGradient id="${bodyId}" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0%" stop-color="${pal.b1}" />
          <stop offset="48%" stop-color="${pal.b2}" />
          <stop offset="100%" stop-color="${pal.b3}" />
        </linearGradient>
        <linearGradient id="${rimId}" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0%" stop-color="${pal.r1}" />
          <stop offset="55%" stop-color="${pal.r2}" />
          <stop offset="100%" stop-color="${pal.r3}" />
        </linearGradient>
      </defs>
      <ellipse cx="60" cy="14" rx="42" ry="7.5" fill="${soilRim}" />
      <ellipse cx="60" cy="13.5" rx="38" ry="5.5" fill="${soilTop}" />
      <path d="M21 22 L99 22 L90 66 Q89 71 83 71 L37 71 Q31 71 30 66 Z" fill="url(#${bodyId})" />
      ${bandSvg}
      <path d="M22 22 L98 22 L96.5 29 L23.5 29 Z" fill="${pal.shade}" opacity="0.22" />
      <rect x="15" y="13" width="90" height="12" rx="4.5" fill="url(#${rimId})" />
      <path d="M21 15.5 L99 15.5" stroke="${pal.hi}" stroke-width="1.3" opacity="0.65" stroke-linecap="round" />
    </svg>`;
}
