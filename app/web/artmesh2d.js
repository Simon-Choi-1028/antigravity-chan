/**
 * Live2D-style 2D ArtMesh Texture Deformer & Spring-Damper Physics Controller
 *
 * Drives real high-resolution Nano Banana artwork (anime, pixel, gekkiga)
 * on a 10x14 triangulated 2D mesh grid using:
 * - Virtual skeletal zones (head/hair, torso, left/right arms, legs)
 * - 2nd-order Spring-Damper physics (hair sway, head follow-through, body momentum)
 * - Volume-preserving Squash & Stretch (scaleX = 1 / sqrt(scaleY))
 * - Anticipation -> Action -> Overshoot -> Settle for taskbar_climb & edge_peek_*
 * - Overlapping action phase delays across torso -> shoulders -> arms -> hair
 * - Speech-bubble lip/talk-bob synced to setTalking(true/false)
 */

class Spring1D {
  constructor(stiffness = 160, damping = 16, initial = 0) {
    this.k = stiffness;
    this.d = damping;
    this.val = initial;
    this.vel = 0;
  }

  reset(v = 0) {
    this.val = v;
    this.vel = 0;
  }

  step(target, dt) {
    const acc = this.k * (target - this.val) - this.d * this.vel;
    this.vel += acc * dt;
    this.val += this.vel * dt;
    return this.val;
  }
}

function clamp(v, lo, hi) {
  return v < lo ? lo : v > hi ? hi : v;
}

function lerp(a, b, t) {
  return a + (b - a) * t;
}

function smoothstep(t) {
  const x = clamp(t, 0, 1);
  return x * x * (3 - 2 * x);
}

function easeOutBack(t, s = 1.65) {
  const x = clamp(t, 0, 1) - 1;
  return 1 + (s + 1) * x * x * x + s * x * x;
}

/**
 * Draw an affine UV-mapped textured triangle onto a 2D canvas context.
 * Slightly expands vertices by 0.65px around centroid (anti-seam bleed) so no hairline cracks appear.
 */
function drawTriangle(ctx, img, sx0, sy0, sx1, sy1, sx2, sy2, dx0, dy0, dx1, dy1, dx2, dy2, bleed = 0.0) {
  // Expand dest triangle slightly to prevent sub-pixel seam lines between mesh triangles
  const cx = (dx0 + dx1 + dx2) / 3;
  const cy = (dy0 + dy1 + dy2) / 3;
  const ex = (x, y) => {
    const vx = x - cx;
    const vy = y - cy;
    const len = Math.hypot(vx, vy) || 1;
    return [x + (vx / len) * bleed, y + (vy / len) * bleed];
  };
  const [pdx0, pdy0] = bleed > 0 ? ex(dx0, dy0) : [dx0, dy0];
  const [pdx1, pdy1] = bleed > 0 ? ex(dx1, dy1) : [dx1, dy1];
  const [pdx2, pdy2] = bleed > 0 ? ex(dx2, dy2) : [dx2, dy2];

  const denom = sx0 * (sy2 - sy1) - sx1 * sy2 + sx2 * sy1 + (sx1 - sx2) * sy0;
  if (Math.abs(denom) < 1e-5) return;

  ctx.save();
  ctx.beginPath();
  ctx.moveTo(pdx0, pdy0);
  ctx.lineTo(pdx1, pdy1);
  ctx.lineTo(pdx2, pdy2);
  ctx.closePath();
  ctx.clip();

  const m11 = -(sy0 * (dx2 - dx1) - sy1 * dx2 + sy2 * dx1 + (sy1 - sy2) * dx0) / denom;
  const m12 = (sy1 * dy2 + sy0 * (dy1 - dy2) - sy2 * dy1 + (sy2 - sy1) * dy0) / denom;
  const m21 = (sx0 * (dx2 - dx1) - sx1 * dx2 + sx2 * dx1 + (sx1 - sx2) * dx0) / denom;
  const m22 = -(sx1 * dy2 + sx0 * (dy1 - dy2) - sx2 * dy1 + (sx2 - sx1) * dy0) / denom;
  const dx = (sx0 * (sy2 * dx1 - sy1 * dx2) + sy0 * (sx1 * dx2 - sx2 * dx1) + (sx2 * sy1 - sx1 * sy2) * dx0) / denom;
  const dy = (sx0 * (sy2 * dy1 - sy1 * dy2) + sy0 * (sx1 * dy2 - sx2 * dy1) + (sx2 * sy1 - sx1 * sy2) * dy0) / denom;

  ctx.transform(m11, m12, m21, m22, dx, dy);
  ctx.drawImage(img, 0, 0);
  ctx.restore();
}

