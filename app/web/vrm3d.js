/**
 * Desktop Mate-style VRM 3D Character Controller (@pixiv/three-vrm 3.3.0)
 *
 * Drives full humanoid CC0 VRoid .vrm avatars with:
 * - True separated shoulder/elbow/wrist/finger bone posing (VRM normalized bones)
 * - Bust-up close-up framing matching Desktop Mate (Miku resting hands on taskbar,
 *   then lifting right arm & pointing/waving toward the viewer!)
 * - Physical edge slide-in/out (NO opacity fade-in!)
 * - Native VRM SpringBone hair & ribbon physics via vrm.update(dt)
 * - Natural random blinking, mood expressions, and real-time lip-sync
 * - 3 visual rendering styles: 'anime' (crisp MToon), 'pixel' (low-res pixelated 3D),
 *   and 'gekkiga' (high-contrast manga ink)
 */

import * as THREE from "three";
import { GLTFLoader } from "three/addons/GLTFLoader.js";
import { VRMLoaderPlugin, VRMUtils } from "@pixiv/three-vrm";

function clamp(v, lo, hi) {
  return v < lo ? lo : v > hi ? hi : v;
}

function lerp(a, b, t) {
  return a + (b - a) * t;
}

function smoothstep(t) {
  const x = clamp(t, 0, 1);
  return x * x * (3 - 2 * x);
}

function easeOutCubic(t) {
  const x = clamp(t, 0, 1);
  return 1 - Math.pow(1 - x, 3);
}

export class VRM3DController {
  constructor() {
    this.canvas = null;
    this.renderer = null;
    this.scene = null;
    this.camera = null;
    this.clock = new THREE.Clock();
    this.loader = new GLTFLoader();
    this.loader.register((parser) => new VRMLoaderPlugin(parser));

    this.vrmCache = new Map();
    this.currentVrm = null;
    this.activeUrl = null;
    this.active = false;
    this.rafId = null;
    this.lastTs = 0;

    this.styleMode = "anime";
    this.mood = "happy";
    this.motion = "taskbar_climb";
    this.bubbleSide = "left";
    this.anchor = "bottom";
    this.clipTime = 0;
    this.totalTime = 0;
    this.talking = false;
    this.ptrX = 0;
    this.ptrY = 0;
    this.petLevel = 0;
    this.petDir = 0;

    this.headY = 1.40;
    this.chestY = 1.15;

    this.blinkTimer = 2.0;
    this.blinkDur = 0;
    this.poseOverride = null;
    this.poseIdx = 0;
    this.poseOrder = ["point", "wave", "grip", "cheer"];
  }

  attach(canvasEl) {
    this.canvas = canvasEl;
    this._ensureRenderer(360, 360, true);
  }

  _ensureRenderer(w, h, antialias) {
    if (this.renderer && this.canvas._vrmW === w && this.canvas._vrmH === h) return;
    if (this.renderer) {
      this.renderer.dispose();
    }
    this.canvas._vrmW = w;
    this.canvas._vrmH = h;
    this.renderer = new THREE.WebGLRenderer({
      canvas: this.canvas,
      alpha: true,
      antialias,
      premultipliedAlpha: false,
      preserveDrawingBuffer: true,
    });
    this.renderer.setPixelRatio(antialias ? Math.min(window.devicePixelRatio || 1, 2) : 1);
    this.renderer.setSize(w, h, false);
    this.renderer.setClearColor(0x000000, 0);
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.NoToneMapping; // keep crisp MToon anime colors!

    if (!this.scene) {
      this.scene = new THREE.Scene();
      this.camera = new THREE.PerspectiveCamera(26, 1.0, 0.05, 30);

      const hemi = new THREE.HemisphereLight(0xffffff, 0xe8ecff, 1.15);
      this.scene.add(hemi);

      const key = new THREE.DirectionalLight(0xffffff, 1.35);
      key.position.set(1.2, 2.2, 2.4);
      this.scene.add(key);

      const rim = new THREE.DirectionalLight(0xb8ecff, 0.65);
      rim.position.set(-1.6, 1.6, -1.8);
      this.scene.add(rim);
    }
  }

