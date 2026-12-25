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

function smoothstep(e0, e1, x) {
  const t = clamp((x - e0) / (e1 - e0), 0, 1);
  return t * t * (3 - 2 * t);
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
    this.gripHandsCache = new Map();
    this.activeGripHands = null;
    this.activeGripHandL = null;
    this.activeGripHandR = null;
    this.ledgeMask = null;
    this.peekMode = "none";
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
    this._lastHeadZDeg = 0;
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
      this.app.ticker.add(() => {
        if (!this.active || !this.activeHalo || !this.currentModel) return;
        if (this.currentFraming?.haloAttachToEyes || this.currentFraming?.haloTrackEyes) {
          this._updateHalo(this.currentModel.internalModel?.coreModel);
        }
      }, this, PIXI.UPDATE_PRIORITY.LOW);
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

  _findEyeDrawableIndices(model) {
    if (model._agEyeIdx) return model._agEyeIdx;
    const internal = model?.internalModel;
    const core = internal?.coreModel;
    if (!internal || typeof internal.getDrawableBounds !== "function" || !core) return null;
    const ids = (typeof core.getDrawableIds === "function" ? core.getDrawableIds() : null)
      || core._model?.drawables?.ids
      || [];
    const findId = (name) => {
      for (let i = 0; i < ids.length; i++) {
        if (ids[i] === name) return i;
      }
      return -1;
    };
    let idxR = findId("ArtMeshEyewhiteR");
    let idxL = findId("ArtMeshEyewhiteL");
    if (idxR < 0 || idxL < 0) {
      idxR = findId("ArtMeshIridesR");
      idxL = findId("ArtMeshIridesL");
    }
    if (idxR < 0 || idxL < 0) return null;
    model._agEyeIdx = { idxR, idxL };
    return model._agEyeIdx;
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

    const attachEyes = Boolean(this.currentFraming.haloAttachToEyes || this.currentFraming.haloTrackEyes);
    const model = this.currentModel;
    const internal = model?.internalModel;
    const PIXI = window.PIXI;
    if (attachEyes && model && internal && typeof internal.getDrawableBounds === "function" && PIXI && this.app) {
      const pair = this._findEyeDrawableIndices(model);
      if (pair) {
        const bR = internal.getDrawableBounds(pair.idxR);
        const bL = internal.getDrawableBounds(pair.idxL);
        if (bR && bL && bR.width > 1 && bL.width > 1) {
          const pR = this.app.stage.toLocal(new PIXI.Point(bR.x + bR.width * 0.5, bR.y + bR.height * 0.5), model);
          const pL = this.app.stage.toLocal(new PIXI.Point(bL.x + bL.width * 0.5, bL.y + bL.height * 0.5), model);
          const [leftPt, rightPt] = pL.x <= pR.x ? [pL, pR] : [pR, pL];
          const dx = rightPt.x - leftPt.x;
          const dy = rightPt.y - leftPt.y;
          const eyeDist = Math.hypot(dx, dy);
          if (Number.isFinite(eyeDist) && eyeDist > 12) {
            const mx = 0.5 * (leftPt.x + rightPt.x);
            const my = 0.5 * (leftPt.y + rightPt.y) + (this.currentFraming.haloEyeOffsetY ?? 1.5);
            const scaleMul = this.currentFraming.haloScaleMul ?? 1.04;
            const tw = Math.max(1, halo.texture?.orig?.width || halo.texture?.width || 360);
            const th = Math.max(1, halo.texture?.orig?.height || halo.texture?.height || 128);
            const targetW = (eyeDist / 0.4778) * scaleMul;
            const targetH = ((190 * Math.abs(model.scale.y || 1) / 0.4778) * (th / tw)) * scaleMul;
            halo.scale.set(targetW / tw, targetH / th);
            halo.position.set(mx, my);
            halo.rotation = Math.atan2(dy, dx);
            halo.alpha = 1.0;
            halo.visible = true;
            if (halo.parent && this.app) {
              this.app.stage.setChildIndex(halo, this.app.stage.children.length - 1);
            }
            window.__LAST_HALO_DEBUG__ = {
              url: halo._agUrl || "",
              mode: "eye-bounds",
              x: Math.round(halo.x * 10) / 10,
              y: Math.round(halo.y * 10) / 10,
              eyeL: [Math.round(leftPt.x * 10) / 10, Math.round(leftPt.y * 10) / 10],
              eyeR: [Math.round(rightPt.x * 10) / 10, Math.round(rightPt.y * 10) / 10],
              w: Math.round(halo.width * 10) / 10,
              h: Math.round(halo.height * 10) / 10,
              rotDeg: Math.round((halo.rotation * 180 / Math.PI) * 10) / 10,
              ax: Math.round(ax * 10) / 10,
              ay: Math.round(ay * 10) / 10,
              vis: halo.visible,
              alpha: 1,
              par: Boolean(halo.parent),
              valid: Boolean(halo.texture?.baseTexture?.valid),
            };
            return;
          }
        }
      }
    }

    const baseX = 180 + (this.currentFraming.haloOffsetX ?? 0);
    const baseY = 76 + (this.currentFraming.haloOffsetY ?? 0);
    const rigid = Boolean(this.currentFraming.haloRigidScaleY);
    const fullMul = this.viewH === 540 ? 0.55 : 1.0;
    const bob = rigid ? 0 : Math.sin(this.totalTime * 2.5) * 3.5 * fullMul;
    const nx = baseX + ax * (rigid ? 0.95 : 0.55) * fullMul;
    const ny = baseY - ay * (rigid ? 0.72 : 0.35) * fullMul - by * 0.35 * fullMul - breath * 2.5 * fullMul + bob;
    halo.position.set(Number.isFinite(nx) ? nx : baseX, Number.isFinite(ny) ? ny : baseY);
    const rot = (az * Math.PI) / 180 * (rigid ? 0.85 : 0.55) + (rigid ? 0 : 0.025 * Math.sin(this.totalTime * 1.6));
    halo.rotation = Number.isFinite(rot) ? rot : 0;
    const baseScaleY = halo._agBaseScaleY || halo.scale.y || 1;
    halo.scale.y = rigid ? baseScaleY : baseScaleY * (1.0 + clamp(-ay / 90, -0.25, 0.25));
    halo.alpha = rigid ? 1.0 : (0.90 + 0.10 * Math.sin(this.totalTime * 4.2));
    halo.visible = true;
    if (halo.parent && this.app) {
      this.app.stage.setChildIndex(halo, this.app.stage.children.length - 1);
    }
    window.__LAST_HALO_DEBUG__ = {
      url: halo._agUrl || "",
      mode: "offset",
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
        // Gentle fox-ear spring micro-motion + relaxed ear droop when petted (no high-freq shake!)
        const p = ctrl.petLevel;
        const earBase = Math.sin(ctrl.totalTime * 2.4) * 0.16;
        const earPat = p > 0.02 ? (Math.sin(ctrl.totalTime * 2.8) * 0.14 - 0.28) * p : 0;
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
        if (p > 0.01) {
          const nuzzle = (ctrl.petDir * 5.2 + Math.sin(ctrl.totalTime * 2.6) * 2.8) * p;
          const smoothClose = smoothstep(0.14, 0.52, p);
          headZ += nuzzle;
          try { core.addParameterValueById("ParamAngleY", 3.8 * p); } catch {}
          try { core.addParameterValueById("ParamBrowLY", 0.30 * p); } catch {}
          try { core.addParameterValueById("ParamBrowRY", 0.30 * p); } catch {}
          try { core.setParameterValueById("ParamEyeLOpen", clamp(1.0 - smoothClose, 0, 1)); } catch {}
          try { core.setParameterValueById("ParamEyeROpen", clamp(1.0 - smoothClose, 0, 1)); } catch {}
          try { core.setParameterValueById("ParamEyeLSmile", smoothClose); } catch {}
          try { core.setParameterValueById("ParamEyeRSmile", smoothClose); } catch {}
          try { core.setParameterValueById("ParamCheek", clamp(p, 0, 1)); } catch {}
          try { core.setParameterValueById("ParamMouthForm", 0.85 * p); } catch {}
        }
        ctrl._lastHeadZDeg = headZ;
        if (bodyZ !== 0) { try { core.addParameterValueById("ParamBodyAngleZ", bodyZ); } catch {} }
        if (headZ !== 0) { try { core.addParameterValueById("ParamAngleZ", headZ); } catch {} }
      }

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
    if (modelSpec.haloUrl) {
      try {
        const hs = await this._loadHaloTexture(modelSpec.haloUrl);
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
    if (!model.parent) {
      this.app.stage.addChild(model);
    }
    model.visible = true;

    // Optional proportional ledge-gripping hands ("손만") for Live2D strictly on eye_peek / window_top_peek / side peeks!
    // Uses exact anatomical eye-distance ratios (eyeMidY = ledgeY - 0.66*E, handW = 0.88*E, handOffsetX = ±1.24*E).
    if (!this.ledgeMask) {
      this.ledgeMask = new PIXI.Graphics();
      this.app.stage.addChild(this.ledgeMask);
    }
    for (const oldSpr of [this.activeGripHands, this.activeGripHandL, this.activeGripHandR]) {
      if (oldSpr && oldSpr.parent) {
        oldSpr.visible = false;
        this.app.stage.removeChild(oldSpr);
      }
    }
    this.activeGripHands = null;
    this.activeGripHandL = null;
    this.activeGripHandR = null;

    const isEyePeek = (motion === "taskbar_eye_peek" || motion === "window_top_peek" || motion === "edge_peek_right" || motion === "edge_peek_left");
    this.peekMode = isEyePeek ? (motion === "edge_peek_right" ? "side_right" : (motion === "edge_peek_left" ? "side_left" : "eye")) : "none";
    this.ledgeMask.clear();
    const ledgeY = viewH - 10;

    if (isEyePeek) {
      // Scale Fubuki down to 0.78x so her head matches the taskbar peek frame cleanly (not giant!)
      model.scale.set(model.scale.x * 0.78, model.scale.y * 0.78);
      // Force calm Idle expression/motion BEFORE measuring eye bounds (prevents TapBody ear-tilt dipping eyes into taskbar!)
      const [idleGrp] = (() => {
        const defs = this._getMotionDefs(model, "Idle");
        return defs.length > 0 ? ["Idle", defs.length] : [null, 0];
      })();
      if (idleGrp) { try { model.motion(idleGrp, 0); } catch {} }
      try {
        const core0 = model.internalModel?.coreModel;
        if (core0 && typeof core0.setParameterValueById === "function") {
          core0.setParameterValueById("ParamAngleX", 0);
          core0.setParameterValueById("ParamAngleY", 0);
          core0.setParameterValueById("ParamAngleZ", 0);
          core0.setParameterValueById("ParamBodyAngleZ", 0);
        }
      } catch {}
      model.update(16);

      // Measure exact live pupil-to-pupil distance E in Pixi stage coordinates!
      let eyeDist = 64.0;
      let eyeMidX = 180.0;
      let eyeMidY = ledgeY - 46.0;
      const internal = model.internalModel;
      const pair = this._findEyeDrawableIndices(model);
      if (pair && internal && typeof internal.getDrawableBounds === "function" && this.app) {
        const bR = internal.getDrawableBounds(pair.idxR);
        const bL = internal.getDrawableBounds(pair.idxL);
        if (bR && bL && bR.width > 1 && bL.width > 1) {
          const pR = this.app.stage.toLocal(new PIXI.Point(bR.x + bR.width * 0.5, bR.y + bR.height * 0.5), model);
          const pL = this.app.stage.toLocal(new PIXI.Point(bL.x + bL.width * 0.5, bL.y + bL.height * 0.5), model);
          const d = Math.hypot(pR.x - pL.x, pR.y - pL.y);
          if (Number.isFinite(d) && d > 18) {
            eyeDist = d;
            eyeMidX = 0.5 * (pL.x + pR.x);
            eyeMidY = 0.5 * (pL.y + pR.y);
          }
        }
      }
      // Align eyes cleanly at `0.66 * E` (~43px) above ledge line so cheeks/nose/eyes are NEVER buried!
      const targetEyeY = ledgeY - 0.66 * eyeDist;
      model.position.y += (targetEyeY - eyeMidY);
      model.update(16);

      // Mount independent studio-painted left/right hands scaled precisely to `0.88 * E` at `eyeMidX ± 1.24 * E`!
      const handW = Math.max(40, Math.min(72, 0.88 * eyeDist));
      const handOffX = 1.24 * eyeDist;
      const loadShared = async (url) => {
        let sp = this.gripHandsCache.get(url);
        if (!sp) {
          sp = await this._loadHaloTexture(url);
          sp.anchor.set(0.5, 57 / 92);
          this.gripHandsCache.set(url, sp);
        }
        return sp;
      };
      try {
        const [sprL, sprR] = await Promise.all([
          loadShared("/models/shared_hands/hand_left.png"),
          loadShared("/models/shared_hands/hand_right.png"),
        ]);
        const twL = Math.max(1, sprL.texture?.orig?.width || 184);
        const twR = Math.max(1, sprR.texture?.orig?.width || 184);
        sprL.scale.set(handW / twL);
        sprR.scale.set(handW / twR);
        sprL.position.set(eyeMidX - handOffX, ledgeY);
        sprR.position.set(eyeMidX + handOffX, ledgeY);
        sprL.rotation = 0;
        sprR.rotation = 0;
        sprL.visible = true;
        sprR.visible = true;
        this.activeGripHandL = sprL;
        this.activeGripHandR = sprR;
        this.app.stage.addChild(sprL);
        this.app.stage.addChild(sprR);
        this.app.stage.setChildIndex(sprL, this.app.stage.children.length - 2);
        this.app.stage.setChildIndex(sprR, this.app.stage.children.length - 1);
        window.__LIVE2D_PEEK_DEBUG__ = {
          eyeDist: Math.round(eyeDist * 10) / 10,
          eyeMidX: Math.round(eyeMidX * 10) / 10,
          targetEyeY: Math.round(targetEyeY * 10) / 10,
          handW: Math.round(handW * 10) / 10,
          handLX: Math.round((eyeMidX - handOffX) * 10) / 10,
          handRX: Math.round((eyeMidX + handOffX) * 10) / 10,
        };
      } catch (err) {
        console.warn("[Live2D] shared hands load failed:", err);
      }

      this.ledgeMask.beginFill(0xffffff, 1);
      this.ledgeMask.drawRect(0, 0, SIZE, ledgeY);
      this.ledgeMask.endFill();
      model.mask = this.ledgeMask;
    } else {
      model.mask = null;
    }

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
    if (isEyePeek) {
      // Stay calm Idle during eye_peek so her head never tilts an eye below the taskbar ledge!
      const [grp] = pickMotion("Idle");
      if (grp) { try { model.motion(grp, 0); } catch {} }
    } else if (motion !== "idle") {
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
    if (this.activeHalo && this.app) {
      this.activeHalo.visible = false;
      this.app.stage.removeChild(this.activeHalo);
      this.activeHalo = null;
    }
    for (const spr of [this.activeGripHands, this.activeGripHandL, this.activeGripHandR]) {
      if (spr && this.app) {
        spr.visible = false;
        if (spr.parent) this.app.stage.removeChild(spr);
      }
    }
    this.activeGripHands = null;
    this.activeGripHandL = null;
    this.activeGripHandR = null;
    if (this.currentModel && this.app) {
      this.currentModel.mask = null;
      this.currentModel.visible = false;
      this.app.stage.removeChild(this.currentModel);
    }
    if (this.app) {
      this.app.ticker.stop();
    }
  }
}
