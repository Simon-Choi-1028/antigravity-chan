/**
 * Authentic SD 2.2-Head Pixel-Art Deforme Multi-Part Rig (`PixelDeformeController`)
 *
 * Renders directly onto an exact 60x60 integer pixel framebuffer (1 dot = 6x6 px on 360x360)
 * using a locked 18-color palette, ZERO anti-aliasing, ZERO mixels, and automatic 1-dot
 * #161a36 pixel-perfect outlines around every separated moving part:
 *   - Floating dual-tone neon cyan-violet pixel halo (head-tracking + gravity bob)
 *   - Rounded platinum-silver short bob with cyan/violet inner-hair blocks & angel-ring shine
 *   - Crisp 4-point pixel star hairpins (✦) on front bangs
 *   - Large expressive 5x6 starry pixel eyes (cursor gaze, 3-frame blink, > < panic)
 *   - 3-frame pixel lip-sync mouth synced to speech bubble typing
 *   - Spring-damper hair locks (side locks, back hair, ahoge, drawstrings) with directional gravity
 *   - Separated 2-joint articulated pixel arms (wave, point at bubble, grip bezel, cheer, panic)
 *   - Solid waist cut dead-flush on bottom row y = 59
 */

const W = 60;
const H = 60;

// Locked 18-color indexed palette (index 0 = transparent)
const PALETTE = [
  [0, 0, 0, 0],         // 0  TRANSPARENT
  [22, 26, 54, 255],    // 1  OUTLINE       #161a36
  [255, 255, 255, 255], // 2  HAIR_WHITE    #ffffff
  [237, 242, 255, 255], // 3  HAIR_BASE     #edf2ff
  [197, 210, 239, 255], // 4  HAIR_SHADE    #c5d2ef
  [154, 170, 212, 255], // 5  HAIR_DEEP     #9aaad4
  [62, 240, 255, 255],  // 6  CYAN          #3ef0ff
  [14, 165, 233, 255],  // 7  CYAN_MID      #0ea5e9
  [29, 78, 216, 255],   // 8  COBALT        #1d4ed8
  [166, 107, 255, 255], // 9  VIOLET        #a66bff
  [124, 92, 255, 255],  // 10 VIOLET_DARK   #7c5cff
  [255, 230, 216, 255], // 11 SKIN          #ffe6d8
  [242, 196, 179, 255], // 12 SKIN_SHADE    #f2c4b3
  [255, 143, 171, 255], // 13 BLUSH         #ff8fab
  [158, 50, 82, 255],   // 14 MOUTH_DARK    #9e3252
  [255, 122, 152, 255], // 15 MOUTH_PINK    #ff7a98
  [245, 248, 255, 255], // 16 HOODIE_WHITE  #f5f8ff
  [203, 214, 239, 255], // 17 HOODIE_SHADE  #cbd6ef
  [30, 37, 71, 255],    // 18 NAVY_TOP      #1e2547
  [45, 56, 105, 255],   // 19 NAVY_LIGHT    #2d3869
];

const C = {
  NONE: 0, OUTLINE: 1, WHITE: 2, H_BASE: 3, H_SHADE: 4, H_DEEP: 5,
  CYAN: 6, CYAN_M: 7, COBALT: 8, VIOLET: 9, VIOLET_D: 10,
  SKIN: 11, SKIN_S: 12, BLUSH: 13, M_DARK: 14, M_PINK: 15,
  HOOD_W: 16, HOOD_S: 17, NAVY: 18, NAVY_L: 19,
};

const CHAR_MAP = {
  ".": 0, "O": 1, "W": 2, "B": 3, "S": 4, "D": 5,
  "C": 6, "M": 7, "U": 8, "V": 9, "P": 10,
  "K": 11, "s": 12, "b": 13, "m": 14, "p": 15,
  "H": 16, "h": 17, "N": 18, "n": 19,
};

function clamp(v, lo, hi) {
  return v < lo ? lo : v > hi ? hi : v;
}

function createLayer() {
  return new Uint8Array(W * H);
}

function setDot(layer, x, y, col) {
  const xi = Math.round(x);
  const yi = Math.round(y);
  if (xi < 0 || xi >= W || yi < 0 || yi >= H) return;
  layer[yi * W + xi] = col;
}

