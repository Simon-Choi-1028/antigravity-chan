/**
 * Integer-Grid Pixel-Art Sprite Rig (`PixelDeformeController`)
 *
 * Displays quantized Nano Banana pixel-art sprites (`models/antigravity-pixel/concept_a.png`
 * or `concept_b.png`) on an exact integer dot grid (`90x90` or `64x64`, `imageSmoothingEnabled = false`)
 * with crisp integer-dot animation (breathing bounce, directional gravity lean, talking hop,
 * panic shake, and twinkling pixel sparkle) — ZERO blurry anti-aliasing or mixels.
 */

function clamp(v, lo, hi) {
  return v < lo ? lo : v > hi ? hi : v;
}

export class PixelDeformeController {
  constructor() {
    this.canvas = null;
    this.ctx = null;
    this.gridW = 90;
    this.gridH = 90;
    this.img = null;
    this.imgUrl = null;
    this.spriteCache = new Map();
    this.active = false;
    this.rafId = null;
    this.framingMode = "bust";

    this.mood = "happy";
    this.anchor = "bottom";
    this.bubbleSide = "left";
    this.totalTime = 0;
    this.clipTime = 0;
    this.lastTs = 0;
    this.talking = false;
    this.ptrX = 0;
    this.ptrY = 0;
    this.petLevel = 0;
    this.petDir = 0;
    this.poseOverride = null;
    this.poseIdx = 0;
    this.poseOrder = ["idle", "hop", "tilt", "shake"];
  }

  attach(canvasEl) {
    this.canvas = canvasEl;
    this.ctx = this.canvas.getContext("2d", { alpha: true });
    this.ctx.imageSmoothingEnabled = false;
  }

  async _loadSprite(url) {
    if (this.spriteCache.has(url)) return this.spriteCache.get(url);
    const loaded = await new Promise((resolve, reject) => {
      const im = new Image();
      im.onload = () => resolve(im);
      im.onerror = () => reject(new Error(`Failed loading pixel sprite ${url}`));
      im.src = url;
    });
    if (typeof loaded.decode === "function") {
      try { await loaded.decode(); } catch {}
    }
    this.spriteCache.set(url, loaded);
    return loaded;
  }

  async preload(modelSpec) {
    const urls = [modelSpec.spriteUrl, modelSpec.fullSpriteUrl].filter(Boolean);
    if (!urls.length) urls.push("/models/antigravity-pixel/concept_a.png");
    await Promise.all(urls.map((u) => this._loadSprite(u).catch(() => null)));
  }

  async loadAndPlay(modelSpec, mood, motion, bubbleSide, anchor = "bottom", framingMode = "bust") {
    this.mood = mood || "happy";
    this.anchor = anchor || "bottom";
    this.bubbleSide = bubbleSide || "left";
    this.framingMode = framingMode === "full" && modelSpec.fullSpriteUrl ? "full" : "bust";
    this.clipTime = 0;
    this.poseOverride = null;

    const url = (this.framingMode === "full" && modelSpec.fullSpriteUrl)
      ? modelSpec.fullSpriteUrl
      : (modelSpec.spriteUrl || "/models/antigravity-pixel/concept_a.png");
    if (!this.img || this.imgUrl !== url) {
      const loaded = await this._loadSprite(url);
      this.img = loaded;
      this.imgUrl = url;
      this.gridW = loaded.naturalWidth || 90;
      this.gridH = loaded.naturalHeight || (this.framingMode === "full" ? 135 : 90);
      this.canvas.width = this.gridW;
      this.canvas.height = this.gridH;
      this.ctx.imageSmoothingEnabled = false;
    }

    this.active = true;
    this.lastTs = performance.now();
    this._renderFrame();
    this._startLoop();
  }

  setTalking(v) {
    this.talking = Boolean(v);
  }

  setPetting(level, dir = 0) {
    this.petLevel = clamp(level || 0, 0, 1);
    this.petDir = clamp(dir || 0, -1, 1);
  }

  setPointer(nx, ny) {
    this.ptrX = clamp(nx, -1, 1);
    this.ptrY = clamp(ny, -1, 1);
  }

  cyclePose() {
    this.poseIdx = (this.poseIdx + 1) % this.poseOrder.length;
    this.poseOverride = this.poseOrder[this.poseIdx];
    this.clipTime = 0;
    this._renderFrame();
    return this.poseOverride;
  }

  stop() {
    this.active = false;
    if (this.rafId !== null) {
      cancelAnimationFrame(this.rafId);
      this.rafId = null;
    }
  }

