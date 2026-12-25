/**
 * MMD 3D Character Controller (Three.js MMDLoader + MMDAnimationHelper)
 *
 * Drop any `.pmx` or `.pmd` model folder (with optional `.vmd` motion) into
 * `models/<name>/` or `%LOCALAPPDATA%\Antigravity-chan\custom_models\<name>\`.
 * - Auto-normalizes height & feet to y = 0 with Box3 for both Full-Body (360x540) and Bust (360x360)
 * - Supports optional `.vmd` motion playback AND rich procedural animation when no `.vmd` is provided
 * - Global desktop mouse gaze tracking, blinking, lip-sync, directional gravity lean, & head-patting
 */

import * as THREE from "three";
import { MMDLoader } from "three/addons/MMDLoader.js";
import { MMDAnimationHelper } from "three/addons/MMDAnimationHelper.js";

function clamp(v, lo, hi) {
  return v < lo ? lo : v > hi ? hi : v;
}

function findBone(mesh, names) {
  const bones = mesh?.skeleton?.bones || [];
  for (const name of names) {
    const exact = bones.find((b) => b.name === name);
    if (exact) return exact;
  }
  for (const name of names) {
    const lo = name.toLowerCase();
    const partial = bones.find((b) => b.name.toLowerCase().includes(lo));
    if (partial) return partial;
  }
  return null;
}

function findMorphIdx(mesh, names) {
  const dict = mesh?.morphTargetDictionary;
  if (!dict) return -1;
  for (const n of names) {
    if (typeof dict[n] === "number") return dict[n];
  }
  const keys = Object.keys(dict);
  for (const n of names) {
    const lo = n.toLowerCase();
    const hit = keys.find((k) => k.toLowerCase().includes(lo));
    if (hit) return dict[hit];
  }
  return -1;
}

export class MMD3DController {
  constructor() {
    this.canvas = null;
    this.renderer = null;
    this.scene = null;
    this.camera = null;
    this.loader = new MMDLoader();
    this.helper = new MMDAnimationHelper({ afterglow: 2.0 });
    this.cache = new Map();
    this.current = null;
    this.active = false;
    this.rafId = null;
    this.lastTs = 0;

    this.viewW = 360;
    this.viewH = 360;
    this.framingMode = "bust";
    this.mood = "happy";
    this.anchor = "bottom";
    this.bubbleSide = "left";
    this.talking = false;
    this.talkPhase = 0;
    this.totalTime = 0;
    this.ptrX = 0;
    this.ptrY = 0;
    this.smoothPX = 0;
    this.smoothPY = 0;
    this.petLevel = 0;
    this.petDir = 0;
    this.blinkTimer = 2.6;
    this.blinkPhase = 0;
    this.poseIdx = 0;
    this.poseOrder = ["idle", "wave", "cheer"];
  }

  attach(canvasEl) {
    this.canvas = canvasEl;
    this._ensureRenderer(360, 360);
  }

  _ensureRenderer(w = 360, h = 360) {
    if (!this.renderer) {
      this.renderer = new THREE.WebGLRenderer({
        canvas: this.canvas,
        alpha: true,
        antialias: true,
        premultipliedAlpha: false,
        preserveDrawingBuffer: true,
      });
      this.renderer.setClearColor(0x000000, 0);
      this.renderer.outputColorSpace = THREE.SRGBColorSpace;
      this.renderer.toneMapping = THREE.NoToneMapping;
      this.scene = new THREE.Scene();
      this.camera = new THREE.PerspectiveCamera(28, w / h, 0.05, 80);

      const hemi = new THREE.HemisphereLight(0xffffff, 0xe8ecff, 1.15);
      this.scene.add(hemi);
      const key = new THREE.DirectionalLight(0xffffff, 1.25);
      key.position.set(2.0, 3.0, 3.0);
      this.scene.add(key);
      const rim = new THREE.DirectionalLight(0xc8ecff, 0.55);
      rim.position.set(-2.0, 2.0, -2.0);
      this.scene.add(rim);
    }
    if (this.viewW !== w || this.viewH !== h) {
      this.viewW = w;
      this.viewH = h;
      this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      this.renderer.setSize(w, h, false);
      this.camera.aspect = w / h;
      this.camera.updateProjectionMatrix();
    }
  }

