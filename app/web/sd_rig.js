/**
 * Multi-Joint Full-Body + Walking + Ledge-Gripping Desktop Pet Rig (`SDChibiController` v3)
 *
 * Hierarchical PixiJS WebGL bone tree animating 10~18 separated PNG parts:
 *   stageWrap
 *    ├─ bodyClipWrap (masked by `ledgeMask` ONLY while peeking over taskbar/window/bezel!)
 *    │   └─ root (180, 540)
 *    │       ├─ tailBone        (optional dragon/fox tail behind legs)
 *    │       ├─ hagoromoBone    (optional celestial ribbon behind torso)
 *    │       ├─ backBone        (pendulum back hair)
 *    │       ├─ legLBone        (hip-pivoted left walking leg tucked behind skirt hem!)
 *    │       ├─ legRBone        (hip-pivoted right walking leg tucked behind skirt hem!)
 *    │       ├─ torso           (chest + waist + opaque skirt/apron hem)
 *    │       ├─ armRBone -> forearmRBone
 *    │       ├─ neckBone -> (headStack [eyeWhites, irisL, irisR, headMesh, mouthClosed, mouthOpen, headBlink, headSmile], sideLBone, sideRBone, crownBone)
 *    │       ├─ armLBone -> forearmLBone
 *    │       └─ haloSpr         (own extracted prism halo OR optional modelSpec.haloUrl)
 *    └─ gripHandsSpr          (OUTSIDE `bodyClipWrap` so rounded fingers hang 8~10px past `ledgeMask`!)
 *
 * Native 5 Desktop Pet States (ZERO CSS negative-margin clipping):
 *   1. `taskbar_eye_peek` / `window_top_peek`  (eye-level grip-peek over taskbar / open app window top!)
 *   2. `taskbar_bust_lean`                     (climbs from eye_peek -> waist/chest leaning on hands!)
 *   3. `edge_peek_right` / `edge_peek_left`    (PixiJS ±90° side-bezel grip-peek!)
 *   4. `edge_hang_top`                         (PixiJS 180° upside-down top-bezel grip-peek!)
 *   5. `taskbar_walk` / `"none"`               (100% uncut full-body with alternating leg-stride walk!)
 */

import { OneEuroFilter } from "/facial_filter.js";

const SIZE = 360;
const FULL_H = 540;
const SEG = 18;
const HAIR_SEG = 10;
const LEDGE_MARGIN = 10; // 10px canvas overhang so curled fingertips drape OVER the edge!

function clamp(v, lo, hi) {
  return v < lo ? lo : v > hi ? hi : v;
}

function softClamp(v, limit) {
  const lim = Math.max(limit, 1e-6);
  return lim * Math.tanh(v / lim);
}

