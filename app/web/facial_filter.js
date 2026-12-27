/**
 * Adaptive Motion Filtering, Dual-Condition Blink Gating, Voice-vs-Noise Gating,
 * and Korean Hangul / English Vowel Viseme Mapper.
 *
 * Distilled from practical AI virtual-character production workflows:
 * - OneEuroFilter: removes high-frequency micro-jitter without lagging fast motion
 * - DualConditionBlinkGate: prevents false eye closure when tilting head sideways
 * - VoiceNoiseGate: rejects short keyboard clicks / breath bursts while gating speech
 * - charToViseme: maps Hangul syllables (Jungseong vowels) & Latin vowels to A/I/U/E/O shapes
 */

export class OneEuroFilter {
  constructor(minCutoff = 1.6, beta = 0.08, dCutoff = 1.0) {
    if (minCutoff && typeof minCutoff === "object") {
      const opts = minCutoff;
      this.minCutoff = typeof opts.minCutoff === "number" ? opts.minCutoff : 1.6;
      this.beta = typeof opts.beta === "number" ? opts.beta : 0.08;
      this.dCutoff = typeof opts.dCutoff === "number" ? opts.dCutoff : 1.0;
    } else {
      this.minCutoff = minCutoff;
      this.beta = beta;
      this.dCutoff = dCutoff;
    }
    this.xPrev = null;
    this.dxPrev = 0;
  }

  static _alpha(cutoff, dt) {
    const tau = 1.0 / (2.0 * Math.PI * Math.max(cutoff, 1e-4));
    return 1.0 / (1.0 + tau / Math.max(dt, 1e-4));
  }

  reset(value = null) {
    this.xPrev = value;
    this.dxPrev = 0;
  }

  filter(x, dt = 1 / 60) {
    const safeDt = Math.min(Math.max(dt || 1 / 60, 1e-4), 0.1);
    if (this.xPrev === null) {
      this.xPrev = x;
      this.dxPrev = 0;
      return x;
    }
    const dx = (x - this.xPrev) / safeDt;
    const aD = OneEuroFilter._alpha(this.dCutoff, safeDt);
    const dxHat = aD * dx + (1 - aD) * this.dxPrev;
    const cutoff = this.minCutoff + this.beta * Math.abs(dxHat);
    const aX = OneEuroFilter._alpha(cutoff, safeDt);
    const xHat = aX * x + (1 - aX) * this.xPrev;
    this.xPrev = xHat;
    this.dxPrev = dxHat;
    return xHat;
  }
}

export class DualConditionBlinkGate {
  /**
   * Closes the avatar's eyes ONLY when both geometric eye-aperture ratio (EAR)
   * and dedicated blink probability agree — eliminating head-tilt false blinks.
   */
  constructor({ earThreshold = 0.21, scoreThreshold = 0.58, headYawTolerance = 0.55 } = {}) {
    this.earThreshold = earThreshold;
    this.scoreThreshold = scoreThreshold;
    this.headYawTolerance = headYawTolerance;
    this.smoothBlink = 0;
  }

  update({ ear = 0.32, blinkScore = 0.0, headYawRad = 0.0, headRollRad = 0.0, dt = 1 / 60 } = {}) {
    // Slightly relax EAR threshold when head is rotated/tilted so side perspective doesn't fool it
    const tiltFactor = Math.min(1, (Math.abs(headYawRad) + Math.abs(headRollRad)) / Math.max(this.headYawTolerance, 0.1));
    const effectiveEarThr = this.earThreshold * (1.0 - 0.18 * tiltFactor);
    const earClosed = ear <= effectiveEarThr;
    const scoreClosed = blinkScore >= this.scoreThreshold;
    const rawTarget = (earClosed && scoreClosed) ? Math.min(1, Math.max(blinkScore, (effectiveEarThr - ear) / Math.max(effectiveEarThr, 0.05) + 0.5)) : 0;
    const rate = rawTarget > this.smoothBlink ? 24.0 : 16.0;
    this.smoothBlink += (rawTarget - this.smoothBlink) * (1 - Math.exp(-rate * Math.min(dt, 0.05)));
    return this.smoothBlink;
  }
}

