/**
 * Authentic Shirakami / Kurokami Fubuki Voice Player & Real-Time WebAudio Lip-Sync.
 *
 * - Loads curated MP3 metadata from `/models/voices/voices.json`
 * - Routes playback through WebAudio AnalyserNode -> GainNode for smooth
 *   OneEuro-filtered mouth openness and spectral vowel-form estimation
 * - Fails silently with `hasSignal: false` if WebAudio/autoplay is blocked or
 *   running under headless CI with no audio output device (falls back to text visemes)
 */
import { OneEuroFilter } from "/facial_filter.js";

function clamp(v, lo, hi) {
  return v < lo ? lo : v > hi ? hi : v;
}

export class FubukiVoicePlayer {
  constructor() {
    this.catalog = [];
    this.loaded = false;
    this.loadingPromise = null;
    this.enabled = true;
    this.volume = 0.75;
    this.lastClipByBucket = new Map();
    this.lastPetVoiceTs = 0;
    this.lastTapVoiceTs = 0;
    this.currentClip = null;
    this.playing = false;

    this.ctx = null;
    this.audio = null;
    this.source = null;
    this.analyser = null;
    this.gainNode = null;
    this.freqBuf = null;
    this.openFilter = new OneEuroFilter({ minCutoff: 3.2, beta: 0.35, dCutoff: 1.2 });
    this.formFilter = new OneEuroFilter({ minCutoff: 2.2, beta: 0.25, dCutoff: 1.0 });
    this.lowEnergySec = 0;
    this.playSeq = 0;
    this.lastSample = { playing: false, hasSignal: false, open: 0, form: 0, rms: 0, clipId: null };
  }

  async ensureLoaded() {
    if (this.loaded) return this.catalog;
    if (this.loadingPromise) return this.loadingPromise;
    this.loadingPromise = (async () => {
      try {
        const resp = await fetch("/models/voices/voices.json", { cache: "no-cache" });
        if (!resp.ok) throw new Error(`voices.json HTTP ${resp.status}`);
        const data = await resp.json();
        this.catalog = Array.isArray(data?.clips) ? data.clips : [];
        this.loaded = true;
      } catch (err) {
        console.warn("[voice] failed loading voices.json:", err && err.message || err);
        this.catalog = [];
        this.loaded = false;
      } finally {
        this.loadingPromise = null;
      }
      return this.catalog;
    })();
    return this.loadingPromise;
  }

  setSettings(enabled, volumePct) {
    if (typeof enabled === "boolean") {
      this.enabled = enabled;
      if (!this.enabled) this.stop();
    }
    if (typeof volumePct === "number" && Number.isFinite(volumePct)) {
      this.volume = clamp(volumePct / 100.0, 0, 1);
      if (this.gainNode && this.ctx) {
        try {
          this.gainNode.gain.setTargetAtTime(this.volume, this.ctx.currentTime, 0.02);
        } catch {
          this.gainNode.gain.value = this.volume;
        }
      } else if (this.audio) {
        this.audio.volume = this.volume;
      }
    }
  }

  _profileForModel(modelSpec) {
    if (modelSpec?.voiceProfile) return String(modelSpec.voiceProfile).toLowerCase();
    if (modelSpec?.variant) return String(modelSpec.variant).toLowerCase();
    const id = String(modelSpec?.id || "").toLowerCase();
    if (id.includes("kurokami")) return "kurokami";
    if (id.includes("glasses")) return "glasses";
    return "shirakami";
  }

  _matchesHour(clip, hour) {
    if (!Array.isArray(clip?.hours) || clip.hours.length !== 2) return true;
    const start = Number(clip.hours[0]);
    const end = Number(clip.hours[1]);
    if (!Number.isFinite(start) || !Number.isFinite(end)) return true;
    const h = ((Number(hour) % 24) + 24) % 24;
    if (start === end) return true;
    return start < end ? (h >= start && h < end) : (h >= start || h < end);
  }