function cubicOut(t) {
  const k = clamp(t, 0, 1);
  return 1 - Math.pow(1 - k, 3);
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

function makeGridMesh(texture, w = SIZE, h = SIZE, seg = SEG, subBox = null) {
  const PIXI = window.PIXI;
  const cols = seg + 1;
  const rows = seg + 1;
  const verts = new Float32Array(cols * rows * 2);
  const uvs = new Float32Array(cols * rows * 2);
  const indices = [];
  const x0 = subBox ? subBox[0] : 0;
  const y0 = subBox ? subBox[1] : 0;
  const x1 = subBox ? subBox[2] : w;
  const y1 = subBox ? subBox[3] : h;
  const bw = x1 - x0;
  const bh = y1 - y0;
  for (let r = 0; r < rows; r++) {
    const v = r / seg;
    for (let c = 0; c < cols; c++) {
      const u = c / seg;
      const i = (r * cols + c) * 2;
      verts[i] = x0 + u * bw;
      verts[i + 1] = y0 + v * bh;
      uvs[i] = (x0 + u * bw) / w;
      uvs[i + 1] = (y0 + v * bh) / h;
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

/**
 * Curves a hair SimpleMesh quadratically below its root pivotY so strands whip
 * and arc smoothly instead of swinging like rigid cardboard cutouts (Ch 4).
 */
function deformHairRibbon(mesh, pivotY, renderH, bendX, wavePhase, waveAmp) {
  if (!mesh || !mesh._baseVerts) return;
  const buf = mesh.geometry.getBuffer("aVertexPosition");
  const out = buf.data;
  const base = mesh._baseVerts;
  const span = Math.max(renderH - pivotY, 40);
  for (let i = 0; i < base.length; i += 2) {
    const bx = base[i];
    const by = base[i + 1];
    const t = clamp((by - pivotY) / span, 0, 1);
    const curve = t * t;
    const wave = Math.sin(wavePhase - t * 2.4) * waveAmp * curve;
    const dx = bendX * curve + wave;
    out[i] = bx + dx;
    out[i + 1] = by - Math.abs(dx) * 0.08 * t;
  }
  buf.update();
}

export class SDChibiController {
  constructor() {
    this.canvas = null;
    this.app = null;
    this.stageWrap = null;
    this.bodyClipWrap = null;
    this.ledgeMask = null;
    this.rigCache = new Map();
    this.activeRig = null;
    this.active = false;
    this.viewH = FULL_H;
    this.framingMode = "full";

    this.mood = "happy";
    this.motion = "taskbar_walk";
    this.peekMode = "none"; // "none" | "eye" | "bust" | "side_right" | "side_left" | "top"
    this.peekSinkY = 0;
    this.peekTargetSinkY = 0;
    this.peekClimbT = 0;
    this.poseOverride = null;
    this.poseIdx = 0;
    this.poseOrder = ["wave", "cheer", "curious_tilt", "panic"];
    this.anchor = "bottom";
    this.bubbleSide = "left";

    this.walking = false;
    this.walkDir = 1;
    this.walkPhase = 0;
    this.isDragging = false;
    this.dragVX = 0;
    this.smoothDragVX = 0;

    this.totalTime = 0;
    this.clipTime = 0;
    this.bounceImpulse = 0;
    this.talking = false;
    this.talkPhase = 0;
    this.viseme = "sil";
    this.visemeTargetOpen = 0;
    this.visemeTargetWidth = 0.5;
    this.visemeOpen = 0;
    this.visemeWidth = 0.5;

    this.ptrX = 0;
    this.ptrY = 0;
    this.smoothPX = 0;
    this.smoothPY = 0;
    this._gazeXFilter = new OneEuroFilter({ minCutoff: 2.2, beta: 0.35, dCutoff: 1.0 });
    this._gazeYFilter = new OneEuroFilter({ minCutoff: 2.2, beta: 0.35, dCutoff: 1.0 });
    this.petLevel = 0;
    this.petDir = 0;
    this._lastHeadZDeg = 0;

    this.blinkTimer = 2.4;
    this.blinkPhase = 0;

    this.hairLag = { rot: 0, vrot: 0, x: 0, vx: 0, y: 0, vy: 0 };
    this.crownLag = { rot: 0, vrot: 0 };
  }

  attach(canvasEl) {
    this.canvas = canvasEl;
  }

  _ensureApp(viewH = FULL_H) {
    const PIXI = window.PIXI;
    const targetRes = Math.min(window.devicePixelRatio || 1, 2);
    if (!this.app) {
      this.app = new PIXI.Application({
        view: this.canvas,
        width: SIZE,
        height: viewH,
        backgroundAlpha: 0,
        antialias: true,
        autoDensity: true,
        resolution: targetRes,
        preserveDrawingBuffer: true,
      });
      this.app.ticker.maxFPS = 120;
      this.viewH = viewH;

      this.stageWrap = new PIXI.Container();
      this.bodyClipWrap = new PIXI.Container();
      this.ledgeMask = new PIXI.Graphics();
      this.stageWrap.addChild(this.bodyClipWrap);
      this.stageWrap.addChild(this.ledgeMask);
      this.app.stage.addChild(this.stageWrap);

      this.app.ticker.add(() => {
        if (!this.active || !this.activeRig) return;
        const dt = Math.min((this.app.ticker.elapsedMS || 8.33) / 1000, 0.05);
        this._step(dt);
      });
    } else if (this.viewH !== viewH || Math.abs((this.app.renderer.resolution || 1) - targetRes) > 0.01) {
      this.viewH = viewH;
      this.app.renderer.resolution = targetRes;
      this.app.renderer.resize(SIZE, viewH);
    }
  }

  async _loadRig(dir, haloUrl) {
    const key = `${dir}|${haloUrl || ""}`;
    if (this.rigCache.has(key)) return this.rigCache.get(key);

    const PIXI = window.PIXI;
    const rigMeta = await fetch(`${dir}/rig.json`).then((r) => r.json());
    const metaW = rigMeta.width || 720;
    const metaH = rigMeta.height || 1080;
    const renderW = SIZE;
    const renderH = rigMeta.fullBody ? Math.round(SIZE * (metaH / metaW)) : SIZE;
    const scale = renderW / metaW;
    const pv = (name, defX, defY) => {
      const p = rigMeta.pivots?.[name] || [defX, defY];
      return { x: p[0] * scale, y: p[1] * scale };
    };

    const opt = (cond, url) => (cond ? loadTex(url).catch(() => null) : Promise.resolve(null));
    const [
      tBack, tTorso, tArmL, tArmR, tForeL, tForeR, tLegL, tLegR,
      tSideL, tSideR, tHead, tHeadPanic, tCrown, tHalo, tOwnHalo,
      tTail, tHagoromo, tEyeWhites, tIrisL, tIrisR, tHeadBlink,
      tHeadSmile, tMouthClosed, tMouthOpen, tGripHands,
    ] = await Promise.all([
      loadTex(`${dir}/parts/back_hair.png`),
      loadTex(`${dir}/parts/torso.png`),
      loadTex(`${dir}/parts/arm_l.png`),
      loadTex(`${dir}/parts/arm_r.png`),
      opt(rigMeta.hasForearms, `${dir}/parts/forearm_l.png`),
      opt(rigMeta.hasForearms, `${dir}/parts/forearm_r.png`),
      opt(rigMeta.hasLegs, `${dir}/parts/leg_l.png`),
      opt(rigMeta.hasLegs, `${dir}/parts/leg_r.png`),
      loadTex(`${dir}/parts/side_hair_l.png`),
      loadTex(`${dir}/parts/side_hair_r.png`),
      loadTex(`${dir}/parts/head_face.png`),
      loadTex(`${dir}/parts/head_panic.png`),
      loadTex(`${dir}/parts/crown_acc.png`),
      opt(Boolean(haloUrl), haloUrl),
      opt(rigMeta.hasOwnHalo, `${dir}/parts/halo_own.png`),
      opt(rigMeta.hasTail, `${dir}/parts/tail.png`),
      opt(rigMeta.hasHagoromo, `${dir}/parts/hagoromo.png`),
      opt(rigMeta.hasLayeredEyes, `${dir}/parts/eye_whites.png`),
      opt(rigMeta.hasLayeredEyes, `${dir}/parts/iris_l.png`),
      opt(rigMeta.hasLayeredEyes, `${dir}/parts/iris_r.png`),
      opt(rigMeta.hasLayeredEyes, `${dir}/parts/head_blink.png`),
      opt(rigMeta.hasLayeredEyes, `${dir}/parts/head_smile.png`),
      opt(rigMeta.hasLayeredEyes, `${dir}/parts/mouth_closed.png`),
      opt(rigMeta.hasMouthOpen, `${dir}/parts/mouth_open.png`),
      opt(rigMeta.hasGripHands, `${dir}/parts/grip_hands.png`),
    ]);

    const root = new PIXI.Container();
    root.position.set(renderW / 2, renderH);

    // 0a. Optional tail (behind legs & torso!)
    let tailBone = null;
    if (tTail) {
      const tailP = pv("tail", metaW * 0.52, metaH * 0.56);
      tailBone = new PIXI.Container();
      tailBone.position.set(tailP.x - renderW / 2, tailP.y - renderH);
      const tailSpr = new PIXI.Sprite(tTail);
      tailSpr.width = renderW; tailSpr.height = renderH;
      tailSpr.position.set(-tailP.x, -tailP.y);
      tailBone.addChild(tailSpr);
      root.addChild(tailBone);
    }

    // 0b. Optional celestial hagoromo ribbon
    let hagoromoBone = null;
    let hagoromoBaseY = 0;
    if (tHagoromo) {
      const hgP = pv("hagoromo", metaW * 0.50, metaH * 0.30);
      hagoromoBone = new PIXI.Container();
      hagoromoBaseY = hgP.y - renderH;
      hagoromoBone.position.set(hgP.x - renderW / 2, hagoromoBaseY);
      const hgSpr = new PIXI.Sprite(tHagoromo);
      hgSpr.width = renderW; hgSpr.height = renderH;
      hgSpr.position.set(-hgP.x, -hgP.y);
      hagoromoBone.addChild(hgSpr);
      root.addChild(hagoromoBone);
    }

    // 1. Back hair (deformable curved SimpleMesh ribbon anchored at neck root)
    const neckP = pv("neck", metaW * 0.5, metaH * 0.25);
    const backHair = makeGridMesh(tBack, renderW, renderH, HAIR_SEG);
    const backBone = new PIXI.Container();
    backBone.position.set(neckP.x - renderW / 2, neckP.y - renderH);
    backHair.position.set(-neckP.x, -neckP.y);
    backBone.addChild(backHair);
    root.addChild(backBone);

    // 1b. Walking LEGS (hip-pivoted behind opaque skirt/apron hem!)
    let legLBone = null, legRBone = null;
    let hipLBaseY = 0, hipRBaseY = 0;
    if (tLegL && tLegR) {
      const hipLP = pv("hipL", metaW * 0.44, metaH * 0.56);
      legLBone = new PIXI.Container();
      hipLBaseY = hipLP.y - renderH;
      legLBone.position.set(hipLP.x - renderW / 2, hipLBaseY);
      const legLSpr = new PIXI.Sprite(tLegL);
      legLSpr.width = renderW; legLSpr.height = renderH;
      legLSpr.position.set(-hipLP.x, -hipLP.y);
      legLBone.addChild(legLSpr);
      root.addChild(legLBone);

      const hipRP = pv("hipR", metaW * 0.56, metaH * 0.56);
      legRBone = new PIXI.Container();
      hipRBaseY = hipRP.y - renderH;
      legRBone.position.set(hipRP.x - renderW / 2, hipRBaseY);
      const legRSpr = new PIXI.Sprite(tLegR);
      legRSpr.width = renderW; legRSpr.height = renderH;
      legRSpr.position.set(-hipRP.x, -hipRP.y);
      legRBone.addChild(legRSpr);
      root.addChild(legRBone);
    }

    // 2. Torso + opaque skirt/apron hem
    const torso = new PIXI.Sprite(tTorso);
    torso.width = renderW; torso.height = renderH;
    torso.position.set(-renderW / 2, -renderH);
    root.addChild(torso);

    // 3. Arm R (2-joint)
    const shR = pv("shoulderR", metaW * 0.60, metaH * 0.28);
    const armRBone = new PIXI.Container();
    armRBone.position.set(shR.x - renderW / 2, shR.y - renderH);
    const armR = new PIXI.Sprite(tArmR);
    armR.width = renderW; armR.height = renderH;
    armR.position.set(-shR.x, -shR.y);
    armRBone.addChild(armR);
    let forearmRBone = null;
    if (tForeR) {
      const elR = pv("elbowR", metaW * 0.65, metaH * 0.38);
      forearmRBone = new PIXI.Container();
      forearmRBone.position.set(elR.x - shR.x, elR.y - shR.y);
      const foreR = new PIXI.Sprite(tForeR);
      foreR.width = renderW; foreR.height = renderH;
      foreR.position.set(-elR.x, -elR.y);
      forearmRBone.addChild(foreR);
      armRBone.addChild(forearmRBone);
    }
    root.addChild(armRBone);

    // 4. Neck/Head stack
    const neckBone = new PIXI.Container();
    const neckBoneBaseX = neckP.x - renderW / 2;
    neckBone.position.set(neckBoneBaseX, neckP.y - renderH);

    const tL = pv("templeL", metaW * 0.39, metaH * 0.17);
    const sideLBaseX = tL.x - neckP.x;
    const sideLBaseY = tL.y - neckP.y;
    const sideLBone = new PIXI.Container();
    sideLBone.position.set(sideLBaseX, sideLBaseY);
    const sideL = makeGridMesh(tSideL, renderW, renderH, HAIR_SEG);
    sideL.position.set(-tL.x, -tL.y);
    sideLBone.addChild(sideL);

    const tR = pv("templeR", metaW * 0.61, metaH * 0.17);
    const sideRBaseX = tR.x - neckP.x;
    const sideRBaseY = tR.y - neckP.y;
    const sideRBone = new PIXI.Container();
    sideRBone.position.set(sideRBaseX, sideRBaseY);
    const sideR = makeGridMesh(tSideR, renderW, renderH, HAIR_SEG);
    sideR.position.set(-tR.x, -tR.y);
    sideRBone.addChild(sideR);

    const subBox = Array.isArray(rigMeta.headBox) && rigMeta.headBox.length === 4
      ? rigMeta.headBox.map((v) => v * scale)
      : null;
    const headMesh = makeGridMesh(tHead, renderW, renderH, SEG, subBox);
    headMesh.position.set(-neckP.x, -neckP.y);

    const fmInit = rigMeta.face || { eyeL: [0.46, 0.18], eyeR: [0.54, 0.18], mouth: [0.50, 0.21], center: [0.50, 0.18] };
    const mouthPx = (fmInit.mouth?.[0] ?? 0.50) * renderW;
    const mouthPy = (fmInit.mouth?.[1] ?? 0.21) * renderH;

    let eyeWhitesSpr = null, irisLSpr = null, irisRSpr = null;
    let headBlinkSpr = null, headSmileSpr = null, mouthClosedSpr = null, mouthOpenSpr = null, mouthOpenPivot = null;
    const headStack = new PIXI.Container();
    if (rigMeta.hasLayeredEyes && tEyeWhites && tIrisL && tIrisR) {
      eyeWhitesSpr = new PIXI.Sprite(tEyeWhites);
      eyeWhitesSpr.width = renderW; eyeWhitesSpr.height = renderH;
      eyeWhitesSpr.position.set(-neckP.x, -neckP.y);

      irisLSpr = new PIXI.Sprite(tIrisL);
      irisLSpr.width = renderW; irisLSpr.height = renderH;
      irisLSpr.position.set(-neckP.x, -neckP.y);

      irisRSpr = new PIXI.Sprite(tIrisR);
      irisRSpr.width = renderW; irisRSpr.height = renderH;
      irisRSpr.position.set(-neckP.x, -neckP.y);

      headStack.addChild(eyeWhitesSpr, irisLSpr, irisRSpr, headMesh);

      if (tMouthClosed) {
        mouthClosedSpr = new PIXI.Sprite(tMouthClosed);
        mouthClosedSpr.width = renderW; mouthClosedSpr.height = renderH;
        mouthClosedSpr.position.set(-neckP.x, -neckP.y);
        headStack.addChild(mouthClosedSpr);
      }
      if (tMouthOpen) {
        mouthOpenPivot = new PIXI.Container();
        mouthOpenPivot.position.set(mouthPx - neckP.x, mouthPy - neckP.y);
        mouthOpenSpr = new PIXI.Sprite(tMouthOpen);
        mouthOpenSpr.width = renderW; mouthOpenSpr.height = renderH;
        mouthOpenSpr.position.set(-mouthPx, -mouthPy);
        mouthOpenSpr.alpha = 0;
        mouthOpenSpr.visible = false;
        mouthOpenPivot.addChild(mouthOpenSpr);
        headStack.addChild(mouthOpenPivot);
      }
      if (tHeadBlink) {
        headBlinkSpr = new PIXI.Sprite(tHeadBlink);
        headBlinkSpr.width = renderW; headBlinkSpr.height = renderH;
        headBlinkSpr.position.set(-neckP.x, -neckP.y);
        headBlinkSpr.alpha = 0;
        headStack.addChild(headBlinkSpr);
      }
      if (tHeadSmile) {
        headSmileSpr = new PIXI.Sprite(tHeadSmile);
        headSmileSpr.width = renderW; headSmileSpr.height = renderH;
        headSmileSpr.position.set(-neckP.x, -neckP.y);
        headSmileSpr.alpha = 0;
        headStack.addChild(headSmileSpr);
      }
    } else {
      headStack.addChild(headMesh);
    }

    const crP = pv("crown", metaW * 0.50, metaH * 0.12);
    const crownBaseX = crP.x - neckP.x;
    const crownBaseY = crP.y - neckP.y;
    const crownBone = new PIXI.Container();
    crownBone.position.set(crownBaseX, crownBaseY);
    const crownSpr = new PIXI.Sprite(tCrown);
    crownSpr.width = renderW; crownSpr.height = renderH;
    crownSpr.position.set(-crP.x, -crP.y);
    crownBone.addChild(crownSpr);

    neckBone.addChild(headStack, sideLBone, sideRBone, crownBone);
    root.addChild(neckBone);

    // 5. Arm L (2-joint)
    const shL = pv("shoulderL", metaW * 0.40, metaH * 0.28);
    const armLBone = new PIXI.Container();
    armLBone.position.set(shL.x - renderW / 2, shL.y - renderH);
    const armL = new PIXI.Sprite(tArmL);
    armL.width = renderW; armL.height = renderH;
    armL.position.set(-shL.x, -shL.y);
    armLBone.addChild(armL);
    let forearmLBone = null;
    if (tForeL) {
      const elL = pv("elbowL", metaW * 0.35, metaH * 0.38);
      forearmLBone = new PIXI.Container();
      forearmLBone.position.set(elL.x - shL.x, elL.y - shL.y);
      const foreL = new PIXI.Sprite(tForeL);
      foreL.width = renderW; foreL.height = renderH;
      foreL.position.set(-elL.x, -elL.y);
      forearmLBone.addChild(foreL);
      armLBone.addChild(forearmLBone);
    }
    root.addChild(armLBone);

    // 6. Floating Halo (own extracted prism halo preferred!)
    let haloSpr = null;
    let haloIsOwn = false;
    if (tOwnHalo) {
      haloSpr = new PIXI.Sprite(tOwnHalo);
      haloSpr.width = renderW; haloSpr.height = renderH;
      haloSpr.position.set(-renderW / 2, -renderH);
      haloIsOwn = true;
      root.addChild(haloSpr);
    } else if (tHalo) {
      haloSpr = new PIXI.Sprite(tHalo);
      haloSpr.anchor.set(0.5, 0.5);
      haloSpr.width = 148; haloSpr.height = 36;
      haloSpr.position.set(0, -renderH + 44);
      root.addChild(haloSpr);
    }

    // 7. Ledge-gripping hands sprite ("손만" — studio-painted cute curled fingers, mounted OUTSIDE `bodyClipWrap`!)
    let gripHandsSpr = null;
    if (tGripHands) {
      gripHandsSpr = new PIXI.Sprite(tGripHands);
      gripHandsSpr.anchor.set(0.5, 68 / 110);
      gripHandsSpr.visible = false;
      gripHandsSpr.alpha = 1.0;
    }

    const eyeY360 = (rigMeta.face?.eyeL?.[1] ?? 0.17) * renderH;

    const bundle = {
      root, tailBone, hagoromoBone, hagoromoBaseY,
      backBone, backHair, sideL, sideR,
      legLBone, legRBone, hipLBaseY, hipRBaseY,
      torso, armLBone, armRBone, forearmLBone, forearmRBone, neckBone,
      sideLBone, sideRBone, headMesh, headStack,
      eyeWhitesSpr, irisLSpr, irisRSpr, headBlinkSpr, headSmileSpr,
      mouthClosedSpr, mouthOpenSpr, mouthOpenPivot, crownBone, haloSpr, haloIsOwn,
      gripHandsSpr,
      tHead, tHeadPanic, rigMeta, renderW, renderH, scale, eyeY360,
      neckBaseX: -neckP.x,
      neckBoneBaseX,
      neckBaseY: neckP.y - renderH,
      neckPx: neckP.x,
      neckPy: neckP.y,
      templeLY: tL.y,
      templeRY: tR.y,
      sideLBaseX, sideLBaseY,
      sideRBaseX, sideRBaseY,
      crownBaseX, crownBaseY,
      mouthBaseX: mouthPx - neckP.x,
      mouthBaseY: mouthPy - neckP.y,
      baseScale: 1.0,
      rootBaseY: renderH,
    };
    this.rigCache.set(key, bundle);
    return bundle;
  }

  _peekModeForMotion(motion) {
    if (motion === "taskbar_eye_peek" || motion === "window_top_peek") return "eye";
    if (motion === "taskbar_bust_lean") return "bust";
    if (motion === "edge_peek_right") return "side_right";
    if (motion === "edge_peek_left") return "side_left";
    if (motion === "edge_hang_top") return "top";
    return "none";
  }

  _targetSinkForPeekMode(mode, rig) {
    if (mode === "bust_frame_eye") {
      // Shift zoomed bust portrait down inside 360x360 canvas so eyes sit ~42px above ledgeY (350)!
      const eyeInCanvas = (rig.eyeY360 || 90) * (rig.baseScale || 1.0) + (rig.rootBaseY - rig.renderH * (rig.baseScale || 1.0));
      const ledgeY = this.viewH - LEDGE_MARGIN;
      const curEyeY = rig.rootBaseY - (rig.renderH - (rig.eyeY360 || 90)) * (rig.baseScale || 1.0);
      void eyeInCanvas;
      return clamp((ledgeY - 46) - curEyeY, -60, 260);
    }
    if (mode === "bust_frame_lean") {
      return 0;
    }
    const eyeY = rig.eyeY360 || 90;
    const ledgeY = FULL_H - LEDGE_MARGIN; // 530
    if (mode === "eye" || mode === "top") {
      // Lower eye/cheek line sits cleanly on the ledge border with crisp face clearance!
      return clamp(ledgeY - (eyeY + 28), 335, 442);
    }
    if (mode === "side_right" || mode === "side_left") {
      // Side bezel peeks expose ~10px more face so both eyes clear the bezel!
      return clamp(ledgeY - (eyeY + 32), 330, 440);
    }
    if (mode === "bust") {
      // Chest/waist leans above the ledge border with real 2-joint arms visible & waving!
      return clamp(ledgeY - (eyeY + 132), 230, 330);
    }
    return 0;
  }

  _applyStageClipAndTransform() {
    const r = this.activeRig;
    if (!r || !this.bodyClipWrap || !this.ledgeMask) return;
    const b = this.bodyClipWrap;
    const g = this.ledgeMask;
    g.clear();

    const mode = this.peekMode;
    if (mode === "none") {
      b.mask = null;
      b.pivot.set(0, 0);
      b.position.set(0, 0);
      b.rotation = 0;
      if (r.gripHandsSpr) r.gripHandsSpr.visible = false;
      r.armLBone.visible = true;
      r.armRBone.visible = true;
      return;
    }

    const viewH = this.viewH || FULL_H;
    const ledgeY = viewH - LEDGE_MARGIN; // 530 (full) or 350 (bust)
    g.beginFill(0xffffff, 1);
    if (mode === "bust_frame_eye") {
      // Bust mode: CSS #char-slot already handles ±90° / 180° bezel rotation!
      b.pivot.set(0, 0);
      b.position.set(0, 0);
      b.rotation = 0;
      g.drawRect(0, 0, SIZE, ledgeY);
      r.armLBone.visible = false;
      r.armRBone.visible = false;
      if (r.gripHandsSpr) {
        r.gripHandsSpr.visible = true;
        r.gripHandsSpr.alpha = 1.0;
        r.gripHandsSpr.position.set(SIZE / 2, ledgeY);
        r.gripHandsSpr.rotation = 0;
        r.gripHandsSpr.scale.set(0.98);
      }
    } else if (mode === "bust_frame_lean") {
      b.pivot.set(0, 0);
      b.position.set(0, 0);
      b.rotation = 0;
      g.drawRect(0, 0, SIZE, ledgeY);
      r.armLBone.visible = true;
      r.armRBone.visible = true;
      if (r.gripHandsSpr) r.gripHandsSpr.visible = false;
    } else if (mode === "side_right") {
      const ledgeX = SIZE - LEDGE_MARGIN; // 350
      b.pivot.set(SIZE / 2, ledgeY);
      b.position.set(ledgeX, FULL_H / 2);
      b.rotation = -Math.PI / 2;
      g.drawRect(0, 0, ledgeX, FULL_H);
      r.armLBone.visible = false;
      r.armRBone.visible = false;
      if (r.gripHandsSpr) {
        r.gripHandsSpr.visible = true;
        r.gripHandsSpr.alpha = 1.0;
        r.gripHandsSpr.position.set(ledgeX, FULL_H / 2);
        r.gripHandsSpr.rotation = -Math.PI / 2;
        r.gripHandsSpr.scale.set(0.95);
      }
    } else if (mode === "side_left") {
      const ledgeX = LEDGE_MARGIN; // 10
      b.pivot.set(SIZE / 2, ledgeY);
      b.position.set(ledgeX, FULL_H / 2);
      b.rotation = Math.PI / 2;
      g.drawRect(ledgeX, 0, SIZE - ledgeX, FULL_H);
      r.armLBone.visible = false;
      r.armRBone.visible = false;
      if (r.gripHandsSpr) {
        r.gripHandsSpr.visible = true;
        r.gripHandsSpr.alpha = 1.0;
        r.gripHandsSpr.position.set(ledgeX, FULL_H / 2);
        r.gripHandsSpr.rotation = Math.PI / 2;
        r.gripHandsSpr.scale.set(0.95);
      }
    } else if (mode === "top") {
      b.pivot.set(SIZE / 2, ledgeY);
      b.position.set(SIZE / 2, LEDGE_MARGIN);
      b.rotation = Math.PI;
      g.drawRect(0, LEDGE_MARGIN, SIZE, FULL_H - LEDGE_MARGIN);
      r.armLBone.visible = false;
      r.armRBone.visible = false;
      if (r.gripHandsSpr) {
        r.gripHandsSpr.visible = true;
        r.gripHandsSpr.alpha = 1.0;
        r.gripHandsSpr.position.set(SIZE / 2, LEDGE_MARGIN);
        r.gripHandsSpr.rotation = Math.PI;
        r.gripHandsSpr.scale.set(0.95);
      }
    } else {
      // "eye" shows hands-only over edge; "bust" hoists up to real 2-joint arms (ZERO floating hands!)
      b.pivot.set(0, 0);
      b.position.set(0, 0);
      b.rotation = 0;
      g.drawRect(0, 0, SIZE, ledgeY);
      const isBust = mode === "bust";
      const showGripNow = !isBust || this.peekClimbT < 0.32;
      r.armLBone.visible = isBust && !showGripNow;
      r.armRBone.visible = isBust && !showGripNow;
      if (r.gripHandsSpr) {
        r.gripHandsSpr.visible = showGripNow;
        r.gripHandsSpr.alpha = showGripNow ? 1.0 : 0.0;
        r.gripHandsSpr.position.set(SIZE / 2, ledgeY);
        r.gripHandsSpr.rotation = 0;
        r.gripHandsSpr.scale.set(0.96);
      }
    }
    g.endFill();
    b.mask = g;
  }

  getHeadGlobalOffsetToFull() {
    const r = this.activeRig;
    if (!r || this.peekMode === "none" || this.peekMode.startsWith("bust_frame_")) return { dx: 0, dy: 0 };
    const localHeadX = SIZE / 2;
    const localHeadY = r.eyeY360 + this.peekSinkY;
    const curPt = this.bodyClipWrap.toGlobal({ x: localHeadX, y: localHeadY });
    const fullHeadY = r.eyeY360;
    return {
      dx: Math.round(curPt.x - localHeadX),
      dy: Math.round(curPt.y - fullHeadY),
    };
  }

  releasePeekToFullBody() {
    const off = this.getHeadGlobalOffsetToFull();
    if (this.peekMode === "none") return { dx: 0, dy: 0, wasPeeking: false };
    this.peekMode = "none";
    this.motion = "taskbar_walk";
    this.peekSinkY = 0;
    this.peekTargetSinkY = 0;
    this.anchor = "bottom";
    this._applyStageClipAndTransform();
    if (this.activeRig) {
      this.activeRig.root.position.y = this.activeRig.rootBaseY;
      this.activeRig.legLBone && (this.activeRig.legLBone.rotation = 0);
      this.activeRig.legRBone && (this.activeRig.legRBone.rotation = 0);
    }
    return { dx: off.dx, dy: off.dy, wasPeeking: true };
  }

  setWalkState(walking, dir = 1) {
    // 2D rigs NEVER crab-walk; walking is strictly limited to cartoon-rendered 3D models!
    this.walking = false;
    if (dir !== 0) this.walkDir = dir > 0 ? 1 : -1;
  }

  setDragState(dragging, vx = 0) {
    this.isDragging = Boolean(dragging);
    this.dragVX = clamp(vx || 0, -60, 60);
  }

  async preload(modelSpec) {
    this._ensureApp(this.active ? this.viewH : FULL_H);
    const rig = await this._loadRig(
      modelSpec.assetsDir || "/models/hisui-tenya",
      modelSpec.haloUrl || null
    );
    if (!this.active) {
      const prevAlpha = rig.root.alpha;
      rig.root.alpha = 0;
      rig.root.position.set(SIZE / 2, rig.renderH);
      rig.root.scale.set(1);
      if (!rig.root.parent) this.bodyClipWrap.addChild(rig.root);
      try { this.app.renderer.render(this.app.stage); } catch {}
      rig.root.alpha = prevAlpha;
      this.bodyClipWrap.removeChild(rig.root);
      this.app.ticker.stop();
    }
  }

  async loadAndPlay(modelSpec, mood, motion, bubbleSide, anchor = "bottom", framingMode = "full") {
    const rig = await this._loadRig(
      modelSpec.assetsDir || "/models/hisui-tenya",
      modelSpec.haloUrl || null
    );
    const useFull = (framingMode === "full" && Boolean(rig.rigMeta.fullBody));
    const viewH = useFull ? FULL_H : SIZE;
    this.framingMode = useFull ? "full" : "bust";
    this._ensureApp(viewH);

    // Swap active rig inside bodyClipWrap & gripHandsSpr outside mask
    if (this.activeRig && this.activeRig !== rig) {
      this.bodyClipWrap.removeChild(this.activeRig.root);
      if (this.activeRig.gripHandsSpr && this.activeRig.gripHandsSpr.parent) {
        this.stageWrap.removeChild(this.activeRig.gripHandsSpr);
      }
    }
    this.activeRig = rig;
    if (!rig.root.parent) this.bodyClipWrap.addChild(rig.root);
    if (rig.gripHandsSpr && !rig.gripHandsSpr.parent) {
      this.stageWrap.addChild(rig.gripHandsSpr);
    }

    if (rig.rigMeta.fullBody) {
      rig.baseScale = useFull ? (rig.rigMeta.fullScale || 1.0) : (rig.rigMeta.bustZoom || 1.68);
      rig.rootBaseY = useFull
        ? viewH
        : Math.round(SIZE + (rig.renderH * (1 - (rig.rigMeta.bustFocusY ?? 0.44))) * rig.baseScale);
    } else {
      rig.baseScale = 1.0;
      rig.rootBaseY = viewH;
    }

    this.mood = mood || "happy";
    this.motion = motion === "taskbar_walk" ? "taskbar_eye_peek" : (motion || "taskbar_eye_peek");
    this.bubbleSide = bubbleSide || "left";
    this.anchor = anchor || "bottom";
    this.poseOverride = null;
    this.walking = false; // 2D never walks!
    this.isDragging = false;
    this.dragVX = 0;

    // Configure native WebGL peek mode & ledge-gripping hands!
    if (useFull) {
      this.peekMode = this._peekModeForMotion(this.motion);
    } else {
      const m = this.motion;
      if (m === "taskbar_eye_peek" || m === "window_top_peek" || m === "edge_peek_right" || m === "edge_peek_left" || m === "edge_hang_top") {
        this.peekMode = "bust_frame_eye";
      } else if (m === "taskbar_bust_lean") {
        this.peekMode = "bust_frame_lean";
      } else {
        this.peekMode = "none";
      }
    }
    this.peekClimbT = 0;
    if (this.peekMode === "bust") {
      this.peekSinkY = this._targetSinkForPeekMode("eye", rig);
      this.peekTargetSinkY = this._targetSinkForPeekMode("bust", rig);
    } else if (this.peekMode !== "none") {
      this.peekSinkY = this._targetSinkForPeekMode(this.peekMode, rig);
      this.peekTargetSinkY = this.peekSinkY;
    } else {
      this.peekSinkY = 0;
      this.peekTargetSinkY = 0;
    }

    this._applyStageClipAndTransform();
    rig.root.position.set(SIZE / 2, rig.rootBaseY + this.peekSinkY);
    this.clipTime = 0;
    this.bounceImpulse = this.peekMode === "none" ? 0.85 : 0;
    this.talkPhase = 0;
    this.hairLag = { rot: 0, vrot: 0, x: 0, vx: 0, y: 0, vy: 0 };
    this.crownLag = { rot: 0, vrot: 0 };

    this.active = true;
    this.app.ticker.start();
    this._step(0.016);
    this.app.renderer.render(this.app.stage);
    window.__PEEK_OFFSET__ = this.getHeadGlobalOffsetToFull();
    window.__CURRENT_PEEK_MODE__ = this.peekMode;
  }

  setTalking(v) {
    this.talking = Boolean(v);
    if (!this.talking) {
      this.viseme = "sil";
      this.visemeTargetOpen = 0;
      this.visemeTargetWidth = 0.5;
    }
  }

  setViseme(viseme, open = 0, width = 0.5) {
    this.viseme = viseme || "sil";
    this.visemeTargetOpen = clamp(Number(open) || 0, 0, 1);
    this.visemeTargetWidth = clamp(Number(width) || 0.5, 0.15, 1.0);
  }

  setPetting(level, dir = 0) {
    this.petLevel = clamp(level || 0, 0, 1);
    this.petDir = clamp(dir || 0, -1, 1);
  }

  setPointer(nx, ny) {
    this.ptrX = clamp(nx, -1.2, 1.2);
    this.ptrY = clamp(ny, -1.2, 1.2);
  }

  cyclePose() {
    // Clicking a bust-mode peeking character smoothly transitions eye -> lean -> pose cycle
    if (this.peekMode === "bust_frame_eye") {
      this.peekMode = "bust_frame_lean";
      this.peekTargetSinkY = 0;
      this._applyStageClipAndTransform();
      window.__CURRENT_PEEK_MODE__ = this.peekMode;
      return "bust_lean";
    }
    if (this.peekMode === "bust_frame_lean") {
      this.poseIdx = (this.poseIdx + 1) % this.poseOrder.length;
      this.poseOverride = this.poseOrder[this.poseIdx];
      this.clipTime = 0;
      this.bounceImpulse = 0.7;
      return this.poseOverride;
    }
    // Clicking a peeking character smoothly climbs out step by step!
    if (this.peekMode === "eye") {
      this.peekMode = "bust";
      this.peekTargetSinkY = this._targetSinkForPeekMode("bust", this.activeRig);
      this.peekClimbT = 0.35;
      this._applyStageClipAndTransform();
      window.__CURRENT_PEEK_MODE__ = this.peekMode;
      return "bust_lean";
    }
    if (this.peekMode !== "none") {
      this.releasePeekToFullBody();
      window.__CURRENT_PEEK_MODE__ = "none";
      return "full_body";
    }
    this.poseIdx = (this.poseIdx + 1) % this.poseOrder.length;
    this.poseOverride = this.poseOrder[this.poseIdx];
    this.clipTime = 0;
    this.bounceImpulse = 0.9;
    return this.poseOverride;
  }

  stop() {
    this.active = false;
    this.talking = false;
    this.walking = false;
    this.isDragging = false;
    if (this.app) this.app.ticker.stop();
  }

  _step(dt) {
    const r = this.activeRig;
    if (!r) return;
    this.totalTime += dt;
    this.clipTime += dt;
    this.bounceImpulse = Math.max(0, this.bounceImpulse - dt * 2.1);
    const t = this.totalTime;

    // Adaptive One-Euro filtering removes micro mouse jitter while staying snappy on fast turns (Ch 8)
    this.smoothPX = this._gazeXFilter.filter(this.ptrX, dt);
    this.smoothPY = this._gazeYFilter.filter(this.ptrY, dt);
    this.smoothDragVX += (this.dragVX - this.smoothDragVX) * Math.min(1, dt * 12);

    // Smooth climb-up choreography for `taskbar_bust_lean`:
    //   0.00..0.32s: eye peek with hands-only gripping edge
    //   0.32..0.76s: fade gripHandsSpr away cleanly & reveal real 2-joint waving arms (ZERO 4-arm overlap!)
    if (this.peekMode === "bust") {
      this.peekClimbT += dt;
      if (this.peekClimbT > 0.32) {
        const k = cubicOut((this.peekClimbT - 0.32) / 0.44);
        const startY = this._targetSinkForPeekMode("eye", r);
        this.peekSinkY = startY + (this.peekTargetSinkY - startY) * k;
        const gripAlpha = clamp(1.0 - (this.peekClimbT - 0.32) / 0.16, 0, 1);
        if (r.gripHandsSpr) {
          r.gripHandsSpr.alpha = gripAlpha;
          r.gripHandsSpr.visible = gripAlpha > 0.01;
        }
        r.armLBone.visible = true;
        r.armRBone.visible = true;
      } else {
        if (r.gripHandsSpr) {
          r.gripHandsSpr.alpha = 1.0;
          r.gripHandsSpr.visible = true;
        }
        r.armLBone.visible = false;
        r.armRBone.visible = false;
      }
    } else {
      this.peekSinkY += (this.peekTargetSinkY - this.peekSinkY) * Math.min(1, dt * 10);
    }

    const pose = this.poseOverride || (this.mood === "panic" ? "panic" : "wave");
    const isPanic = pose === "panic";
    r.headMesh.texture = isPanic ? r.tHeadPanic : r.tHead;

    const pet = this.petLevel || 0;
    const bs = r.baseScale || 1.0;
    const isFullRig = Boolean(r.rigMeta.fullBody);
    const amp = isFullRig ? 0.45 : 1.0;
    const isWalkingNow = false; // 2D walking disabled — only 3D models walk!

    // 1. Walk stride phase + root breathing / upward-only hop
    let walkBounce = 0;
    let sWalk = 0;
    if (isWalkingNow) {
      this.walkPhase += dt * 7.2;
      sWalk = Math.sin(this.walkPhase);
      walkBounce = -Math.abs(sWalk) * 3.8;
    } else {
      this.walkPhase *= Math.exp(-6.0 * dt);
    }

    const squash = this.bounceImpulse > 0 ? Math.sin(this.clipTime * 15.0) * this.bounceImpulse * 0.045 * amp : 0;
    const talkHop = this.talking && this.peekMode === "none" ? Math.abs(Math.sin(t * 10.0)) * 0.018 * amp : 0;
    const petPurr = pet > 0.02 ? Math.sin(t * 2.8) * 0.012 * pet * amp : 0;
    const breathS = Math.sin(t * 2.6) * 0.012 * amp;
    const scaleY = isFullRig && this.framingMode === "full" && this.peekMode === "none"
      ? Math.max(1.0, 1.0 + squash + breathS + talkHop - petPurr * 0.3)
      : (1.0 + squash + breathS + talkHop - petPurr);
    r.root.scale.set(
      bs * (1.0 - (scaleY - 1.0) * 0.40),
      bs * scaleY
    );
    r.root.position.y = r.rootBaseY + this.peekSinkY + walkBounce;
    r.root.position.x = SIZE / 2 + (isPanic && this.peekMode === "none" ? Math.sin(t * 32.0) * 2.0 : 0);

    // Subtle body lean when walking or being dragged
    const targetRootRot = this.isDragging
      ? clamp(-this.smoothDragVX * 0.008, -0.22, 0.22)
      : (isWalkingNow ? this.walkDir * 0.028 : 0);
    r.root.rotation += (targetRootRot - r.root.rotation) * Math.min(1, dt * 10);

    // Update live grip hands micro breathing sway
    if (r.gripHandsSpr && r.gripHandsSpr.visible) {
      const curH = this.viewH || FULL_H;
      const baseX = this.peekMode === "side_right" ? SIZE - LEDGE_MARGIN : (this.peekMode === "side_left" ? LEDGE_MARGIN : SIZE / 2);
      const baseY = (this.peekMode === "side_right" || this.peekMode === "side_left") ? curH / 2 : (this.peekMode === "top" ? LEDGE_MARGIN : curH - LEDGE_MARGIN);
      if (this.peekMode === "side_right" || this.peekMode === "side_left") {
        r.gripHandsSpr.position.set(baseX, baseY + Math.sin(t * 2.6) * 1.2);
      } else {
        r.gripHandsSpr.position.set(baseX, baseY + Math.sin(t * 2.6) * 0.8);
      }
    }

    // 2. Walking LEGS (`legLBone`, `legRBone`) behind opaque skirt/apron hem!
    if (r.legLBone && r.legRBone) {
      if (isWalkingNow) {
        r.legLBone.rotation = sWalk * 0.20;
        r.legRBone.rotation = -sWalk * 0.20;
        r.legLBone.position.y = r.hipLBaseY - Math.max(0, Math.cos(this.walkPhase)) * 4.5;
        r.legRBone.position.y = r.hipRBaseY - Math.max(0, -Math.cos(this.walkPhase)) * 4.5;
      } else if (this.isDragging) {
        const dangle = clamp(-this.smoothDragVX * 0.014, -0.28, 0.28);
        r.legLBone.rotation += (dangle + Math.sin(t * 4.5) * 0.05 - r.legLBone.rotation) * Math.min(1, dt * 10);
        r.legRBone.rotation += (dangle - Math.sin(t * 4.5) * 0.05 - r.legRBone.rotation) * Math.min(1, dt * 10);
        r.legLBone.position.y = r.hipLBaseY;
        r.legRBone.position.y = r.hipRBaseY;
      } else {
        r.legLBone.rotation *= Math.exp(-9.0 * dt);
        r.legRBone.rotation *= Math.exp(-9.0 * dt);
        r.legLBone.position.y = r.hipLBaseY;
        r.legRBone.position.y = r.hipRBaseY;
      }
    }

    // 3. Neck/Head rotation & bobbing + depth-ordered head-turn parallax (Ch 4)
    let targetHeadRot = Math.sin(t * 2.2) * (isFullRig ? 0.048 : 0.08) + this.smoothPX * (isFullRig ? 0.085 : 0.13);
    let targetNeckY = r.neckBaseY + Math.sin(t * 2.8 - 0.3) * (isFullRig ? 1.5 : 3.2);
    if (pet > 0.01) {
      targetHeadRot += (this.petDir * 0.075 + Math.sin(t * 2.6) * 0.038) * pet;
      targetNeckY += 2.6 * pet;
    }
    this._lastHeadZDeg = (targetHeadRot * 180) / Math.PI;
    if (pose === "curious_tilt") {
      targetHeadRot = Math.sin(t * 3.4) * 0.08 + 0.11;
    } else if (pose === "cheer" && this.peekMode === "none") {
      targetHeadRot = Math.sin(t * 6.0) * 0.065;
      targetNeckY -= Math.abs(Math.sin(t * 6.0)) * 2.8;
    } else if (isPanic) {
      targetHeadRot = Math.sin(t * 24.0) * 0.055;
    }
    if (this.talking) targetNeckY += Math.sin(t * 13.0) * 1.3;
    r.neckBone.rotation = targetHeadRot;
    r.neckBone.position.y = targetNeckY;

    // Depth-layered parallax prevents the face from sliding like a flat mask during head turns
    const px = clamp(this.smoothPX, -1.0, 1.0);
    const py = clamp(this.smoothPY, -1.0, 1.0);
    const parallaxHeadX = px * 1.8;
    const parallaxHeadY = py * 1.1;
    const parallaxBackX = -px * 3.8;
    const parallaxBackY = -py * 1.4;
    r.headStack.position.set(parallaxHeadX, parallaxHeadY);
    r.sideLBone.position.set(r.sideLBaseX + px * 3.1, r.sideLBaseY + py * 1.4);
    r.sideRBone.position.set(r.sideRBaseX + px * 3.1, r.sideRBaseY + py * 1.4);
    r.sideLBone.scale.x = 1.0 - px * 0.04;
    r.sideRBone.scale.x = 1.0 + px * 0.04;
    r.crownBone.position.set(r.crownBaseX + px * 2.3, r.crownBaseY + py * 0.9);

    // 4. Arms (bust_lean reaches down to grip edge; walk counter-swings; free stands wave!)
    const restArmL = r.rigMeta.restArmL ?? 0;
    const restArmR = r.rigMeta.restArmR ?? 0;
    if (this.peekMode === "bust") {
      const sway = Math.sin(t * 2.4) * 0.03;
      r.armLBone.rotation = restArmL - 0.28 + sway;
      r.armRBone.rotation = restArmR + 0.28 - sway;
      if (r.forearmLBone) r.forearmLBone.rotation = 0.22 - sway;
      if (r.forearmRBone) r.forearmRBone.rotation = -0.22 + sway;
    } else if (r.forearmLBone && r.forearmRBone) {
      if (isWalkingNow) {
        r.armLBone.rotation = restArmL - sWalk * 0.22 + 0.06;
        r.forearmLBone.rotation = 0.18 + Math.max(0, -sWalk) * 0.22;
        r.armRBone.rotation = restArmR + sWalk * 0.22 - 0.06;
        r.forearmRBone.rotation = -0.18 - Math.max(0, sWalk) * 0.22;
      } else if (pose === "cheer") {
        const p = Math.sin(t * 7.2);
        r.armLBone.rotation = restArmL + 0.45 + p * 0.16;
        r.forearmLBone.rotation = 0.38 + p * 0.24;
        r.armRBone.rotation = restArmR - 0.45 - p * 0.16;
        r.forearmRBone.rotation = -0.38 - p * 0.24;
      } else if (isPanic) {
        const sh = Math.sin(t * 22.0);
        r.armLBone.rotation = restArmL + 0.26 + sh * 0.14;
        r.forearmLBone.rotation = 0.30 - sh * 0.20;
        r.armRBone.rotation = restArmR - 0.26 + sh * 0.14;
        r.forearmRBone.rotation = -0.30 - sh * 0.20;
      } else {
        const waveFreq = this.talking ? 5.8 : 3.6;
        const patSway = pet > 0.04 ? Math.sin(t * 3.0) * 0.07 * pet : 0;
        r.armLBone.rotation = restArmL + 0.14 + Math.sin(t * waveFreq) * 0.09 + patSway * 0.5;
        r.forearmLBone.rotation = 0.16 + Math.sin(t * waveFreq - 0.45) * 0.20 + patSway;
        if (this.talking) {
          r.armRBone.rotation = restArmR - 0.16 + Math.sin(t * 5.0) * 0.09;
          r.forearmRBone.rotation = -0.22 + Math.sin(t * 5.0 - 0.5) * 0.18;
        } else {
          r.armRBone.rotation = restArmR - 0.08 + Math.sin(t * 2.6 - 0.6) * 0.06 - patSway * 0.4;
          r.forearmRBone.rotation = -0.09 + Math.sin(t * 2.6 - 1.1) * 0.08 - patSway * 0.6;
        }
      }
    }

    // 5. Secondary spring physics on hair (soft tanh saturation + curved SimpleMesh ribbon bending)
    let gravRot = 0;
    let gravX = 0;
    if (this.peekMode === "side_left") { gravRot = -0.28; gravX = 12; }
    else if (this.peekMode === "side_right") { gravRot = 0.28; gravX = -12; }
    else if (this.peekMode === "top") { gravX = Math.sin(t * 1.6) * 10; }

    const targetHairRot = -targetHeadRot * 0.62 + gravRot + Math.sin(t * 2.2 - 0.5) * 0.04 - (this.isDragging ? this.smoothDragVX * 0.006 : 0);
    this.hairLag.vrot += ((targetHairRot - this.hairLag.rot) * 32 - this.hairLag.vrot * 5.4) * dt;
    this.hairLag.rot = softClamp(this.hairLag.rot + this.hairLag.vrot * dt, 0.48);
    this.hairLag.vx += ((gravX - this.hairLag.x) * 28 - this.hairLag.vx * 5.2) * dt;
    this.hairLag.x = softClamp(this.hairLag.x + this.hairLag.vx * dt, 18);

    r.sideLBone.rotation = this.hairLag.rot * 0.42;
    r.sideRBone.rotation = this.hairLag.rot * 0.38;
    r.backBone.rotation = targetHeadRot * 0.24 + this.hairLag.rot * 0.32;
    r.backBone.position.x = r.neckBoneBaseX + parallaxBackX + this.hairLag.x * 0.30;
    r.backBone.position.y = r.neckBaseY + parallaxBackY + (r.neckBone.position.y - r.neckBaseY) * 0.72;

    // Curve lower hair strands quadratically so tips arc organically instead of snapping rigidly
    const hairMeshBendX = softClamp(this.hairLag.rot * 34 + this.hairLag.x * 0.9 - px * 4.5, 22);
    deformHairRibbon(r.backHair, r.neckPy, r.renderH, hairMeshBendX, t * 2.4, 2.2);
    deformHairRibbon(r.sideL, r.templeLY, r.renderH, hairMeshBendX * 0.78, t * 2.7 + 0.4, 1.5);
    deformHairRibbon(r.sideR, r.templeRY, r.renderH, hairMeshBendX * 0.74, t * 2.6 + 1.1, 1.5);

    if (r.tailBone) {
      const wagFreq = pet > 0.04 ? 3.6 : (isWalkingNow ? 5.2 : 2.1);
      const wagAmp = pet > 0.04 ? 0.16 : 0.095;
      r.tailBone.rotation = Math.sin(t * wagFreq - 0.9) * wagAmp + this.hairLag.rot * 0.25;
    }
    if (r.hagoromoBone) {
      r.hagoromoBone.position.y = r.hagoromoBaseY + Math.sin(t * 1.9 + 0.4) * 5.0;
      r.hagoromoBone.rotation = Math.sin(t * 1.4) * 0.03 + this.hairLag.rot * 0.12;
    }

    const targetCrownRot = -targetHeadRot * 0.50 + Math.sin(t * 3.0 - 0.8) * 0.035;
    this.crownLag.vrot += ((targetCrownRot - this.crownLag.rot) * 44 - this.crownLag.vrot * 5.4) * dt;
    this.crownLag.rot = softClamp(this.crownLag.rot + this.crownLag.vrot * dt, 0.30);
    r.crownBone.rotation = this.crownLag.rot;

    // 6. Layered Eyes, Smoothstep Eye-Smile & Vowel-Shaped Lip-Sync (`mouthOpenPivot` / `mouthClosedSpr`)
    this.blinkTimer -= dt;
    if (this.blinkTimer <= 0) {
      this.blinkPhase = 0.14;
      this.blinkTimer = 2.6 + Math.random() * 2.2;
    } else if (this.blinkPhase > 0) {
      this.blinkPhase = Math.max(0, this.blinkPhase - dt);
    }
    const rawBlink = this.blinkPhase > 0 ? Math.sin((this.blinkPhase / 0.14) * Math.PI) : 0;
    const blinkAmt = typeof this._debugBlink === "number" ? this._debugBlink : rawBlink;
    const petSt = clamp((pet - 0.15) / 0.33, 0, 1);
    const petSmile = petSt * petSt * (3 - 2 * petSt);
    const smileAmt = Math.max(petSmile, pose === "cheer" && !isPanic ? 1.0 : 0);

    if (this.talking) this.talkPhase += dt * 16.0;
    const fallbackOpen = this.talking ? Math.max(0, Math.sin(this.talkPhase)) * 0.72 : 0;
    const targetOpen = this.visemeTargetOpen > 0.02 ? this.visemeTargetOpen : fallbackOpen;
    const targetWidth = this.visemeTargetOpen > 0.02 ? this.visemeTargetWidth : 0.65;
    const vLerp = Math.min(1, dt * 22);
    this.visemeOpen += (targetOpen - this.visemeOpen) * vLerp;
    this.visemeWidth += (targetWidth - this.visemeWidth) * vLerp;
    const mouthOpenNorm = this.visemeOpen;

    // Map vowel (aa/ih/ou/ee/oh) to organic mouth aspect ratio around the mouth pivot
    let mouthScaleX = 1.0;
    let mouthScaleY = 1.0;
    if (this.viseme === "aa") { mouthScaleX = 1.08; mouthScaleY = 1.18; }
    else if (this.viseme === "ih") { mouthScaleX = 1.16; mouthScaleY = 0.76; }
    else if (this.viseme === "ou") { mouthScaleX = 0.72; mouthScaleY = 0.96; }
    else if (this.viseme === "oh") { mouthScaleX = 0.86; mouthScaleY = 1.14; }
    else if (this.viseme === "ee") { mouthScaleX = 1.14; mouthScaleY = 0.88; }
    else {
      mouthScaleX = 0.78 + this.visemeWidth * 0.42;
      mouthScaleY = 0.78 + mouthOpenNorm * 0.38;
    }

    const fm = r.rigMeta.face || { eyeL: [0.46, 0.18], eyeR: [0.54, 0.18], mouth: [0.50, 0.21], center: [0.50, 0.18] };
    const faceR = fm.faceRadius || 0.075;
    const warpDX = this.smoothPX * 3.0;
    const warpDY = this.smoothPY * 1.9;
    const mU = fm.mouth?.[0] ?? fm.center[0];
    const mV = fm.mouth?.[1] ?? (fm.center[1] + 0.03);
    const mGauss = gauss(mU, mV, fm.center[0], fm.center[1], faceR);
    const mouthWarpX = warpDX * mGauss;
    const mouthWarpY = warpDY * mGauss;

    let showSmile = false;
    let showBlink = false;
    let eyesClosed = false;
    let showMouthOpen = false;
    if (r.rigMeta.hasLayeredEyes && r.irisLSpr && r.irisRSpr) {
      const el = r.rigMeta.eyeLayer || { maxDX: 5.5, maxDY: 3.4 };
      const sc = r.scale || (r.renderW / (r.rigMeta.width || 720));
      const saccX = Math.sin(t * 1.7) * 0.30 + Math.sin(t * 4.1) * 0.14;
      const saccY = Math.cos(t * 2.0) * 0.22;
      const ix = clamp(this.smoothPX * el.maxDX + saccX, -el.maxDX, el.maxDX) * sc;
      const iy = clamp(this.smoothPY * el.maxDY + saccY, -el.maxDY, el.maxDY) * sc;

      // Crisp anime eye-state switching: NEVER draw semi-transparent skin over open irises (prevents zombie/double eyes!)
      showSmile = !isPanic && Boolean(r.headSmileSpr) && smileAmt >= 0.35;
      showBlink = !isPanic && !showSmile && Boolean(r.headBlinkSpr) && blinkAmt >= 0.42;
      eyesClosed = showSmile || showBlink;

      r.eyeWhitesSpr.position.set(-r.neckPx + warpDX, -r.neckPy + warpDY);
      r.irisLSpr.position.set(-r.neckPx + warpDX + ix, -r.neckPy + warpDY + iy);
      r.irisRSpr.position.set(-r.neckPx + warpDX + ix, -r.neckPy + warpDY + iy);
      r.eyeWhitesSpr.visible = !isPanic && !eyesClosed;
      r.irisLSpr.visible = !isPanic && !eyesClosed;
      r.irisRSpr.visible = !isPanic && !eyesClosed;

      showMouthOpen = !isPanic && Boolean(r.mouthOpenSpr) && mouthOpenNorm >= 0.12;
      if (r.mouthClosedSpr) {
        r.mouthClosedSpr.position.set(-r.neckPx + mouthWarpX, -r.neckPy + mouthWarpY);
        r.mouthClosedSpr.visible = !isPanic && !showMouthOpen;
        r.mouthClosedSpr.alpha = 1.0;
      }
      if (r.mouthOpenSpr) {
        r.mouthOpenSpr.visible = showMouthOpen;
        r.mouthOpenSpr.alpha = 1.0;
        if (r.mouthOpenPivot) {
          r.mouthOpenPivot.position.set(r.mouthBaseX + mouthWarpX, r.mouthBaseY + mouthWarpY);
          const openScaleY = 0.58 + clamp(mouthOpenNorm, 0, 1) * 0.52;
          r.mouthOpenPivot.scale.set(mouthScaleX, mouthScaleY * openScaleY);
        }
      }
      if (r.headSmileSpr) {
        r.headSmileSpr.position.set(-r.neckPx + warpDX, -r.neckPy + warpDY);
        r.headSmileSpr.visible = showSmile;
        r.headSmileSpr.alpha = showSmile ? 1.0 : 0.0;
      }
      if (r.headBlinkSpr) {
        r.headBlinkSpr.position.set(-r.neckPx + warpDX, -r.neckPy + warpDY);
        r.headBlinkSpr.visible = showBlink;
        r.headBlinkSpr.alpha = showBlink ? 1.0 : 0.0;
      }
    }

    const buf = r.headMesh.geometry.getBuffer("aVertexPosition");
    const out = buf.data;
    const base = r.headMesh._baseVerts;
    const uvs = r.headMesh._uvs;
    for (let i = 0; i < uvs.length; i += 2) {
      const u = uvs[i], v = uvs[i + 1];
      const gW = gauss(u, v, fm.center[0], fm.center[1], faceR);
      out[i] = base[i] + warpDX * gW;
      out[i + 1] = base[i + 1] + warpDY * gW;
    }
    buf.update();

    // 7. Floating Halo (own extracted prism halo floats gently above head!)
    if (r.haloSpr) {
      if (r.haloIsOwn) {
        r.haloSpr.position.set(
          -r.renderW / 2 + targetHeadRot * 36 + this.smoothPX * 2.5,
          -r.renderH + Math.sin(t * 2.8) * 3.2 + (r.neckBone.position.y - r.neckBaseY) * 0.7
        );
        r.haloSpr.rotation = targetHeadRot * 0.22;
      } else {
        r.haloSpr.position.set(
          r.neckBone.position.x * 0.5 + targetHeadRot * 72 + this.smoothPX * 4.0,
          -r.renderH + 44 + Math.sin(t * 2.9) * 3.5 + (r.neckBone.position.y - r.neckBaseY)
        );
        r.haloSpr.rotation = targetHeadRot * 0.65;
      }
    }

    window.__PEEK_OFFSET__ = this.getHeadGlobalOffsetToFull();
    window.__CURRENT_PEEK_MODE__ = this.peekMode;
    window.__SD_STATE__ = {
      hairMeshBendX: Math.round(hairMeshBendX * 100) / 100,
      hairLagRot: Math.round(this.hairLag.rot * 1000) / 1000,
      parallaxBackX: Math.round(parallaxBackX * 100) / 100,
      parallaxHeadX: Math.round(parallaxHeadX * 100) / 100,
      viseme: this.viseme,
      mouthOpen: Math.round(mouthOpenNorm * 1000) / 1000,
      mouthScaleX: Math.round(mouthScaleX * 100) / 100,
      mouthScaleY: Math.round(mouthScaleY * 100) / 100,
      eyesClosed,
      showSmile,
      showBlink,
      showMouthOpen,
      irisVisible: Boolean(r.irisLSpr?.visible),
      headBlinkAlpha: r.headBlinkSpr ? r.headBlinkSpr.alpha : 0,
      headSmileAlpha: r.headSmileSpr ? r.headSmileSpr.alpha : 0,
    };
  }
}