  async _loadModel(modelSpec) {
    const url = modelSpec.pmx || modelSpec.pmd;
    if (!url) throw new Error("MMD model missing pmx/pmd URL");
    const vmdUrl = modelSpec.vmd || null;
    const key = `${url}|${vmdUrl || ""}`;
    if (this.cache.has(key)) return this.cache.get(key);

    const mesh = await new Promise((resolve, reject) => {
      this.loader.load(url, resolve, undefined, reject);
    });

    // Sanitize empty morph attribute arrays (MMDLoader adds empty [] for 0-morph PMX files,
    // which causes Three.js to emit USE_MORPHTARGETS without MORPHTARGETS_COUNT!)
    const ma = mesh.geometry?.morphAttributes;
    if (ma) {
      for (const key of Object.keys(ma)) {
        if (!Array.isArray(ma[key]) || ma[key].length === 0) delete ma[key];
      }
    }
    if (!ma || Object.keys(ma).length === 0) {
      mesh.morphTargetInfluences = undefined;
      mesh.morphTargetDictionary = undefined;
    }

    // Replace MMDLoader's version-coupled shader materials with native Three.js MeshToonMaterial
    // so crisp anime cel-shading compiles cleanly across every Three.js release!
    const rawMats = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
    const safeMats = rawMats.map((m) => {
      if (!m) return m;
      const color = m.color && typeof m.color.clone === "function" ? m.color.clone() : new THREE.Color(0xffffff);
      const opacity = typeof m.opacity === "number" ? m.opacity : 1.0;
      return new THREE.MeshToonMaterial({
        name: m.name || "",
        color,
        map: m.map || null,
        transparent: Boolean(m.transparent || opacity < 0.99),
        opacity,
        alphaTest: m.alphaTest || (m.map ? 0.05 : 0),
        side: THREE.DoubleSide,
      });
    });
    mesh.material = Array.isArray(mesh.material) ? safeMats : safeMats[0];

    // Normalize feet to y=0, total height to 1.70 units
    const root = new THREE.Group();
    root.add(mesh);
    root.updateMatrixWorld(true);
    const box = new THREE.Box3().setFromObject(mesh);
    const size = new THREE.Vector3();
    const center = new THREE.Vector3();
    box.getSize(size);
    box.getCenter(center);
    const h = Math.max(0.001, size.y);
    const normScale = 1.7 / h;
    mesh.scale.setScalar(normScale);
    mesh.position.set(-center.x * normScale, -box.min.y * normScale, -center.z * normScale);

    // Optional VMD animation playback
    let hasVmd = false;
    if (vmdUrl) {
      try {
        const anim = await new Promise((resolve, reject) => {
          this.loader.loadAnimation(vmdUrl, mesh, resolve, undefined, reject);
        });
        this.helper.add(mesh, { animation: anim, physics: false, ik: true });
        hasVmd = true;
      } catch (err) {
        console.warn("[MMD] VMD load failed, using procedural animation:", err);
      }
    }

    const bones = {
      head: findBone(mesh, ["頭", "head"]),
      neck: findBone(mesh, ["首", "neck"]),
      upper: findBone(mesh, ["上半身", "upper body"]),
      armL: findBone(mesh, ["左腕", "left arm", "arm_l"]),
      armR: findBone(mesh, ["右腕", "right arm", "arm_r"]),
      elbowL: findBone(mesh, ["左ひじ", "left elbow"]),
      elbowR: findBone(mesh, ["右ひじ", "right elbow"]),
    };
    const restRot = {};
    for (const [k, b] of Object.entries(bones)) {
      if (b) restRot[k] = b.rotation.clone();
    }
    const morphs = {
      blink: findMorphIdx(mesh, ["まばたき", "blink"]),
      smile: findMorphIdx(mesh, ["笑い", "にこり", "smile", "happy"]),
      blush: findMorphIdx(mesh, ["照れ", "赤面", "blush"]),
      mouthA: findMorphIdx(mesh, ["あ", "a", "mouth_a"]),
      surprise: findMorphIdx(mesh, ["びっくり", "驚", "surprise"]),
    };

    const entry = { root, mesh, bones, restRot, morphs, hasVmd };
    this.cache.set(key, entry);
    return entry;
  }

  _applyCamera(framingMode) {
    if (framingMode === "full") {
      this.camera.fov = 26;
      this.camera.position.set(0, 0.88, 4.35);
      this.camera.lookAt(0, 0.85, 0);
    } else {
      this.camera.fov = 26;
      this.camera.position.set(0, 1.38, 1.92);
      this.camera.lookAt(0, 1.32, 0);
    }
    this.camera.updateProjectionMatrix();
  }

  async preload(modelSpec) {
    this._ensureRenderer(360, this.active ? this.viewH : 360);
    const entry = await this._loadModel(modelSpec);
    if (!this.active) {
      entry.root.visible = false;
      this.scene.add(entry.root);
      try { this.renderer.compile(this.scene, this.camera); } catch {}
      this.scene.remove(entry.root);
      entry.root.visible = true;
    }
  }

  async loadAndPlay(modelSpec, mood, motion, bubbleSide, anchor = "bottom", framingMode = "bust") {
    const useFull = framingMode === "full";
    this.framingMode = useFull ? "full" : "bust";
    this._ensureRenderer(360, useFull ? 540 : 360);
    this._applyCamera(this.framingMode);

    const entry = await this._loadModel(modelSpec);
    if (this.current && this.current !== entry) {
      this.scene.remove(this.current.root);
    }
    this.current = entry;
    this.scene.add(entry.root);
    entry.root.visible = true;

    this.mood = mood || "happy";
    this.bubbleSide = bubbleSide || "left";
    this.anchor = anchor || "bottom";
    this.active = true;
    this.lastTs = performance.now();
    this._step(0.016);
    this.renderer.render(this.scene, this.camera);
    this._startLoop();
  }

