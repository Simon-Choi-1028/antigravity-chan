/**
 * Real Live2D Cubism 4 Character Controller (live2dcubismcore + pixi.js 6.5 + pixi-live2d-display 0.4)
 *
 * Drives official rigged .moc3 Live2D avatars (Rice, Mao, Hiyori, or any custom .model3.json) with:
 * - Authentic Live2D mesh deformation, breathing, blinking, physics3.json hair/cloth simulation
 * - Directional gravity/wind physics when hanging upside-down or peeking sideways from screen edges
 * - Real motion3.json playback (Idle & TapBody groups) and exp3.json facial expressions
 * - Real-time lip-sync synced to the speech bubble typing animation
 * - Cursor gaze tracking via model.focus(...) driving head, eyes, and physics follow-through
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
    this.currentModel = null;
    this.currentUrl = null;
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
    const targetRes = style === "pixel" ? 0.30 : Math.min(window.devicePixelRatio || 1, 2);
    if (!this.app) {
      this.app = new PIXI.Application({
        view: this.canvas,
        width: SIZE,
        height: SIZE,
        backgroundAlpha: 0,
        antialias: style !== "pixel",
        autoDensity: true,
        resolution: targetRes,
        preserveDrawingBuffer: true,
      });
      this.app.ticker.maxFPS = 60;
    } else if (Math.abs((this.app.renderer.resolution || 1) - targetRes) > 0.01) {
      this.app.renderer.resolution = targetRes;
      this.app.renderer.resize(SIZE, SIZE);
    }
    this.canvas.classList.toggle("pixelated", style === "pixel");
    this.canvas.classList.toggle("gekkiga", style === "gekkiga");
  }

  _computeWindVector(anchor, t, ct, includeImpulse = true) {
    const imp = includeImpulse && ct < 0.8 ? Math.exp(-4.2 * ct) * Math.cos(9.5 * ct) : 0;
    if (anchor === "left") {
      // Visually verified in Cubism 4: negative wind.x drapes hair DOWN when rotated +90deg CW
      return { x: -2.15 + 0.14 * Math.sin(t * 2.0), y: -0.68 - 0.55 * imp };
    }
    if (anchor === "right") {
      // Visually verified in Cubism 4: positive wind.x drapes hair DOWN when rotated -90deg CCW
      return { x: 2.15 + 0.14 * Math.sin(t * 2.0), y: -0.68 - 0.55 * imp };
    }
    if (anchor === "top") {
      // Canvas -Y points screen DOWN (180deg upside-down)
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

  _bindPhysicsAndLipSync(model) {
    if (model._agHooksBound) return;
    model._agHooksBound = true;
    const ctrl = this;
    const internal = model.internalModel;
    if (!internal || typeof internal.on !== "function") return;

    // Runs AFTER motionUpdate and BEFORE internal.physics.evaluate(coreModel, t)
    internal.on("afterMotionUpdate", () => {
      if (ctrl.currentModel !== model || !ctrl.active) return;
      const dtSec = Math.min(((ctrl.app?.ticker?.elapsedMS) || 16.67) / 1000, 0.05);
      ctrl.totalTime += dtSec;
      ctrl.clipTime += dtSec;
      ctrl._applyPhysicsOptions(model, ctrl.totalTime, ctrl.clipTime, true);
    });

    // Transient post-saveParameters hook: lip-sync + natural orientation tilt
    internal.on("beforeModelUpdate", () => {
      if (ctrl.currentModel !== model || !ctrl.active) return;
      const core = internal.coreModel;
      if (!core) return;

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
        if (ctrl.anchor === "bl") {
          bodyZ = -5; headZ = -6;
        } else if (ctrl.anchor === "br") {
          bodyZ = 5; headZ = 6;
        } else if (ctrl.anchor === "left") {
          bodyZ = -6; headZ = -10;
        } else if (ctrl.anchor === "right") {
          bodyZ = 6; headZ = 10;
        } else if (ctrl.anchor === "top") {
          bodyZ = 3 * Math.sin(ctrl.totalTime * 1.5);
          headZ = 5 * Math.sin(ctrl.totalTime * 1.5);
        }
        if (bodyZ !== 0) {
          try { core.addParameterValueById("ParamBodyAngleZ", bodyZ); } catch {}
        }
        if (headZ !== 0) {
          try { core.addParameterValueById("ParamAngleZ", headZ); } catch {}
        }
      }
    });
  }

  _applyFraming(model, framing = {}) {
    const scaleMul = framing.scaleMul ?? 1.0;
    const focusX = framing.focusX ?? 0.5;
    const focusY = framing.focusY ?? 0.28; // anchor Y ratio in model space (0=top, 1=bottom)
    const posX = framing.posX ?? 0;
    const posY = framing.posY ?? 0;

    model.scale.set(1);
    const internal = model.internalModel || {};
    const baseW = internal.originalWidth || internal.width || model.width || 1000;
    const baseH = internal.originalHeight || internal.height || model.height || 1000;

    // Bust-up taskbar framing: fit upper body comfortably into 360x360 square canvas
    const baseScale = Math.max(SIZE / baseW, SIZE / baseH) * scaleMul;
    model.scale.set(baseScale);

    model.anchor.set(focusX, focusY);
    model.position.set(180 + posX, 180 + posY);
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

    // Pre-evaluate physics under steady target gravity so hair starts deflected immediately
    if (model.internalModel?.physics && model.internalModel?.coreModel) {
      this._applyPhysicsOptions(model, this.totalTime, 1.0, false);
      for (let k = 0; k < 10; k++) {
        try { model.internalModel.physics.evaluate(model.internalModel.coreModel, 0.016); } catch {}
      }
    }
    this.clipTime = 0;

    this.app.ticker.start();

    // Subtle gaze toward the speech bubble side initially
    const initNx = bubbleSide === "left" ? -0.35 : 0.35;
    this.setPointer(initNx, -0.05);

    // Trigger mood expression if the model defines expressions
    const expDefs = this._getExpressionDefs(model);
    if (expDefs.length > 0 && typeof model.expression === "function") {
      if (this.mood === "panic") {
        const panicIdx = Math.min(expDefs.length - 1, Math.max(0, 3));
        model.expression(panicIdx);
      } else {
        model.expression(0);
      }
    }

    // Play an entrance motion (TapBody fallback to Idle)
    const tapDefs = this._getMotionDefs(model, "TapBody");
    const idleDefs = this._getMotionDefs(model, "Idle");
    if (tapDefs.length > 0 && motion !== "idle") {
      const idx = this.motionIdx % tapDefs.length;
      this.motionIdx += 1;
      try { model.motion("TapBody", idx); } catch {}
    } else if (idleDefs.length > 0) {
      try { model.motion("Idle", 0); } catch {}
    }

    // Render one immediate frame so grab()/initial paint is never blank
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
    const tapDefs = this._getMotionDefs(model, "TapBody");
    const idleDefs = this._getMotionDefs(model, "Idle");
    const expDefs = this._getExpressionDefs(model);

    const totalTap = tapDefs.length;
    const totalIdle = idleDefs.length;
    if (totalTap + totalIdle > 0) {
      const slot = this.motionIdx % (totalTap + totalIdle);
      this.motionIdx += 1;
      if (slot < totalTap) {
        try { model.motion("TapBody", slot); } catch {}
      } else {
        try { model.motion("Idle", slot - totalTap); } catch {}
      }
    }
    if (expDefs.length > 0 && typeof model.expression === "function") {
      this.expIdx = (this.expIdx + 1) % expDefs.length;
      try { model.expression(this.expIdx); } catch {}
    }
  }

  stop() {
    this.active = false;
    this.talking = false;
    if (this.currentModel && this.app) {
      this.currentModel.visible = false;
      this.app.stage.removeChild(this.currentModel);
    }
    if (this.app) {
      this.app.ticker.stop();
    }
  }
}
