/**
 * 2.2-Head SD Chibi Anime Controller (`SDChibiController`)
 *
 * Uses PixiJS WebGL `PIXI.SimpleMesh` (36x36 vertex grid) over dedicated high-polish
 * SD chibi anime portraits (`models/antigravity-sd/{normal,panic}.png`) + head-tracking
 * floating neon cyan-violet halo (`/halo.png`):
 * - Bottom waist vertices (v >= 0.94) pinned strictly at y = 360 (0px dead-flush bezel cut!)
 * - Bouncy SD squash-and-stretch entrance & click tap reaction
 * - 2.5D head/face cursor gaze parallax
 * - Mesh-pinch eye blinking + lip-sync jaw/mouth deformation
 * - Directional spring-damper hair & hoodie gravity for sideways/upside-down edge peeks
 */

const SIZE = 360;
const SEG = 36;

function clamp(v, lo, hi) {
  return v < lo ? lo : v > hi ? hi : v;
}

function gauss(u, v, cu, cv, r) {
  const du = u - cu;
  const dv = v - cv;
  return Math.exp(-(du * du + dv * dv) / (2 * r * r));
}

function loadTex(url) {
  const PIXI = window.PIXI;
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(PIXI.Texture.from(img));
    img.onerror = () => reject(new Error(`Failed loading ${url}`));
    img.src = url;
  });
}

export class SDChibiController {
  constructor() {
    this.canvas = null;
    this.app = null;
    this.textures = {};
    this.meta = null;
    this.mesh = null;
    this.baseVerts = null;
    this.uvs = null;
    this.haloSprite = null;

    this.active = false;
    this.assetsDir = "/models/antigravity-sd";
    this.haloUrl = "/halo.png";
    this.mood = "happy";
    this.poseOverride = null; // null | "bounce" | "cheer_tilt" | "panic"
    this.poseIdx = 0;
    this.poseOrder = ["bounce", "cheer_tilt", "panic"];
    this.anchor = "bottom";
    this.bubbleSide = "left";

    this.totalTime = 0;
    this.clipTime = 0;
    this.bounceImpulse = 0;
    this.talking = false;
    this.talkPhase = 0;
    this.ptrX = 0;
    this.ptrY = 0;
    this.smoothPX = 0;
    this.smoothPY = 0;

    this.blinkTimer = 2.4;
    this.blinkPhase = 0;
    this.springHair = { x: 0, y: 0, vx: 0, vy: 0 };
  }

  attach(canvasEl) {
    this.canvas = canvasEl;
  }

  _ensureApp() {
    const PIXI = window.PIXI;
    if (this.app) return;
    this.app = new PIXI.Application({
      view: this.canvas,
      width: SIZE,
      height: SIZE,
      backgroundAlpha: 0,
      antialias: true,
      autoDensity: true,
      resolution: Math.min(window.devicePixelRatio || 1, 2),
      preserveDrawingBuffer: true,
    });
    this.app.ticker.maxFPS = 60;
    this.app.ticker.add(() => {
      if (!this.active || !this.mesh) return;
      const dt = Math.min((this.app.ticker.elapsedMS || 16.67) / 1000, 0.05);
      this._step(dt);
    });
  }

  _buildGridMesh(texture) {
    const PIXI = window.PIXI;
    const cols = SEG + 1;
    const rows = SEG + 1;
    const verts = new Float32Array(cols * rows * 2);
    const uvs = new Float32Array(cols * rows * 2);
    const indices = [];

    for (let r = 0; r < rows; r++) {
      const v = r / SEG;
      for (let c = 0; c < cols; c++) {
        const u = c / SEG;
        const i = (r * cols + c) * 2;
        verts[i] = u * SIZE;
        verts[i + 1] = v * SIZE;
        uvs[i] = u;
        uvs[i + 1] = v;
      }
    }
    for (let r = 0; r < SEG; r++) {
      for (let c = 0; c < SEG; c++) {
        const a = r * cols + c;
        const b = a + 1;
        const d = a + cols;
        const e = d + 1;
        indices.push(a, b, d, b, e, d);
      }
    }

    const geom = new PIXI.MeshGeometry(verts, uvs, new Uint16Array(indices));
    const mesh = new PIXI.SimpleMesh(texture, verts, uvs, new Uint16Array(indices));
    mesh.geometry = geom;
    this.baseVerts = new Float32Array(verts);
    this.uvs = uvs;
    return mesh;
  }