export class VoiceNoiseGate {
  /**
   * Separates sustained speech energy (300Hz-3400Hz formant band) from transient
   * keyboard clacks (short spikes / high-frequency ratio) and quiet breath noise.
   */
  constructor({ rmsFloor = 0.035, minSustainSec = 0.045, maxHighFreqRatio = 0.58 } = {}) {
    this.rmsFloor = rmsFloor;
    this.minSustainSec = minSustainSec;
    this.maxHighFreqRatio = maxHighFreqRatio;
    this._sustainSec = 0;
    this._openFilter = new OneEuroFilter(3.5, 0.25, 1.5);
  }

  update({ rms = 0, voiceBandEnergy = 0, highFreqEnergy = 0, dt = 1 / 60 } = {}) {
    const safeDt = Math.min(Math.max(dt || 1 / 60, 0.001), 0.1);
    const total = voiceBandEnergy + highFreqEnergy + 1e-6;
    const hfRatio = highFreqEnergy / total;
    const isLikelyKeyboardOrBreath = hfRatio > this.maxHighFreqRatio || rms < this.rmsFloor;
    if (!isLikelyKeyboardOrBreath) {
      this._sustainSec = Math.min(0.25, this._sustainSec + safeDt);
    } else {
      this._sustainSec = Math.max(0, this._sustainSec - safeDt * 2.4);
    }
    const speaking = this._sustainSec >= this.minSustainSec;
    const rawOpen = speaking ? Math.min(1.0, (rms - this.rmsFloor) / 0.16) : 0.0;
    const openness = Math.max(0, Math.min(1, this._openFilter.filter(rawOpen, safeDt)));
    return { speaking, openness };
  }
}

// Hangul Jungseong (21 vowels, index 0..20) -> 5 standard visemes: aa, ih, ou, ee, oh
const JUNGSEONG_VISEME = [
  "aa", // 0: ㅏ
  "ee", // 1: ㅐ
  "aa", // 2: ㅑ
  "ee", // 3: ㅒ
  "oh", // 4: ㅓ
  "ee", // 5: ㅔ
  "oh", // 6: ㅕ
  "ee", // 7: ㅖ
  "oh", // 8: ㅗ
  "aa", // 9: ㅘ
  "ee", // 10: ㅙ
  "ee", // 11: ㅚ
  "oh", // 12: ㅛ
  "ou", // 13: ㅜ
  "oh", // 14: ㅝ
  "ee", // 15: ㅞ
  "ih", // 16: ㅟ
  "ou", // 17: ㅠ
  "ih", // 18: ㅡ
  "ih", // 19: ㅢ
  "ih", // 20: ㅣ
];

export const VISEME_SHAPES = {
  sil: { viseme: "sil", open: 0.0, width: 1.0, form: 0.0 },
  aa:  { viseme: "aa",  open: 0.96, width: 1.08, form: 0.15 },
  ih:  { viseme: "ih",  open: 0.44, width: 1.32, form: 0.65 },
  ou:  { viseme: "ou",  open: 0.56, width: 0.64, form: -0.65 },
  ee:  { viseme: "ee",  open: 0.62, width: 1.24, form: 0.45 },
  oh:  { viseme: "oh",  open: 0.80, width: 0.78, form: -0.35 },
};

/**
 * Maps a single character (Hangul syllable, Latin letter, or punctuation) to a viseme descriptor.
 */
export function charToViseme(ch) {
  if (!ch) return VISEME_SHAPES.sil;
  const code = ch.charCodeAt(0);
  // Precomposed Hangul syllables: U+AC00..U+D7A3
  if (code >= 0xac00 && code <= 0xd7a3) {
    const idx = code - 0xac00;
    const jung = Math.floor((idx % 588) / 28);
    const v = JUNGSEONG_VISEME[jung] || "aa";
    return VISEME_SHAPES[v];
  }
  // Standalone Hangul vowels: U+314F..U+3163
  if (code >= 0x314f && code <= 0x3163) {
    const v = JUNGSEONG_VISEME[code - 0x314f] || "aa";
    return VISEME_SHAPES[v];
  }
  const low = ch.toLowerCase();
  if (low === "a") return VISEME_SHAPES.aa;
  if (low === "i" || low === "y") return VISEME_SHAPES.ih;
  if (low === "u" || low === "w") return VISEME_SHAPES.ou;
  if (low === "e") return VISEME_SHAPES.ee;
  if (low === "o") return VISEME_SHAPES.oh;
  if (/[a-z0-9]/.test(low)) return { viseme: "ee", open: 0.34, width: 1.02, form: 0.1 };
  return VISEME_SHAPES.sil;
}
