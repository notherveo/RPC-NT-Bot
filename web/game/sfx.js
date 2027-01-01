/**
 * Bloom — Daylight Greenhouse
 * Gentle synthesized Web Audio chimes (zero external audio assets).
 */

let ctx = null;

function ensureCtx(enabled) {
  if (!enabled) return null;
  const AudioCtx = window.AudioContext || window.webkitAudioContext;
  if (!AudioCtx) return null;
  if (!ctx) ctx = new AudioCtx();
  if (ctx.state === "suspended") {
    ctx.resume().catch(() => {});
  }
  return ctx;
}

function tone({ freq, toFreq, type = "sine", dur = 0.14, gain = 0.045, delay = 0 }, enabled) {
  const c = ensureCtx(enabled);
  if (!c) return;
  const t = c.currentTime + delay;
  const osc = c.createOscillator();
  const vol = c.createGain();
  osc.type = type;
  osc.frequency.setValueAtTime(freq, t);
  if (toFreq) osc.frequency.exponentialRampToValueAtTime(toFreq, t + dur);

  vol.gain.setValueAtTime(0.0001, t);
  vol.gain.linearRampToValueAtTime(gain, t + 0.015);
  vol.gain.exponentialRampToValueAtTime(0.0001, t + dur);

  osc.connect(vol);
  vol.connect(c.destination);
  osc.start(t);
  osc.stop(t + dur + 0.02);
}

export const sfx = {
  plant(enabled) {
    tone({ freq: 210, toFreq: 280, type: "triangle", dur: 0.11, gain: 0.045 }, enabled);
  },
  mist(enabled) {
    tone({ freq: 520, toFreq: 760, type: "sine", dur: 0.1, gain: 0.032 }, enabled);
    tone({ freq: 680, toFreq: 980, type: "sine", dur: 0.09, gain: 0.018, delay: 0.045 }, enabled);
  },
  harvest(enabled, isRare = false) {
    const notes = isRare ? [523.25, 659.25, 783.99, 1046.5] : [523.25, 659.25, 783.99];
    notes.forEach((n, idx) => {
      tone({ freq: n, type: "sine", dur: 0.26, gain: 0.04, delay: idx * 0.065 }, enabled);
    });
  },
  buy(enabled) {
    tone({ freq: 392, type: "triangle", dur: 0.1, gain: 0.038 }, enabled);
    tone({ freq: 587.33, type: "sine", dur: 0.18, gain: 0.038, delay: 0.06 }, enabled);
  },
  bloom(enabled) {
    tone({ freq: 440, toFreq: 660, type: "sine", dur: 0.22, gain: 0.025 }, enabled);
  },
};
