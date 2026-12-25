/**
 * Real Live2D Cubism 4 Character Controller (live2dcubismcore + pixi.js 6.5 + pixi-live2d-display 0.4)
 *
 * Drives official rigged .moc3 Live2D avatars (Antigravity-chan, Rice, Mao, Hiyori, or any custom .model3.json) with:
 * - Authentic Live2D mesh deformation, breathing, blinking, physics3.json hair/cloth simulation
 * - Directional gravity/wind physics when hanging upside-down or peeking sideways from screen edges
 * - Real motion3.json playback (Idle & TapBody groups) and exp3.json facial expressions
 * - Real-time lip-sync synced to the speech bubble typing animation
 * - Optional `hideParts` (e.g. hiding witch hat/wand) and head-tracking `haloUrl` sprite overlay
 * - 3 visual rendering styles: 'anime' (crisp high-res), 'pixel' (low-res pixelated canvas),
 *   and 'gekkiga' (high-contrast manga ink filter)
 */

function clamp(v, lo, hi) {
  return v < lo ? lo : v > hi ? hi : v;
}

const SIZE = 360;

export class Live2DController {
  constructor() {
    this.canvas = null;
    this.app = null;
    this.modelCache = new Map();
    this.haloCache = new Map();
    this.currentModel = null;
    this.currentUrl = null;
    this.activeHideParts = [];
    this.activeDefaultParams = null;
    this.activeHalo = null;
    this.activeLowerBody = null;
    this.activeWaist = null;
    this.activeTail = null;
    this.activeTailBase = null;
    this.activeLowerBase = null;
    this.activeWaistBase = null;
    this._lastDtSec = 1 / 120;
    this.active = false;
    this.styleMode = "anime";
    this.mood = "happy";
    this.anchor = "bottom";
    this.bubbleSide = "left";
    this.talking = false;
    this.talkPhase = 0;
    this.clipTime = 0;
    this.totalTime = 0;
    this.motionIdx = 0;
    this.expIdx = 0;
    this.viewH = SIZE;
    this.framingMode = "bust";
    this.petLevel = 0;
    this.petDir = 0;
    this.currentFraming = { scaleMul: 1.0, focusX: 0.5, focusY: 0.28, posX: 0, posY: 0 };
  }

  attach(canvasEl) {
    this.canvas = canvasEl;
  }