export class ArtMesh2DController {
  constructor() {
    this.canvas = null;
    this.ctx = null;
    this.cols = 10;
    this.rows = 14;
    this.width = 250;
    this.height = 300;
    this.dpr = 1;

    this.imageCache = new Map();
    this.sprites = {};
    this.activeKey = "happy";
    this.targetKey = "happy";
    this.prevImg = null;
    this.activeImg = null;
    this.fadeAlpha = 1;

    this.theme = "anime";
    this.pixelated = false;
    this.mood = "happy";
    this.motion = "taskbar_climb";
    this.bubbleSide = "right";

    this.rafId = null;
    this.lastTime = 0;
    this.totalTime = 0;
    this.clipTime = 0;
    this.talking = false;
    this.ptrX = 0;
    this.ptrY = 0;
    this.prevRootX = 0;
    this.prevRootY = 0;

    this.reactionIdx = 0;
    this.overrideClip = null;
    this.overrideTimer = 0;

    // 2nd-order Spring-Damper physics (zeta ~0.48-0.65: expressive, zero jello!)
    this.springs = {
      headRot: new Spring1D(175, 16, 0),
      hairSway: new Spring1D(130, 12, 0),
      armWaveL: new Spring1D(180, 16, 0),
      armWaveR: new Spring1D(180, 16, 0),
      bodyLean: new Spring1D(150, 15, 0),
      legSwing: new Spring1D(140, 13, 0),
      breathOffset: new Spring1D(120, 14, 0),
    };
  }

  attach(canvasEl) {
    this.canvas = canvasEl;
    this.dpr = Math.min(window.devicePixelRatio || 1, 2);
    this.width = 250;
    this.height = 300;
    this.canvas.width = Math.round(this.width * this.dpr);
    this.canvas.height = Math.round(this.height * this.dpr);
    this.canvas.style.width = `${this.width}px`;
    this.canvas.style.height = `${this.height}px`;
    this.ctx = this.canvas.getContext("2d");
  }

  _loadImage(url) {
    if (!url) return Promise.resolve(null);
    if (this.imageCache.has(url)) return Promise.resolve(this.imageCache.get(url));
    return new Promise((resolve) => {
      const img = new Image();
      img.crossOrigin = "anonymous";
      img.onload = () => {
        this.imageCache.set(url, img);
        resolve(img);
      };
      img.onerror = () => resolve(null);
      img.src = url;
    });
  }

  async setModel(modelSpec, mood, motion, bubbleSide) {
    this.sprites = modelSpec.sprites || {};
    this.theme = modelSpec.theme || "anime";
    this.pixelated = modelSpec.kind === "pixel";
    this.mood = mood || "happy";
    this.motion = motion || "taskbar_climb";
    this.bubbleSide = bubbleSide || "right";
    this.clipTime = 0;
    this.overrideClip = null;
    this.overrideTimer = 0;
    this.prevRootX = 0;
    this.prevRootY = 0;
    Object.values(this.springs).forEach((s) => s.reset(0));

    // Preload all sprites for this model in parallel
    const entries = Object.entries(this.sprites);
    await Promise.all(entries.map(([, u]) => this._loadImage(u)));

    const preferredFinal = this.sprites[this.mood] ? this.mood : (this.sprites.happy ? "happy" : entries[0]?.[0]);
    this.targetKey = preferredFinal || "happy";

    if (this.motion === "taskbar_climb" && this.sprites.climb) {
      this._switchSprite("climb", true);
    } else {
      this._switchSprite(this.targetKey, true);
    }

    this.startLoop();
  }

