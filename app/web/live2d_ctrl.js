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

import { OneEuroFilter } from "/facial_filter.js";

function clamp(v, lo, hi) {
  return v < lo ? lo : v > hi ? hi : v;
}

function softClamp(v, limit) {
  const lim = Math.max(limit, 1e-6);
  return lim * Math.tanh(v / lim);
}

function smoothstep(e0, e1, x) {
  const t = clamp((x - e0) / (e1 - e0), 0, 1);
  return t * t * (3 - 2 * t);
}

const SIZE = 360;
const SLOT_Z_ORDER = {
  shoulder_l: 10,
  shoulder_r: 11,
  neck: 20,
  ear_side: 30,
  head: 40,
  face: 50,
  eyewear: 60,
  mic: 70,
};

export class Live2DController {
  constructor() {
    this.canvas = null;
    this.app = null;
    this.modelCache = new Map();
    this.haloCache = new Map();
    this.accessoryCache = new Map();
    this.activeAccessories = [];
    this.activeAccessorySpecs = [];
    this._baseHaloUrl = null;
    this.currentModel = null;
    this.currentUrl = null;
    this.activeHideParts = [];
    this.activeDefaultParams = null;
    this.activeVariant = "shirakami";
    this.isQuestion = false;
    this.audioLip = { active: false, open: 0, form: 0 };
    this.activeHalo = null;
    this.gripHandsCache = new Map();
    this.activeGripHands = null;
    this.activeGripHandL = null;
    this.activeGripHandR = null;
    this.ledgeMask = null;
    this.ledgeClearOverlay = null;
    this.clipBottomCssPx = 0;
    this.peekMode = "none";
    this._lastDtSec = 1 / 120;
    this.active = false;
    this.styleMode = "anime";
    this.mood = "happy";
    this.anchor = "bottom";
    this.bubbleSide = "left";
    this.talking = false;
    this.talkPhase = 0;
    this.visemeOpen = 0;
    this.visemeForm = 0;
    this.smoothMouthOpen = 0;
    this.smoothMouthForm = 0;
    this.smoothMouthFormWeight = 0;
    this.ptrX = 0;
    this.ptrY = 0;
    this.smoothPX = 0;
    this.smoothPY = 0;
    this._gazeXFilter = new OneEuroFilter({ minCutoff: 2.0, beta: 0.30, dCutoff: 1.0 });
    this._gazeYFilter = new OneEuroFilter({ minCutoff: 2.0, beta: 0.30, dCutoff: 1.0 });
    this._renderedParams = {
      ax: 0, ay: 0, az: 0, bx: 0, by: 0, bz: 0, breath: 0,
      eyeL: 1, eyeR: 1, mOpen: 0, mForm: 0,
      earL: 0, earR: 0, bodyLean: 0, pout: 0, fright: 0, eyeJelly: 0,
    };
    this.clipTime = 0;
    this.totalTime = 0;
    this.motionIdx = 0;
    this.expIdx = 0;
    this.viewH = SIZE;
    this.framingMode = "bust";
    this.petLevel = 0;
    this.petDir = 0;
    this._lastHeadZDeg = 0;
    this.renderScale = 1.0;
    this._accSeq = 0;
    this._loadSeq = 0;
    this.currentFraming = { scaleMul: 1.0, focusX: 0.5, focusY: 0.28, posX: 0, posY: 0 };
  }

  attach(canvasEl) {
    this.canvas = canvasEl;
  }

  setDisplayScale(scaleFactor = 1.0) {
    const next = clamp(Number(scaleFactor) || 1.0, 0.6, 1.5);
    if (Math.abs(next - this.renderScale) > 0.005) {
      this.renderScale = next;
      if (this.app) {
        this._ensureApp(this.styleMode, this.viewH);
      }
    }
  }