  _ensureApp(style, viewH = SIZE) {
    const PIXI = window.PIXI;
    if (!PIXI) {
      throw new Error("PIXI is not loaded");
    }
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
    } else if (this.viewH !== viewH || Math.abs((this.app.renderer.resolution || 1) - targetRes) > 0.01) {
      this.viewH = viewH;
      this.app.renderer.resolution = targetRes;
      this.app.renderer.resize(SIZE, viewH);
    }
  }

  _computeWindVector(anchor, t, ct, includeImpulse = true) {
    const imp = includeImpulse && ct < 0.8 ? Math.exp(-4.2 * ct) * Math.cos(9.5 * ct) : 0;
    if (anchor === "left") {
      return { x: -2.15 + 0.14 * Math.sin(t * 2.0), y: -0.68 - 0.55 * imp };
    }
    if (anchor === "right") {
      return { x: 2.15 + 0.14 * Math.sin(t * 2.0), y: -0.68 - 0.55 * imp };
    }
    if (anchor === "top") {
      const asym = this.bubbleSide === "left" ? 0.36 : -0.36;
      return { x: asym + 0.28 * Math.sin(t * 1.5), y: -2.35 + 0.55 * imp };
    }
    if (anchor === "bl") {
      return { x: -0.32 + 0.08 * Math.sin(t * 1.8), y: -0.75 * imp };
    }
    if (anchor === "br") {
      return { x: 0.32 + 0.08 * Math.sin(t * 1.8), y: -0.75 * imp };
    }
    return { x: 0.07 * Math.sin(t * 1.6), y: -0.80 * imp };
  }

  _applyPhysicsOptions(model, t, ct, includeImpulse = true) {
    const phys = model?.internalModel?.physics;
    if (!phys) return;
    const opts = phys._options || (typeof phys.getOption === "function" ? phys.getOption() : null);
    if (!opts) return;
    if (opts.gravity) {
      opts.gravity.x = 0;
      opts.gravity.y = -1;
    }
    const w = this._computeWindVector(this.anchor, t, ct, includeImpulse);
    if (opts.wind) {
      opts.wind.x = w.x;
      opts.wind.y = w.y;
    }
  }

  _updateHalo(core) {
    const halo = this.activeHalo;
    if (!halo || !this.active || !core) return;
    let ax = 0, ay = 0, az = 0, bx = 0, by = 0, bz = 0, breath = 0;
    try { const v = core.getParameterValueById("ParamAngleX"); if (Number.isFinite(v)) ax = clamp(v, -30, 30); } catch {}
    try { const v = core.getParameterValueById("ParamAngleY"); if (Number.isFinite(v)) ay = clamp(v, -30, 30); } catch {}
    try { const v = core.getParameterValueById("ParamAngleZ"); if (Number.isFinite(v)) az = clamp(v, -30, 30); } catch {}
    try { const v = core.getParameterValueById("ParamBodyAngleX"); if (Number.isFinite(v)) bx = clamp(v, -15, 15); } catch {}
    try { const v = core.getParameterValueById("ParamBodyAngleY"); if (Number.isFinite(v)) by = clamp(v, -10, 10); } catch {}
    try { const v = core.getParameterValueById("ParamBodyAngleZ"); if (Number.isFinite(v)) bz = clamp(v, -15, 15); } catch {}
    try { const v = core.getParameterValueById("ParamBreath"); if (Number.isFinite(v)) breath = clamp(v, 0, 1); } catch {}

    const baseX = 180 + (this.currentFraming.haloOffsetX ?? 0);
    const baseY = 76 + (this.currentFraming.haloOffsetY ?? 0);
    const rigid = Boolean(this.currentFraming.haloRigidScaleY);
    const trackEyes = Boolean(this.currentFraming.haloTrackEyes);
    const fullMul = this.viewH === 540 ? 0.55 : 1.0;
    const bob = (rigid || trackEyes) ? 0 : Math.sin(this.totalTime * 2.5) * 3.5 * fullMul;
    const nx = trackEyes
      ? baseX + (ax * 0.92 + bx * 0.35) * fullMul
      : baseX + ax * (rigid ? 0.95 : 0.55) * fullMul;
    const ny = trackEyes
      ? baseY - (ay * 0.78 + by * 0.35) * fullMul - breath * 2.2 * fullMul
      : baseY - ay * (rigid ? 0.72 : 0.35) * fullMul - by * 0.35 * fullMul - breath * 2.5 * fullMul + bob;
    halo.position.set(Number.isFinite(nx) ? nx : baseX, Number.isFinite(ny) ? ny : baseY);
    const rot = trackEyes
      ? ((az + bz * 0.35) * Math.PI) / 180 * 0.92
      : (az * Math.PI) / 180 * (rigid ? 0.85 : 0.55) + (rigid ? 0 : 0.025 * Math.sin(this.totalTime * 1.6));
    halo.rotation = Number.isFinite(rot) ? rot : 0;
    const baseScaleY = halo._agBaseScaleY || halo.scale.y || 1;
    halo.scale.y = (rigid || trackEyes) ? baseScaleY : baseScaleY * (1.0 + clamp(-ay / 90, -0.25, 0.25));
    halo.alpha = (rigid || trackEyes) ? 1.0 : (0.90 + 0.10 * Math.sin(this.totalTime * 4.2));
    halo.visible = true;
    if (halo.parent && this.app) {
      this.app.stage.setChildIndex(halo, this.app.stage.children.length - 1);
    }
    window.__LAST_HALO_DEBUG__ = {
      url: halo._agUrl || "",
      x: Math.round(halo.x),
      y: Math.round(halo.y),
      w: Math.round(halo.width),
      h: Math.round(halo.height),
      ax: Math.round(ax * 10) / 10,
      ay: Math.round(ay * 10) / 10,
      vis: halo.visible,
      alpha: Math.round(halo.alpha * 100) / 100,
      par: Boolean(halo.parent),
      valid: Boolean(halo.texture?.baseTexture?.valid),
    };
  }

  _updateBodyExt(core) {
    if (!this.active || this.viewH !== 540 || !core) return;
    let bx = 0, bz = 0, breath = 0;
    try { const v = core.getParameterValueById("ParamBodyAngleX"); if (Number.isFinite(v)) bx = clamp(v, -15, 15); } catch {}
    try { const v = core.getParameterValueById("ParamBodyAngleZ"); if (Number.isFinite(v)) bz = clamp(v, -15, 15); } catch {}
    try { const v = core.getParameterValueById("ParamBreath"); if (Number.isFinite(v)) breath = clamp(v, 0, 1); } catch {}

    if (this.activeLowerBody && this.activeLowerBase) {
      const lb = this.activeLowerBody;
      const cfg = this.activeLowerBase;
      lb.position.set(cfg.x + bx * 0.28, cfg.y - breath * 1.4);
      lb.rotation = (bz * Math.PI) / 180 * 0.16;
      lb.scale.set(cfg.sx, cfg.sy * (1.0 + breath * 0.008));
      lb.visible = true;
    }
    if (this.activeWaist && this.activeWaistBase) {
      const ws = this.activeWaist;
      const cfg = this.activeWaistBase;
      ws.position.set(cfg.x + bx * 0.28, cfg.y - breath * 1.4);
      ws.rotation = (bz * Math.PI) / 180 * 0.16;
      ws.visible = true;
      if (ws.parent && this.app) {
        const idx = this.activeHalo && this.activeHalo.parent ? this.app.stage.children.length - 2 : this.app.stage.children.length - 1;
        this.app.stage.setChildIndex(ws, Math.max(0, idx));
      }
    }
    if (this.activeTail && this.activeTailBase) {
      const tl = this.activeTail;
      const cfg = this.activeTailBase;
      const wagFreq = this.petLevel > 0.05 ? 8.8 : 2.8;
      const wagAmp = this.petLevel > 0.05 ? 0.24 : 0.11;
      tl.position.set(cfg.x + bx * 0.22, cfg.y - breath * 1.2);
      tl.rotation = Math.sin(this.totalTime * wagFreq) * wagAmp + (bz * Math.PI) / 180 * 0.22;
      tl.visible = true;
    }
  }

  _bindPhysicsAndLipSync(model) {
    if (model._agHooksBound) return;
    model._agHooksBound = true;
    const ctrl = this;
    const internal = model.internalModel;
    if (!internal || typeof internal.on !== "function") return;

    internal.on("afterMotionUpdate", () => {
      if (ctrl.currentModel !== model || !ctrl.active) return;
      const dtSec = Math.min(((ctrl.app?.ticker?.elapsedMS) || 8.33) / 1000, 0.05);
      ctrl._lastDtSec = dtSec;
      ctrl.totalTime += dtSec;
      ctrl.clipTime += dtSec;
      ctrl._applyPhysicsOptions(model, ctrl.totalTime, ctrl.clipTime, true);
    });

    internal.on("beforeModelUpdate", () => {
      if (ctrl.currentModel !== model || !ctrl.active) return;
      const core = internal.coreModel;
      if (!core) return;

      // Apply per-model hidden parts (e.g. remove witch hat/wand/rabbit on Antigravity-chan!)
      if (ctrl.activeHideParts.length > 0 && typeof core.setPartOpacityById === "function") {
        for (const pid of ctrl.activeHideParts) {
          try { core.setPartOpacityById(pid, 0); } catch {}
        }
      }

      // Apply per-model default parameter overrides (e.g. Fubuki Chibi proportion or Kurokami hairpin off!)
      if (ctrl.activeDefaultParams && typeof core.setParameterValueById === "function") {
        for (const [paramId, val] of Object.entries(ctrl.activeDefaultParams)) {
          try { core.setParameterValueById(paramId, Number(val)); } catch {}
        }
      }

      // dt-independent lip-sync (runs identically at 60 or 120 FPS!)
      if (ctrl.talking && typeof core.setParameterValueById === "function") {
        ctrl.talkPhase += (ctrl._lastDtSec || (1 / 120)) * 16.5;
        const open = clamp(
          0.18 + 0.58 * Math.abs(Math.sin(ctrl.talkPhase)) + 0.20 * Math.sin(ctrl.talkPhase * 2.3),
          0,
          1
        );
        try { core.setParameterValueById("ParamMouthOpenY", open); } catch {}
        try { core.setParameterValueById("ParamA", open); } catch {}
      }

      if (typeof core.addParameterValueById === "function") {
        // Lively fox-ear spring micro-motion (no-op on models without these params)
        const earBase = Math.sin(ctrl.totalTime * 3.4) * 0.22;
        const earPat = ctrl.petLevel > 0.04 ? Math.sin(ctrl.totalTime * 11.0) * 0.45 * ctrl.petLevel : 0;
        try { core.addParameterValueById("ParamEarSpringL", earBase + earPat); } catch {}
        try { core.addParameterValueById("ParamEarSpringR", -earBase * 0.85 - earPat); } catch {}
        let bodyZ = 0;
        let headZ = 0;
        if (ctrl.anchor === "bl") { bodyZ = -5; headZ = -6; }
        else if (ctrl.anchor === "br") { bodyZ = 5; headZ = 6; }
        else if (ctrl.anchor === "left") { bodyZ = -6; headZ = -10; }
        else if (ctrl.anchor === "right") { bodyZ = 6; headZ = 10; }
        else if (ctrl.anchor === "top") {
          bodyZ = 3 * Math.sin(ctrl.totalTime * 1.5);
          headZ = 5 * Math.sin(ctrl.totalTime * 1.5);
        }
        if (ctrl.petLevel > 0.04) {
          const p = ctrl.petLevel;
          const nuzzle = (ctrl.petDir || Math.sin(ctrl.totalTime * 6.5)) * 9.0 * p;
          headZ += nuzzle;
          try { core.addParameterValueById("ParamAngleY", 5.0 * p); } catch {}
          try { core.setParameterValueById("ParamEyeLOpen", clamp(1.0 - 0.92 * p, 0, 1)); } catch {}
          try { core.setParameterValueById("ParamEyeROpen", clamp(1.0 - 0.92 * p, 0, 1)); } catch {}
          try { core.setParameterValueById("ParamEyeLSmile", clamp(p, 0, 1)); } catch {}
          try { core.setParameterValueById("ParamEyeRSmile", clamp(p, 0, 1)); } catch {}
          try { core.setParameterValueById("ParamCheek", clamp(p * 1.1, 0, 1)); } catch {}
          try { core.setParameterValueById("ParamMouthForm", 1.0); } catch {}
        }
        if (bodyZ !== 0) { try { core.addParameterValueById("ParamBodyAngleZ", bodyZ); } catch {} }
        if (headZ !== 0) { try { core.addParameterValueById("ParamAngleZ", headZ); } catch {} }
      }

      ctrl._updateBodyExt(core);
      ctrl._updateHalo(core);
    });
  }

  _applyFraming(model, framing = {}, viewH = SIZE) {
    const scaleMul = framing.scaleMul ?? 1.0;
    const focusX = framing.focusX ?? 0.5;
    const focusY = framing.focusY ?? 0.28;
    const posX = framing.posX ?? 0;
    const posY = framing.posY ?? 0;

    model.scale.set(1);
    const internal = model.internalModel || {};
    const baseW = internal.originalWidth || internal.width || model.width || 1000;
    const baseH = internal.originalHeight || internal.height || model.height || 1000;
    const baseScale = viewH === 540
      ? Math.min(SIZE / baseW, viewH / baseH) * scaleMul
      : Math.max(SIZE / baseW, SIZE / baseH) * scaleMul;
    model.scale.set(baseScale);

    model.anchor.set(focusX, focusY);
    model.position.set(180 + posX, viewH / 2 + posY);
  }

  async _loadHaloTexture(haloUrl) {
    const PIXI = window.PIXI;
    let sprite = this.haloCache.get(haloUrl);
    if (!sprite) {
      const tex = await new Promise((resolve, reject) => {
        const img = new Image();
        img.onload = () => resolve(PIXI.Texture.from(img));
        img.onerror = () => reject(new Error(`halo load failed: ${haloUrl}`));
        img.src = haloUrl;
      });
      sprite = new PIXI.Sprite(tex);
      sprite.anchor.set(0.5, 0.5);
      this.haloCache.set(haloUrl, sprite);
    }
    return sprite;
  }

  async _ensureHalo(haloUrl) {
    if (!haloUrl) {
      if (this.activeHalo && this.app) this.app.stage.removeChild(this.activeHalo);
      this.activeHalo = null;
      return;
    }
    const sprite = await this._loadHaloTexture(haloUrl);
    sprite._agUrl = haloUrl;
    const tw = Math.max(1, sprite.texture?.orig?.width || sprite.texture?.width || 100);
    const th = Math.max(1, sprite.texture?.orig?.height || sprite.texture?.height || 100);
    const targetW = this.currentFraming.haloWidth ?? 124;
    const targetH = this.currentFraming.haloHeight ?? 30;
    sprite.scale.set(targetW / tw, targetH / th);
    sprite._agBaseScaleY = sprite.scale.y;
    sprite.position.set(180 + (this.currentFraming.haloOffsetX ?? 0), 76 + (this.currentFraming.haloOffsetY ?? 0));
    sprite.alpha = 1.0;
    if (this.activeHalo && this.activeHalo !== sprite && this.app) {
      this.app.stage.removeChild(this.activeHalo);
    }
    this.activeHalo = sprite;
    if (!sprite.parent) this.app.stage.addChild(sprite);
    this.app.stage.setChildIndex(sprite, this.app.stage.children.length - 1);
    sprite.visible = true;
  }

  async _ensureBodyExt(modelSpec, useFull) {
    // Clean previous hybrid lower-body / waist / tail sprites
    if (this.activeLowerBody && this.app) {
      this.activeLowerBody.visible = false;
      this.app.stage.removeChild(this.activeLowerBody);
      this.activeLowerBody = null;
      this.activeLowerBase = null;
    }
    if (this.activeWaist && this.app) {
      this.activeWaist.visible = false;
      this.app.stage.removeChild(this.activeWaist);
      this.activeWaist = null;
      this.activeWaistBase = null;
    }
    if (this.activeTail && this.app) {
      this.activeTail.visible = false;
      this.app.stage.removeChild(this.activeTail);
      this.activeTail = null;
      this.activeTailBase = null;
    }
    if (!useFull || !modelSpec.lowerBodyUrl) return;

    const lbCfg = modelSpec.fullFraming?.lowerBody || {};
    const lbSpr = await this._loadHaloTexture(modelSpec.lowerBodyUrl);
    lbSpr.anchor.set(0.5, 0.0);
    const ltw = Math.max(1, lbSpr.texture?.orig?.width || lbSpr.texture?.width || 100);
    const lth = Math.max(1, lbSpr.texture?.orig?.height || lbSpr.texture?.height || 100);
    const lw = lbCfg.width ?? 230;
    const lh = lbCfg.height ?? Math.round((lth / ltw) * lw);
    const lsx = lw / ltw;
    const lsy = lh / lth;
    lbSpr.scale.set(lsx, lsy);
    const lx = 180 + (lbCfg.offsetX ?? 0);
    const ly = lbCfg.offsetY ?? 220;
    lbSpr.position.set(lx, ly);
    lbSpr.visible = true;
    this.activeLowerBody = lbSpr;
    this.activeLowerBase = { x: lx, y: ly, sx: lsx, sy: lsy };

    if (modelSpec.tailUrl) {
      const tlCfg = modelSpec.fullFraming?.tail || {};
      const tlSpr = await this._loadHaloTexture(modelSpec.tailUrl);
      tlSpr.anchor.set(0.22, 0.72);
      const ttw = Math.max(1, tlSpr.texture?.orig?.width || tlSpr.texture?.width || 100);
      const tth = Math.max(1, tlSpr.texture?.orig?.height || tlSpr.texture?.height || 100);
      const tw = tlCfg.width ?? 165;
      const th = tlCfg.height ?? Math.round((tth / ttw) * tw);
      tlSpr.scale.set(tw / ttw, th / tth);
      const tx = 180 + (tlCfg.offsetX ?? 24);
      const ty = tlCfg.offsetY ?? 402;
      tlSpr.position.set(tx, ty);
      tlSpr.visible = true;
      this.activeTail = tlSpr;
      this.activeTailBase = { x: tx, y: ty };
      this.app.stage.addChildAt(tlSpr, 0);
      this.app.stage.addChildAt(lbSpr, 1);
    } else {
      this.app.stage.addChildAt(lbSpr, 0);
    }

    if (modelSpec.waistUrl) {
      const wsCfg = modelSpec.fullFraming?.waist || {};
      const wsSpr = await this._loadHaloTexture(modelSpec.waistUrl);
      wsSpr.anchor.set(0.5, 0.5);
      const wtw = Math.max(1, wsSpr.texture?.orig?.width || wsSpr.texture?.width || 100);
      const wth = Math.max(1, wsSpr.texture?.orig?.height || wsSpr.texture?.height || 100);
      const ww = wsCfg.width ?? 176;
      const wh = wsCfg.height ?? Math.round((wth / wtw) * ww);
      wsSpr.scale.set(ww / wtw, wh / wth);
      const wx = 180 + (wsCfg.offsetX ?? 0);
      const wy = wsCfg.offsetY ?? 240;
      wsSpr.position.set(wx, wy);
      wsSpr.visible = true;
      this.activeWaist = wsSpr;
      this.activeWaistBase = { x: wx, y: wy };
      this.app.stage.addChild(wsSpr);
    }
  }

  async preload(modelSpec) {
    const PIXI = window.PIXI;
    if (!PIXI || !PIXI.live2d || !PIXI.live2d.Live2DModel) return;
    this._ensureApp(modelSpec.style || "anime", this.active ? this.viewH : SIZE);
    const url = modelSpec.model3;
    let model = this.modelCache.get(url);
    if (!model) {
      model = await PIXI.live2d.Live2DModel.from(url, { autoInteract: false });
      this._bindPhysicsAndLipSync(model);
      this.modelCache.set(url, model);
    }
    for (const extraUrl of [modelSpec.haloUrl, modelSpec.lowerBodyUrl, modelSpec.waistUrl, modelSpec.tailUrl]) {
      if (!extraUrl) continue;
      try {
        const hs = await this._loadHaloTexture(extraUrl);
        if (!this.active && this.app.renderer?.texture?.bind) {
          this.app.renderer.texture.bind(hs.texture.baseTexture);
        }
      } catch {}
    }
    if (!this.active) {
      const prevAlpha = model.alpha;
      model.alpha = 0;
      model.visible = true;
      this._applyFraming(model, modelSpec.framing || {}, this.viewH);
      if (!model.parent) this.app.stage.addChild(model);
      try { model.update(16); } catch {}
      try { this.app.renderer.render(this.app.stage); } catch {}
      model.alpha = prevAlpha;
      model.visible = false;
      this.app.stage.removeChild(model);
      this.app.ticker.stop();
    }
  }

  _getMotionDefs(model, group) {
    const defs = model.internalModel?.motionManager?.definitions;
    return (defs && Array.isArray(defs[group])) ? defs[group] : [];
  }

  _getExpressionDefs(model) {
    const defs = model.internalModel?.motionManager?.expressionManager?.definitions;
    return Array.isArray(defs) ? defs : [];
  }

  async loadAndPlay(modelSpec, mood, motion, bubbleSide, anchor = "bottom", framingMode = "bust") {
    const PIXI = window.PIXI;
    if (!PIXI || !PIXI.live2d || !PIXI.live2d.Live2DModel) {
      throw new Error("PIXI.live2d.Live2DModel is not available");
    }

    const useFull = (framingMode === "full" && Boolean(modelSpec.fullFraming));
    const viewH = useFull ? 540 : SIZE;
    this.styleMode = modelSpec.style || "anime";
    this.mood = mood || "happy";
    this.bubbleSide = bubbleSide || "left";
    this.anchor = anchor || "bottom";
    this.framingMode = useFull ? "full" : "bust";
    this.currentFraming = useFull ? modelSpec.fullFraming : (modelSpec.framing || {});
    this.activeHideParts = Array.isArray(modelSpec.hideParts) ? modelSpec.hideParts : [];
    this.activeDefaultParams = modelSpec.defaultParams || null;
    this._ensureApp(this.styleMode, viewH);

    const url = modelSpec.model3;
    let model = this.modelCache.get(url);
    if (!model) {
      model = await PIXI.live2d.Live2DModel.from(url, {
        autoInteract: false,
      });
      this._bindPhysicsAndLipSync(model);
      this.modelCache.set(url, model);
    }

    if (this.currentModel && this.currentModel !== model) {
      this.app.stage.removeChild(this.currentModel);
    }
    this.currentModel = model;
    this.currentUrl = url;
    this.active = true;
    this.talkPhase = 0;
    this.clipTime = 0;

    this._applyFraming(model, this.currentFraming, viewH);
    await this._ensureBodyExt(modelSpec, useFull);
    if (!model.parent) {
      this.app.stage.addChild(model);
    } else if (this.activeLowerBody) {
      const targetIdx = this.activeTail ? 2 : 1;
      this.app.stage.setChildIndex(model, Math.min(targetIdx, this.app.stage.children.length - 1));
    }
    model.visible = true;

    await this._ensureHalo(modelSpec.haloUrl || null);
    if (this.activeHalo && this.activeHalo.parent) {
      this.app.stage.setChildIndex(this.activeHalo, this.app.stage.children.length - 1);
    }
    window.__LAST_HALO_DEBUG__ = this.activeHalo ? {
      url: modelSpec.haloUrl,
      x: Math.round(this.activeHalo.x),
      y: Math.round(this.activeHalo.y),
      w: Math.round(this.activeHalo.width),
      h: Math.round(this.activeHalo.height),
      vis: this.activeHalo.visible,
      alpha: this.activeHalo.alpha,
      valid: Boolean(this.activeHalo.texture && this.activeHalo.texture.baseTexture && this.activeHalo.texture.baseTexture.valid),
    } : null;

    if (model.internalModel?.physics && model.internalModel?.coreModel) {
      this._applyPhysicsOptions(model, this.totalTime, 1.0, false);
      for (let k = 0; k < 10; k++) {
        try { model.internalModel.physics.evaluate(model.internalModel.coreModel, 0.016); } catch {}
      }
    }
    this.clipTime = 0;
    this.app.ticker.start();

    const initNx = bubbleSide === "left" ? -0.35 : 0.35;
    this.setPointer(initNx, -0.05);

    const expDefs = this._getExpressionDefs(model);
    if (expDefs.length > 0 && typeof model.expression === "function") {
      const findExp = (...names) => {
        const idx = expDefs.findIndex((d) => {
          const n = String(d?.Name || d?.name || "").toLowerCase();
          return names.some((k) => n.includes(k));
        });
        return idx >= 0 ? idx : -1;
      };
      if (this.mood === "panic") {
        const i = findExp("startled", "surprised", "sad", "concerned");
        model.expression(i >= 0 ? i : Math.min(expDefs.length - 1, Math.max(0, 3)));
      } else if (this.mood === "explain") {
        const i = findExp("smile", "neutral", "referencesmile");
        model.expression(i >= 0 ? i : 0);
      } else {
        const i = findExp("happy", "laugh", "smile");
        model.expression(i >= 0 ? i : 0);
      }
    }

    const pickMotion = (...groups) => {
      for (const g of groups) {
        const defs = this._getMotionDefs(model, g);
        if (defs.length > 0) return [g, defs.length];
      }
      return [null, 0];
    };
    if (motion !== "idle") {
      const [grp, cnt] = this.mood === "panic"
        ? pickMotion("Shake", "TapBody", "Tap", "Idle")
        : this.mood === "explain"
          ? pickMotion("Nod", "TapBody", "Tap", "Idle")
          : pickMotion("TapBody", "Tap", "Nod", "Idle");
      if (grp && cnt > 0) {
        const idx = this.motionIdx % cnt;
        this.motionIdx += 1;
        try { model.motion(grp, idx); } catch {}
      }
    } else {
      const [grp] = pickMotion("Idle");
      if (grp) { try { model.motion(grp, 0); } catch {} }
    }

    model.update(16);
    this._updateBodyExt(model.internalModel?.coreModel);
    this._updateHalo(model.internalModel?.coreModel);
    this.app.renderer.render(this.app.stage);
  }

  setTalking(v) {
    this.talking = Boolean(v);
    if (!this.talking && this.currentModel) {
      const core = this.currentModel.internalModel?.coreModel;
      if (core && typeof core.setParameterValueById === "function") {
        try { core.setParameterValueById("ParamMouthOpenY", 0); } catch {}
        try { core.setParameterValueById("ParamA", 0); } catch {}
      }
    }
  }

  setPetting(level, dir = 0) {
    this.petLevel = clamp(level || 0, 0, 1);
    this.petDir = clamp(dir || 0, -1, 1);
  }

  setPointer(nx, ny) {
    if (!this.active || !this.currentModel) return;
    if (typeof this.currentModel.focus !== "function") return;
    const x = 180 + clamp(nx, -1.5, 1.5) * 165;
    const y = 145 + clamp(ny, -1.5, 1.5) * 125;
    try {
      this.currentModel.focus(x, y);
    } catch {}
  }

  cycleMotion() {
    if (!this.active || !this.currentModel) return;
    const model = this.currentModel;
    const availGroups = ["TapBody", "Tap", "Nod", "Shake", "Idle"]
      .map((g) => ({ g, defs: this._getMotionDefs(model, g) }))
      .filter((x) => x.defs.length > 0);
    const flat = [];
    for (const x of availGroups) {
      for (let i = 0; i < x.defs.length; i++) flat.push([x.g, i]);
    }
    if (flat.length > 0) {
      const [g, idx] = flat[this.motionIdx % flat.length];
      this.motionIdx += 1;
      try { model.motion(g, idx); } catch {}
    }
    const expDefs = this._getExpressionDefs(model);
    if (expDefs.length > 0 && typeof model.expression === "function") {
      this.expIdx = (this.expIdx + 1) % expDefs.length;
      try { model.expression(this.expIdx); } catch {}
    }
  }

  stop() {
    this.active = false;
    this.talking = false;
    if (this.activeLowerBody && this.app) {
      this.activeLowerBody.visible = false;
      this.app.stage.removeChild(this.activeLowerBody);
      this.activeLowerBody = null;
      this.activeLowerBase = null;
    }
    if (this.activeWaist && this.app) {
      this.activeWaist.visible = false;
      this.app.stage.removeChild(this.activeWaist);
      this.activeWaist = null;
      this.activeWaistBase = null;
    }
    if (this.activeTail && this.app) {
      this.activeTail.visible = false;
      this.app.stage.removeChild(this.activeTail);
      this.activeTail = null;
      this.activeTailBase = null;
    }
    if (this.activeHalo && this.app) {
      this.activeHalo.visible = false;
      this.app.stage.removeChild(this.activeHalo);
      this.activeHalo = null;
    }
    if (this.currentModel && this.app) {
      this.currentModel.visible = false;
      this.app.stage.removeChild(this.currentModel);
    }
    if (this.app) {
      this.app.ticker.stop();
    }
  }
}