function fillRect(layer, x0, y0, w, h, col) {
  const xi0 = Math.round(x0), yi0 = Math.round(y0);
  for (let dy = 0; dy < h; dy++) {
    for (let dx = 0; dx < w; dx++) {
      setDot(layer, xi0 + dx, yi0 + dy, col);
    }
  }
}

function fillEllipse(layer, cx, cy, rx, ry, col) {
  const xMin = Math.floor(cx - rx - 1), xMax = Math.ceil(cx + rx + 1);
  const yMin = Math.floor(cy - ry - 1), yMax = Math.ceil(cy + ry + 1);
  for (let y = yMin; y <= yMax; y++) {
    for (let x = xMin; x <= xMax; x++) {
      const nx = (x - cx) / rx;
      const ny = (y - cy) / ry;
      if (nx * nx + ny * ny <= 1.0) setDot(layer, x, y, col);
    }
  }
}

function fillCapsule(layer, x0, y0, x1, y1, r, col) {
  const minX = Math.floor(Math.min(x0, x1) - r - 1);
  const maxX = Math.ceil(Math.max(x0, x1) + r + 1);
  const minY = Math.floor(Math.min(y0, y1) - r - 1);
  const maxY = Math.ceil(Math.max(y0, y1) + r + 1);
  const vx = x1 - x0, vy = y1 - y0;
  const len2 = vx * vx + vy * vy || 1;
  const r2 = r * r;
  for (let y = minY; y <= maxY; y++) {
    for (let x = minX; x <= maxX; x++) {
      const t = clamp(((x - x0) * vx + (y - y0) * vy) / len2, 0, 1);
      const px = x0 + vx * t, py = y0 + vy * t;
      const dx = x - px, dy = y - py;
      if (dx * dx + dy * dy <= r2) setDot(layer, x, y, col);
    }
  }
}

function blitAscii(layer, rows, ox, oy) {
  for (let r = 0; r < rows.length; r++) {
    const row = rows[r];
    for (let c = 0; c < row.length; c++) {
      const ch = row[c];
      const col = CHAR_MAP[ch];
      if (col) setDot(layer, ox + c, oy + r, col);
    }
  }
}

function applyPixelPerfectOutline(layer, outCol = C.OUTLINE, flushBottom = false) {
  const out = new Uint8Array(layer);
  for (let y = 0; y < H; y++) {
    for (let x = 0; x < W; x++) {
      const idx = y * W + x;
      if (layer[idx] !== 0) continue;
      if (flushBottom && y === H - 1) continue;
      const n = y > 0 && layer[idx - W] !== 0 && layer[idx - W] !== outCol;
      const s = y < H - 1 && layer[idx + W] !== 0 && layer[idx + W] !== outCol;
      const w = x > 0 && layer[idx - 1] !== 0 && layer[idx - 1] !== outCol;
      const e = x < W - 1 && layer[idx + 1] !== 0 && layer[idx + 1] !== outCol;
      if (n || s || w || e) out[idx] = outCol;
    }
  }
  return out;
}

function composite(dst, src) {
  for (let i = 0; i < W * H; i++) {
    if (src[i] !== 0) dst[i] = src[i];
  }
}

// Hand-sculpted SD 2.2-head chibi head & bob crown templates
// 24 wide x 17 tall face (ox = 18, oy = 21)
const FACE_ROWS = [
  "......ssssssssssss......",
  "....ssKKKKKKKKKKKKss....",
  "...sKKKKKKKKKKKKKKKKs...",
  "..sKKKKKKKKKKKKKKKKKKs..",
  "..KKKKKKKKKKKKKKKKKKKK..",
  "..KKKKKKKKKKKKKKKKKKKK..",
  "..KKKKKKKKKKKKKKKKKKKK..",
  "..KKKKKKKKKKKKKKKKKKKK..",
  "..KKKKKKKKKKKKKKKKKKKK..",
  "..KKKKKKKKKKKKKKKKKKKK..",
  "..KKKKKKKKKKKKKKKKKKKK..",
  "..KKbbKKKKKKKKKKKKbbKK..",
  "...KKKKKKKKKKKKKKKKKK...",
  "....KKKKKKKKKKKKKKKK....",
  ".....KKKKKKKKKKKKKK.....",
  ".......KKKKKKKKKK.......",
  ".........ssKKss.........",
];

