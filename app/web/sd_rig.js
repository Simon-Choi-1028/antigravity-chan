/**
 * True Part-Split Multi-Joint SD Chibi Skeletal Rig (`SDChibiController` v2)
 *
 * Hierarchical PixiJS WebGL bone tree animating 7~8 independent separated PNG parts:
 *   root (180, 360)
 *    ├─ backHairMesh   (pendulum spring lag + directional screen-floor gravity drape)
 *    ├─ torsoSprite    (anchored dead-flush on y = 360; breathing & squash/stretch)
 *    ├─ armLBone       (shoulder-pivoted waving / gesturing / cheering / panic sleeve)
 *    ├─ neckBone       (continuous lively head tilt ±14°, nodding, cursor gaze turn)
 *    │   ├─ sideHairL  (temple-pivoted pendulum hair lock + directional gravity droop)
 *    │   ├─ sideHairR  (temple-pivoted pendulum hair lock + directional gravity droop)
 *    │   ├─ headMesh   (20x20 SimpleMesh: 2.5D parallax, eye-blink pinch, jaw lip-sync)
 *    │   └─ crownBone  (elastic spring boing on dragon horns / starburst flower / ahoge)
 *    ├─ armRBone       (shoulder-pivoted counter-sway / cheering / panic arm)
 *    └─ haloSprite     (ONLY for characters with modelSpec.haloUrl, e.g. Antigravity-chan!)
 */

const SIZE = 360;
const SEG = 18;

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

function makeGridMesh(texture, seg = SEG) {
  const PIXI = window.PIXI;
  const cols = seg + 1;
  const rows = seg + 1;
  const verts = new Float32Array(cols * rows * 2);
  const uvs = new Float32Array(cols * rows * 2);
  const indices = [];
  for (let r = 0; r < rows; r++) {
    const v = r / seg;
    for (let c = 0; c < cols; c++) {
      const u = c / seg;
      const i = (r * cols + c) * 2;
      verts[i] = u * SIZE;
      verts[i + 1] = v * SIZE;
      uvs[i] = u;
      uvs[i + 1] = v;
    }
  }
  for (let r = 0; r < seg; r++) {
    for (let c = 0; c < seg; c++) {
      const a = r * cols + c;
      const b = a + 1;
      const d = a + cols;
      const e = d + 1;
      indices.push(a, b, d, b, e, d);
    }
  }
  const mesh = new PIXI.SimpleMesh(texture, verts, uvs, new Uint16Array(indices));
  mesh._baseVerts = new Float32Array(verts);
  mesh._uvs = uvs;
  return mesh;
}