  _pickClip(profile, category, clipId = null, nowHour = null) {
    if (!this.catalog.length) return null;
    if (clipId) {
      const exact = this.catalog.find((c) => c.id === clipId || c.file === clipId);
      if (exact) return exact;
    }
    const cat = String(category || "greeting").toLowerCase();
    let pool = this.catalog.filter(
      (c) => Array.isArray(c.profiles) && c.profiles.includes(profile) && Array.isArray(c.categories) && c.categories.includes(cat)
    );
    if (!pool.length) {
      pool = this.catalog.filter(
        (c) => Array.isArray(c.profiles) && c.profiles.includes("shirakami") && Array.isArray(c.categories) && c.categories.includes(cat)
      );
    }
    if (!pool.length) {
      pool = this.catalog.filter((c) => Array.isArray(c.profiles) && c.profiles.includes(profile));
    }
    if (!pool.length) pool = this.catalog.slice();

    const hr = (nowHour === null || nowHour === undefined) ? new Date().getHours() : Number(nowHour);
    const hourMatched = pool.filter((c) => this._matchesHour(c, hr));
    if (hourMatched.length) {
      pool = hourMatched;
    } else {
      const unrestricted = pool.filter((c) => !Array.isArray(c?.hours) || c.hours.length !== 2);
      if (unrestricted.length) pool = unrestricted;
    }

    const bucket = `${profile}:${cat}`;
    const lastId = this.lastClipByBucket.get(bucket);
    const filtered = pool.length > 1 ? pool.filter((c) => c.id !== lastId) : pool;

    let totalW = 0;
    const weights = filtered.map((c) => {
      const w = typeof c.weight === "object" && c.weight ? Number(c.weight[profile] ?? 1.0) : Number(c.weight ?? 1.0);
      const sw = Number.isFinite(w) && w > 0 ? w : 1.0;
      totalW += sw;
      return sw;
    });
    let r = Math.random() * totalW;
    let chosen = filtered[0];
    for (let i = 0; i < filtered.length; i++) {
      r -= weights[i];
      if (r <= 0) {
        chosen = filtered[i];
        break;
      }
    }
    this.lastClipByBucket.set(bucket, chosen.id);
    return chosen;
  }

  _ensureGraph() {
    if (!this.audio) {
      this.audio = new Audio();
      this.audio.preload = "auto";
      this.audio.crossOrigin = "anonymous";
      this.audio.addEventListener("ended", () => {
        this.playing = false;
        this.currentClip = null;
        this.lowEnergySec = 0;
      });
      this.audio.addEventListener("error", () => {
        this.playing = false;
        this.currentClip = null;
      });
    }
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (AudioCtx && !this.ctx) {
      try {
        this.ctx = new AudioCtx();
        this.source = this.ctx.createMediaElementSource(this.audio);
        this.analyser = this.ctx.createAnalyser();
        this.analyser.fftSize = 256;
        this.analyser.smoothingTimeConstant = 0.5;
        this.gainNode = this.ctx.createGain();
        this.gainNode.gain.value = this.volume;
        this.source.connect(this.analyser);
        this.analyser.connect(this.gainNode);
        this.gainNode.connect(this.ctx.destination);
        this.freqBuf = new Uint8Array(this.analyser.frequencyBinCount);
      } catch (err) {
        console.warn("[voice] WebAudio graph init fallback:", err && err.message || err);
        this.ctx = null;
        this.analyser = null;
        this.gainNode = null;
        this.freqBuf = null;
      }
    }
  }

  async playForEvent({ modelSpec, category = "happy", clipId = null, force = false } = {}) {
    await this.ensureLoaded();
    if ((!this.enabled && !force) || this.volume <= 0.001) return null;
    const profile = this._profileForModel(modelSpec);
    const clip = this._pickClip(profile, category, clipId);
    if (!clip) return null;

    this._ensureGraph();
    const mySeq = ++this.playSeq;
    this.currentClip = clip;
    this.lowEnergySec = 0;
    this.openFilter.reset(0);
    this.formFilter.reset(0);

    try {
      this.audio.pause();
      if (this.gainNode && this.ctx) {
        try {
          if (this.ctx.state === "suspended") {
            await this.ctx.resume();
          }
          this.gainNode.gain.cancelScheduledValues(this.ctx.currentTime);
          this.gainNode.gain.setValueAtTime(this.volume, this.ctx.currentTime);
        } catch {}
      } else {
        this.audio.volume = this.volume;
      }
      if (mySeq !== this.playSeq) return null;
      this.audio.src = clip.url;
      this.audio.currentTime = 0;
      const playPromise = this.audio.play();
      this.playing = true;
      if (playPromise && typeof playPromise.catch === "function") {
        playPromise.catch(() => {
          if (mySeq === this.playSeq) {
            this.playing = false;
            this.currentClip = null;
          }
        });
      }
    } catch {
      if (mySeq === this.playSeq) {
        this.playing = false;
        this.currentClip = null;
      }
    }
    return clip;
  }