  async _ensureAssets(dir, haloUrl) {
    if (this.textures.normal && this.assetsDir === dir && this.haloUrl === haloUrl) return;
    this.assetsDir = dir;
    this.haloUrl = haloUrl;
    const [normal, panic, halo, metaRes] = await Promise.all([
      loadTex(`${dir}/normal.png`),
      loadTex(`${dir}/panic.png`),
      loadTex(haloUrl),
      fetch(`${dir}/meta.json`).then((r) => r.json()).catch(() => ({})),
    ]);
    this.textures = { normal, panic, halo };
    this.meta = metaRes;
  }

  _gravityVec() {
    if (this.anchor === "left") return { x: 1.0, y: 0.0 };
    if (this.anchor === "right") return { x: -1.0, y: 0.0 };
    if (this.anchor === "top") return { x: 0.0, y: -1.0 };
    if (this.anchor === "bl") return { x: 0.25, y: 0.96 };
    if (this.anchor === "br") return { x: -0.25, y: 0.96 };
    return { x: 0.0, y: 1.0 };
  }

  _currentKey() {
    if (this.poseOverride === "panic") return "panic";
    if (this.poseOverride === "bounce" || this.poseOverride === "cheer_tilt") return "normal";
    return this.mood === "panic" ? "panic" : "normal";
  }

  async loadAndPlay(modelSpec, mood, motion, bubbleSide, anchor = "bottom") {
    this._ensureApp();
    await this._ensureAssets(
      modelSpec.assetsDir || "/models/antigravity-sd",
      modelSpec.haloUrl || "/halo.png"
    );

    this.mood = mood || "happy";
    this.bubbleSide = bubbleSide || "left";
    this.anchor = anchor || "bottom";
    this.poseOverride = null;
    this.clipTime = 0;
    this.bounceImpulse = 1.0;
    this.talkPhase = 0;

    const g = this._gravityVec();
    this.springHair = { x: g.x * 16, y: g.y * 6, vx: 0, vy: -14 };

    const key = this._currentKey();
    if (!this.mesh) {
      this.mesh = this._buildGridMesh(this.textures[key]);
      this.app.stage.addChild(this.mesh);
    } else {
      this.mesh.texture = this.textures[key];
    }
    if (!this.haloSprite) {
      this.haloSprite = new window.PIXI.Sprite(this.textures.halo);
      this.haloSprite.anchor.set(0.5, 0.5);
      this.haloSprite.width = 148;
      this.haloSprite.height = 36;
      this.app.stage.addChild(this.haloSprite);
    } else {
      this.haloSprite.texture = this.textures.halo;
    }

    this.app.stage.setChildIndex(this.haloSprite, 0);
    this.app.stage.setChildIndex(this.mesh, 1);

    this.active = true;
    this.app.ticker.start();
    this._step(0.016);
    this.app.renderer.render(this.app.stage);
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
    this.bounceImpulse = 1.0;
    if (this.mesh) {
      this.mesh.texture = this.textures[this._currentKey()];
    }
    return this.poseOverride;
  }

  stop() {
    this.active = false;
    this.talking = false;
    if (this.app) {
      this.app.ticker.stop();
    }
  }