export class SDChibiController {
  constructor() {
    this.canvas = null;
    this.app = null;
    this.rigCache = new Map();
    this.activeRig = null;
    this.active = false;

    this.mood = "happy";
    this.poseOverride = null; // null | "wave" | "cheer" | "curious_tilt" | "panic"
    this.poseIdx = 0;
    this.poseOrder = ["wave", "cheer", "curious_tilt", "panic"];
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

    // Secondary physics springs
    this.hairLag = { rot: 0, vrot: 0, x: 0, vx: 0, y: 0, vy: 0 };
    this.crownLag = { rot: 0, vrot: 0 };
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
      if (!this.active || !this.activeRig) return;
      const dt = Math.min((this.app.ticker.elapsedMS || 16.67) / 1000, 0.05);
      this._step(dt);
    });
  }

  async _loadRig(dir, haloUrl) {
    const key = `${dir}|${haloUrl || ""}`;
    if (this.rigCache.has(key)) return this.rigCache.get(key);

    const PIXI = window.PIXI;
    const rigMeta = await fetch(`${dir}/rig.json`).then((r) => r.json());
    const scale = SIZE / (rigMeta.size || 720);
    const pv = (name, defX, defY) => {
      const p = rigMeta.pivots?.[name] || [defX, defY];
      return { x: p[0] * scale, y: p[1] * scale };
    };

    const [
      tBack, tTorso, tArmL, tArmR, tSideL, tSideR, tHead, tHeadPanic, tCrown, tHalo
    ] = await Promise.all([
      loadTex(`${dir}/parts/back_hair.png`),
      loadTex(`${dir}/parts/torso.png`),
      loadTex(`${dir}/parts/arm_l.png`),
      loadTex(`${dir}/parts/arm_r.png`),
      loadTex(`${dir}/parts/side_hair_l.png`),
      loadTex(`${dir}/parts/side_hair_r.png`),
      loadTex(`${dir}/parts/head_face.png`),
      loadTex(`${dir}/parts/head_panic.png`),
      loadTex(`${dir}/parts/crown_acc.png`),
      haloUrl ? loadTex(haloUrl).catch(() => null) : Promise.resolve(null),
    ]);

    const root = new PIXI.Container();
    root.position.set(SIZE / 2, SIZE); // Anchored dead-flush at bottom bezel y = 360!

    // 1. Back hair (behind torso & neck)
    const backHair = new PIXI.Sprite(tBack);
    backHair.width = SIZE; backHair.height = SIZE;
    const neckP = pv("neck", 360, 520);
    const backBone = new PIXI.Container();
    backBone.position.set(neckP.x - SIZE / 2, neckP.y - SIZE);
    backHair.position.set(-neckP.x, -neckP.y);
    backBone.addChild(backHair);
    root.addChild(backBone);

    // 2. Torso (fixed waist at y = 360)
    const torso = new PIXI.Sprite(tTorso);
    torso.width = SIZE; torso.height = SIZE;
    torso.position.set(-SIZE / 2, -SIZE);
    root.addChild(torso);

    // 3. Separated Arm R (viewer's right, behind/beside head)
    const shR = pv("shoulderR", 492, 588);
    const armRBone = new PIXI.Container();
    armRBone.position.set(shR.x - SIZE / 2, shR.y - SIZE);
    const armR = new PIXI.Sprite(tArmR);
    armR.width = SIZE; armR.height = SIZE;
    armR.position.set(-shR.x, -shR.y);
    armRBone.addChild(armR);
    root.addChild(armRBone);

    // 4. Hierarchical Neck/Head Bone -> sideHairL, sideHairR, headMesh, crownBone
    const neckBone = new PIXI.Container();
    neckBone.position.set(neckP.x - SIZE / 2, neckP.y - SIZE);

    const tL = pv("templeL", 196, 326);
    const sideLBone = new PIXI.Container();
    sideLBone.position.set(tL.x - neckP.x, tL.y - neckP.y);
    const sideL = new PIXI.Sprite(tSideL);
    sideL.width = SIZE; sideL.height = SIZE;
    sideL.position.set(-tL.x, -tL.y);
    sideLBone.addChild(sideL);

    const tR = pv("templeR", 524, 326);
    const sideRBone = new PIXI.Container();
    sideRBone.position.set(tR.x - neckP.x, tR.y - neckP.y);
    const sideR = new PIXI.Sprite(tSideR);
    sideR.width = SIZE; sideR.height = SIZE;
    sideR.position.set(-tR.x, -tR.y);
    sideRBone.addChild(sideR);

    const headMesh = makeGridMesh(tHead, SEG);
    headMesh.position.set(-neckP.x, -neckP.y);

    const crP = pv("crown", 360, 196);
    const crownBone = new PIXI.Container();
    crownBone.position.set(crP.x - neckP.x, crP.y - neckP.y);
    const crownSpr = new PIXI.Sprite(tCrown);
    crownSpr.width = SIZE; crownSpr.height = SIZE;
    crownSpr.position.set(-crP.x, -crP.y);
    crownBone.addChild(crownSpr);

    neckBone.addChild(sideLBone, sideRBone, headMesh, crownBone);
    root.addChild(neckBone);

    // 5. Separated Arm L (viewer's left — primary waving chibi arm drawn in front!)
    const shL = pv("shoulderL", 232, 588);
    const armLBone = new PIXI.Container();
    armLBone.position.set(shL.x - SIZE / 2, shL.y - SIZE);
    const armL = new PIXI.Sprite(tArmL);
    armL.width = SIZE; armL.height = SIZE;
    armL.position.set(-shL.x, -shL.y);
    armLBone.addChild(armL);
    root.addChild(armLBone);

    // 6. Optional floating halo (ONLY when modelSpec.haloUrl is provided!)
    let haloSpr = null;
    if (tHalo) {
      haloSpr = new PIXI.Sprite(tHalo);
      haloSpr.anchor.set(0.5, 0.5);
      haloSpr.width = 148;
      haloSpr.height = 36;
      haloSpr.position.set(0, -SIZE + 44);
      root.addChild(haloSpr);
    }

    const bundle = {
      root, backBone, torso, armLBone, armRBone, neckBone,
      sideLBone, sideRBone, headMesh, crownBone, haloSpr,
      tHead, tHeadPanic, rigMeta, neckBaseY: neckP.y - SIZE,
    };
    this.rigCache.set(key, bundle);
    return bundle;
  }

  async loadAndPlay(modelSpec, mood, motion, bubbleSide, anchor = "bottom") {
    this._ensureApp();
    const rig = await this._loadRig(
      modelSpec.assetsDir || "/models/antigravity-sd",
      modelSpec.haloUrl || null
    );
    if (this.activeRig && this.activeRig !== rig) {
      this.app.stage.removeChild(this.activeRig.root);
    }
    this.activeRig = rig;
    if (!rig.root.parent) this.app.stage.addChild(rig.root);

    this.mood = mood || "happy";
    this.bubbleSide = bubbleSide || "left";
    this.anchor = anchor || "bottom";
    this.poseOverride = null;
    this.clipTime = 0;
    this.bounceImpulse = 1.0;
    this.talkPhase = 0;
    this.hairLag = { rot: 0, vrot: 0, x: 0, vx: 0, y: 0, vy: 0 };
    this.crownLag = { rot: 0, vrot: 0 };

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
    return this.poseOverride;
  }

  stop() {
    this.active = false;
    this.talking = false;
    if (this.app) this.app.ticker.stop();
  }

  _step(dt) {
    const r = this.activeRig;
    if (!r) return;
    this.totalTime += dt;
    this.clipTime += dt;
    this.bounceImpulse = Math.max(0, this.bounceImpulse - dt * 1.7);
    const t = this.totalTime;

    this.smoothPX += (this.ptrX - this.smoothPX) * Math.min(1, dt * 8);
    this.smoothPY += (this.ptrY - this.smoothPY) * Math.min(1, dt * 8);

    const pose = this.poseOverride || (this.mood === "panic" ? "panic" : "wave");
    const isPanic = pose === "panic";

    // Swap normal vs panic separated head texture cleanly!
    r.headMesh.texture = isPanic ? r.tHeadPanic : r.tHead;

    // 1. Torso squash-stretch & lively SD bounce (anchored dead-flush on y = 360!)
    const squash = this.bounceImpulse > 0 ? Math.sin(this.clipTime * 15.0) * this.bounceImpulse * 0.05 : 0;
    const talkHop = this.talking ? Math.abs(Math.sin(t * 10.0)) * 0.024 : 0;
    const breathS = Math.sin(t * 2.6) * 0.015;
    r.root.scale.set(1.0 - squash * 0.65 - breathS * 0.5, 1.0 + squash + breathS + talkHop);

    // 2. Neck/Head rotation & bobbing (REAL visible skeletal head articulation!)
    let targetHeadRot = Math.sin(t * 1.9) * 0.09 + this.smoothPX * 0.14;
    let targetNeckY = r.neckBaseY + Math.sin(t * 2.6 - 0.3) * 3.5;
    if (pose === "curious_tilt") {
      targetHeadRot = Math.sin(t * 3.2) * 0.16 + 0.18;
    } else if (pose === "cheer") {
      targetHeadRot = Math.sin(t * 5.2) * 0.12;
      targetNeckY -= Math.abs(Math.sin(t * 5.2)) * 6.0;
    } else if (isPanic) {
      targetHeadRot = Math.sin(t * 24.0) * 0.08;
      r.root.position.x = SIZE / 2 + Math.sin(t * 30.0) * 2.8;
    } else {
      r.root.position.x = SIZE / 2;
    }
    if (this.talking) targetNeckY += Math.sin(t * 11.0) * 2.8;
    r.neckBone.rotation = targetHeadRot;
    r.neckBone.position.y = targetNeckY;

    // 3. Separated Arm L & Arm R shoulder articulation!
    if (pose === "cheer") {
      const p = Math.sin(t * 6.8);
      r.armLBone.rotation = 0.28 + p * 0.24;
      r.armRBone.rotation = -0.32 - p * 0.24;
    } else if (isPanic) {
      const sh = Math.sin(t * 26.0);
      r.armLBone.rotation = 0.18 + sh * 0.12;
      r.armRBone.rotation = -0.18 + sh * 0.12;
    } else if (pose === "curious_tilt") {
      r.armLBone.rotation = -0.12 + Math.sin(t * 2.2) * 0.10;
      r.armRBone.rotation = 0.08 + Math.sin(t * 2.2 - 0.4) * 0.08;
    } else {
      // Energetic waving right-side chibi arm (viewer's left!)
      const waveFreq = this.talking ? 5.8 : 4.2;
      r.armLBone.rotation = Math.sin(t * waveFreq) * 0.26 - 0.08;
      r.armRBone.rotation = Math.sin(t * 2.6 - 0.6) * 0.12;
    }

    // 4. Secondary pendulum physics on hair locks, back hair & crown ornament + directional gravity!
    let gravRot = 0;
    let gravX = 0;
    if (this.anchor === "left") { gravRot = -0.32; gravX = 14; }
    else if (this.anchor === "right") { gravRot = 0.32; gravX = -14; }
    else if (this.anchor === "top") { gravRot = 0; gravX = Math.sin(t * 1.8) * 12; }

    const targetHairRot = -targetHeadRot * 0.65 + gravRot + Math.sin(t * 2.2 - 0.5) * 0.05;
    this.hairLag.vrot += ((targetHairRot - this.hairLag.rot) * 32 - this.hairLag.vrot * 5.2) * dt;
    this.hairLag.rot = clamp(this.hairLag.rot + this.hairLag.vrot * dt, -0.55, 0.55);
    this.hairLag.vx += ((gravX - this.hairLag.x) * 28 - this.hairLag.vx * 5.0) * dt;
    this.hairLag.x = clamp(this.hairLag.x + this.hairLag.vx * dt, -22, 22);

    r.sideLBone.rotation = this.hairLag.rot;
    r.sideRBone.rotation = this.hairLag.rot * 0.92;
    r.backBone.rotation = targetHeadRot * 0.35 + this.hairLag.rot * 0.72;
    r.backBone.position.x = r.neckBone.position.x + this.hairLag.x * 0.45;
    r.backBone.position.y = r.neckBaseY + (r.neckBone.position.y - r.neckBaseY) * 0.75;

    const targetCrownRot = -targetHeadRot * 0.55 + Math.sin(t * 3.1 - 0.8) * 0.08;
    this.crownLag.vrot += ((targetCrownRot - this.crownLag.rot) * 44 - this.crownLag.vrot * 5.4) * dt;
    this.crownLag.rot = clamp(this.crownLag.rot + this.crownLag.vrot * dt, -0.35, 0.35);
    r.crownBone.rotation = this.crownLag.rot;

    // 5. Head mesh interior facial micro-animation (eye blink pinch + lip-sync mouth + 2.5D gaze parallax)
    this.blinkTimer -= dt;
    if (this.blinkTimer <= 0) {
      this.blinkPhase = 0.14;
      this.blinkTimer = 2.5 + Math.random() * 2.5;
    } else if (this.blinkPhase > 0) {
      this.blinkPhase = Math.max(0, this.blinkPhase - dt);
    }
    const blinkAmt = this.blinkPhase > 0 ? Math.sin((this.blinkPhase / 0.14) * Math.PI) : 0;
    if (this.talking) this.talkPhase += dt * 15.0;
    const mouthOpen = this.talking ? Math.max(0, Math.sin(this.talkPhase)) * 5.0 : 0;

    const fm = r.rigMeta.face || { eyeL: [0.40, 0.50], eyeR: [0.60, 0.50], mouth: [0.50, 0.61], center: [0.50, 0.50] };
    const buf = r.headMesh.geometry.getBuffer("aVertexPosition");
    const out = buf.data;
    const base = r.headMesh._baseVerts;
    const uvs = r.headMesh._uvs;
    for (let i = 0; i < uvs.length; i += 2) {
      const u = uvs[i], v = uvs[i + 1];
      let dx = this.smoothPX * 6.0 * gauss(u, v, fm.center[0], fm.center[1], 0.18);
      let dy = this.smoothPY * 3.8 * gauss(u, v, fm.center[0], fm.center[1], 0.18);
      if (blinkAmt > 0.01 && !isPanic) {
        dy += (gauss(u, v, fm.eyeL[0], fm.eyeL[1] - 0.015, 0.045) + gauss(u, v, fm.eyeR[0], fm.eyeR[1] - 0.015, 0.045)) * blinkAmt * 11.0;
      }
      if (mouthOpen > 0.1) {
        dy += gauss(u, v, fm.mouth[0], fm.mouth[1] + 0.02, 0.055) * mouthOpen;
      }
      out[i] = base[i] + dx;
      out[i + 1] = base[i + 1] + dy;
    }
    buf.update();

    // 6. Optional floating halo (Antigravity-chan SD only!)
    if (r.haloSpr) {
      r.haloSpr.position.set(
        r.neckBone.position.x * 0.5 + targetHeadRot * 72 + this.smoothPX * 4.0,
        -SIZE + 44 + Math.sin(t * 2.9) * 3.5 + (r.neckBone.position.y - r.neckBaseY)
      );
      r.haloSpr.rotation = targetHeadRot * 0.65;
    }
  }
}