  async loadAndPlay(modelSpec, mood, motion, bubbleSide, anchor = "bottom") {
    this.styleMode = modelSpec.style || "anime";
    this.mood = mood || "happy";
    this.motion = motion || "taskbar_climb";
    this.bubbleSide = bubbleSide || "left";
    this.anchor = anchor || "bottom";
    this.hasAgAccessories = Boolean(modelSpec.antigravityAccessories);
    this.clipTime = 0;
    this.poseOverride = null;

    // Always render crisp full-resolution VRM (pixel/gekkiga have dedicated authentic rigs)
    this._ensureRenderer(360, 360, true);
    this.canvas.style.width = "360px";
    this.canvas.style.height = "360px";

    const url = modelSpec.vrm;
    if (this.currentVrm && this.activeUrl !== url) {
      this.scene.remove(this.currentVrm.scene);
      this.currentVrm = null;
    }

    let vrm = this.vrmCache.get(url);
    if (!vrm) {
      const gltf = await this.loader.loadAsync(url);
      vrm = gltf.userData.vrm;
      if (!vrm) {
        throw new Error(`No VRM data found in ${url}`);
      }
      VRMUtils.removeUnnecessaryVertices(gltf.scene);
      VRMUtils.rotateVRM0(vrm); // Sets standard +Z facing orientation; combined with Math.PI offset in _applyPose
      vrm.scene.traverse((obj) => {
        obj.frustumCulled = false;
      });
      // Save baseline SpringBone stiffness & gravityPower for directional gravity updates
      const joints = vrm.springBoneManager?.joints;
      if (joints) {
        for (const j of joints) {
          if (j._agBaseStiff === undefined) {
            j._agBaseStiff = j.settings?.stiffness ?? 1.0;
            j._agBaseGrav = j.settings?.gravityPower ?? 0.0;
          }
        }
      }
      this.vrmCache.set(url, vrm);
    }

    if (this.currentVrm !== vrm) {
      this.currentVrm = vrm;
      this.activeUrl = url;
      this.scene.add(vrm.scene);
    }

    this._ensureAntigravityAccessories(vrm);

    // Measure actual head & chest bone heights for exact Desktop Mate bust-up framing!
    vrm.scene.position.set(0, 0, 0);
    vrm.scene.rotation.set(0, 0, 0);
    vrm.scene.updateMatrixWorld(true);
    const headNode = vrm.humanoid.getNormalizedBoneNode("head");
    const chestNode = vrm.humanoid.getNormalizedBoneNode("upperChest") || vrm.humanoid.getNormalizedBoneNode("chest");
    const hPos = new THREE.Vector3();
    const cPos = new THREE.Vector3();
    if (headNode) headNode.getWorldPosition(hPos);
    if (chestNode) chestNode.getWorldPosition(cPos);
    this.headY = hPos.y > 0.4 ? hPos.y : 1.38;
    this.chestY = cPos.y > 0.3 ? cPos.y : this.headY - 0.25;

    // Frame bust-up closely like the Hatsune Miku Desktop Mate screenshots — face, shoulders & hands visible!
    // Give upside-down hanging or halo accessories slightly extra headroom so nothing clips.
    const isTop = this.anchor === "top";
    const targetY = this.chestY + (isTop ? 0.05 : (this.hasAgAccessories ? 0.12 : 0.08));
    const camZ = isTop ? 1.88 : (this.hasAgAccessories ? 1.76 : 1.56);
    this.camera.position.set(0, targetY + 0.05, camZ);
    this.camera.lookAt(0, targetY, 0);

    // Apply initial pose and warm up SpringBone physics in the target gravity direction!
    this.active = true;
    this.clock.getDelta();
    this._applyPose(0.016);
    vrm.springBoneManager?.reset();
    for (let i = 0; i < 14; i++) {
      this._updateSpringBoneGravity(vrm, 0, 1.0);
      vrm.update(0.016);
    }
    this.clipTime = 0;
    this._applyPose(0.016);
    this._updateSpringBoneGravity(vrm, this.totalTime, this.clipTime);
    vrm.update(0.016);
    this.renderer.render(this.scene, this.camera);
    this._startLoop();
  }

