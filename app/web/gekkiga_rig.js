/**
 * Authentic Pure B&W Gekkiga / Seinen Manga Ink Controller (`GekkigaMeshController`)
 *
 * Uses PixiJS WebGL `PIXI.SimpleMesh` (36x36 vertex grid) over crisp pure black-and-white
 * sumi-ink & G-pen crosshatched portraits (`models/antigravity-gekkiga/{normal,panic,halo}.png`):
 * - Bottom waist vertices (v >= 0.94) pinned strictly at y = 360 (0px dead-flush bezel cut!)
 * - 2.5D cranial/nose-bridge parallax following cursor gaze
 * - Mesh-pinch eye blinking on the actual G-pen inked eyes
 * - Lip-sync lower-jaw deformation synced to speech bubble typing
 * - Directional spring-damper hair & collar physics for sideways/upside-down edge peeks
 * - Calligraphic sumi-brush halo tracking head tilt + subtle menacing `ゴゴゴ` ink glyphs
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

export class GekkigaMeshController {
  constructor() {
    this.canvas = null;
    this.app = null;
    this.textures = {};
    this.meta = null;
    this.mesh = null;
    this.baseVerts = null;
    this.uvs = null;
    this.haloSprite = null;
    this.auraText = null;

    this.active = false;
    this.assetsDir = "/models/antigravity-gekkiga";
    this.mood = "explain";
    this.poseOverride = null; // null | "heroic" | "menacing" | "shock"
    this.poseIdx = 0;
    this.poseOrder = ["heroic", "menacing", "shock"];
    this.anchor = "bottom";
    this.bubbleSide = "left";

    this.totalTime = 0;
    this.clipTime = 0;
    this.talking = false;
    this.talkPhase = 0;
    this.ptrX = 0;
    this.ptrY = 0;
    this.smoothPX = 0;
    this.smoothPY = 0;
    this.petLevel = 0;
    this.petDir = 0;

    this.blinkTimer = 2.8;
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
    this.app.ticker.add((delta) => {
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

  async _ensureAssets(dir) {
    if (this.textures.normal && this.assetsDir === dir) return;
    this.assetsDir = dir;
    const [normal, panic, halo, metaRes] = await Promise.all([
      loadTex(`${dir}/normal.png`),
      loadTex(`${dir}/panic.png`),
      loadTex(`${dir}/halo.png`),
      fetch(`${dir}/meta.json`).then((r) => r.json()).catch(() => ({})),
    ]);
    this.textures = { normal, panic, halo };
    this.meta = metaRes;
  }

  async preload(modelSpec) {
    this._ensureApp();
    await this._ensureAssets(modelSpec.assetsDir || "/models/antigravity-gekkiga");
    if (this.active) return;
    try {
      const texBind = this.app.renderer?.texture;
      if (texBind && typeof texBind.bind === "function") {
        for (const key of ["normal", "panic", "halo"]) {
          if (this.textures[key]) texBind.bind(this.textures[key].baseTexture);
        }
      }
      if (!this.mesh) {
        this.mesh = this._buildGridMesh(this.textures.normal);
        this.mesh.alpha = 0;
        this.app.stage.addChild(this.mesh);
        this.app.renderer.render(this.app.stage);
        this.mesh.alpha = 1;
        this.app.stage.removeChild(this.mesh);
      }
      this.app.ticker.stop();
    } catch {}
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
    if (this.poseOverride === "shock") return "panic";
    if (this.poseOverride === "heroic" || this.poseOverride === "menacing") return "normal";
    return this.mood === "panic" ? "panic" : "normal";
  }

  _ensureAuraSprites() {
    const PIXI = window.PIXI;
    if (!this.haloSprite) {
      this.haloSprite = new PIXI.Sprite(this.textures.halo);
      this.haloSprite.anchor.set(0.5, 0.5);
      this.haloSprite.width = 160;
      this.haloSprite.height = 48;
      this.app.stage.addChild(this.haloSprite);
    }
    if (!this.auraText) {
      const style = new PIXI.TextStyle({
        fontFamily: '"Yu Gothic", "Malgun Gothic", serif',
        fontSize: 28,
        fontWeight: "900",
        fill: "#090a0f",
        stroke: "#fcfcfa",
        strokeThickness: 5,
        dropShadow: false,
      });
      this.auraText = new PIXI.Text("ゴ", style);
      this.auraText.anchor.set(0.5, 0.5);
      this.app.stage.addChild(this.auraText);
    }
  }

  async loadAndPlay(modelSpec, mood, motion, bubbleSide, anchor = "bottom") {
    this._ensureApp();
    await this._ensureAssets(modelSpec.assetsDir || "/models/antigravity-gekkiga");

    this.mood = mood || "explain";
    this.bubbleSide = bubbleSide || "left";
    this.anchor = anchor || "bottom";
    this.poseOverride = null;
    this.clipTime = 0;
    this.talkPhase = 0;

    const g = this._gravityVec();
    this.springHair = { x: g.x * 16, y: g.y * 5, vx: 0, vy: -12 };

    const key = this._currentKey();
    if (!this.mesh) {
      this.mesh = this._buildGridMesh(this.textures[key]);
    } else {
      this.mesh.texture = this.textures[key];
    }
    this.mesh.alpha = 1;
    this.mesh.visible = true;
    if (!this.mesh.parent) {
      this.app.stage.addChild(this.mesh);
    }
    this._ensureAuraSprites();
    if (!this.haloSprite.parent) this.app.stage.addChild(this.haloSprite);
    if (!this.auraText.parent) this.app.stage.addChild(this.auraText);
    // Keep halo behind or cleanly above head; aura glyph floating beside shoulder
    this.app.stage.setChildIndex(this.haloSprite, 0);
    this.app.stage.setChildIndex(this.mesh, 1);
    this.app.stage.setChildIndex(this.auraText, 2);

    this.active = true;
    this.app.ticker.start();
    this._step(0.016);
    this.app.renderer.render(this.app.stage);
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
    const t = this.totalTime;

    this.smoothPX += (this.ptrX - this.smoothPX) * Math.min(1, dt * 7);
    this.smoothPY += (this.ptrY - this.smoothPY) * Math.min(1, dt * 7);

    // Directional spring physics for outer hair strands & collar
    const g = this._gravityVec();
    const tgtX = g.x * 18.0 + Math.sin(t * 1.4) * 3.0;
    const tgtY = (this.anchor === "top" ? -18.0 : 4.0) + Math.cos(t * 1.8) * 1.5;
    this.springHair.vx += ((tgtX - this.springHair.x) * 34 - this.springHair.vx * 5.8) * dt;
    this.springHair.vy += ((tgtY - this.springHair.y) * 34 - this.springHair.vy * 5.8) * dt;
    this.springHair.x = clamp(this.springHair.x + this.springHair.vx * dt, -26, 26);
    this.springHair.y = clamp(this.springHair.y + this.springHair.vy * dt, -22, 18);

    // Natural eye blink
    this.blinkTimer -= dt;
    if (this.blinkTimer <= 0) {
      this.blinkPhase = 0.13;
      this.blinkTimer = 3.0 + Math.random() * 2.5;
    } else if (this.blinkPhase > 0) {
      this.blinkPhase = Math.max(0, this.blinkPhase - dt);
    }
    const blinkAmt = this.blinkPhase > 0 ? Math.sin((this.blinkPhase / 0.13) * Math.PI) : 0;

    // Lip sync jaw open
    if (this.talking) this.talkPhase += dt * 15.0;
    const mouthOpen = this.talking ? Math.max(0, Math.sin(this.talkPhase)) * 5.5 : 0;

    const key = this._currentKey();
    const m = (this.meta && this.meta[key]) || {
      faceCenter: [0.5, 0.34],
      eyeL: [0.46, 0.33],
      eyeR: [0.55, 0.33],
      mouth: [0.51, 0.42],
      hairL: [0.30, 0.36],
      hairR: [0.68, 0.36],
      haloOffsetY: -132,
    };

    const buf = this.mesh.geometry.getBuffer("aVertexPosition");
    const out = buf.data;
    const base = this.baseVerts;
    const uvs = this.uvs;

    const isShock = key === "panic";
    const isPet = this.petLevel > 0.18;
    const shockShakeX = isShock ? Math.sin(t * 28.0) * 2.2 : (isPet ? Math.sin(t * 18.0) * 1.2 * this.petLevel : 0);
    const breathY = Math.sin(t * 2.1) * 2.6;
    const swayX = Math.sin(t * 1.15) * 2.4;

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

      let dx = shockShakeX * pin;
      let dy = 0;

      // Subtle breathing expansion
      dy += breathY * Math.pow(1 - v, 0.85) * pin;
      dx += swayX * Math.pow(1 - v, 1.3) * pin;

      // 2.5D cranial parallax following cursor
      const wFaceInner = gauss(u, v, fcU, fcV, 0.17);
      const wFaceOuter = gauss(u, v, fcU, fcV, 0.33);
      dx += (this.smoothPX * 7.5 * wFaceInner + this.smoothPX * 3.0 * wFaceOuter) * pin;
      dy += (this.smoothPY * 4.5 * wFaceInner + this.smoothPY * 1.8 * wFaceOuter) * pin;

      // Mesh-pinch eyelid blink
      if (blinkAmt > 0.01 && !isShock) {
        const gEL = gauss(u, v, eLU, eLV - 0.012, 0.032);
        const gER = gauss(u, v, eRU, eRV - 0.012, 0.032);
        dy += (gEL + gER) * blinkAmt * 8.5 * pin;
      }

      // Lip-sync jaw lowering
      if (mouthOpen > 0.1) {
        const gM = gauss(u, v, mU, mV + 0.025, 0.055);
        dy += gM * mouthOpen * pin;
      }

      // Directional gravity physics on outer hair locks
      const wHair = gauss(u, v, hLU, hLV, 0.16) + gauss(u, v, hRU, hRV, 0.16);
      dx += this.springHair.x * wHair * pin;
      dy += this.springHair.y * wHair * pin;

      out[i] = base[i] + dx;
      out[i + 1] = base[i + 1] + dy;
    }
    buf.update();

    // Update sumi-brush halo above crown tracking head parallax & gravity
    const bob = Math.sin(t * 2.4) * 3.5;
    this.haloSprite.position.set(
      SIZE * 0.50 + swayX + this.smoothPX * 4.0 + this.springHair.x * 0.18,
      SIZE * 0.50 + (m.haloOffsetY ?? -132) + breathY + bob + this.smoothPY * 2.5
    );
    this.haloSprite.rotation = -0.05 + this.smoothPX * 0.06 + Math.sin(t * 1.5) * 0.025;

    // Dramatic menacing `ゴ` katakana glyph pulsing beside shoulder (tsundere `ッ…!` when petted!)
    const showAura = isPet || isShock || this.poseOverride === "menacing" || this.mood === "explain";
    this.auraText.visible = showAura;
    if (showAura) {
      const sideSign = this.bubbleSide === "left" ? 1 : -1;
      const pulse = Math.sin(t * (isShock ? 12.0 : 4.2));
      this.auraText.text = isPet ? "ッ…!" : (isShock ? "ドッ" : "ゴ");
      this.auraText.position.set(
        SIZE * 0.50 + sideSign * 118 + Math.sin(t * 6.0) * 1.8,
        SIZE * 0.25 + Math.cos(t * 4.8) * 2.8
      );
      this.auraText.rotation = sideSign * -0.14 + pulse * 0.05;
      this.auraText.scale.set(0.95 + pulse * 0.08);
    }
  }
}