// 32 wide x 16 tall fluffy short bob crown & asymmetric bangs (ox = 14, oy = 12)
const CROWN_ROWS = [
  "............BBBBBBBB............",
  "........BBBBBBBBBBBBBBBB........",
  "......BBBBBBBBBBBBBBBBBBBB......",
  ".....BBBBBBBBBBBBBBBBBBBBBB.....",
  "....BBBWWBBBBWWBBWWBBBBWWBBB....",
  "...BBWWBBBBWWBBWWBBBBBBWWBBBB...",
  "...BBBBBBBBBBBBBBBBBBBBBBBBBB...",
  "..BBBBBBBBBBBBBBBBBBBBBBBBBBBB..",
  "..BBBBBBSBBBBBBBBBBBSBBBBBBBBB..",
  "..BBBBBSBBBCBBBBBBBBPBBBBBBBBB..",
  ".BBBBBSSBBBCBBBBBBBBSBBBBBBBBBB.",
  ".BBBBBS.BBBSBB.BBBBB.SBBB.BBBBB.",
  ".BBBBS..BBB..B..BBB..SBB..SSBBB.",
  ".BBBS...SS...B..SSS...SS...SSBB.",
  ".BBS........................SSB.",
  ".BS..........................SB.",
];

// Hand-sculpted SD open hoodie torso (24 wide x 21 tall, ox = 18, oy = 39 — bottom row y=59 FLUSH!)
const TORSO_ROWS = [
  "........ssKKKKss........",
  "......PP..NNNN..PP......",
  "....PPPHCNNNNNNCHPPP....",
  "...PPPPHCNNNNNNCHPPPP...",
  "..PPPHHHCNnNNnNCHHHHPPP.",
  "..HHHhHHCNNNNNNCHHHhHHH.",
  "..HHHhHHCNNNNNNCHHHhHHH.",
  "..HHHHHHCNNNNNNCHHHHHHH.",
  "..HHHHHHCNNNNNNCHHHHHHH.",
  "..HhHHHHCNNNNNNCHHHHhHH.",
  "..HhHHHHCNNNNNNCHHHHhHH.",
  "..HHHHHHCNNNNNNCHHHHHHH.",
  "..HHHHHHCNNNNNNCHHHHHHH.",
  "..HHhHHHCNNNNNNCHHHhHHH.",
  "..HHhHHHCNNNNNNCHHHhHHH.",
  "..HHHHHHCNNNNNNCHHHHHHH.",
  "..HHhHHHCNNNNNNCHHHhHHH.",
  "..HHhHHHCNNNNNNCHHHhHHH.",
  "..HHHHHHCNNNNNNCHHHHHHH.",
  "..HHHHHHCNNNNNNCHHHHHHH.",
  "..HHHHHHCNNNNNNCHHHHHHH.",
];

export class PixelDeformeController {
  constructor() {
    this.canvas = null;
    this.ctx = null;
    this.imgData = null;
    this.active = false;
    this.rafId = null;

    this.mood = "happy";
    this.motion = "taskbar_climb";
    this.bubbleSide = "left";
    this.anchor = "bottom";

    this.totalTime = 0;
    this.clipTime = 0;
    this.lastTs = 0;
    this.talking = false;
    this.talkPhase = 0;
    this.ptrX = 0;
    this.ptrY = 0;

    this.blinkTimer = 2.2;
    this.blinkPhase = 0; // 0 = open, >0 = blinking
    this.poseOverride = null;
    this.poseIdx = 0;
    this.poseOrder = ["wave", "point", "grip", "cheer"];

    // 2D spring-damper physics for gravity-responsive hair & drawstrings
    this.hairS = { x: 0, y: 0, vx: 0, vy: 0 };
    this.ahogeS = { x: 0, y: 0, vx: 0, vy: 0 };
  }

  attach(canvasEl) {
    this.canvas = canvasEl;
    this.canvas.width = W;
    this.canvas.height = H;
    this.ctx = this.canvas.getContext("2d", { alpha: true });
    this.ctx.imageSmoothingEnabled = false;
    this.imgData = this.ctx.createImageData(W, H);
  }