  async preload(modelSpec) {
    const url = modelSpec?.vrm;
    if (!url || this.vrmCache.has(url)) return;
    const gltf = await this.loader.loadAsync(url);
    const vrm = gltf.userData.vrm;
    if (!vrm) return;
    VRMUtils.removeUnnecessaryVertices(gltf.scene);
    VRMUtils.rotateVRM0(vrm);
    vrm.scene.traverse((obj) => {
      obj.frustumCulled = false;
    });
    const joints = vrm.springBoneManager?.joints;
    if (joints) {
      for (const j of joints) {
        if (j._agBaseStiff === undefined) {
          j._agBaseStiff = j.settings?.stiffness ?? 1.0;
          j._agBaseGrav = j.settings?.gravityPower ?? 0.0;
        }
      }
    }
    this.vrmCache.set(url, vrm);
  }

  setTalking(v) {
    this.talking = Boolean(v);
    if (!this.talking) {
      this.activeViseme = "sil";
      this.visemeOpen = 0;
    }
  }

  setViseme(viseme = "sil", open = 0) {
    this.activeViseme = String(viseme || "sil");
    this.visemeOpen = clamp(Number(open) || 0, 0, 1);
  }

  setPointer(nx, ny) {
    this.ptrX = clamp(nx, -1, 1);
    this.ptrY = clamp(ny, -1, 1);
  }

  setPetting(level, dir = 0) {
    this.petLevel = clamp(level || 0, 0, 1);
    this.petDir = clamp(dir || 0, -1, 1);
  }

  cyclePose() {
    this.poseIdx = (this.poseIdx + 1) % this.poseOrder.length;
    this.poseOverride = this.poseOrder[this.poseIdx];
    this.clipTime = 0;
    return this.poseOverride;
  }

  stop() {
    this.active = false;
    if (this.rafId !== null) {
      cancelAnimationFrame(this.rafId);
      this.rafId = null;
    }
  }

  _startLoop() {
    if (this.rafId !== null) return;
    this.lastTs = performance.now();
    const tick = (now) => {
      this.rafId = requestAnimationFrame(tick);
      if (!this.active || !this.currentVrm) return;
      const elapsed = now - this.lastTs;
      if (elapsed < 7.9) return; // Cap cleanly at 120 FPS
      this.lastTs = now;
      const dt = Math.min(elapsed / 1000, 0.033);
      this.totalTime += dt;
      this.clipTime += dt;
      this._applyPose(dt);
      this.currentVrm.update(dt);
      this.renderer.render(this.scene, this.camera);
    };
    this.rafId = requestAnimationFrame(tick);
  }

  _makeStar4Mesh(radius, thickness, colorHex) {
    const shape = new THREE.Shape();
    const inner = radius * 0.30;
    for (let i = 0; i < 8; i++) {
      const a = i * (Math.PI / 4) - Math.PI / 2;
      const r = i % 2 === 0 ? radius : inner;
      const x = Math.cos(a) * r;
      const y = Math.sin(a) * r;
      if (i === 0) shape.moveTo(x, y);
      else shape.lineTo(x, y);
    }
    shape.closePath();
    const geo = new THREE.ExtrudeGeometry(shape, { depth: thickness, bevelEnabled: false });
    geo.center();
    const mat = new THREE.MeshBasicMaterial({ color: colorHex });
    return new THREE.Mesh(geo, mat);
  }