  _ensureApp(style, viewH = SIZE) {
    const PIXI = window.PIXI;
    if (!PIXI) {
      throw new Error("PIXI is not loaded");
    }
    const targetRes = clamp((window.devicePixelRatio || 1) * Math.max(1.0, this.renderScale || 1.0), 1, 3);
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

      // Live2DModel (Cubism 4) renders directly via gl.drawElements and ignores Pixi stencil masks.
      // This lightweight pass clears the bottom 10px ledge overhang AFTER model+halo and BEFORE grip hands!
      const ctrl = this;
      const clearNode = new PIXI.Container();
      clearNode.render = function (renderer) {
        const cutCss = ctrl.clipBottomCssPx || 0;
        if (!ctrl.active || cutCss <= 0) return;
        if (renderer.batch && typeof renderer.batch.flush === "function") {
          renderer.batch.flush();
        }
        const gl = renderer.gl;
        if (!gl) return;
        const fbW = gl.drawingBufferWidth || renderer.width;
        const fbH = gl.drawingBufferHeight || renderer.height;
        const vh = Math.max(1, ctrl.viewH || SIZE);
        const cutPx = Math.max(1, Math.round(cutCss * (fbH / vh)));
        const wasScissor = gl.isEnabled(gl.SCISSOR_TEST);
        const prevBox = gl.getParameter(gl.SCISSOR_BOX);
        const prevClear = gl.getParameter(gl.COLOR_CLEAR_VALUE);
        gl.enable(gl.SCISSOR_TEST);
        gl.scissor(0, 0, fbW, cutPx);
        gl.clearColor(0, 0, 0, 0);
        gl.clear(gl.COLOR_BUFFER_BIT);
        if (prevClear && prevClear.length === 4) {
          gl.clearColor(prevClear[0], prevClear[1], prevClear[2], prevClear[3]);
        }
        if (prevBox && prevBox.length === 4) {
          gl.scissor(prevBox[0], prevBox[1], prevBox[2], prevBox[3]);
        }
        if (!wasScissor) gl.disable(gl.SCISSOR_TEST);
      };
      this.ledgeClearOverlay = clearNode;
      this.app.stage.addChild(clearNode);
    } else if (this.viewH !== viewH || Math.abs((this.app.renderer.resolution || 1) - targetRes) > 0.01) {
      this.viewH = viewH;
      this.app.renderer.resolution = targetRes;
      this.app.renderer.resize(SIZE, viewH);
    }
  }

  _syncStageOrder() {
    if (!this.app) return;
    const st = this.app.stage;
    // Strict draw order: model -> halo/glasses -> accessories (sorted by slot) -> ledgeClearOverlay -> gripHands (L/R)
    const accSprites = (this.activeAccessories || []).map((a) => a.sprite);
    const ordered = [
      this.currentModel,
      this.activeHalo,
      ...accSprites,
      this.ledgeClearOverlay,
      this.activeGripHandL,
      this.activeGripHandR,
    ].filter((obj) => obj && obj.parent === st);
    for (let i = 0; i < ordered.length; i++) {
      try { st.setChildIndex(ordered[i], st.children.length - ordered.length + i); } catch {}
    }
  }

  _computeWindVector(anchor, t, ct, includeImpulse = true) {
    const imp = includeImpulse && ct < 0.8 ? Math.exp(-4.2 * ct) * Math.cos(9.5 * ct) : 0;
    const petWind = this.petLevel > 0.02 ? (this.petDir * 0.45 + Math.sin(t * 2.6) * 0.22) * this.petLevel : 0;
    let wx = 0.07 * Math.sin(t * 1.6) + petWind;
    let wy = -0.80 * imp;
    if (anchor === "left") {
      wx = -2.15 + 0.14 * Math.sin(t * 2.0) + petWind;
      wy = -0.68 - 0.55 * imp;
    } else if (anchor === "right") {
      wx = 2.15 + 0.14 * Math.sin(t * 2.0) + petWind;
      wy = -0.68 - 0.55 * imp;
    } else if (anchor === "top") {
      const asym = this.bubbleSide === "left" ? 0.36 : -0.36;
      wx = asym + 0.28 * Math.sin(t * 1.5) + petWind;
      wy = -2.35 + 0.55 * imp;
    } else if (anchor === "bl") {
      wx = -0.32 + 0.08 * Math.sin(t * 1.8) + petWind;
      wy = -0.75 * imp;
    } else if (anchor === "br") {
      wx = 0.32 + 0.08 * Math.sin(t * 1.8) + petWind;
      wy = -0.75 * imp;
    }
    // Smooth tanh saturation prevents abrupt hair/ear physics snaps on anchor switches (Ch 4)
    return { x: softClamp(wx, 2.25), y: softClamp(wy, 2.40) };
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

  _findNeckDrawableIndex(model) {
    if (model._agNeckIdx !== undefined) return model._agNeckIdx;
    const core = model?.internalModel?.coreModel;
    if (!core) return -1;
    const ids = (typeof core.getDrawableIds === "function" ? core.getDrawableIds() : null)
      || core._model?.drawables?.ids
      || [];
    let found = -1;
    for (const candidate of ["ArtMeshNeckwear2", "ArtMeshTopwear"]) {
      for (let i = 0; i < ids.length; i++) {
        if (ids[i] === candidate) {
          found = i;
          break;
        }
      }
      if (found >= 0) break;
    }
    model._agNeckIdx = found;
    return found;
  }

  async _loadAccessorySprite(spec) {
    const PIXI = window.PIXI;
    if (!PIXI || !spec?.id || !spec?.url) return null;
    let sprite = this.accessoryCache.get(spec.id);
    if (!sprite) {
      const tex = await new Promise((resolve, reject) => {
        const img = new Image();
        img.onload = () => resolve(PIXI.Texture.from(img));
        img.onerror = () => reject(new Error(`accessory load failed: ${spec.url}`));
        img.src = spec.url;
      });
      sprite = new PIXI.Sprite(tex);
      sprite._agAccId = spec.id;
      this.accessoryCache.set(spec.id, sprite);
    }
    sprite.anchor.set(
      Number.isFinite(Number(spec.anchorX)) ? Number(spec.anchorX) : 0.5,
      Number.isFinite(Number(spec.anchorY)) ? Number(spec.anchorY) : 0.5,
    );
    return sprite;
  }

  async setAccessories(specs = []) {
    const seq = ++this._accSeq;
    const arr = Array.isArray(specs) ? specs : [];
    // Deduplicate by slot (later entry wins) and sort by anatomical Z-order
    const bySlot = new Map();
    for (const raw of arr) {
      if (!raw || typeof raw !== "object" || !raw.id || !raw.url) continue;
      const slot = String(raw.slot || "head");
      bySlot.set(slot, raw);
    }
    const deduped = Array.from(bySlot.values()).sort(
      (a, b) => (SLOT_Z_ORDER[a.slot] ?? 50) - (SLOT_Z_ORDER[b.slot] ?? 50)
    );
    this.activeAccessorySpecs = deduped;

    // Coordinate eyewear slot with variant's built-in haloUrl (never double-stack glasses!)
    const hasEyewear = deduped.some((s) => s.slot === "eyewear");
    if (hasEyewear) {
      if (this.activeHalo && this.app) {
        this.activeHalo.visible = false;
        if (this.activeHalo.parent === this.app.stage) {
          this.app.stage.removeChild(this.activeHalo);
        }
        this.activeHalo = null;
      }
    } else if (this._baseHaloUrl) {
      try { await this._ensureHalo(this._baseHaloUrl); } catch {}
      if (seq !== this._accSeq) return;
    } else if (this.activeHalo && this.app) {
      this.activeHalo.visible = false;
      if (this.activeHalo.parent === this.app.stage) {
        this.app.stage.removeChild(this.activeHalo);
      }
      this.activeHalo = null;
    }

    const nextActive = [];
    for (const spec of deduped) {
      try {
        const sprite = await this._loadAccessorySprite(spec);
        if (seq !== this._accSeq) return;
        if (!sprite) continue;
        sprite.visible = false;
        nextActive.push({ spec, sprite });
      } catch (err) {
        if (seq !== this._accSeq) return;
        console.warn("[Live2D] accessory load failed:", spec.id, err);
      }
    }
    if (seq !== this._accSeq) return;

    // Atomically sweep any stale accessory sprite on stage and mount only nextActive
    const keepSprites = new Set(nextActive.map((item) => item.sprite));
    if (this.app?.stage?.children) {
      for (const ch of this.app.stage.children.slice()) {
        if (ch && ch._agAccId && !keepSprites.has(ch)) {
          ch.visible = false;
          this.app.stage.removeChild(ch);
        }
      }
    }
    for (const prev of this.activeAccessories || []) {
      if (prev?.sprite && !keepSprites.has(prev.sprite)) {
        prev.sprite.visible = false;
        if (this.app && prev.sprite.parent === this.app.stage) {
          this.app.stage.removeChild(prev.sprite);
        }
      }
    }
    for (const { sprite } of nextActive) {
      sprite.visible = Boolean(this.active);
      if (this.app && sprite.parent !== this.app.stage) {
        this.app.stage.addChild(sprite);
      }
    }
    this.activeAccessories = nextActive;

    if (this.active && this.currentModel && this.app) {
      this._updateAccessories(this.currentModel.internalModel?.coreModel);
      this._syncStageOrder();
      try { this.app.renderer.render(this.app.stage); } catch {}
    } else {
      window.__ACCESSORY_STATE__ = [];
    }
  }

  _updateAccessories(core) {
    const items = this.activeAccessories || [];
    if (!items.length || !this.active || !core) {
      window.__ACCESSORY_STATE__ = [];
      return;
    }
    const model = this.currentModel;
    const internal = model?.internalModel;
    const PIXI = window.PIXI;
    if (!model || !internal || typeof internal.getDrawableBounds !== "function" || !PIXI || !this.app) {
      window.__ACCESSORY_STATE__ = [];
      return;
    }
    const pair = this._findEyeDrawableIndices(model);
    if (!pair) {
      window.__ACCESSORY_STATE__ = [];
      return;
    }
    const bR = internal.getDrawableBounds(pair.idxR);
    const bL = internal.getDrawableBounds(pair.idxL);
    if (!bR || !bL || bR.width <= 1 || bL.width <= 1) {
      window.__ACCESSORY_STATE__ = [];
      return;
    }
    const pR = this.app.stage.toLocal(new PIXI.Point(bR.x + bR.width * 0.5, bR.y + bR.height * 0.5), model);
    const pL = this.app.stage.toLocal(new PIXI.Point(bL.x + bL.width * 0.5, bL.y + bL.height * 0.5), model);
    const [leftPt, rightPt] = pL.x <= pR.x ? [pL, pR] : [pR, pL];
    const dx = rightPt.x - leftPt.x;
    const dy = rightPt.y - leftPt.y;
    const eyeDist = Math.hypot(dx, dy);
    if (!Number.isFinite(eyeDist) || eyeDist <= 12) {
      window.__ACCESSORY_STATE__ = [];
      return;
    }

    const rp = this._renderedParams || {};
    const ax = Number.isFinite(rp.ax) ? clamp(rp.ax, -30, 30) : 0;
    const ay = Number.isFinite(rp.ay) ? clamp(rp.ay, -30, 30) : 0;
    const bz = Number.isFinite(rp.bz) ? clamp(rp.bz, -15, 15) : 0;
    const bodyLean = Number.isFinite(rp.bodyLean) ? clamp(rp.bodyLean, -0.5, 0.5) : 0;
    const eyeOpenAvg = 0.5 * ((rp.eyeL ?? 1) + (rp.eyeR ?? 1));
    const closedDrop = clamp((0.6 - eyeOpenAvg) / 0.6, 0, 1) * 1.8;
    const rot = Math.atan2(dy, dx);
    const ux = dx / eyeDist;
    const uy = dy / eyeDist;
    const vx = -uy;
    const vy = ux;
    const mx0 = 0.5 * (leftPt.x + rightPt.x);
    const my0 = 0.5 * (leftPt.y + rightPt.y);
    const vertE = 190 * Math.abs(model.scale.y || 1);

    // Body / collar anchor from ArtMeshNeckwear2 (fallback to projected offset below eyes)
    let neckX = mx0 + vx * (0.92 * eyeDist);
    let neckY = my0 + vy * (0.92 * eyeDist);
    const neckIdx = this._findNeckDrawableIndex(model);
    if (neckIdx >= 0) {
      const bNeck = internal.getDrawableBounds(neckIdx);
      if (bNeck && bNeck.width > 1 && bNeck.height > 1) {
        const pN = this.app.stage.toLocal(new PIXI.Point(bNeck.x + bNeck.width * 0.5, bNeck.y), model);
        if (Number.isFinite(pN.x) && Number.isFinite(pN.y)) {
          neckX = pN.x;
          neckY = pN.y;
        }
      }
    }
    const bodyRot = (bz * Math.PI) / 180 + bodyLean * 0.16;

    const debugOut = [];
    for (const { spec, sprite } of items) {
      const tw = Math.max(1, sprite.texture?.orig?.width || sprite.texture?.width || 100);
      const th = Math.max(1, sprite.texture?.orig?.height || sprite.texture?.height || 100);
      const anchorType = String(spec.anchor || "head");
      const floatAmp = Number(spec.floatAmp || 0);
      const floatFreq = Number(spec.floatFreq || 2.5);
      const bob = floatAmp !== 0 ? Math.sin(this.totalTime * floatFreq) * floatAmp * (eyeDist / 70.0) : 0;

      if (anchorType === "eyes") {
        const scaleRatio = eyeDist / 68.0;
        const localDown = ((spec.eyeOffsetY ?? 4.2) + closedDrop) * scaleRatio;
        const scaleMul = spec.scaleMul ?? 0.96;
        const targetW = (eyeDist / 0.4778) * scaleMul;
        const targetH = ((vertE / 0.4778) * (th / tw)) * scaleMul;
        sprite.position.set(mx0 - Math.sin(rot) * localDown, my0 + Math.cos(rot) * localDown);
        sprite.scale.set(targetW / tw, targetH / th);
        sprite.rotation = rot;
      } else if (anchorType === "body") {
        const ox = (Number(spec.xMul) || 0) * eyeDist;
        const oy = (Number(spec.yMul) || 0) * eyeDist;
        const cB = Math.cos(bodyRot);
        const sB = Math.sin(bodyRot);
        const targetW = eyeDist * (Number(spec.wMul) || 0.8);
        const sc = targetW / tw;
        sprite.position.set(neckX + cB * ox - sB * oy, neckY + sB * ox + cB * oy + bob);
        sprite.scale.set(sc, sc);
        sprite.rotation = bodyRot * (spec.bodyRotMul ?? 1.0) + ((Number(spec.rotDeg) || 0) * Math.PI) / 180;
      } else {
        // head / ear_side / face / mic — tracked directly in the eye-derived head frame!
        const ox = (Number(spec.xMul) || 0) * eyeDist;
        const oy = (Number(spec.yMul) || 0) * eyeDist;
        const pxShift = (Number(spec.parallaxX) || 0) * ax * (eyeDist / 70.0);
        const pyShift = (Number(spec.parallaxY) || 0) * ay * (eyeDist / 70.0);
        const localX = ox + pxShift;
        const localY = oy + pyShift;
        const targetW = eyeDist * (Number(spec.wMul) || 1.0);
        let scX = targetW / tw;
        let scY = scX;
        if (spec.yawScaleX) {
          scX *= clamp(1.0 + Number(spec.yawScaleX) * ax, 0.78, 1.22);
        }
        if (spec.pitchTiltScaleY) {
          scY *= clamp(1.0 + Number(spec.pitchTiltScaleY) * ay, 0.75, 1.28);
        }
        if (spec.petSquish && this.petLevel > 0.01) {
          scY *= 1.0 - 0.10 * this.petLevel;
          scX *= 1.0 + 0.06 * this.petLevel;
        }
        let earRot = 0;
        if (spec.earFollow === "R") {
          earRot = (Number(rp.earR) || 0) * 0.12;
        } else if (spec.earFollow === "L") {
          earRot = -(Number(rp.earL) || 0) * 0.12;
        }
        sprite.position.set(
          mx0 + ux * localX + vx * localY,
          my0 + uy * localX + vy * localY + bob,
        );
        sprite.scale.set(scX, scY);
        sprite.rotation = rot + ((Number(spec.rotDeg) || 0) * Math.PI) / 180 + earRot;
      }

      sprite.alpha = 1.0;
      sprite.visible = true;
      if (sprite.parent && this.app) {
        sprite.updateTransform();
      }
      debugOut.push({
        id: spec.id,
        slot: spec.slot,
        x: Math.round(sprite.x * 10) / 10,
        y: Math.round(sprite.y * 10) / 10,
        w: Math.round(sprite.width * 10) / 10,
        h: Math.round(sprite.height * 10) / 10,
        rotDeg: Math.round(((sprite.rotation * 180) / Math.PI) * 10) / 10,
        visible: sprite.visible,
      });
    }
    window.__ACCESSORY_STATE__ = debugOut;
  }

  _flushModelUpdate(model, dtMs = 16) {
    if (!model?.internalModel || typeof model.internalModel.update !== "function") return;
    const now = performance.now();
    this._lastDtSec = Math.min(Math.max(dtMs / 1000, 1 / 240), 0.05);
    model.internalModel.update(dtMs, now);
    if ("deltaTime" in model) model.deltaTime = 0;
  }

  _updateHalo(core) {
    const halo = this.activeHalo;
    if (!halo || !this.active || !core) return;
    const rp = this._renderedParams || {};
    const ax = Number.isFinite(rp.ax) ? clamp(rp.ax, -30, 30) : 0;
    const ay = Number.isFinite(rp.ay) ? clamp(rp.ay, -30, 30) : 0;
    const az = Number.isFinite(rp.az) ? clamp(rp.az, -30, 30) : 0;
    const by = Number.isFinite(rp.by) ? clamp(rp.by, -10, 10) : 0;
    const breath = Number.isFinite(rp.breath) ? clamp(rp.breath, 0, 1) : 0;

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
            const rot = Math.atan2(dy, dx);
            const eyeOpenAvg = 0.5 * ((rp.eyeL ?? 1) + (rp.eyeR ?? 1));
            const closedDrop = clamp((0.6 - eyeOpenAvg) / 0.6, 0, 1) * 1.8;
            const scaleRatio = eyeDist / 68.0;
            const localDown = ((this.currentFraming.haloEyeOffsetY ?? 4.2) + closedDrop) * scaleRatio;
            const mx = 0.5 * (leftPt.x + rightPt.x) - Math.sin(rot) * localDown;
            const my = 0.5 * (leftPt.y + rightPt.y) + Math.cos(rot) * localDown;
            const scaleMul = this.currentFraming.haloScaleMul ?? 0.96;
            const tw = Math.max(1, halo.texture?.orig?.width || halo.texture?.width || 360);
            const th = Math.max(1, halo.texture?.orig?.height || halo.texture?.height || 128);
            const targetW = (eyeDist / 0.4778) * scaleMul;
            const targetH = ((190 * Math.abs(model.scale.y || 1) / 0.4778) * (th / tw)) * scaleMul;
            halo.scale.set(targetW / tw, targetH / th);
            halo.position.set(mx, my);
            halo.rotation = rot;
            halo.alpha = 1.0;
            halo.visible = true;
            if (halo.parent && this.app) {
              this._syncStageOrder();
              // Recompute worldTransform IMMEDIATELY so this render pass draws glasses at frame N (0-frame lag!)
              halo.updateTransform();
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
      this._syncStageOrder();
      halo.updateTransform();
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

  _applyGazeFocus(model, nx, ny) {
    const fc = model?.internalModel?.focusController;
    if (fc && typeof fc.focus === "function") {
      const gx = clamp((Number(nx) || 0) * 0.50, -0.56, 0.56);
      const gy = clamp(-(Number(ny) || 0) * 0.40, -0.44, 0.44);
      try { fc.focus(gx, gy); } catch {}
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

      // Adaptive One-Euro gaze smoothing removes micro mouse jitter before focusController updates
      ctrl.smoothPX = ctrl._gazeXFilter.filter(ctrl.ptrX, dtSec);
      ctrl.smoothPY = ctrl._gazeYFilter.filter(ctrl.ptrY, dtSec);
      ctrl._applyGazeFocus(model, ctrl.smoothPX, ctrl.smoothPY);

      ctrl._applyPhysicsOptions(model, ctrl.totalTime, ctrl.clipTime, true);
    });

    internal.on("beforeModelUpdate", () => {
      if (ctrl.currentModel !== model || !ctrl.active) return;
      const core = internal.coreModel;
      if (!core) return;

      // Apply per-model hidden parts (restore previously hidden parts when switching models sharing the same .moc3!)
      const prevHidden = model._agHiddenPartsPrev || [];
      if (typeof core.setPartOpacityById === "function") {
        for (const pid of prevHidden) {
          if (!ctrl.activeHideParts.includes(pid)) {
            try { core.setPartOpacityById(pid, 1.0); } catch {}
          }
        }
        for (const pid of ctrl.activeHideParts) {
          try { core.setPartOpacityById(pid, 0); } catch {}
        }
      }
      model._agHiddenPartsPrev = ctrl.activeHideParts.slice();

      // Apply per-model default parameter overrides (and restore previously overridden params when switching back!)
      if (!model._agParamDefaults) model._agParamDefaults = {};
      if (!model._agOverriddenParamsPrev) model._agOverriddenParamsPrev = [];
      if (!model._agAppliedParams) model._agAppliedParams = {};
      if (typeof core.setParameterValueById === "function") {
        const curParams = ctrl.activeDefaultParams || {};
        for (const pid of model._agOverriddenParamsPrev) {
          if (!(pid in curParams)) {
            let defVal = model._agParamDefaults[pid];
            if (typeof defVal !== "number") defVal = 0.0;
            try {
              core.setParameterValueById(pid, defVal);
              model._agAppliedParams[pid] = defVal;
            } catch {}
          }
        }
        for (const [paramId, val] of Object.entries(curParams)) {
          if (!(paramId in model._agParamDefaults)) {
            let defVal = 0.0;
            try {
              if (typeof core.getParameterIndex === "function" && typeof core.getParameterDefaultValue === "function") {
                const idx = core.getParameterIndex(paramId);
                if (idx >= 0) {
                  const d = core.getParameterDefaultValue(idx);
                  if (Number.isFinite(d)) defVal = d;
                }
              } else if (typeof core.getParameterValueById === "function") {
                const d = core.getParameterValueById(paramId);
                if (Number.isFinite(d)) defVal = d;
              }
            } catch {}
            model._agParamDefaults[paramId] = defVal;
          }
          try {
            const numVal = Number(val);
            core.setParameterValueById(paramId, numVal);
            model._agAppliedParams[paramId] = numVal;
          } catch {}
        }
        model._agOverriddenParamsPrev = Object.keys(curParams);
      }

      // dt-independent lip-sync: pure WebAudio when voice signal is active (zero synthetic sine bleed),
      // vowel-aware text visemes otherwise, and ALWAYS write ParamMouthOpenY so expressions cannot pop jaw open.
      if (typeof core.setParameterValueById === "function") {
        const dtS = ctrl._lastDtSec || (1 / 120);
        let exprMouthForm = 0;
        try {
          const curF = core.getParameterValueById("ParamMouthForm");
          if (Number.isFinite(curF)) exprMouthForm = curF;
        } catch {}

        const audioActive = Boolean(ctrl.audioLip && ctrl.audioLip.active);
        if (audioActive) {
          const targetOpen = clamp(ctrl.audioLip.open, 0, 0.88);
          const targetForm = clamp(ctrl.audioLip.form, -1, 1);
          const k = 1 - Math.exp(-24 * dtS);
          ctrl.smoothMouthOpen += (targetOpen - ctrl.smoothMouthOpen) * k;
          ctrl.smoothMouthForm += (targetForm - ctrl.smoothMouthForm) * k;
          ctrl.smoothMouthFormWeight += (1.0 - ctrl.smoothMouthFormWeight) * (1 - Math.exp(-18 * dtS));
        } else if (ctrl.talking) {
          ctrl.talkPhase += dtS * 15.5;
          const fallbackOpen = clamp(
            0.14 + 0.52 * Math.abs(Math.sin(ctrl.talkPhase)) + 0.18 * Math.sin(ctrl.talkPhase * 2.3),
            0,
            0.85
          );
          const targetOpen = ctrl.visemeOpen > 0.01 ? clamp(ctrl.visemeOpen, 0, 0.88) : fallbackOpen;
          const targetForm = clamp(ctrl.visemeForm, -1, 1);
          const k = 1 - Math.exp(-24 * dtS);
          ctrl.smoothMouthOpen += (targetOpen - ctrl.smoothMouthOpen) * k;
          ctrl.smoothMouthForm += (targetForm - ctrl.smoothMouthForm) * k;
          ctrl.smoothMouthFormWeight += (1.0 - ctrl.smoothMouthFormWeight) * (1 - Math.exp(-18 * dtS));
        } else {
          const decay = Math.exp(-20 * dtS);
          ctrl.smoothMouthOpen *= decay;
          ctrl.smoothMouthFormWeight *= decay;
          if (ctrl.smoothMouthOpen < 0.004) ctrl.smoothMouthOpen = 0;
          if (ctrl.smoothMouthFormWeight < 0.004) ctrl.smoothMouthFormWeight = 0;
        }

        const finalMouthOpen = clamp(ctrl.smoothMouthOpen, 0, 0.90);
        try { core.setParameterValueById("ParamMouthOpenY", finalMouthOpen); } catch {}
        try { core.setParameterValueById("ParamA", finalMouthOpen); } catch {}
        if (ctrl.smoothMouthFormWeight > 0.001 && ctrl.petLevel <= 0.01) {
          const blendedForm = exprMouthForm + (clamp(ctrl.smoothMouthForm, -1, 1) - exprMouthForm) * ctrl.smoothMouthFormWeight;
          try { core.setParameterValueById("ParamMouthForm", clamp(blendedForm, -1, 1)); } catch {}
        }
      }

      if (typeof core.addParameterValueById === "function") {
        const p = ctrl.petLevel;
        const isKurokami = ctrl.activeVariant === "kurokami";
        const isEyePeek = (
          ctrl.peekMode === "eye"
          || ctrl.peekMode === "side_right"
          || ctrl.peekMode === "side_left"
          || ctrl.peekMode === "top"
        );

        // Fox-ear choreography: gentle sway + periodic double "kon-kon!" twitch + speech perk + question tilt + panic flatten
        const earBase = Math.sin(ctrl.totalTime * 2.4) * 0.14;
        const twitchPhase = ctrl.totalTime % 5.2;
        const twitchL = Math.exp(-Math.pow((twitchPhase - 1.15) / 0.055, 2)) + 0.72 * Math.exp(-Math.pow((twitchPhase - 1.33) / 0.055, 2));
        const twitchR = Math.exp(-Math.pow((twitchPhase - 1.18) / 0.055, 2)) + 0.65 * Math.exp(-Math.pow((twitchPhase - 1.36) / 0.055, 2));
        const speechPerk = ctrl.smoothMouthOpen * 0.24;
        const panicFlatten = ctrl.mood === "panic" ? -0.45 * Math.max(0.35, Math.exp(-0.35 * ctrl.clipTime)) : 0;
        const qEarL = (ctrl.isQuestion && p <= 0.02) ? 0.28 : 0;
        const qEarR = (ctrl.isQuestion && p <= 0.02) ? -0.14 : 0;
        const earPat = p > 0.02 ? (Math.sin(ctrl.totalTime * 2.8) * 0.14 - 0.28) * p : 0;
        try { core.addParameterValueById("ParamEarSpringL", clamp(earBase + twitchL * 0.42 + speechPerk + panicFlatten + qEarL + earPat, -1, 1)); } catch {}
        try { core.addParameterValueById("ParamEarSpringR", clamp(-earBase * 0.85 + twitchR * 0.36 + speechPerk + panicFlatten + qEarR - earPat, -1, 1)); } catch {}

        // Eye jelly sparkle bounce on entrance & excited happy speech
        const jellyEntrance = ctrl.clipTime < 0.65 ? Math.exp(-4.5 * ctrl.clipTime) * Math.sin(ctrl.clipTime * 18.0) * 0.55 : 0;
        const jellyTalk = ctrl.mood === "happy" ? ctrl.smoothMouthOpen * 0.18 : 0;
        try { core.addParameterValueById("ParamEyeBallForm", clamp(jellyEntrance + jellyTalk, -1, 1)); } catch {}

        // Scarf billow driven by anchor wind vector
        const wind = ctrl._computeWindVector(ctrl.anchor, ctrl.totalTime, ctrl.clipTime, true);
        try { core.setParameterValueById("ParamScarfPullL", clamp(Math.max(0, -wind.x) * 0.28, 0, 0.7)); } catch {}
        try { core.setParameterValueById("ParamScarfPullR", clamp(Math.max(0, wind.x) * 0.28, 0, 0.7)); } catch {}

        // Gentle body lean toward cursor (disabled in eye-peek so eyes never dip into taskbar!)
        let leanVal = isEyePeek ? 0 : clamp(ctrl.smoothPX * 0.35, -0.32, 0.32);

        let bodyZ = 0;
        let headZ = 0;
        if (ctrl.anchor === "bl") { bodyZ = -4; headZ = -5; }
        else if (ctrl.anchor === "br") { bodyZ = 4; headZ = 5; }
        else if (ctrl.anchor === "left") { bodyZ = -5; headZ = -8; }
        else if (ctrl.anchor === "right") { bodyZ = 5; headZ = 8; }
        else if (ctrl.anchor === "top") {
          bodyZ = 3 * Math.sin(ctrl.totalTime * 1.5);
          headZ = 5 * Math.sin(ctrl.totalTime * 1.5);
        }
        if (ctrl.isQuestion && p <= 0.02) {
          headZ += 4.5;
        }
        if (ctrl.mood === "panic") {
          const frightAmt = clamp(Math.exp(-1.8 * ctrl.clipTime), 0, 1);
          try { core.setParameterValueById("ParamFright", frightAmt); } catch {}
        }

        if (p > 0.01) {
          const nuzzle = (ctrl.petDir * 5.2 + Math.sin(ctrl.totalTime * 2.6) * 2.8) * p;
          const smoothClose = smoothstep(0.14, 0.52, p);
          headZ += nuzzle;
          if (!isEyePeek) {
            leanVal += clamp(ctrl.petDir * 0.32, -0.32, 0.32) * p;
          }
          try { core.addParameterValueById("ParamAngleY", (isKurokami ? 2.4 : 3.8) * p); } catch {}
          let curMouthF = 0;
          try {
            const v = core.getParameterValueById("ParamMouthForm");
            if (Number.isFinite(v)) curMouthF = v;
          } catch {}

          if (isKurokami) {
            // Canon tsundere Kurokami headpat: slight frown/pout + eyes narrow/close + shy blush recovery
            const poutAmt = clamp(Math.sin(Math.min(1, p) * Math.PI * 0.75) * 0.65, 0, 0.7);
            try { core.setParameterValueById("ParamEyeLOpen", clamp(1.0 - 0.88 * smoothClose, 0, 1)); } catch {}
            try { core.setParameterValueById("ParamEyeROpen", clamp(1.0 - 0.88 * smoothClose, 0, 1)); } catch {}
            try { core.setParameterValueById("ParamPout", poutAmt); } catch {}
            try { core.setParameterValueById("ParamBrowAngle", clamp(0.35 * p, -1, 1)); } catch {}
            const kuroMouth = curMouthF + (0.18 - curMouthF) * p;
            try { core.setParameterValueById("ParamMouthForm", clamp(kuroMouth, -1, 1)); } catch {}
          } else {
            // Blissful Shirakami & Glasses fox headpat!
            try { core.addParameterValueById("ParamBrowLY", 0.32 * p); } catch {}
            try { core.addParameterValueById("ParamBrowRY", 0.32 * p); } catch {}
            try { core.setParameterValueById("ParamBrowAngle", clamp(-0.35 * p, -1, 1)); } catch {}
            try { core.setParameterValueById("ParamEyeLOpen", clamp(1.0 - smoothClose, 0, 1)); } catch {}
            try { core.setParameterValueById("ParamEyeROpen", clamp(1.0 - smoothClose, 0, 1)); } catch {}
            const petMouth = curMouthF + (Math.max(curMouthF, 0.72) - curMouthF) * p;
            try { core.setParameterValueById("ParamMouthForm", clamp(petMouth, -1, 1)); } catch {}
          }
        }
        try { core.setParameterValueById("ParamBodyLean", clamp(leanVal, -0.32, 0.32)); } catch {}
        ctrl._lastHeadZDeg = headZ;
        if (bodyZ !== 0) { try { core.addParameterValueById("ParamBodyAngleZ", bodyZ); } catch {} }
        if (headZ !== 0) { try { core.addParameterValueById("ParamAngleZ", headZ); } catch {} }
      }

      // Clamp combined head & body angles so motion + gaze + headpat stay within .moc3 facial alignment envelope
      const rd = (id, defVal = 0) => {
        try {
          const v = core.getParameterValueById(id);
          return Number.isFinite(v) ? v : defVal;
        } catch {
          return defVal;
        }
      };
      if (typeof core.setParameterValueById === "function") {
        const clampParam = (id, lo, hi) => {
          try {
            const v = rd(id, 0);
            const cv = clamp(v, lo, hi);
            if (Math.abs(cv - v) > 1e-4) core.setParameterValueById(id, cv);
          } catch {}
        };
        clampParam("ParamAngleX", -16, 16);
        clampParam("ParamAngleY", -12, 12);
        clampParam("ParamAngleZ", -12, 12);
        clampParam("ParamBodyAngleX", -8, 8);
        clampParam("ParamBodyAngleZ", -8, 8);
        clampParam("ParamBodyLean", -0.32, 0.32);
      }

      // Snapshot true rendered parameters right before coreModel.update() (before cubism4 calls loadParameters()!)
      ctrl._renderedParams = {
        ax: rd("ParamAngleX"),
        ay: rd("ParamAngleY"),
        az: rd("ParamAngleZ"),
        bx: rd("ParamBodyAngleX"),
        by: rd("ParamBodyAngleY"),
        bz: rd("ParamBodyAngleZ"),
        breath: rd("ParamBreath"),
        eyeL: rd("ParamEyeLOpen", 1),
        eyeR: rd("ParamEyeROpen", 1),
        mOpen: rd("ParamMouthOpenY"),
        mForm: rd("ParamMouthForm"),
        hairpin: rd("ParamHairpinVisible", 1),
        earL: rd("ParamEarSpringL"),
        earR: rd("ParamEarSpringR"),
        bodyLean: rd("ParamBodyLean"),
        pout: rd("ParamPout"),
        fright: rd("ParamFright"),
        eyeJelly: rd("ParamEyeBallForm"),
      };
    });

    // Wrap internal.update ONCE so _updateHalo runs IMMEDIATELY AFTER coreModel.update() deforms eye vertices!
    if (!internal._agUpdateWrapped && typeof internal.update === "function") {
      internal._agUpdateWrapped = true;
      const origUpdate = internal.update.bind(internal);
      internal.update = function (dt, now) {
        const ret = origUpdate(dt, now);
        if (ctrl.currentModel === model && ctrl.active) {
          ctrl._updateHalo(internal.coreModel);
          ctrl._updateAccessories(internal.coreModel);
          const rp = ctrl._renderedParams || {};
          window.__LIVE2D_STATE__ = {
            variant: ctrl.activeVariant,
            ax: Math.round((rp.ax || 0) * 100) / 100,
            ay: Math.round((rp.ay || 0) * 100) / 100,
            az: Math.round((rp.az || 0) * 100) / 100,
            eyeL: Math.round((rp.eyeL ?? 1) * 1000) / 1000,
            eyeR: Math.round((rp.eyeR ?? 1) * 1000) / 1000,
            mouthOpen: Math.round((rp.mOpen || 0) * 1000) / 1000,
            mouthForm: Math.round((rp.mForm || 0) * 1000) / 1000,
            hairpin: Math.round((rp.hairpin ?? 1) * 1000) / 1000,
            earL: Math.round((rp.earL || 0) * 1000) / 1000,
            earR: Math.round((rp.earR || 0) * 1000) / 1000,
            bodyLean: Math.round((rp.bodyLean || 0) * 1000) / 1000,
            pout: Math.round((rp.pout || 0) * 1000) / 1000,
            fright: Math.round((rp.fright || 0) * 1000) / 1000,
            eyeJelly: Math.round((rp.eyeJelly || 0) * 1000) / 1000,
            gazeX: Math.round(ctrl.smoothPX * 1000) / 1000,
            gazeY: Math.round(ctrl.smoothPY * 1000) / 1000,
            petLevel: Math.round(ctrl.petLevel * 1000) / 1000,
            haloMode: window.__LAST_HALO_DEBUG__?.mode || null,
            haloRotDeg: window.__LAST_HALO_DEBUG__?.rotDeg ?? null,
          };
        }
        return ret;
      };
    }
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
    this._syncStageOrder();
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

    const loadSeq = ++this._loadSeq;
    const useFull = (framingMode === "full" && Boolean(modelSpec.fullFraming));
    const useCloseup = (framingMode === "full" && !useFull && Boolean(modelSpec.closeupFraming));
    const viewH = useFull ? 540 : SIZE;
    this.styleMode = modelSpec.style || "anime";
    this.mood = mood || "happy";
    this.bubbleSide = bubbleSide || "left";
    this.anchor = anchor || "bottom";
    this.framingMode = useFull ? "full" : (useCloseup ? "closeup" : "bust");
    this.currentFraming = useFull
      ? modelSpec.fullFraming
      : (useCloseup ? modelSpec.closeupFraming : (modelSpec.framing || {}));
    this.activeHideParts = Array.isArray(modelSpec.hideParts) ? modelSpec.hideParts : [];
    this.activeDefaultParams = modelSpec.defaultParams || null;
    const rawVar = String(modelSpec.variant || modelSpec.voiceProfile || "").toLowerCase();
    if (rawVar === "kurokami" || rawVar === "glasses" || rawVar === "shirakami") {
      this.activeVariant = rawVar;
    } else {
      const mid = String(modelSpec.id || "").toLowerCase();
      this.activeVariant = mid.includes("kurokami") ? "kurokami" : (mid.includes("glasses") ? "glasses" : "shirakami");
    }
    this.isQuestion = Boolean(modelSpec.isQuestion);
    this._ensureApp(this.styleMode, viewH);

    const url = modelSpec.model3;
    let model = this.modelCache.get(url);
    if (!model) {
      model = await PIXI.live2d.Live2DModel.from(url, {
        autoInteract: false,
      });
      if (loadSeq !== this._loadSeq) return;
      this._bindPhysicsAndLipSync(model);
      this.modelCache.set(url, model);
    }
    if (loadSeq !== this._loadSeq) return;

    if (this.currentModel && this.currentModel !== model) {
      this.app.stage.removeChild(this.currentModel);
    }
    this.currentModel = model;
    this.currentUrl = url;
    this.active = true;
    this.talking = false;
    this.audioLip = { active: false, open: 0, form: 0 };
    this.talkPhase = 0;
    this.visemeOpen = 0;
    this.visemeForm = 0;
    this.smoothMouthOpen = 0;
    this.smoothMouthForm = 0;
    this.smoothMouthFormWeight = 0;
    this.petLevel = 0;
    this.petDir = 0;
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

    const isEyePeek = (
      motion === "taskbar_eye_peek"
      || motion === "window_top_peek"
      || motion === "edge_peek_right"
      || motion === "edge_peek_left"
      || motion === "edge_hang_top"
    );
    const clipLedge = isEyePeek || motion === "taskbar_bust_lean";
    this.clipBottomCssPx = clipLedge ? 10 : 0;
    this.peekMode = isEyePeek
      ? (motion === "edge_peek_right" ? "side_right" : (motion === "edge_peek_left" ? "side_left" : (motion === "edge_hang_top" ? "top" : "eye")))
      : "none";
    this.ledgeMask.clear();
    model.mask = null;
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
      this.ptrX = 0;
      this.ptrY = 0;
      this.smoothPX = 0;
      this.smoothPY = 0;
      this._gazeXFilter.reset(0);
      this._gazeYFilter.reset(0);
      this._applyGazeFocus(model, 0, 0);
      this._flushModelUpdate(model, 16);
      model.updateTransform();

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
      model.updateTransform();
      this._flushModelUpdate(model, 16);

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
          loadShared("/models/fubuki-live2d/hand_left.png"),
          loadShared("/models/fubuki-live2d/hand_right.png"),
        ]);
        if (loadSeq !== this._loadSeq) return;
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
    }

    this._baseHaloUrl = modelSpec.haloUrl || null;
    await this.setAccessories(Array.isArray(modelSpec.accessories) ? modelSpec.accessories : []);
    if (loadSeq !== this._loadSeq) return;
    this._syncStageOrder();

    if (model.internalModel?.physics && model.internalModel?.coreModel) {
      this._applyPhysicsOptions(model, this.totalTime, 1.0, false);
      for (let k = 0; k < 10; k++) {
        try { model.internalModel.physics.evaluate(model.internalModel.coreModel, 0.016); } catch {}
      }
    }
    this.clipTime = 0;
    this.app.ticker.start();

    const initNx = bubbleSide === "left" ? -0.26 : 0.26;
    this._gazeXFilter.reset(initNx);
    this._gazeYFilter.reset(-0.03);
    this.setPointer(initNx, -0.03);

    const expDefs = this._getExpressionDefs(model);
    if (expDefs.length > 0 && typeof model.expression === "function") {
      const findExp = (...names) => {
        const idx = expDefs.findIndex((d) => {
          const n = String(d?.Name || d?.name || "").toLowerCase();
          return names.some((k) => n.includes(k));
        });
        return idx >= 0 ? idx : -1;
      };
      if (this.activeVariant === "kurokami") {
        if (this.mood === "panic") {
          const i = findExp("angry", "startled", "surprised", "concerned");
          model.expression(i >= 0 ? i : 0);
        } else if (this.isQuestion) {
          const i = findExp("pout", "concerned", "surprised");
          model.expression(i >= 0 ? i : 0);
        } else if (this.mood === "explain") {
          const i = findExp("neutral", "smile", "referencesmile");
          model.expression(i >= 0 ? i : 0);
        } else {
          const i = findExp("smile", "neutral", "referencesmile");
          model.expression(i >= 0 ? i : 0);
        }
      } else if (this.activeVariant === "glasses") {
        if (this.mood === "panic") {
          const i = findExp("concerned", "startled", "surprised", "sad");
          model.expression(i >= 0 ? i : Math.min(expDefs.length - 1, Math.max(0, 3)));
        } else if (this.isQuestion) {
          const i = findExp("concerned", "smile", "surprised");
          model.expression(i >= 0 ? i : 0);
        } else if (this.mood === "explain") {
          const i = findExp("smile", "happy", "referencesmile");
          model.expression(i >= 0 ? i : 0);
        } else {
          const i = findExp("happy", "smile", "referencesmile");
          model.expression(i >= 0 ? i : 0);
        }
      } else {
        if (this.mood === "panic") {
          const i = findExp("concerned", "startled", "surprised", "sad");
          model.expression(i >= 0 ? i : Math.min(expDefs.length - 1, Math.max(0, 3)));
        } else if (this.isQuestion) {
          const i = findExp("smile", "concerned", "surprised");
          model.expression(i >= 0 ? i : 0);
        } else if (this.mood === "explain") {
          const i = findExp("smile", "happy", "referencesmile");
          model.expression(i >= 0 ? i : 0);
        } else {
          const i = findExp("happy", "smile", "referencesmile");
          model.expression(i >= 0 ? i : 0);
        }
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

    model.updateTransform();
    this._flushModelUpdate(model, 16);
    this.app.renderer.render(this.app.stage);
  }

  setTalking(v) {
    this.talking = Boolean(v);
    if (!this.talking) {
      this.visemeOpen = 0;
      this.visemeForm = 0;
    }
  }

  setViseme(_viseme, open = 0, form = 0) {
    this.visemeOpen = clamp(Number(open) || 0, 0, 1);
    this.visemeForm = clamp(Number(form) || 0, -1, 1);
  }

  setQuestionMode(v) {
    this.isQuestion = Boolean(v);
  }

  setAudioLipSync(active, open = 0, form = 0) {
    this.audioLip = {
      active: Boolean(active),
      open: clamp(Number(open) || 0, 0, 1),
      form: clamp(Number(form) || 0, -1, 1),
    };
  }

  setPetting(level, dir = 0) {
    this.petLevel = clamp(level || 0, 0, 1);
    this.petDir = clamp(dir || 0, -1, 1);
  }

  setPointer(nx, ny) {
    this.ptrX = clamp(nx || 0, -1.5, 1.5);
    this.ptrY = clamp(ny || 0, -1.5, 1.5);
    if (!this.active || !this.currentModel) return;
    const gx = clamp(this._gazeXFilter.filter(this.ptrX, this._lastDtSec || 1 / 60), -1.5, 1.5);
    const gy = clamp(this._gazeYFilter.filter(this.ptrY, this._lastDtSec || 1 / 60), -1.5, 1.5);
    this._applyGazeFocus(this.currentModel, gx, gy);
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
    this._loadSeq += 1;
    this._accSeq += 1;
    this.active = false;
    this.talking = false;
    this.isQuestion = false;
    this.audioLip = { active: false, open: 0, form: 0 };
    this.clipBottomCssPx = 0;
    this.visemeOpen = 0;
    this.visemeForm = 0;
    this.smoothMouthOpen = 0;
    this.smoothMouthForm = 0;
    this.smoothMouthFormWeight = 0;
    this.petLevel = 0;
    this.petDir = 0;
    this._gazeXFilter.reset(0);
    this._gazeYFilter.reset(0);
    if (this.activeHalo && this.app) {
      this.activeHalo.visible = false;
      this.app.stage.removeChild(this.activeHalo);
      this.activeHalo = null;
    }
    this._baseHaloUrl = null;
    for (const item of this.activeAccessories || []) {
      if (item?.sprite) {
        item.sprite.visible = false;
        if (this.app && item.sprite.parent) this.app.stage.removeChild(item.sprite);
      }
    }
    this.activeAccessories = [];
    this.activeAccessorySpecs = [];
    window.__ACCESSORY_STATE__ = [];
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
