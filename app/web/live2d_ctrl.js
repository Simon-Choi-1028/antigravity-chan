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
    this.activeHalo = null;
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
    this.currentFraming = { scaleMul: 1.0, focusX: 0.5, focusY: 0.28, posX: 0, posY: 0 };
  }

  attach(canvasEl) {
    this.canvas = canvasEl;
  }

  _ensureApp(style) {
    const PIXI = window.PIXI;
    if (!PIXI) {
      throw new Error("PIXI is not loaded");
    }
    const targetRes = Math.min(window.devicePixelRatio || 1, 2);
    if (!this.app) {
      this.app = new PIXI.Application({
        view: this.canvas,
        width: SIZE,
        height: SIZE,
        backgroundAlpha: 0,
        antialias: true,
        autoDensity: true,
        resolution: targetRes,
        preserveDrawingBuffer: true,
      });
      this.app.ticker.maxFPS = 60;
    } else if (Math.abs((this.app.renderer.resolution || 1) - targetRes) > 0.01) {
      this.app.renderer.resolution = targetRes;
      this.app.renderer.resize(SIZE, SIZE);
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
    let ax = 0, ay = 0, az = 0, by = 0, breath = 0;
    try { ax = core.getParameterValueById("ParamAngleX") || 0; } catch {}
    try { ay = core.getParameterValueById("ParamAngleY") || 0; } catch {}
    try { az = core.getParameterValueById("ParamAngleZ") || 0; } catch {}
    try { by = core.getParameterValueById("ParamBodyAngleY") || 0; } catch {}
    try { breath = core.getParameterValueById("ParamBreath") || 0; } catch {}

    const baseX = 180 + (this.currentFraming.haloOffsetX ?? 0);
    const baseY = 76 + (this.currentFraming.haloOffsetY ?? 0);
    const rigid = Boolean(this.currentFraming.haloRigidScaleY);
    const bob = rigid ? 0 : Math.sin(this.totalTime * 2.5) * 3.5;
    halo.position.set(
      baseX + ax * (rigid ? 0.95 : 0.55),
      baseY - ay * (rigid ? 0.72 : 0.35) - by * 0.35 - breath * 2.5 + bob
    );
    halo.rotation = (az * Math.PI) / 180 * (rigid ? 0.85 : 0.55) + (rigid ? 0 : 0.025 * Math.sin(this.totalTime * 1.6));
    const baseScaleY = halo._agBaseScaleY || 1;
    halo.scale.y = rigid ? baseScaleY : baseScaleY * (1.0 + clamp(-ay / 90, -0.25, 0.25));
    halo.alpha = rigid ? 1.0 : (0.90 + 0.10 * Math.sin(this.totalTime * 4.2));
  }

  _bindPhysicsAndLipSync(model) {
    if (model._agHooksBound) return;
    model._agHooksBound = true;
    const ctrl = this;
    const internal = model.internalModel;
    if (!internal || typeof internal.on !== "function") return;

    internal.on("afterMotionUpdate", () => {
      if (ctrl.currentModel !== model || !ctrl.active) return;
      const dtSec = Math.min(((ctrl.app?.ticker?.elapsedMS) || 16.67) / 1000, 0.05);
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

      if (ctrl.talking && typeof core.setParameterValueById === "function") {
        ctrl.talkPhase += 0.24;
        const open = clamp(
          0.18 + 0.58 * Math.abs(Math.sin(ctrl.talkPhase)) + 0.20 * Math.sin(ctrl.talkPhase * 2.3),
          0,
          1
        );
        try { core.setParameterValueById("ParamMouthOpenY", open); } catch {}
        try { core.setParameterValueById("ParamA", open); } catch {}
      }

      if (typeof core.addParameterValueById === "function") {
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
        if (bodyZ !== 0) { try { core.addParameterValueById("ParamBodyAngleZ", bodyZ); } catch {} }
        if (headZ !== 0) { try { core.addParameterValueById("ParamAngleZ", headZ); } catch {} }
      }

      ctrl._updateHalo(core);
    });
  }

  _applyFraming(model, framing = {}) {
    const scaleMul = framing.scaleMul ?? 1.0;
    const focusX = framing.focusX ?? 0.5;
    const focusY = framing.focusY ?? 0.28;
    const posX = framing.posX ?? 0;
    const posY = framing.posY ?? 0;

    model.scale.set(1);
    const internal = model.internalModel || {};
    const baseW = internal.originalWidth || internal.width || model.width || 1000;
    const baseH = internal.originalHeight || internal.height || model.height || 1000;
    const baseScale = Math.max(SIZE / baseW, SIZE / baseH) * scaleMul;
    model.scale.set(baseScale);

    model.anchor.set(focusX, focusY);
    model.position.set(180 + posX, 180 + posY);
  }

  async _ensureHalo(haloUrl) {
    if (!haloUrl) {
      if (this.activeHalo && this.app) this.app.stage.removeChild(this.activeHalo);
      this.activeHalo = null;
      return;
    }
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
    sprite.width = this.currentFraming.haloWidth ?? 124;
    sprite.height = this.currentFraming.haloHeight ?? 30;
    sprite._agBaseScaleY = sprite.scale.y;
    if (this.activeHalo && this.activeHalo !== sprite && this.app) {
      this.app.stage.removeChild(this.activeHalo);
    }
    this.activeHalo = sprite;
    if (!sprite.parent) this.app.stage.addChild(sprite);
    sprite.visible = true;
  }

  _getMotionDefs(model, group) {
    const defs = model.internalModel?.motionManager?.definitions;
    return (defs && Array.isArray(defs[group])) ? defs[group] : [];
  }

  _getExpressionDefs(model) {
    const defs = model.internalModel?.motionManager?.expressionManager?.definitions;
    return Array.isArray(defs) ? defs : [];
  }

  async loadAndPlay(modelSpec, mood, motion, bubbleSide, anchor = "bottom") {
    const PIXI = window.PIXI;
    if (!PIXI || !PIXI.live2d || !PIXI.live2d.Live2DModel) {
      throw new Error("PIXI.live2d.Live2DModel is not available");
    }

    this.styleMode = modelSpec.style || "anime";
    this.mood = mood || "happy";
    this.bubbleSide = bubbleSide || "left";
    this.anchor = anchor || "bottom";
    this.currentFraming = modelSpec.framing || {};
    this.activeHideParts = Array.isArray(modelSpec.hideParts) ? modelSpec.hideParts : [];
    this._ensureApp(this.styleMode);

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

    this._applyFraming(model, this.currentFraming);
    if (!model.parent) {
      this.app.stage.addChild(model);
    }
    model.visible = true;

    await this._ensureHalo(modelSpec.haloUrl || null);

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
    if (this.currentModel && this.app) {
      this.currentModel.visible = false;
      this.app.stage.removeChild(this.currentModel);
    }
    if (this.app) {
      this.app.ticker.stop();
    }
  }
}