  _ensureAntigravityAccessories(vrm) {
    if (!vrm._agAccGroup) {
      const headNode = vrm.humanoid?.getNormalizedBoneNode("head");
      if (!headNode) return;
      const group = new THREE.Group();
      group.name = "AntigravityAccessories";

      // Dual concentric neon cyan-violet halo + soft outer glow
      const halo = new THREE.Group();
      const outerRing = new THREE.Mesh(
        new THREE.TorusGeometry(0.118, 0.0052, 14, 64),
        new THREE.MeshBasicMaterial({ color: 0x3ef0ff })
      );
      const innerRing = new THREE.Mesh(
        new THREE.TorusGeometry(0.105, 0.0040, 14, 64),
        new THREE.MeshBasicMaterial({ color: 0xa66bff })
      );
      const glowRing = new THREE.Mesh(
        new THREE.TorusGeometry(0.112, 0.0115, 10, 64),
        new THREE.MeshBasicMaterial({ color: 0x4df2ff, transparent: true, opacity: 0.25, depthWrite: false })
      );
      halo.add(glowRing, outerRing, innerRing);
      halo.position.set(0, 0.285, -0.01);
      halo.rotation.x = Math.PI / 2 - 0.14;
      halo.rotation.z = -0.05;
      group.add(halo);
      vrm._agHalo = halo;

      // Crisp 3D 4-point star hairpins on front-side bangs (local -Z faces camera after rotateVRM0 + Math.PI!)
      const starCyanL = this._makeStar4Mesh(0.022, 0.005, 0x3ef0ff);
      starCyanL.position.set(-0.072, 0.118, -0.098);
      starCyanL.rotation.set(0.12, -0.45, 0.18);
      const starVioletL = this._makeStar4Mesh(0.015, 0.005, 0xa66bff);
      starVioletL.position.set(-0.088, 0.094, -0.088);
      starVioletL.rotation.set(0.10, -0.58, -0.22);

      const starCyanR = this._makeStar4Mesh(0.020, 0.005, 0x3ef0ff);
      starCyanR.position.set(0.074, 0.115, -0.096);
      starCyanR.rotation.set(0.12, 0.45, -0.18);
      const starVioletR = this._makeStar4Mesh(0.014, 0.005, 0xa66bff);
      starVioletR.position.set(0.089, 0.092, -0.086);
      starVioletR.rotation.set(0.10, 0.58, 0.22);

      group.add(starCyanL, starVioletL, starCyanR, starVioletR);
      headNode.add(group);
      vrm._agAccGroup = group;
    }
    vrm._agAccGroup.visible = this.hasAgAccessories;
  }

  _bone(name) {
    return this.currentVrm?.humanoid?.getNormalizedBoneNode(name) || null;
  }

  _setRot(name, x, y, z) {
    const b = this._bone(name);
    if (b) b.rotation.set(x, y, z);
  }

  _curlFingers(side, amount = 0.65, indexStraight = false) {
    // Verified sign in VRM 0.0 rotated space: positive Z on left curls inward/down? Negate if needed after grab.
    const sgn = side === "left" ? -1 : 1;
    const fingers = ["Index", "Middle", "Ring", "Little"];
    for (const f of fingers) {
      const a = indexStraight && f === "Index" ? 0.02 : amount;
      this._setRot(`${side}${f}Proximal`, 0, 0, sgn * a * 0.85);
      this._setRot(`${side}${f}Intermediate`, 0, 0, sgn * a * 1.0);
      this._setRot(`${side}${f}Distal`, 0, 0, sgn * a * 0.7);
    }
    this._setRot(`${side}ThumbProximal`, 0, -sgn * 0.35, sgn * 0.2);
  }