  _startLoop() {
    if (this.rafId !== null) return;
    const tick = (now) => {
      this.rafId = requestAnimationFrame(tick);
      if (!this.active) return;
      const elapsed = now - this.lastTs;
      if (elapsed < 7.9) return; // Cap cleanly at 120 FPS
      const dt = Math.min(elapsed / 1000, 0.05);
      this.lastTs = now;
      this.totalTime += dt;
      this.clipTime += dt;
      this._renderFrame();
    };
    this.rafId = requestAnimationFrame(tick);
  }

  _renderFrame() {
    if (!this.ctx || !this.img) return;
    const GW = this.gridW;
    const GH = this.gridH;
    const isFull = this.framingMode === "full";
    const ctx = this.ctx;
    ctx.clearRect(0, 0, GW, GH);
    ctx.imageSmoothingEnabled = false;

    const t = this.totalTime;
    const pose = this.poseOverride || (this.mood === "panic" ? "shake" : "idle");

    let dx = 0;
    let dy = 0;
    if (pose === "shake") {
      dx = Math.floor(t * 22) % 2 === 0 ? -1 : 1;
    } else if (pose === "hop") {
      dy = Math.sin(t * 10.5) > 0.25 ? -2 : 0;
    } else if (pose === "tilt") {
      dx = Math.round(Math.sin(t * 5.2));
    } else {
      // Gentle integer-dot breathing + talking hop + happy petting bounce (keep shoes grounded when idle in full mode!)
      if (this.petLevel > 0.20) dy = Math.sin(t * 18.0) > 0.2 ? -2 : 0;
      else if (this.talking) dy = Math.sin(t * 15.0) > 0.45 ? -1 : 0;
      else dy = isFull ? 0 : (Math.sin(t * 3.0) > 0.78 ? -1 : 0);
      dx = Math.round(this.ptrX * 1.0);
    }

    // Subtle directional gravity shear row-by-row (integer dots ONLY!) on side/top anchors
    const gravX = this.anchor === "left" ? 1 : this.anchor === "right" ? -1 : 0;
    const gravY = this.anchor === "top" ? -1 : 0;

    if (gravX !== 0 && !isFull) {
      // Upper rows lean subtly toward screen DOWN while keeping waist rows flush!
      for (let y = 0; y < GH; y++) {
        const w = clamp((GH - 14 - y) / GH, 0, 1);
        const shear = Math.round(gravX * 2.5 * w * w + (Math.sin(t * 2.6) > 0.7 ? gravX : 0) * w);
        ctx.drawImage(this.img, 0, y, GW, 1, shear + dx, y, GW, 1);
      }
    } else {
      // In full-body mode shift up by 1 dot only (no strip-repeat artifact on shoes!)
      const drawY = isFull ? dy : dy + gravY * (Math.sin(t * 2.6) > 0.7 ? 1 : 0);
      ctx.drawImage(this.img, dx, drawY);
      if (!isFull && dy < 0) {
        // Repeat solid bottom waist strip so there is never a gap at the bezel during a bust hop!
        ctx.drawImage(this.img, 0, GH - 2, GW, 2, dx, GH - 2, GW, 2);
      }
    }

    // Crisp twinkling 1-dot cyan/white pixel star beside shoulder
    const tw = Math.sin(t * 6.0) > 0;
    const sx = this.bubbleSide === "left" ? GW - 10 : 9;
    const sy = 16;
    ctx.fillStyle = "#161a36";
    ctx.fillRect(sx - 1, sy - 2, 3, 5);
    ctx.fillRect(sx - 2, sy - 1, 5, 3);
    ctx.fillStyle = "#3ef0ff";
    ctx.fillRect(sx, sy - 1, 1, 3);
    ctx.fillRect(sx - 1, sy, 3, 1);
    if (tw) {
      ctx.fillStyle = "#ffffff";
      ctx.fillRect(sx, sy, 1, 1);
    }

    // Retro pixel heart when being petted!
    if (this.petLevel > 0.22) {
      const hx = this.bubbleSide === "left" ? GW - 13 : 12;
      const hy = Math.round(24 - ((t * 14) % 8));
      const pat = [
        "0110110",
        "1221221",
        "1222221",
        "0122210",
        "0012100",
        "0001000",
      ];
      for (let ry = 0; ry < pat.length; ry++) {
        for (let rx = 0; rx < pat[ry].length; rx++) {
          const ch = pat[ry][rx];
          if (ch === "0") continue;
          ctx.fillStyle = ch === "1" ? "#161a36" : "#ff5f9e";
          ctx.fillRect(hx - 3 + rx, hy + ry, 1, 1);
        }
      }
    }
  }
}