  _switchSprite(key, immediate = false) {
    const url = this.sprites[key];
    const img = url ? this.imageCache.get(url) : null;
    if (!img) return;
    if (this.activeKey === key && this.activeImg === img && this.fadeAlpha >= 0.99) return;
    if (immediate || !this.activeImg) {
      this.prevImg = null;
      this.activeImg = img;
      this.fadeAlpha = 1;
    } else {
      this.prevImg = this.activeImg;
      this.activeImg = img;
      this.fadeAlpha = 0;
    }
    this.activeKey = key;
  }

  setTalking(isTalking) {
    this.talking = Boolean(isTalking);
  }

  setPointer(nx, ny) {
    this.ptrX = clamp(nx, -1, 1);
    this.ptrY = clamp(ny, -1, 1);
  }

  cycleReaction() {
    const keys = Object.keys(this.sprites);
    if (keys.length > 0) {
      this.reactionIdx = (this.reactionIdx + 1) % keys.length;
      this._switchSprite(keys[this.reactionIdx], false);
    }
    const clips = ["bounce_cheer", "tilt_wave", "spin_pop"];
    this.overrideClip = clips[this.reactionIdx % clips.length];
    this.overrideTimer = 1.6;
    this.clipTime = 0;
    return this.overrideClip;
  }

  startLoop() {
    if (this.rafId !== null) return;
    this.lastTime = performance.now();
    const tick = (now) => {
      const dt = Math.min((now - this.lastTime) / 1000, 0.033);
      this.lastTime = now;
      this.updateAndRender(dt);
      this.rafId = requestAnimationFrame(tick);
    };
    this.rafId = requestAnimationFrame(tick);
  }

  stop() {
    if (this.rafId !== null) {
      cancelAnimationFrame(this.rafId);
      this.rafId = null;
    }
  }