  _updateSpringBoneGravity(vrm, t, ct) {
    const joints = vrm?.springBoneManager?.joints;
    if (!joints) return;
    const imp = ct < 0.75 ? Math.exp(-4.2 * ct) * Math.cos(9.5 * ct) * 0.45 : 0;
    let dx = 0, dy = -1, dz = 0.04;
    let hairPower = 0.09;
    let bustPower = 0.02;
    let stiffMul = 1.0;

    if (this.anchor === "left") {
      // +90deg CW: canvas +X is screen DOWN
      dx = 1.0; dy = imp; dz = 0.14 + 0.06 * Math.sin(t * 1.8);
      hairPower = 0.48; bustPower = 0.05; stiffMul = 0.58;
    } else if (this.anchor === "right") {
      // -90deg CCW: canvas -X is screen DOWN
      dx = -1.0; dy = imp; dz = 0.14 + 0.06 * Math.sin(t * 1.8);
      hairPower = 0.48; bustPower = 0.05; stiffMul = 0.58;
    } else if (this.anchor === "top") {
      // 180deg upside-down: canvas +Y is screen DOWN (+Z drapes forward around cheeks!)
      dx = 0.12 + 0.14 * Math.sin(t * 1.5); dy = 1.0; dz = 0.32;
      hairPower = 0.56; bustPower = 0.05; stiffMul = 0.42;
    } else {
      const leanX = this.anchor === "bl" ? 0.14 : this.anchor === "br" ? -0.14 : 0;
      dx = leanX + 0.04 * Math.sin(t * 1.5); dy = -1.0 + imp; dz = 0.04;
      hairPower = 0.09; bustPower = 0.02; stiffMul = 1.0;
    }

    const len = Math.hypot(dx, dy, dz) || 1;
    const ndx = dx / len, ndy = dy / len, ndz = dz / len;

    for (const j of joints) {
      if (!j.settings) continue;
      const bName = (j.bone?.name || j.settings.comment || "").toLowerCase();
      const isBust = bName.includes("bust") || bName.includes("breast");
      const baseStiff = j._agBaseStiff ?? j.settings.stiffness ?? 1.0;
      const baseGrav = j._agBaseGrav ?? 0.0;
      j.settings.gravityDir.set(ndx, ndy, ndz);
      j.settings.gravityPower = isBust ? bustPower : (this.anchor === "bottom" || this.anchor === "bl" || this.anchor === "br" ? Math.max(baseGrav, hairPower) : hairPower);
      j.settings.stiffness = baseStiff * stiffMul;
    }
  }