  setTalking(v) {
    this.talking = Boolean(v);
  }

  setPointer(nx, ny) {
    this.ptrX = clamp(nx, -1.5, 1.5);
    this.ptrY = clamp(ny, -1.5, 1.5);
  }

  setPetting(level, dir = 0) {
    this.petLevel = clamp(level || 0, 0, 1);
    this.petDir = clamp(dir || 0, -1, 1);
  }

  cyclePose() {
    this.poseIdx = (this.poseIdx + 1) % this.poseOrder.length;
    return this.poseOrder[this.poseIdx];
  }

  stop() {
    this.active = false;
    this.talking = false;
    if (this.rafId !== null) {
      cancelAnimationFrame(this.rafId);
      this.rafId = null;
    }
    if (this.current && this.scene) {
      this.scene.remove(this.current.root);
    }
  }

  _startLoop() {
    if (this.rafId !== null) return;
    const tick = (now) => {
      this.rafId = requestAnimationFrame(tick);
      if (!this.active || !this.current) return;
      const elapsed = now - this.lastTs;
      if (elapsed < 7.9) return; // Cap cleanly at 120 FPS
      const dt = Math.min(elapsed / 1000, 0.05);
      this.lastTs = now;
      this._step(dt);
      this.renderer.render(this.scene, this.camera);
    };
    this.rafId = requestAnimationFrame(tick);
  }

  _step(dt) {
    const e = this.current;
    if (!e) return;
    this.totalTime += dt;
    const t = this.totalTime;

    this.smoothPX += (this.ptrX - this.smoothPX) * Math.min(1, dt * 16);
    this.smoothPY += (this.ptrY - this.smoothPY) * Math.min(1, dt * 16);

    if (e.hasVmd) {
      try { this.helper.update(dt); } catch {}
    }

    // Gravity lean for side/top bezel peeks
    let leanZ = 0;
    if (this.anchor === "left") leanZ = -0.10;
    else if (this.anchor === "right") leanZ = 0.10;

    const { bones, restRot, morphs, mesh } = e;
    const pose = this.poseOrder[this.poseIdx] || "idle";
    const pet = this.petLevel || 0;

    if (bones.upper && restRot.upper) {
      bones.upper.rotation.set(
        restRot.upper.x + Math.sin(t * 2.0) * 0.025,
        restRot.upper.y + this.smoothPX * 0.08,
        restRot.upper.z + leanZ
      );
    }
    if (bones.head && restRot.head) {
      const petNuzzle = pet > 0.04 ? (this.petDir || Math.sin(t * 6.5)) * 0.14 * pet : 0;
      bones.head.rotation.set(
        restRot.head.x + this.smoothPY * 0.14 + pet * 0.08,
        restRot.head.y + this.smoothPX * 0.24,
        restRot.head.z + Math.sin(t * 1.4) * 0.03 + petNuzzle
      );
    }
    if (!e.hasVmd) {
      if (bones.armL && restRot.armL) {
        bones.armL.rotation.z = restRot.armL.z + (pose === "cheer" ? 0.55 + Math.sin(t * 6) * 0.2 : -0.58);
      }
      if (bones.armR && restRot.armR) {
        const wave = pose === "wave" ? (0.45 + Math.sin(t * 5.2) * 0.22) : (pose === "cheer" ? -0.55 - Math.sin(t * 6) * 0.2 : 0.58);
        bones.armR.rotation.z = restRot.armR.z + wave;
      }
      if (bones.elbowR && restRot.elbowR && pose === "wave") {
        bones.elbowR.rotation.z = restRot.elbowR.z - 0.55 + Math.sin(t * 5.2) * 0.22;
      }
    }

    // Morph expressions: blink, smile, blush, lip-sync
    const infl = mesh.morphTargetInfluences;
    if (infl) {
      this.blinkTimer -= dt;
      if (this.blinkTimer <= 0) {
        this.blinkPhase = 0.14;
        this.blinkTimer = 2.6 + Math.random() * 2.4;
      } else if (this.blinkPhase > 0) {
        this.blinkPhase = Math.max(0, this.blinkPhase - dt);
      }
      const blink = this.blinkPhase > 0 ? Math.sin((this.blinkPhase / 0.14) * Math.PI) : 0;
      if (morphs.blink >= 0) infl[morphs.blink] = pet > 0.2 ? 0 : blink;
      if (morphs.smile >= 0) infl[morphs.smile] = pet > 0.15 ? pet : (this.mood === "happy" ? 0.25 : 0);
      if (morphs.blush >= 0) infl[morphs.blush] = pet > 0.1 ? pet : 0;
      if (morphs.surprise >= 0) infl[morphs.surprise] = this.mood === "panic" ? 0.85 : 0;
      if (morphs.mouthA >= 0) {
        if (this.talking) {
          this.talkPhase += dt * 15.0;
          infl[morphs.mouthA] = Math.max(0, Math.sin(this.talkPhase)) * 0.85;
        } else {
          infl[morphs.mouthA] = 0;
        }
      }
    }
  }
}