  _computeDeformedGrid(img, dt) {
    const t = this.totalTime;
    const ct = this.clipTime;
    const dir = this.bubbleSide === "right" ? 1 : -1;

    // Fit image cleanly inside canvas preserving aspect ratio (feet anchored near bottom!)
    const padX = 18;
    const padTop = 18;
    const padBottom = 6;
    const maxW = this.width - padX * 2;
    const maxH = this.height - padTop - padBottom;
    const scale = Math.min(maxW / img.naturalWidth, maxH / img.naturalHeight);
    const drawW = img.naturalWidth * scale;
    const drawH = img.naturalHeight * scale;
    const originX = (this.width - drawW) / 2;
    const originY = this.height - padBottom - drawH;

    // Global skeletal choreography (Anticipation -> Action -> Overshoot -> Settle)
    let rootX = 0;
    let rootY = 0;
    let rootRotDeg = 0;
    let scaleY = 1;
    let targetHeadRot = 0;
    let targetLean = 0;
    let targetArmL = 0;
    let targetArmR = 0;
    let targetLegSwing = 0;

    // Subtle alive breathing & overlapping rhythm
    const breath = Math.sin(t * 2.4);
    const breathLag = Math.sin(t * 2.4 - 0.55);
    const talkBob = this.talking ? Math.sin(t * 17.5) * 2.6 : 0;

    rootY += -2.8 * breath + talkBob * 0.45;
    targetHeadRot += 3.0 * Math.sin(t * 1.45 - 0.5) + this.ptrX * 4.5;
    targetLean += 2.0 * Math.sin(t * 1.45) + dir * 2.0;

    const active = this.overrideClip || this.motion;

    if (this.overrideClip === "bounce_cheer") {
      const p = clamp(ct / 1.0, 0, 1);
      const jump = Math.sin(p * Math.PI * 2);
      rootY += -Math.abs(jump) * 18;
      scaleY = 1 + 0.08 * jump;
      targetArmL = -10 * Math.abs(jump);
      targetArmR = -10 * Math.abs(jump);
    } else if (this.overrideClip === "tilt_wave") {
      targetHeadRot += 9 * Math.sin(ct * 8);
      targetLean += 6 * Math.sin(ct * 4);
      targetArmR = -12 * Math.sin(ct * 10);
      targetArmL = 6 * Math.sin(ct * 5);
    } else if (this.overrideClip === "spin_pop") {
      const p = clamp(ct / 0.72, 0, 1);
      rootY += -20 * Math.sin(p * Math.PI);
      scaleY = 1 + 0.1 * Math.sin(p * Math.PI);
      rootRotDeg = Math.sin(p * Math.PI) * 14 * dir;
    } else if (active === "taskbar_climb" && ct < 1.28) {
      // Crossfade from climb gripping sprite -> mood sprite during hoist!
      if (this.sprites.climb && ct > 0.78 && this.activeKey === "climb") {
        this._switchSprite(this.targetKey, false);
      }
      if (ct < 0.44) {
        const p = smoothstep(ct / 0.24);
        rootY = lerp(215, 96, p);
        scaleY = lerp(0.94, 1.03, p);
        targetHeadRot = 8 * Math.sin(ct * 10);
        targetLegSwing = 6 * Math.sin(ct * 8);
      } else if (ct < 0.62) {
        const p = smoothstep((ct - 0.44) / 0.18);
        rootY = lerp(96, 114, p); // anticipation dip
        scaleY = lerp(1.03, 0.89, p);
        targetLean = 5 * p;
      } else if (ct < 1.02) {
        const p = easeOutBack((ct - 0.62) / 0.4, 1.5);
        rootY = lerp(114, 0, p);
        const st = Math.sin(clamp((ct - 0.62) / 0.34, 0, 1) * Math.PI);
        scaleY = 1 + 0.14 * st;
        targetArmL = -8 * st;
        targetArmR = -8 * st;
        targetLegSwing = 10 * st;
      } else {
        const p = smoothstep((ct - 1.02) / 0.26);
        const sq = Math.sin(p * Math.PI);
        scaleY = 1 - 0.11 * sq; // squash settle
        rootY = 5 * sq;
      }
    } else if (active === "taskbar_pop" && ct < 0.84) {
      if (ct < 0.16) {
        rootY = 230;
        scaleY = 0.86;
      } else if (ct < 0.56) {
        const p = (ct - 0.16) / 0.4;
        rootY = lerp(230, 0, easeOutBack(p, 1.75));
        scaleY = 1 + 0.16 * Math.sin(p * Math.PI);
        targetLegSwing = 12 * Math.sin(p * Math.PI);
      } else {
        const sq = Math.sin(((ct - 0.56) / 0.28) * Math.PI);
        scaleY = 1 - 0.12 * sq;
        rootY = 5 * sq;
      }
    } else if (active === "edge_peek_left" || active === "edge_peek_right") {
      const sgn = active === "edge_peek_left" ? 1 : -1;
      const enterP = easeOutBack(clamp(ct / 0.68, 0, 1), 1.3);
      rootX = lerp(-sgn * 130, -sgn * 10, enterP);
      targetLean += sgn * 8.5;
      targetHeadRot += sgn * 5.0;
      if (sgn === 1) targetArmR = -9 * Math.sin(t * 5.2);
      else targetArmL = -9 * Math.sin(t * 5.2);
    } else if (active === "edge_hang_top") {
      rootRotDeg = 3.2 * Math.sin(t * 1.8);
      targetLegSwing = 8 * Math.sin(t * 2.5);
      targetHeadRot = -3.0 * Math.sin(t * 1.8 - 0.5);
    } else if (this.mood === "panic") {
      rootX = 3.8 * Math.sin(t * 28);
      rootY = -3.0 * Math.abs(Math.sin(t * 13));
      targetHeadRot = 6 * Math.sin(t * 22);
      targetArmL = -9 * Math.sin(t * 20);
      targetArmR = 9 * Math.sin(t * 20);
    } else if (this.theme === "pixel") {
      // Snappy retro micro-hop with smooth mesh squash
      const hop = Math.abs(Math.sin(t * 3.8));
      rootY = -7 * hop;
      scaleY = 1 + 0.045 * Math.sin(t * 7.6);
      targetArmL = -4 * hop;
      targetArmR = -4 * hop;
    } else if (this.theme === "gekkiga") {
      // Heavy dramatic menace tremble + wind hair whip!
      rootX = 1.6 * Math.sin(t * 31);
      rootY = 1.2 * Math.cos(t * 27);
      targetLean += 3.5;
      targetArmL = -3.5 * Math.sin(t * 6);
      targetArmR = -3.5 * Math.cos(t * 6);
    } else {
      // Subtle expressive talking/explaining gesture
      targetArmR = (dir === 1 ? -6 : 2) * Math.sin(t * 3.1 - 0.45);
      targetArmL = (dir === -1 ? -6 : 2) * Math.sin(t * 3.1 - 0.45);
    }

    // Ensure final sprite settles after taskbar_climb finishes
    if (active === "taskbar_climb" && ct >= 1.28 && this.activeKey === "climb" && !this.overrideClip) {
      this._switchSprite(this.targetKey, false);
    }

    // Derive velocity for spring physics momentum
    const safeDt = Math.max(dt, 0.008);
    const vx = clamp((rootX - this.prevRootX) / safeDt, -500, 500);
    const vy = clamp((rootY - this.prevRootY) / safeDt, -500, 500);
    this.prevRootX = rootX;
    this.prevRootY = rootY;

    const spHead = this.springs.headRot.step(targetHeadRot + clamp(-vx * 0.025, -10, 10), dt);
    const spHair = this.springs.hairSway.step(
      clamp(-vx * 0.05, -18, 18) + (this.theme === "gekkiga" ? Math.sin(t * 9.5) * 9 : Math.sin(t * 2.1 - 0.8) * 5.2),
      dt
    );
    const spArmL = this.springs.armWaveL.step(targetArmL, dt);
    const spArmR = this.springs.armWaveR.step(targetArmR, dt);
    const spLean = this.springs.bodyLean.step(targetLean, dt);
    const spLeg = this.springs.legSwing.step(targetLegSwing + clamp(-vx * 0.02, -8, 8), dt);
    const spBreath = this.springs.breathOffset.step(breath * 1.0 + (this.talking ? Math.sin(t * 17) * 0.4 : 0), dt);

    // Volume-preserving squash & stretch
    const safeSy = clamp(scaleY, 0.8, 1.22);
    const safeSx = 1 / Math.sqrt(safeSy);

    const cols = this.cols;
    const rows = this.rows;
    const srcPts = [];
    const dstPts = [];

    const pivotX = originX + drawW * 0.5;
    const pivotBottomY = originY + drawH;
    const neckX = originX + drawW * 0.5;
    const neckY = originY + drawH * 0.42;
    const headRad = (spHead * Math.PI) / 180;
    const rootRad = (rootRotDeg * Math.PI) / 180;

    for (let r = 0; r <= rows; r++) {
      const v = r / rows; // 0 (top/head) .. 1 (bottom/feet)
      for (let c = 0; c <= cols; c++) {
        const u = c / cols; // 0 (left) .. 1 (right)
        const sx = u * img.naturalWidth;
        const sy = v * img.naturalHeight;
        srcPts.push([sx, sy]);

        let x = originX + u * drawW;
        let y = originY + v * drawH;

        // 1. Torso Breathing expansion (smooth bell curve around chest v=0.52)
        const chestW = Math.exp(-Math.pow((v - 0.50) / 0.16, 2));
        x += (u - 0.5) * 6.5 * chestW * spBreath;
        y -= 2.6 * chestW * breathLag;

        // 2. Body Lean (anchored at feet v=1)
        const leanFactor = Math.pow(clamp(1 - v, 0, 1), 1.35);
        x += spLean * 0.9 * leanFactor;

        // 3. Head tilt around neck pivot (smoothly blended above v=0.45)
        if (v < 0.46) {
          const hw = smoothstep((0.46 - v) / 0.22);
          const rx = x - neckX;
          const ry = y - neckY;
          const cos = Math.cos(headRad * hw);
          const sin = Math.sin(headRad * hw);
          x = neckX + rx * cos - ry * sin;
          y = neckY + rx * sin + ry * cos;
        }

        // 4. Secondary Spring Hair Sway (outer hair locks & crown tips follow inertia!)
        if (v < 0.48) {
          const outer = Math.max(0, Math.abs(u - 0.5) - 0.14) / 0.36;
          const topTip = Math.pow(clamp(1 - v / 0.48, 0, 1), 1.15);
          const hFactor = outer * 0.9 + topTip * 0.35;
          x += spHair * 1.15 * hFactor * (this.motion === "edge_hang_top" ? 1.25 : 1.0);
          y += Math.max(-4, vy * 0.012) * outer;
        }

        // 5. Left/Right Arm Overlapping Wave / Gesture deformation
        const armBand = Math.exp(-Math.pow((v - 0.52) / 0.17, 2));
        if (u < 0.32) {
          const w = smoothstep((0.32 - u) / 0.26) * armBand;
          y += spArmL * 1.8 * w;
          x -= spArmL * 0.45 * w;
        } else if (u > 0.68) {
          const w = smoothstep((u - 0.68) / 0.26) * armBand;
          y += spArmR * 1.8 * w;
          x += spArmR * 0.45 * w;
        }

        // 6. Subtle gaze parallax on face center (feels alive when cursor moves!)
        const faceMask = Math.exp(-Math.pow((u - 0.5) / 0.18, 2) - Math.pow((v - 0.25) / 0.12, 2));
        x += this.ptrX * 2.8 * faceMask;
        y += this.ptrY * 2.0 * faceMask;

        // 7. Lower leg/skirt trailing sway
        if (v > 0.68) {
          const lw = smoothstep((v - 0.68) / 0.32);
          x += spLeg * 0.9 * lw;
        }

        // 8. Global Root Volume-Preserving Squash & Stretch + rotation + translation
        let gx = (x - pivotX) * safeSx;
        let gy = (y - pivotBottomY) * safeSy;
        if (Math.abs(rootRad) > 0.0005) {
          const rc = Math.cos(rootRad);
          const rs = Math.sin(rootRad);
          const tx = gx * rc - gy * rs;
          const ty = gx * rs + gy * rc;
          gx = tx;
          gy = ty;
        }
        dstPts.push([pivotX + gx + rootX, pivotBottomY + gy + rootY]);
      }
    }

    return { srcPts, dstPts };
  }