  playInteraction(modelSpec, category) {
    if (!this.enabled || this.volume <= 0.001) return null;
    const now = performance.now();
    if (category === "tap") {
      if (now - this.lastTapVoiceTs < 1200) return null;
      this.lastTapVoiceTs = now;
      return this.playForEvent({ modelSpec, category: "tap" });
    }
    if (category === "pet") {
      if (this.playing) return null;
      if (now - this.lastPetVoiceTs < 8000) return null;
      this.lastPetVoiceTs = now;
      return this.playForEvent({ modelSpec, category: "pet" });
    }
    return null;
  }

  sampleLipSync(dt = 1 / 60) {
    const safeDt = clamp(Number(dt) || 1 / 60, 0.001, 0.05);
    if (!this.playing || !this.audio || this.audio.paused || this.audio.ended) {
      if (this.playing && this.audio && this.audio.ended) {
        this.playing = false;
        this.currentClip = null;
      }
      this.lastSample = { playing: false, hasSignal: false, open: 0, form: 0, rms: 0, clipId: null };
      return this.lastSample;
    }

    if (!this.analyser || !this.freqBuf) {
      this.lastSample = { playing: true, hasSignal: false, open: 0, form: 0, rms: 0, clipId: this.currentClip?.id || null };
      return this.lastSample;
    }

    try {
      this.analyser.getByteFrequencyData(this.freqBuf);
    } catch {
      this.lastSample = { playing: true, hasSignal: false, open: 0, form: 0, rms: 0, clipId: this.currentClip?.id || null };
      return this.lastSample;
    }

    let lowSum = 0;
    for (let i = 2; i <= 12 && i < this.freqBuf.length; i++) lowSum += this.freqBuf[i];
    const low = lowSum / (11 * 255);

    let midSum = 0;
    for (let i = 13; i <= 45 && i < this.freqBuf.length; i++) midSum += this.freqBuf[i];
    const midHigh = midSum / (33 * 255);

    let hissSum = 0;
    for (let i = 46; i <= 90 && i < this.freqBuf.length; i++) hissSum += this.freqBuf[i];
    const hiss = hissSum / (45 * 255);

    const rms = clamp(low * 0.58 + midHigh * 0.42 - hiss * 0.08, 0, 1);
    if (rms < 0.002) {
      this.lowEnergySec += safeDt;
    } else {
      this.lowEnergySec = 0;
    }

    const hasSignal = this.lowEnergySec <= 0.25;
    const rawOpen = rms > 0.03 ? clamp((rms - 0.03) / 0.34, 0, 1) : 0;
    const rawForm = clamp(((midHigh - low * 0.75) / (midHigh + low + 1e-4)) * 0.9, -0.55, 0.65);
    const open = clamp(this.openFilter.filter(rawOpen, safeDt), 0, 1);
    const form = clamp(this.formFilter.filter(rawForm, safeDt), -0.55, 0.65);

    this.lastSample = {
      playing: true,
      hasSignal,
      open: Math.round(open * 1000) / 1000,
      form: Math.round(form * 1000) / 1000,
      rms: Math.round(rms * 1000) / 1000,
      clipId: this.currentClip?.id || null,
    };
    return this.lastSample;
  }

  stop() {
    this.playSeq += 1;
    this.playing = false;
    this.currentClip = null;
    this.lowEnergySec = 0;
    if (this.audio) {
      try {
        if (this.gainNode && this.ctx) {
          this.gainNode.gain.setTargetAtTime(0, this.ctx.currentTime, 0.015);
        }
        this.audio.pause();
        this.audio.currentTime = 0;
      } catch {}
    }
    this.lastSample = { playing: false, hasSignal: false, open: 0, form: 0, rms: 0, clipId: null };
  }

  getState() {
    return {
      loaded: this.loaded,
      clipCount: this.catalog.length,
      enabled: this.enabled,
      volumePct: Math.round(this.volume * 100),
      playing: this.playing,
      currentClipId: this.currentClip?.id || null,
      currentClipFile: this.currentClip?.file || null,
      lastSample: this.lastSample,
    };
  }
}