  loadAndPlay(modelSpec, mood, motion, bubbleSide, anchor = "bottom") {
    this.mood = mood || "happy";
    this.motion = motion || "taskbar_climb";
    this.bubbleSide = bubbleSide || "left";
    this.anchor = anchor || "bottom";
    this.clipTime = 0;
    this.poseOverride = null;
    this.talkPhase = 0;
    this.blinkTimer = 2.0 + Math.random() * 1.8;
    this.blinkPhase = 0;

    // Seed initial gravity direction immediately so first frame already droops!
    const g = this._gravityVec();
    this.hairS = { x: g.x * 3.0, y: g.y * 1.6, vx: 0, vy: -1.8 };
    this.ahogeS = { x: g.x * 3.2, y: g.y * 1.4, vx: 0, vy: -2.2 };

    this.active = true;
    this.lastTs = performance.now();
    this._renderFrame();
    this._startLoop();
  }

  setTalking(v) {
    this.talking = Boolean(v);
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

  _gravityVec() {
    if (this.anchor === "left") return { x: 1.0, y: 0.0 };  // +90° CW -> +X is screen DOWN
    if (this.anchor === "right") return { x: -1.0, y: 0.0 }; // -90° CCW -> -X is screen DOWN
    if (this.anchor === "top") return { x: 0.0, y: -1.0 };   // 180° -> -Y is screen DOWN
    if (this.anchor === "bl") return { x: 0.25, y: 0.96 };
    if (this.anchor === "br") return { x: -0.25, y: 0.96 };
    return { x: 0.0, y: 1.0 };
  }

  _stepSprings(dt) {
    const g = this._gravityVec();
    const sway = Math.sin(this.totalTime * 1.9) * 0.45;
    const targetHX = g.x * 3.4 + sway * (this.anchor === "top" ? 1.5 : 0.7);
    const targetHY = g.y * 1.8 - (this.anchor === "bottom" ? 0.5 : 0);

    const k = 38.0, d = 6.2;
    this.hairS.vx += ((targetHX - this.hairS.x) * k - this.hairS.vx * d) * dt;
    this.hairS.vy += ((targetHY - this.hairS.y) * k - this.hairS.vy * d) * dt;
    this.hairS.x = clamp(this.hairS.x + this.hairS.vx * dt, -5, 5);
    this.hairS.y = clamp(this.hairS.y + this.hairS.vy * dt, -4, 4);

    const targetAX = g.x * 3.8 + Math.sin(this.totalTime * 2.7) * 0.8;
    const targetAY = g.y * 2.0;
    this.ahogeS.vx += ((targetAX - this.ahogeS.x) * 44.0 - this.ahogeS.vx * 5.8) * dt;
    this.ahogeS.vy += ((targetAY - this.ahogeS.y) * 44.0 - this.ahogeS.vy * 5.8) * dt;
    this.ahogeS.x = clamp(this.ahogeS.x + this.ahogeS.vx * dt, -5, 5);
    this.ahogeS.y = clamp(this.ahogeS.y + this.ahogeS.vy * dt, -5, 3);
  }

  _startLoop() {
    if (this.rafId !== null) return;
    const tick = (now) => {
      this.rafId = requestAnimationFrame(tick);
      if (!this.active) return;
      const dt = Math.min((now - this.lastTs) / 1000, 0.05);
      this.lastTs = now;
      this.totalTime += dt;
      this.clipTime += dt;

      if (this.talking) this.talkPhase += dt * 11.0;

      this.blinkTimer -= dt;
      if (this.blinkTimer <= 0) {
        this.blinkPhase = 0.16;
        this.blinkTimer = 2.6 + Math.random() * 2.4;
      } else if (this.blinkPhase > 0) {
        this.blinkPhase = Math.max(0, this.blinkPhase - dt);
      }

      this._stepSprings(dt);
      this._renderFrame();
    };
    this.rafId = requestAnimationFrame(tick);
  }

  _drawStar4Pixel(layer, cx, cy, size, mainCol, coreCol = C.WHITE) {
    setDot(layer, cx, cy, coreCol);
    if (size >= 3) {
      setDot(layer, cx - 1, cy, mainCol);
      setDot(layer, cx + 1, cy, mainCol);
      setDot(layer, cx, cy - 1, mainCol);
      setDot(layer, cx, cy + 1, mainCol);
    }
    if (size >= 5) {
      setDot(layer, cx - 2, cy, mainCol);
      setDot(layer, cx + 2, cy, mainCol);
      setDot(layer, cx, cy - 2, mainCol);
      setDot(layer, cx, cy + 2, mainCol);
    }
  }

  _drawEye(layer, ox, oy, pupilDX, pupilDY) {
    if (this.mood === "panic") {
      // Crisp 5x5 > < chevron eyes
      const isLeft = ox < 30;
      if (isLeft) {
        setDot(layer, ox, oy + 1, C.OUTLINE);
        setDot(layer, ox + 1, oy + 2, C.OUTLINE);
        setDot(layer, ox + 2, oy + 3, C.OUTLINE);
        setDot(layer, ox + 1, oy + 4, C.OUTLINE);
        setDot(layer, ox, oy + 5, C.OUTLINE);
        setDot(layer, ox + 3, oy + 3, C.OUTLINE);
      } else {
        setDot(layer, ox + 4, oy + 1, C.OUTLINE);
        setDot(layer, ox + 3, oy + 2, C.OUTLINE);
        setDot(layer, ox + 2, oy + 3, C.OUTLINE);
        setDot(layer, ox + 3, oy + 4, C.OUTLINE);
        setDot(layer, ox + 4, oy + 5, C.OUTLINE);
        setDot(layer, ox + 1, oy + 3, C.OUTLINE);
      }
      return;
    }

    if (this.blinkPhase > 0.05) {
      // Closed happy pixel arch
      setDot(layer, ox, oy + 3, C.OUTLINE);
      setDot(layer, ox + 1, oy + 2, C.OUTLINE);
      setDot(layer, ox + 2, oy + 2, C.OUTLINE);
      setDot(layer, ox + 3, oy + 2, C.OUTLINE);
      setDot(layer, ox + 4, oy + 3, C.OUTLINE);
      return;
    }
    if (this.blinkPhase > 0) {
      // Half-blink 5x3
      fillRect(layer, ox, oy + 2, 5, 1, C.OUTLINE);
      fillRect(layer, ox, oy + 3, 5, 2, C.CYAN_M);
      setDot(layer, ox + 1, oy + 3, C.WHITE);
      setDot(layer, ox + 3, oy + 4, C.CYAN);
      return;
    }

    // Full expressive 5x6 starry pixel eye
    // Winged arched upper lash
    const isLeft = ox < 30;
    fillRect(layer, ox, oy, 5, 1, C.OUTLINE);
    if (isLeft) setDot(layer, ox - 1, oy, C.OUTLINE);
    else setDot(layer, ox + 5, oy, C.OUTLINE);
    setDot(layer, ox, oy + 1, C.OUTLINE);
    setDot(layer, ox + 4, oy + 1, C.OUTLINE);

    // Crisp sclera
    fillRect(layer, ox, oy + 1, 5, 5, C.WHITE);
    fillRect(layer, ox, oy, 5, 1, C.OUTLINE);
    if (isLeft) setDot(layer, ox - 1, oy + 1, C.OUTLINE);
    else setDot(layer, ox + 5, oy + 1, C.OUTLINE);

    // Iris shifting ±1 dot toward cursor
    const ix = ox + 1 + clamp(pupilDX, -1, 1);
    const iy = oy + 1 + clamp(pupilDY, 0, 1);
    fillRect(layer, ix, iy, 3, 1, C.COBALT);
    fillRect(layer, ix, iy + 1, 3, 2, C.CYAN_M);
    fillRect(layer, ix, iy + 3, 3, 1, C.CYAN);
    // Starry pixel highlights
    setDot(layer, ix, iy + 1, C.WHITE);
    setDot(layer, ix + 2, iy + 3, C.WHITE);
  }

  _drawMouth(layer, cx, cy) {
    if (this.mood === "panic") {
      // Shocked open wavy pixel mouth
      fillRect(layer, cx - 2, cy, 4, 3, C.M_DARK);
      setDot(layer, cx - 1, cy + 2, C.M_PINK);
      setDot(layer, cx, cy + 2, C.M_PINK);
      setDot(layer, cx - 2, cy, C.WHITE);
      setDot(layer, cx + 1, cy, C.WHITE);
      return;
    }
    if (this.talking) {
      const f = Math.floor(this.talkPhase) % 3;
      if (f === 0) {
        fillRect(layer, cx - 1, cy + 1, 2, 1, C.M_DARK);
      } else if (f === 1) {
        fillRect(layer, cx - 1, cy, 3, 2, C.M_DARK);
        setDot(layer, cx, cy + 1, C.M_PINK);
      } else {
        fillRect(layer, cx - 2, cy, 4, 3, C.M_DARK);
        setDot(layer, cx - 1, cy + 2, C.M_PINK);
        setDot(layer, cx, cy + 2, C.M_PINK);
      }
      return;
    }
    if (this.mood === "happy") {
      // Cute happy chibi smile (cat/open)
      setDot(layer, cx - 2, cy, C.OUTLINE);
      setDot(layer, cx - 1, cy + 1, C.M_DARK);
      setDot(layer, cx, cy + 1, C.M_DARK);
      setDot(layer, cx + 1, cy, C.OUTLINE);
    } else {
      // Neat confident pixel smile
      setDot(layer, cx - 1, cy, C.M_DARK);
      setDot(layer, cx, cy, C.M_DARK);
      setDot(layer, cx + 1, cy - 1, C.OUTLINE);
    }
  }

  _drawArm(sx, sy, ex, ey, hx, hy, isPointing = false, pointDirX = 1) {
    const layer = createLayer();
    // Upper sleeve (white + violet shoulder patch)
    fillCapsule(layer, sx, sy, ex, ey, 2.0, C.HOOD_W);
    fillCapsule(layer, sx, sy, (sx + ex) / 2, (sy + ey) / 2, 2.0, C.VIOLET_D);
    // Forearm sleeve (white + glowing cyan cuff ring)
    fillCapsule(layer, ex, ey, hx, hy, 2.0, C.HOOD_W);
    const cx = ex + (hx - ex) * 0.78;
    const cy = ey + (hy - ey) * 0.78;
    fillCapsule(layer, cx, cy, hx, hy, 2.0, C.CYAN);
    // Chibi hand (3x3 warm peach)
    fillRect(layer, hx - 1, hy - 1, 3, 3, C.SKIN);
    if (isPointing) {
      setDot(layer, hx + pointDirX * 2, hy - 1, C.SKIN);
      setDot(layer, hx + pointDirX * 2, hy, C.SKIN);
    }
    return applyPixelPerfectOutline(layer, C.OUTLINE, false);
  }

  _renderFrame() {
    if (!this.ctx || !this.imgData) return;

    const frame = createLayer();
    const t = this.totalTime;
    const hxOff = Math.round(this.hairS.x);
    const hyOff = Math.round(this.hairS.y);
    const axOff = Math.round(this.ahogeS.x);
    const ayOff = Math.round(this.ahogeS.y);

    // Choose active pose
    let pose = this.poseOverride;
    if (!pose) {
      if (this.mood === "panic") pose = "panic";
      else if (this.motion === "taskbar_climb" && this.clipTime < 0.55) pose = "grip";
      else if (this.mood === "explain") pose = "point";
      else pose = "wave";
    }

    const shakeX = pose === "panic" ? (Math.floor(t * 20) % 2 === 0 ? -1 : 1) : 0;
    const bounceY = pose === "cheer" ? (Math.sin(t * 8.0) > 0 ? -1 : 0) : (Math.sin(t * 2.5) > 0.75 ? -1 : 0);
    const headX = shakeX;
    const headY = bounceY;

    // 1. Back hair + gravity-draped inner cyan/violet under-hair
    const backHair = createLayer();
    fillEllipse(backHair, 30 + headX + Math.round(hxOff * 0.4), 28 + headY + Math.round(hyOff * 0.25), 16, 13, C.H_DEEP);
    // Gravity-drooped back strands
    fillCapsule(backHair, 17 + headX, 28 + headY, 15 + headX + hxOff, 40 + headY + hyOff, 2.3, C.CYAN);
    fillCapsule(backHair, 43 + headX, 28 + headY, 45 + headX + hxOff, 40 + headY + hyOff, 2.3, C.VIOLET_D);
    fillCapsule(backHair, 19 + headX, 31 + headY, 18 + headX + hxOff, 41 + headY + hyOff, 2.0, C.VIOLET_D);
    fillCapsule(backHair, 41 + headX, 31 + headY, 42 + headX + hxOff, 41 + headY + hyOff, 2.0, C.CYAN);
    composite(frame, applyPixelPerfectOutline(backHair, C.OUTLINE, false));

    // 2. Torso (flush straight waist cut on row y = 59!)
    const torso = createLayer();
    blitAscii(torso, TORSO_ROWS, 18 + shakeX, 39);
    // Clamp extra bottom strip so row 59 is ALWAYS solid flush clothing
    fillRect(torso, 20 + shakeX, 58, 6, 2, C.HOOD_W);
    fillRect(torso, 25 + shakeX, 58, 1, 2, C.CYAN);
    fillRect(torso, 26 + shakeX, 58, 9, 2, C.NAVY);
    fillRect(torso, 35 + shakeX, 58, 1, 2, C.CYAN);
    fillRect(torso, 36 + shakeX, 58, 6, 2, C.HOOD_W);
    // Gravity-responsive hoodie drawstrings
    fillCapsule(torso, 26 + shakeX, 42, 26 + shakeX + Math.round(hxOff * 0.5), 48 + Math.round(hyOff * 0.5), 0.6, C.CYAN);
    fillCapsule(torso, 34 + shakeX, 42, 34 + shakeX + Math.round(hxOff * 0.5), 48 + Math.round(hyOff * 0.5), 0.6, C.CYAN);
    composite(frame, applyPixelPerfectOutline(torso, C.OUTLINE, true));

    // 3. Separated 2-Joint Articulated Pixel Arms
    const waveAng = Math.sin(t * 7.5);
    const pointLeft = this.bubbleSide === "left";
    let armL, armR;

    if (pose === "grip") {
      armL = this._drawArm(20 + shakeX, 44, 17 + shakeX, 51, 21 + shakeX, 57, false);
      armR = this._drawArm(40 + shakeX, 44, 43 + shakeX, 51, 39 + shakeX, 57, false);
    } else if (pose === "point") {
      if (pointLeft) {
        armL = this._drawArm(20 + shakeX, 44, 13 + shakeX, 47, 7 + shakeX, 42, true, -1);
        armR = this._drawArm(40 + shakeX, 44, 43 + shakeX, 51, 39 + shakeX, 57, false);
      } else {
        armL = this._drawArm(20 + shakeX, 44, 17 + shakeX, 51, 21 + shakeX, 57, false);
        armR = this._drawArm(40 + shakeX, 44, 47 + shakeX, 47, 53 + shakeX, 42, true, 1);
      }
    } else if (pose === "cheer") {
      const up = Math.sin(t * 8.0) > 0 ? -2 : 0;
      armL = this._drawArm(20 + shakeX, 44, 13 + shakeX, 40, 10 + shakeX, 32 + up, false);
      armR = this._drawArm(40 + shakeX, 44, 47 + shakeX, 40, 50 + shakeX, 32 + up, false);
    } else if (pose === "panic") {
      armL = this._drawArm(20 + shakeX, 44, 11 + shakeX, 41, 12 + shakeX, 30, false);
      armR = this._drawArm(40 + shakeX, 44, 49 + shakeX, 41, 48 + shakeX, 30, false);
    } else {
      // Cheerful wave (default for happy)
      const wx = waveAng > 0.35 ? 2 : waveAng < -0.35 ? -2 : 0;
      armL = this._drawArm(20 + shakeX, 44, 17 + shakeX, 51, 21 + shakeX, 57, false);
      armR = this._drawArm(40 + shakeX, 44, 47 + shakeX, 42, 50 + shakeX + wx, 33, false);
    }

    // Draw background arm behind head, then head, then foreground gesturing arm cleanly!
    composite(frame, armL);

    // 4. SD Chibi Head, Face, Eyes, Mouth & Silver Bob Crown
    const head = createLayer();
    blitAscii(head, FACE_ROWS, 18 + headX, 22 + headY);

    const pupilDX = Math.round(clamp(this.ptrX, -1, 1));
    const pupilDY = Math.round(clamp(this.ptrY, 0, 1));
    this._drawEye(head, 22 + headX, 27 + headY, pupilDX, pupilDY);
    this._drawEye(head, 33 + headX, 27 + headY, pupilDX, pupilDY);
    this._drawMouth(head, 30 + headX, 35 + headY);

    // Fluffy short platinum-silver bob crown & inner hair framing
    blitAscii(head, CROWN_ROWS, 14 + headX, 12 + headY);

    // Gravity-responsive front side hair locks framing cheeks
    fillCapsule(head, 16 + headX, 25 + headY, 15 + headX + hxOff, 37 + headY + Math.max(-2, hyOff), 1.8, C.H_BASE);
    fillCapsule(head, 17 + headX, 29 + headY, 17 + headX + hxOff, 38 + headY + Math.max(-2, hyOff), 1.1, C.CYAN);
    fillCapsule(head, 44 + headX, 25 + headY, 45 + headX + hxOff, 37 + headY + Math.max(-2, hyOff), 1.8, C.H_BASE);
    fillCapsule(head, 43 + headX, 29 + headY, 43 + headX + hxOff, 38 + headY + Math.max(-2, hyOff), 1.1, C.VIOLET);

    // Cute ahoge curving from crown (kept clear beneath floating halo)
    fillCapsule(head, 30 + headX, 12 + headY, 27 + headX + Math.round(axOff * 0.7), 10 + headY + Math.round(ayOff * 0.5), 0.8, C.H_BASE);
    setDot(head, 26 + headX + Math.round(axOff * 0.7), 10 + headY + Math.round(ayOff * 0.5), C.WHITE);

    // Crisp 4-point star hairpins (✦) on front bangs
    this._drawStar4Pixel(head, 21 + headX, 21 + headY, 5, C.CYAN, C.WHITE);
    this._drawStar4Pixel(head, 18 + headX, 24 + headY, 3, C.VIOLET, C.WHITE);
    this._drawStar4Pixel(head, 40 + headX, 21 + headY, 3, C.CYAN, C.WHITE);
    this._drawStar4Pixel(head, 42 + headX, 24 + headY, 3, C.VIOLET, C.WHITE);

    composite(frame, applyPixelPerfectOutline(head, C.OUTLINE, false));

    // Overlay right gesturing arm (never clips behind hair!)
    composite(frame, armR);

    // 5. Floating Neon Pixel Halo (1-dot outlined, clear air gap above crown & ahoge!)
    const haloBob = Math.round(Math.sin(t * 2.8) * 1.0);
    const haloX = 30 + headX + Math.round(this.hairS.x * 0.25);
    const haloY = 4 + headY + Math.max(0, haloBob);
    const haloLayer = createLayer();
    for (let deg = 0; deg < 360; deg += 4) {
      const a = (deg * Math.PI) / 180;
      const rx = 9.0, ry = 2.5;
      const px = Math.round(haloX + Math.cos(a) * rx);
      const py = Math.round(haloY + Math.sin(a) * ry);
      const isBottom = Math.sin(a) > 0.25;
      setDot(haloLayer, px, py, isBottom ? C.VIOLET : C.CYAN);
    }
    setDot(haloLayer, haloX - 4, haloY - 2, C.WHITE);
    setDot(haloLayer, haloX + 3, haloY - 2, C.WHITE);
    composite(frame, applyPixelPerfectOutline(haloLayer, C.OUTLINE, false));

    // 6. Mood FX Particles (1-dot outlined)
    if (this.mood === "panic") {
      const dropY = 18 + headY + (Math.floor(t * 6) % 5);
      const fx = createLayer();
      setDot(fx, 44 + headX, dropY, C.CYAN);
      setDot(fx, 44 + headX, dropY + 1, C.CYAN);
      setDot(fx, 43 + headX, dropY + 2, C.CYAN);
      setDot(fx, 44 + headX, dropY + 2, C.WHITE);
      setDot(fx, 45 + headX, dropY + 2, C.CYAN);
      setDot(fx, 44 + headX, dropY + 3, C.CYAN);
      composite(frame, applyPixelPerfectOutline(fx, C.OUTLINE, false));
    } else if (pose === "wave" || pose === "cheer") {
      const fx = createLayer();
      const twinkle = Math.sin(t * 5.0) > 0;
      this._drawStar4Pixel(fx, 52, 16, twinkle ? 5 : 3, C.CYAN, C.WHITE);
      if (pose === "cheer") this._drawStar4Pixel(fx, 8, 17, twinkle ? 3 : 5, C.VIOLET, C.WHITE);
      composite(frame, applyPixelPerfectOutline(fx, C.OUTLINE, false));
    }

    // Flush 60x60 indexed buffer into ImageData
    const data = this.imgData.data;
    for (let i = 0; i < W * H; i++) {
      const rgba = PALETTE[frame[i]];
      const o = i * 4;
      data[o] = rgba[0];
      data[o + 1] = rgba[1];
      data[o + 2] = rgba[2];
      data[o + 3] = rgba[3];
    }
    this.ctx.putImageData(this.imgData, 0, 0);
  }
}