  _drawMesh(ctx, img, srcPts, dstPts, alpha = 1) {
    if (!img || alpha <= 0.01) return;
    const cols = this.cols;
    const rows = this.rows;
    const stride = cols + 1;
    // Slight 0.35px bleed eliminates sub-pixel gaps without ghosting clean outlines/skin
    const bleed = this.pixelated ? 0.35 : 0.30;

    ctx.save();
    ctx.globalAlpha = alpha;
    ctx.imageSmoothingEnabled = !this.pixelated;

    for (let r = 0; r < rows; r++) {
      for (let c = 0; c < cols; c++) {
        const i00 = r * stride + c;
        const i10 = i00 + 1;
        const i01 = i00 + stride;
        const i11 = i01 + 1;

        const s00 = srcPts[i00], s10 = srcPts[i10], s01 = srcPts[i01], s11 = srcPts[i11];
        const d00 = dstPts[i00], d10 = dstPts[i10], d01 = dstPts[i01], d11 = dstPts[i11];

        drawTriangle(ctx, img, s00[0], s00[1], s10[0], s10[1], s11[0], s11[1], d00[0], d00[1], d10[0], d10[1], d11[0], d11[1], bleed);
        drawTriangle(ctx, img, s00[0], s00[1], s11[0], s11[1], s01[0], s01[1], d00[0], d00[1], d11[0], d11[1], d01[0], d01[1], bleed);
      }
    }
    ctx.restore();
  }

  updateAndRender(dt) {
    if (!this.ctx || !this.activeImg) return;
    this.totalTime += dt;
    this.clipTime += dt;

    if (this.overrideTimer > 0) {
      this.overrideTimer -= dt;
      if (this.overrideTimer <= 0) this.overrideClip = null;
    }

    if (this.fadeAlpha < 1) {
      this.fadeAlpha = Math.min(1, this.fadeAlpha + dt * 5.2);
    }

    const ctx = this.ctx;
    ctx.save();
    ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
    ctx.clearRect(0, 0, this.width, this.height);

    const { srcPts, dstPts } = this._computeDeformedGrid(this.activeImg, dt);
    if (this.prevImg && this.fadeAlpha < 1) {
      const prevGrid = this._computeDeformedGrid(this.prevImg, 0);
      this._drawMesh(ctx, this.prevImg, prevGrid.srcPts, prevGrid.dstPts, 1 - this.fadeAlpha);
      this._drawMesh(ctx, this.activeImg, srcPts, dstPts, this.fadeAlpha);
    } else {
      this._drawMesh(ctx, this.activeImg, srcPts, dstPts, 1);
    }
    ctx.restore();
  }
}