  _applyPose(dt) {
    const t = this.totalTime;
    const ct = this.clipTime;
    const vrm = this.currentVrm;
    if (!vrm) return;

    this._updateSpringBoneGravity(vrm, t, ct);
    if (vrm._agHalo && vrm._agAccGroup?.visible) {
      vrm._agHalo.position.y = 0.285 + 0.006 * Math.sin(t * 2.6);
      vrm._agHalo.rotation.z = -0.05 + 0.03 * Math.sin(t * 1.4);
    }

    // 1. Physical slide-in Y offset inside 3D viewport (ZERO opacity fade!)
    // Sideways/top edge peeks are rotated flush by #char-slot & slid by CSS.
    let sceneY = 0;
    let sceneX = 0;
    let sceneRotY = 0;
    if (this.motion === "taskbar_climb" && !this.poseOverride) {
      if (ct < 0.38) {
        sceneY = lerp(-0.56, -0.14, easeOutCubic(ct / 0.38)); // head & hands peek up over taskbar!
      } else if (ct < 0.56) {
        sceneY = lerp(-0.14, -0.16, smoothstep((ct - 0.38) / 0.18)); // tiny cute pause
      } else if (ct < 0.96) {
        sceneY = lerp(-0.16, 0.0, easeOutCubic((ct - 0.56) / 0.40)); // hoist up to rest on taskbar!
      } else {
        sceneY = 0;
      }
    }
    vrm.scene.position.set(sceneX, sceneY, 0);
    // VRMUtils.rotateVRM0(vrm) rotates the model 180° onto -Z in three-vrm 3.x;
    // keep Math.PI offset so the character's FACE always faces our +Z camera!
    vrm.scene.rotation.set(0, Math.PI + sceneRotY, 0);

    // 2. Subtle breathing, anchor tilt & head gaze tracking
    const breath = Math.sin(t * 2.1);
    const sway = Math.sin(t * 1.15);
    let anchorLeanZ = 0;
    let headCraneZ = 0;
    if (this.anchor === "bl") {
      anchorLeanZ = -0.08;
    } else if (this.anchor === "br") {
      anchorLeanZ = 0.08;
    } else if (this.anchor === "left") {
      headCraneZ = -0.10;
    } else if (this.anchor === "right") {
      headCraneZ = 0.10;
    }
    const pet = this.petLevel || 0;
    const petTilt = pet > 0.02 ? (this.petDir * 0.14 + Math.sin(t * 2.8) * 0.04) * pet : 0;
    this._setRot("spine", 0.03 + 0.015 * breath, 0.04 * sway, anchorLeanZ + 0.025 * sway);
    this._setRot("chest", 0.02 * breath, -0.03 * sway, 0.02 * Math.sin(t * 1.15 - 0.4));
    this._setRot("neck", 0.03, clamp(this.ptrX * 0.18, -0.22, 0.22), headCraneZ * 0.5 + 0.03 * sway + petTilt * 0.35);
    this._setRot("head", 0.02 + clamp(-this.ptrY * 0.10, -0.14, 0.14) + pet * 0.05, clamp(this.ptrX * 0.24, -0.28, 0.28), headCraneZ * 0.5 + 0.07 * Math.sin(t * 1.2 - 0.5) + petTilt);

    // 3. Choose active Desktop Mate pose
    // Default sequence for taskbar_climb: grip taskbar rim (0..0.95s) -> lift right arm & point/wave!
    let pose = this.poseOverride;
    if (!pose) {
      if (this.mood === "panic") pose = "panic";
      else if (this.motion === "taskbar_climb" && ct < 0.95) pose = "grip";
      else if (this.mood === "explain") pose = "point";
      else pose = "wave";
    }

    // Verified facing +Z camera! In three-vrm 3.x normalized bone space:
    //   leftShoulder/UpperArm: +Z lowers arm; -Y swings forward
    //   rightShoulder/UpperArm: -Z lowers arm; +Y swings forward
    //   leftLowerArm:  -Y bends elbow forward; rightLowerArm: +Y bends elbow forward
    //   Keep wave/point arms tucked near chest center so they never clip the 340px canvas left edge!
    const blendIn = smoothstep(clamp((ct - 0.85) / 0.45, 0, 1));
    const talkGest = this.talking ? Math.sin(t * 8.5) * 0.05 : 0;

    // LEFT ARM — Resting gracefully at taskbar edge (slightly inward!)
    this._setRot("leftShoulder", 0, 0, 0.04);
    this._setRot("leftUpperArm", 0.0, -0.52, 1.08);
    this._setRot("leftLowerArm", 0.0, -1.25, 0.14);
    this._setRot("leftHand", 0.15, 0.0, -0.10);
    this._curlFingers("left", 0.42, false);

    if (pose === "grip") {
      // Both hands resting forward on the taskbar edge (Miku Screenshot 1!)
      this._setRot("rightShoulder", 0, 0, -0.04);
      this._setRot("rightUpperArm", 0.0, 0.52, -1.08);
      this._setRot("rightLowerArm", 0.0, 1.25, -0.14);
      this._setRot("rightHand", 0.15, 0.0, 0.10);
      this._curlFingers("right", 0.42, false);
    } else if (pose === "point") {
      // Right arm lifted forward pointing clearly toward viewer (Miku Screenshot 2!)
      const p = this.poseOverride ? 1.0 : blendIn;
      this._setRot("rightShoulder", 0, 0, -0.08 * p);
      this._setRot("rightUpperArm", lerp(0.0, -0.20 + talkGest, p), lerp(0.52, 1.28, p), lerp(-1.08, -0.78, p));
      this._setRot("rightLowerArm", lerp(0.0, 0.10, p), lerp(1.25, 0.35, p), lerp(-0.14, 0.08, p));
      this._setRot("rightHand", 0.0, 0.0, 0.08 * Math.sin(t * 2.5));
      this._curlFingers("right", 0.90, p > 0.3);
    } else if (pose === "wave") {
      // Cheerful right hand wave tucked cleanly beside her shoulder (inside canvas!)
      const w = Math.sin(t * 6.0);
      this._setRot("rightShoulder", 0, 0, -0.04);
      this._setRot("rightUpperArm", -0.10, 0.42, -0.92 + 0.05 * w);
      this._setRot("rightLowerArm", -0.15, 0.85, 1.55 - 0.18 * w);
      this._setRot("rightHand", 0.0, 0.0, -0.20 * Math.sin(t * 6.0 - 0.4));
      this._curlFingers("right", 0.08, false);
    } else if (pose === "cheer") {
      const bounce = Math.abs(Math.sin(t * 4.5));
      vrm.scene.position.y += bounce * 0.03;
      this._setRot("leftUpperArm", -0.15, -0.35, 0.65 - 0.10 * bounce);
      this._setRot("leftLowerArm", 0.0, -0.55, -1.25);
      this._setRot("rightUpperArm", -0.15, 0.35, -0.65 + 0.10 * bounce);
      this._setRot("rightLowerArm", 0.0, 0.55, 1.25);
      this._curlFingers("left", 0.10, false);
      this._curlFingers("right", 0.10, false);
    } else if (pose === "panic") {
      const sh = Math.sin(t * 22);
      vrm.scene.position.x += sh * 0.012;
      this._setRot("head", 0.12, sh * 0.14, sh * 0.06);
      this._setRot("leftUpperArm", -0.22, -0.55, 0.72);
      this._setRot("leftLowerArm", 0.0, -0.55, -1.55);
      this._setRot("rightUpperArm", -0.22, 0.55, -0.72);
      this._setRot("rightLowerArm", 0.0, 0.55, 1.55);
      this._curlFingers("left", 0.16, false);
      this._curlFingers("right", 0.16, false);
    }

    // 4. VRM Expressions: Blink, Mood, Petting Smile, Live Lip-Sync
    const em = vrm.expressionManager;
    if (em) {
      this.blinkTimer -= dt;
      if (this.blinkTimer <= 0) {
        this.blinkDur = 0.13;
        this.blinkTimer = 2.5 + Math.random() * 2.5;
      }
      const blinkVal = this.blinkDur > 0 ? 1.0 : 0.0;
      if (this.blinkDur > 0) this.blinkDur -= dt;

      em.setValue("blink", blinkVal);
      const baseHappy = this.mood === "happy" ? 0.55 : 0.0;
      em.setValue("happy", Math.max(baseHappy, pet * 0.92));
      em.setValue("relaxed", this.mood === "explain" ? Math.max(0.35, pet * 0.45) : pet * 0.35);
      em.setValue("surprised", this.mood === "panic" && pet < 0.2 ? 0.90 : 0.0);

      const vNames = ["aa", "ih", "ou", "ee", "oh"];
      if (!this._vrmVisWeights) this._vrmVisWeights = { aa: 0, ih: 0, ou: 0, ee: 0, oh: 0 };
      const vk = 1 - Math.exp(-20 * dt);
      const curV = (this.talking && this.mood !== "panic") ? (this.activeViseme || "aa") : "sil";
      const curOpen = (this.talking && this.mood !== "panic")
        ? (this.visemeOpen > 0.01 ? this.visemeOpen : Math.max(0, Math.sin(t * 18)) * 0.72)
        : 0;
      for (const vn of vNames) {
        const tgt = (curV === vn) ? curOpen * 0.85 : 0;
        this._vrmVisWeights[vn] += (tgt - this._vrmVisWeights[vn]) * vk;
        em.setValue(vn, this._vrmVisWeights[vn]);
      }
    }
  }
}
