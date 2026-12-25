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

export class SDChibiController {
  constructor() {
    this.canvas = null;
    this.app = null;
    this.rigCache = new Map();
    this.activeRig = null;
    this.active = false;
    this.viewH = SIZE;
    this.framingMode = "bust";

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
    this.petLevel = 0;
    this.petDir = 0;
    this._lastHeadZDeg = 0;

    this.blinkTimer = 2.4;
    this.blinkPhase = 0;

    // Secondary physics springs
    this.hairLag = { rot: 0, vrot: 0, x: 0, vx: 0, y: 0, vy: 0 };
    this.crownLag = { rot: 0, vrot: 0 };
  }

  attach(canvasEl) {
    this.canvas = canvasEl;
  }

  _ensureApp(viewH = SIZE) {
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
      this.app.ticker.add(() => {
        if (!this.active || !this.activeRig) return;
        const dt = Math.min((this.app.ticker.elapsedMS || 16.67) / 1000, 0.05);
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
    const metaW = rigMeta.width || rigMeta.size || 720;
    const metaH = rigMeta.height || rigMeta.size || 720;
    const renderW = SIZE;
    const renderH = rigMeta.fullBody ? Math.round(SIZE * (metaH / metaW)) : SIZE;
    const scale = renderW / metaW;
    const pv = (name, defX, defY) => {
      const p = rigMeta.pivots?.[name] || [defX, defY];
      return { x: p[0] * scale, y: p[1] * scale };
    };

    const [
      tBack, tTorso, tArmL, tArmR, tForeL, tForeR, tSideL, tSideR,
      tHead, tHeadPanic, tCrown, tHalo, tTail, tHagoromo,
      tEyeWhites, tIrisL, tIrisR, tHeadBlink, tHeadSmile, tMouthClosed,
    ] = await Promise.all([
      loadTex(`${dir}/parts/back_hair.png`),
      loadTex(`${dir}/parts/torso.png`),
      loadTex(`${dir}/parts/arm_l.png`),
      loadTex(`${dir}/parts/arm_r.png`),
      rigMeta.hasForearms ? loadTex(`${dir}/parts/forearm_l.png`).catch(() => null) : Promise.resolve(null),
      rigMeta.hasForearms ? loadTex(`${dir}/parts/forearm_r.png`).catch(() => null) : Promise.resolve(null),
      loadTex(`${dir}/parts/side_hair_l.png`),
      loadTex(`${dir}/parts/side_hair_r.png`),
      loadTex(`${dir}/parts/head_face.png`),
      loadTex(`${dir}/parts/head_panic.png`),
      loadTex(`${dir}/parts/crown_acc.png`),
      haloUrl ? loadTex(haloUrl).catch(() => null) : Promise.resolve(null),
      rigMeta.hasTail ? loadTex(`${dir}/parts/tail.png`).catch(() => null) : Promise.resolve(null),
      rigMeta.hasHagoromo ? loadTex(`${dir}/parts/hagoromo.png`).catch(() => null) : Promise.resolve(null),
      rigMeta.hasLayeredEyes ? loadTex(`${dir}/parts/eye_whites.png`).catch(() => null) : Promise.resolve(null),
      rigMeta.hasLayeredEyes ? loadTex(`${dir}/parts/iris_l.png`).catch(() => null) : Promise.resolve(null),
      rigMeta.hasLayeredEyes ? loadTex(`${dir}/parts/iris_r.png`).catch(() => null) : Promise.resolve(null),
      rigMeta.hasLayeredEyes ? loadTex(`${dir}/parts/head_blink.png`).catch(() => null) : Promise.resolve(null),
      rigMeta.hasLayeredEyes ? loadTex(`${dir}/parts/head_smile.png`).catch(() => null) : Promise.resolve(null),
      rigMeta.hasLayeredEyes ? loadTex(`${dir}/parts/mouth_closed.png`).catch(() => null) : Promise.resolve(null),
    ]);

    const root = new PIXI.Container();
    root.position.set(renderW / 2, renderH); // Local y=0 is ALWAYS the feet/waist bottom line!

    // 0a. Optional dragon tail (behind hagoromo & torso!)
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

    // 0b. Optional floating celestial hagoromo ribbon (behind torso & arms!)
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

    // 1. Back hair (behind torso & neck)
    const backHair = new PIXI.Sprite(tBack);
    backHair.width = renderW; backHair.height = renderH;
    const neckP = pv("neck", metaW * 0.5, metaH * 0.72);
    const backBone = new PIXI.Container();
    backBone.position.set(neckP.x - renderW / 2, neckP.y - renderH);
    backHair.position.set(-neckP.x, -neckP.y);
    backBone.addChild(backHair);
    root.addChild(backBone);

    // 2. Torso (fixed waist/feet at y = 0 in root coords!)
    const torso = new PIXI.Sprite(tTorso);
    torso.width = renderW; torso.height = renderH;
    torso.position.set(-renderW / 2, -renderH);
    root.addChild(torso);

    // 3. Separated Arm R (upper arm -> optional elbow forearm+hand)
    const shR = pv("shoulderR", metaW * 0.68, metaH * 0.81);
    const armRBone = new PIXI.Container();
    armRBone.position.set(shR.x - renderW / 2, shR.y - renderH);
    const armR = new PIXI.Sprite(tArmR);
    armR.width = renderW; armR.height = renderH;
    armR.position.set(-shR.x, -shR.y);
    armRBone.addChild(armR);
    let forearmRBone = null;
    if (tForeR) {
      const elR = pv("elbowR", metaW * 0.72, metaH * 0.42);
      forearmRBone = new PIXI.Container();
      forearmRBone.position.set(elR.x - shR.x, elR.y - shR.y);
      const foreR = new PIXI.Sprite(tForeR);
      foreR.width = renderW; foreR.height = renderH;
      foreR.position.set(-elR.x, -elR.y);
      forearmRBone.addChild(foreR);
      armRBone.addChild(forearmRBone);
    }
    root.addChild(armRBone);

    // 4. Hierarchical Neck/Head Bone -> sideHairL (braid), sideHairR, layered face stack, crownBone (horns)
    const neckBone = new PIXI.Container();
    neckBone.position.set(neckP.x - renderW / 2, neckP.y - renderH);

    const tL = pv("templeL", metaW * 0.27, metaH * 0.45);
    const sideLBone = new PIXI.Container();
    sideLBone.position.set(tL.x - neckP.x, tL.y - neckP.y);
    const sideL = new PIXI.Sprite(tSideL);
    sideL.width = renderW; sideL.height = renderH;
    sideL.position.set(-tL.x, -tL.y);
    sideLBone.addChild(sideL);

    const tR = pv("templeR", metaW * 0.73, metaH * 0.45);
    const sideRBone = new PIXI.Container();
    sideRBone.position.set(tR.x - neckP.x, tR.y - neckP.y);
    const sideR = new PIXI.Sprite(tSideR);
    sideR.width = renderW; sideR.height = renderH;
    sideR.position.set(-tR.x, -tR.y);
    sideRBone.addChild(sideR);

    const subBox = Array.isArray(rigMeta.headBox) && rigMeta.headBox.length === 4
      ? rigMeta.headBox.map((v) => v * scale)
      : null;
    const headMesh = makeGridMesh(tHead, renderW, renderH, SEG, subBox);
    headMesh.position.set(-neckP.x, -neckP.y);

    let eyeWhitesSpr = null, irisLSpr = null, irisRSpr = null, headBlinkSpr = null, headSmileSpr = null, mouthClosedSpr = null;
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

    const crP = pv("crown", metaW * 0.50, metaH * 0.27);
    const crownBone = new PIXI.Container();
    crownBone.position.set(crP.x - neckP.x, crP.y - neckP.y);
    const crownSpr = new PIXI.Sprite(tCrown);
    crownSpr.width = renderW; crownSpr.height = renderH;
    crownSpr.position.set(-crP.x, -crP.y);
    crownBone.addChild(crownSpr);

    neckBone.addChild(headStack, sideLBone, sideRBone, crownBone);
    root.addChild(neckBone);

    // 5. Separated Arm L (upper arm -> optional elbow forearm+hand, primary waving arm!)
    const shL = pv("shoulderL", metaW * 0.32, metaH * 0.81);
    const armLBone = new PIXI.Container();
    armLBone.position.set(shL.x - renderW / 2, shL.y - renderH);
    const armL = new PIXI.Sprite(tArmL);
    armL.width = renderW; armL.height = renderH;
    armL.position.set(-shL.x, -shL.y);
    armLBone.addChild(armL);
    let forearmLBone = null;
    if (tForeL) {
      const elL = pv("elbowL", metaW * 0.28, metaH * 0.42);
      forearmLBone = new PIXI.Container();
      forearmLBone.position.set(elL.x - shL.x, elL.y - shL.y);
      const foreL = new PIXI.Sprite(tForeL);
      foreL.width = renderW; foreL.height = renderH;
      foreL.position.set(-elL.x, -elL.y);
      forearmLBone.addChild(foreL);
      armLBone.addChild(forearmLBone);
    }
    root.addChild(armLBone);

    // 6. Optional floating halo (ONLY when modelSpec.haloUrl is provided!)
    let haloSpr = null;
    if (tHalo) {
      haloSpr = new PIXI.Sprite(tHalo);
      haloSpr.anchor.set(0.5, 0.5);
      haloSpr.width = 148;
      haloSpr.height = 36;
      haloSpr.position.set(0, -renderH + 44);
      root.addChild(haloSpr);
    }

    const bundle = {
      root, tailBone, hagoromoBone, hagoromoBaseY,
      backBone, torso, armLBone, armRBone, forearmLBone, forearmRBone, neckBone,
      sideLBone, sideRBone, headMesh, headStack,
      eyeWhitesSpr, irisLSpr, irisRSpr, headBlinkSpr, headSmileSpr, mouthClosedSpr,
      crownBone, haloSpr,
      tHead, tHeadPanic, rigMeta, renderW, renderH, scale,
      neckBaseX: -neckP.x,
      neckBaseY: neckP.y - renderH,
      neckPx: neckP.x,
      neckPy: neckP.y,
      baseScale: 1.0,
      rootBaseY: renderH,
    };
    this.rigCache.set(key, bundle);
    return bundle;
  }

  async preload(modelSpec) {
    this._ensureApp(this.active ? this.viewH : SIZE);
    const rig = await this._loadRig(
      modelSpec.assetsDir || "/models/antigravity-sd",
      modelSpec.haloUrl || null
    );
    if (!this.active) {
      const prevAlpha = rig.root.alpha;
      rig.root.alpha = 0;
      rig.root.position.set(SIZE / 2, this.viewH);
      rig.root.scale.set(1);
      if (!rig.root.parent) this.app.stage.addChild(rig.root);
      try { this.app.renderer.render(this.app.stage); } catch {}
      rig.root.alpha = prevAlpha;
      this.app.stage.removeChild(rig.root);
      this.app.ticker.stop();
    }
  }

  async loadAndPlay(modelSpec, mood, motion, bubbleSide, anchor = "bottom", framingMode = "bust") {
    const rig = await this._loadRig(
      modelSpec.assetsDir || "/models/antigravity-sd",
      modelSpec.haloUrl || null
    );
    const useFull = (framingMode === "full" && Boolean(rig.rigMeta.fullBody));
    const viewH = useFull ? 540 : SIZE;
    this.framingMode = useFull ? "full" : "bust";
    this._ensureApp(viewH);

    if (rig.rigMeta.fullBody) {
      if (useFull) {
        // Anchor shoe soles dead-flush on y = viewH (taskbar top edge: 0px float, upward-only bounce!)
        // Optional per-rig fullScale leaves side margin for waving 2-joint arms while keeping soles at y=539!
        rig.baseScale = rig.rigMeta.fullScale || 1.0;
        rig.rootBaseY = viewH;
      } else {
        const bz = rig.rigMeta.bustZoom || 1.68;
        const bfy = rig.rigMeta.bustFocusY ?? 0.44;
        rig.baseScale = bz;
        rig.rootBaseY = Math.round(SIZE + (rig.renderH * (1 - bfy)) * bz);
      }
    } else {
      rig.baseScale = 1.0;
      rig.rootBaseY = viewH;
    }

    if (this.activeRig && this.activeRig !== rig) {
      this.app.stage.removeChild(this.activeRig.root);
    }
    this.activeRig = rig;
    if (!rig.root.parent) this.app.stage.addChild(rig.root);
    rig.root.position.set(SIZE / 2, rig.rootBaseY);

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
    this.bounceImpulse = Math.max(0, this.bounceImpulse - dt * 2.1);
    const t = this.totalTime;

    this.smoothPX += (this.ptrX - this.smoothPX) * Math.min(1, dt * 18);
    this.smoothPY += (this.ptrY - this.smoothPY) * Math.min(1, dt * 18);

    const pose = this.poseOverride || (this.mood === "panic" ? "panic" : "wave");
    const isPanic = pose === "panic";

    // Swap normal vs panic separated head texture cleanly!
    r.headMesh.texture = isPanic ? r.tHeadPanic : r.tHead;

    const pet = this.petLevel || 0;
    // 1. Torso squash-stretch & lively bounce (anchored dead-flush on rootBaseY!)
    const bs = r.baseScale || 1.0;
    const isFullRig = Boolean(r.rigMeta.fullBody);
    const amp = isFullRig ? 0.45 : 1.0;
    const squash = this.bounceImpulse > 0 ? Math.sin(this.clipTime * 15.0) * this.bounceImpulse * 0.05 * amp : 0;
    const talkHop = this.talking ? Math.abs(Math.sin(t * 10.0)) * 0.024 * amp : 0;
    const petPurr = pet > 0.02 ? Math.sin(t * 2.8) * 0.012 * pet * amp : 0;
    const breathS = Math.sin(t * 2.6) * 0.015 * amp;
    const scaleY = isFullRig && this.framingMode === "full"
      ? Math.max(1.0, 1.0 + squash + breathS + talkHop - petPurr * 0.35)
      : (1.0 + squash + breathS + talkHop - petPurr);
    r.root.scale.set(
      bs * (1.0 - (scaleY - 1.0) * 0.45),
      bs * scaleY
    );
    r.root.position.y = r.rootBaseY;

    // 2. Neck/Head rotation & bobbing (smooth cozy sway during petting!)
    let targetHeadRot = Math.sin(t * 2.4) * (isFullRig ? 0.055 : 0.09) + this.smoothPX * (isFullRig ? 0.09 : 0.14);
    let targetNeckY = r.neckBaseY + Math.sin(t * 3.1 - 0.3) * (isFullRig ? 1.8 : 3.5);
    if (pet > 0.01) {
      targetHeadRot += (this.petDir * 0.075 + Math.sin(t * 2.6) * 0.038) * pet;
      targetNeckY += 2.6 * pet;
    }
    this._lastHeadZDeg = (targetHeadRot * 180) / Math.PI;
    if (pose === "curious_tilt") {
      targetHeadRot = Math.sin(t * 3.8) * (isFullRig ? 0.09 : 0.16) + (isFullRig ? 0.12 : 0.18);
    } else if (pose === "cheer") {
      targetHeadRot = Math.sin(t * 6.2) * (isFullRig ? 0.07 : 0.12);
      targetNeckY -= Math.abs(Math.sin(t * 6.2)) * (isFullRig ? 3.2 : 6.0);
    } else if (isPanic) {
      targetHeadRot = Math.sin(t * 26.0) * 0.06;
      r.root.position.x = SIZE / 2 + Math.sin(t * 32.0) * 2.4;
    } else {
      r.root.position.x = SIZE / 2;
    }
    if (this.talking) targetNeckY += Math.sin(t * 13.0) * (isFullRig ? 1.4 : 2.8);
    r.neckBone.rotation = targetHeadRot;
    r.neckBone.position.y = targetNeckY;

    // 3. Separated Arm L & Arm R shoulder + optional 2-joint elbow articulation!
    const restArmL = r.rigMeta.restArmL ?? 0;
    const restArmR = r.rigMeta.restArmR ?? 0;
    if (r.forearmLBone && r.forearmRBone) {
      const waveFreq = this.talking ? 6.4 : 4.4;
      if (pose === "cheer") {
        const p = Math.sin(t * 7.6);
        r.armLBone.rotation = restArmL + 0.48 + p * 0.18;
        r.forearmLBone.rotation = 0.42 + p * 0.28;
        r.armRBone.rotation = restArmR - 0.48 - p * 0.18;
        r.forearmRBone.rotation = -0.42 - p * 0.28;
      } else if (isPanic) {
        const sh = Math.sin(t * 24.0);
        r.armLBone.rotation = restArmL + 0.30 + sh * 0.18;
        r.forearmLBone.rotation = 0.34 - sh * 0.24;
        r.armRBone.rotation = restArmR - 0.30 + sh * 0.18;
        r.forearmRBone.rotation = -0.34 - sh * 0.24;
      } else if (pose === "curious_tilt") {
        r.armLBone.rotation = restArmL + 0.26 + Math.sin(t * 2.8) * 0.08;
        r.forearmLBone.rotation = 0.44 + Math.sin(t * 2.8 - 0.5) * 0.12;
        r.armRBone.rotation = restArmR - 0.08 + Math.sin(t * 2.6 - 0.4) * 0.08;
        r.forearmRBone.rotation = -0.10 + Math.sin(t * 2.6 - 0.9) * 0.10;
      } else {
        // Default lively greeting wave + calm relaxed arm sway while being petted
        const patFlut = pet > 0.04 ? Math.sin(t * 3.0) * 0.08 * pet : 0;
        r.armLBone.rotation = restArmL + 0.22 + Math.sin(t * waveFreq) * 0.10 + patFlut * 0.5;
        r.forearmLBone.rotation = 0.24 + Math.sin(t * waveFreq - 0.45) * 0.26 + patFlut;
        if (this.talking) {
          r.armRBone.rotation = restArmR - 0.22 + Math.sin(t * 5.6) * 0.10;
          r.forearmRBone.rotation = -0.28 + Math.sin(t * 5.6 - 0.5) * 0.22;
        } else {
          r.armRBone.rotation = restArmR - 0.10 + Math.sin(t * 3.0 - 0.6) * 0.08 - patFlut * 0.4;
          r.forearmRBone.rotation = -0.12 + Math.sin(t * 3.0 - 1.1) * 0.10 - patFlut * 0.8;
        }
      }
      if (typeof this._debugArmPose === "number") {
        const dp = this._debugArmPose;
        r.armLBone.rotation = restArmL + (dp > 0 ? 0.48 : 0.14);
        r.forearmLBone.rotation = dp > 0 ? 0.66 : -0.10;
        r.armRBone.rotation = restArmR + (dp > 0 ? -0.44 : -0.10);
        r.forearmRBone.rotation = dp > 0 ? -0.58 : 0.06;
      }
    } else {
      const armAmp = isFullRig ? 0.45 : 1.0;
      if (pose === "cheer") {
        const p = Math.sin(t * 7.6);
        r.armLBone.rotation = restArmL + (0.28 + p * 0.24) * armAmp;
        r.armRBone.rotation = restArmR + (-0.32 - p * 0.24) * armAmp;
      } else if (isPanic) {
        const sh = Math.sin(t * 26.0);
        r.armLBone.rotation = restArmL + (0.18 + sh * 0.12) * armAmp;
        r.armRBone.rotation = restArmR + (-0.18 + sh * 0.12) * armAmp;
      } else if (pose === "curious_tilt") {
        r.armLBone.rotation = restArmL + (-0.12 + Math.sin(t * 2.8) * 0.10) * armAmp;
        r.armRBone.rotation = restArmR + (0.08 + Math.sin(t * 2.8 - 0.4) * 0.08) * armAmp;
      } else {
        const waveFreq = this.talking ? 6.4 : 4.4;
        r.armLBone.rotation = restArmL + (Math.sin(t * waveFreq) * 0.26 - 0.06) * armAmp;
        r.armRBone.rotation = restArmR + (Math.sin(t * 3.1 - 0.6) * 0.12) * armAmp;
      }
    }

    // 4. Secondary pendulum physics on hair locks, back hair, braid, tail, hagoromo & crown!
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

    r.sideLBone.rotation = this.hairLag.rot * (isFullRig ? 0.6 : 1.0);
    r.sideRBone.rotation = this.hairLag.rot * (isFullRig ? 0.55 : 0.92);
    r.backBone.rotation = targetHeadRot * 0.35 + this.hairLag.rot * (isFullRig ? 0.45 : 0.72);
    r.backBone.position.x = r.neckBone.position.x + this.hairLag.x * 0.35;
    r.backBone.position.y = r.neckBaseY + (r.neckBone.position.y - r.neckBaseY) * 0.75;

    if (r.tailBone) {
      const wagFreq = pet > 0.04 ? 3.6 : 2.1;
      const wagAmp = pet > 0.04 ? 0.16 : 0.095;
      r.tailBone.rotation = Math.sin(t * wagFreq - 0.9) * wagAmp + this.hairLag.rot * 0.25 + (isPanic ? Math.sin(t * 18) * 0.06 : 0);
    }
    if (r.hagoromoBone) {
      r.hagoromoBone.position.y = r.hagoromoBaseY + Math.sin(t * 1.9 + 0.4) * 5.5;
      r.hagoromoBone.rotation = Math.sin(t * 1.4) * 0.032 + this.hairLag.rot * 0.14;
    }

    const targetCrownRot = -targetHeadRot * 0.55 + Math.sin(t * 3.1 - 0.8) * (isFullRig ? 0.04 : 0.08);
    this.crownLag.vrot += ((targetCrownRot - this.crownLag.rot) * 44 - this.crownLag.vrot * 5.4) * dt;
    this.crownLag.rot = clamp(this.crownLag.rot + this.crownLag.vrot * dt, -0.35, 0.35);
    r.crownBone.rotation = this.crownLag.rot;

    // 5. Head mesh interior facial micro-animation + Layered Live2D-style Eyes & Mouth!
    this.blinkTimer -= dt;
    if (this.blinkTimer <= 0) {
      this.blinkPhase = 0.14;
      this.blinkTimer = 2.5 + Math.random() * 2.2;
    } else if (this.blinkPhase > 0) {
      this.blinkPhase = Math.max(0, this.blinkPhase - dt);
    }
    const rawBlink = this.blinkPhase > 0 ? Math.sin((this.blinkPhase / 0.14) * Math.PI) : 0;
    const blinkAmt = typeof this._debugBlink === "number" ? this._debugBlink : rawBlink;
    const petSt = clamp((pet - 0.15) / 0.33, 0, 1);
    const petSmile = petSt * petSt * (3 - 2 * petSt);
    const smileAmt = Math.max(petSmile, pose === "cheer" && !isPanic ? 0.85 : 0);
    if (this.talking) this.talkPhase += dt * 16.5;
    const mouthOpenNorm = this.talking ? Math.max(0, Math.sin(this.talkPhase)) : 0;
    const mouthOpen = mouthOpenNorm * (isFullRig ? 3.8 : 5.0);

    if (r.rigMeta.hasLayeredEyes && r.irisLSpr && r.irisRSpr) {
      const el = r.rigMeta.eyeLayer || { maxDX: 6.2, maxDY: 3.8 };
      const sc = r.scale || (r.renderW / (r.rigMeta.width || 720));
      const saccX = Math.sin(t * 1.7) * 0.35 + Math.sin(t * 4.3) * 0.15;
      const saccY = Math.cos(t * 2.1) * 0.25;
      const ix = clamp(this.smoothPX * el.maxDX + saccX, -el.maxDX, el.maxDX) * sc;
      const iy = clamp(this.smoothPY * el.maxDY + saccY, -el.maxDY, el.maxDY) * sc;
      r.irisLSpr.position.set(-r.neckPx + ix, -r.neckPy + iy);
      r.irisRSpr.position.set(-r.neckPx + ix, -r.neckPy + iy);
      r.eyeWhitesSpr.visible = !isPanic;
      r.irisLSpr.visible = !isPanic;
      r.irisRSpr.visible = !isPanic;
      if (r.mouthClosedSpr) {
        r.mouthClosedSpr.visible = !isPanic;
        r.mouthClosedSpr.alpha = clamp(1.0 - (mouthOpenNorm - 0.14) / 0.28, 0, 1);
      }
      if (r.headSmileSpr) {
        r.headSmileSpr.visible = !isPanic && smileAmt > 0.02;
        r.headSmileSpr.alpha = clamp(smileAmt, 0, 1);
      }
      if (r.headBlinkSpr) {
        r.headBlinkSpr.visible = !isPanic && smileAmt <= 0.18 && blinkAmt > 0.05;
        r.headBlinkSpr.alpha = clamp((blinkAmt - 0.12) / 0.55, 0, 1);
      }
    }

    const fm = r.rigMeta.face || { eyeL: [0.40, 0.50], eyeR: [0.60, 0.50], mouth: [0.50, 0.61], center: [0.50, 0.50] };
    const eyeR = fm.eyeRadius || 0.045;
    const mouthR = fm.mouthRadius || 0.055;
    const faceR = fm.faceRadius || 0.18;
    const buf = r.headMesh.geometry.getBuffer("aVertexPosition");
    const out = buf.data;
    const base = r.headMesh._baseVerts;
    const uvs = r.headMesh._uvs;
    const effBlink = (r.rigMeta.hasLayeredEyes && r.headBlinkSpr) ? 0 : (pet > 0.18 ? clamp(pet * 1.05, 0, 1) : blinkAmt);
    for (let i = 0; i < uvs.length; i += 2) {
      const u = uvs[i], v = uvs[i + 1];
      let dx = this.smoothPX * (isFullRig ? 3.2 : 6.0) * gauss(u, v, fm.center[0], fm.center[1], faceR);
      let dy = this.smoothPY * (isFullRig ? 2.0 : 3.8) * gauss(u, v, fm.center[0], fm.center[1], faceR);
      if (effBlink > 0.01 && !isPanic) {
        dy += (gauss(u, v, fm.eyeL[0], fm.eyeL[1] - eyeR * 0.3, eyeR) + gauss(u, v, fm.eyeR[0], fm.eyeR[1] - eyeR * 0.3, eyeR)) * effBlink * (isFullRig ? 6.5 : 11.0);
      }
      if (mouthOpen > 0.1 && !(r.rigMeta.hasLayeredEyes && r.mouthClosedSpr)) {
        dy += gauss(u, v, fm.mouth[0], fm.mouth[1] + mouthR * 0.35, mouthR) * mouthOpen;
      }
      out[i] = base[i] + dx;
      out[i + 1] = base[i + 1] + dy;
    }
    buf.update();

    // 6. Optional floating halo (Antigravity-chan SD only!)
    if (r.haloSpr) {
      r.haloSpr.position.set(
        r.neckBone.position.x * 0.5 + targetHeadRot * 72 + this.smoothPX * 4.0,
        -r.renderH + 44 + Math.sin(t * 2.9) * 3.5 + (r.neckBone.position.y - r.neckBaseY)
      );
      r.haloSpr.rotation = targetHeadRot * 0.65;
    }
  }
}