  _step(dt) {
    this.totalTime += dt;
    this.clipTime += dt;
    this.bounceImpulse = Math.max(0, this.bounceImpulse - dt * 1.9);
    const t = this.totalTime;

    this.smoothPX += (this.ptrX - this.smoothPX) * Math.min(1, dt * 8);
    this.smoothPY += (this.ptrY - this.smoothPY) * Math.min(1, dt * 8);

    const g = this._gravityVec();
    const tgtX = g.x * 20.0 + Math.sin(t * 1.8) * 3.0;
    const tgtY = (this.anchor === "top" ? -18.0 : 4.0) + Math.cos(t * 2.1) * 2.0;
    this.springHair.vx += ((tgtX - this.springHair.x) * 36 - this.springHair.vx * 5.6) * dt;
    this.springHair.vy += ((tgtY - this.springHair.y) * 36 - this.springHair.vy * 5.6) * dt;
    this.springHair.x = clamp(this.springHair.x + this.springHair.vx * dt, -28, 28);
    this.springHair.y = clamp(this.springHair.y + this.springHair.vy * dt, -24, 20);

    this.blinkTimer -= dt;
    if (this.blinkTimer <= 0) {
      this.blinkPhase = 0.14;
      this.blinkTimer = 2.6 + Math.random() * 2.4;
    } else if (this.blinkPhase > 0) {
      this.blinkPhase = Math.max(0, this.blinkPhase - dt);
    }
    const blinkAmt = this.blinkPhase > 0 ? Math.sin((this.blinkPhase / 0.14) * Math.PI) : 0;

    if (this.talking) this.talkPhase += dt * 15.0;
    const mouthOpen = this.talking ? Math.max(0, Math.sin(this.talkPhase)) * 5.2 : 0;

    const key = this._currentKey();
    const isPanic = key === "panic";
    const m = (this.meta && this.meta[key]) || {
      faceCenter: [0.50, 0.48],
      eyeL: [0.40, 0.47],
      eyeR: [0.60, 0.47],
      mouth: [0.50, 0.57],
      hairL: [0.22, 0.46],
      hairR: [0.78, 0.46],
      haloOffsetY: -134,
    };

    const buf = this.mesh.geometry.getBuffer("aVertexPosition");
    const out = buf.data;
    const base = this.baseVerts;
    const uvs = this.uvs;

    // Bouncy SD squash & stretch
    const squash = this.bounceImpulse > 0 ? Math.sin(this.clipTime * 16.0) * this.bounceImpulse * 0.055 : 0;
    const tiltAmt = this.poseOverride === "cheer_tilt" ? Math.sin(t * 4.5) * 14.0 : Math.sin(t * 1.9) * 4.0;
    const shakeX = isPanic ? Math.sin(t * 28.0) * 2.4 : 0;
    const breathY = Math.sin(t * 2.6) * 3.2;

    const [fcU, fcV] = m.faceCenter;
    const [eLU, eLV] = m.eyeL;
    const [eRU, eRV] = m.eyeR;
    const [mU, mV] = m.mouth;
    const [hLU, hLV] = m.hairL;
    const [hRU, hRV] = m.hairR;

    for (let i = 0; i < uvs.length; i += 2) {
      const u = uvs[i];
      const v = uvs[i + 1];

      // Strictly pin bottom waist edge at y = 360 (0px dead-flush!)
      const pin = clamp((0.95 - v) / 0.14, 0, 1);

      let dx = shakeX * pin;
      let dy = 0;

      // Squash & stretch anchored at waist y = 360
      dx += (u - 0.5) * SIZE * (-squash * 0.85) * pin;
      dy += (1.0 - v) * SIZE * squash * pin;

      // Idle bounce & cheerful sway
      dy += breathY * Math.pow(1 - v, 0.8) * pin;
      dx += tiltAmt * Math.pow(1 - v, 1.35) * pin;

      // 2.5D chibi head gaze parallax
      const wFaceInner = gauss(u, v, fcU, fcV, 0.20);
      const wFaceOuter = gauss(u, v, fcU, fcV, 0.36);
      dx += (this.smoothPX * 8.0 * wFaceInner + this.smoothPX * 3.2 * wFaceOuter) * pin;
      dy += (this.smoothPY * 4.8 * wFaceInner + this.smoothPY * 2.0 * wFaceOuter) * pin;

      // Mesh-pinch eye blink
      if (blinkAmt > 0.01 && !isPanic) {
        const gEL = gauss(u, v, eLU, eLV - 0.015, 0.045);
        const gER = gauss(u, v, eRU, eRV - 0.015, 0.045);
        dy += (gEL + gER) * blinkAmt * 11.0 * pin;
      }

      // Lip-sync mouth open
      if (mouthOpen > 0.1) {
        const gM = gauss(u, v, mU, mV + 0.025, 0.055);
        dy += gM * mouthOpen * pin;
      }

      // Directional hair gravity spring
      const wHair = gauss(u, v, hLU, hLV, 0.18) + gauss(u, v, hRU, hRV, 0.18);
      dx += this.springHair.x * wHair * pin;
      dy += this.springHair.y * wHair * pin;

      out[i] = base[i] + dx;
      out[i + 1] = base[i + 1] + dy;
    }
    buf.update();

    // Update floating neon cyan-violet halo above chibi crown
    const bob = Math.sin(t * 2.8) * 4.0;
    this.haloSprite.position.set(
      SIZE * 0.50 + tiltAmt * 0.9 + this.smoothPX * 4.5 + this.springHair.x * 0.2,
      SIZE * 0.50 + (m.haloOffsetY ?? -134) + breathY + bob + this.smoothPY * 2.5
    );
    this.haloSprite.rotation = Math.sin(t * 1.7) * 0.035 + this.smoothPX * 0.06;
    this.haloSprite.alpha = 0.92 + 0.08 * Math.sin(t * 4.2);
  }
}
