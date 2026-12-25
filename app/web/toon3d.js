/**
 * Cartoon-Rendered 3D Walking Controller (`Toon3DController`)
 *
 * Drives Meshy biped-rigged `.glb` characters (`antigravity-3d`, `codex-3d`, `claude-3d`) with:
 * - Bright 3-band anime cel-shading (`MeshToonMaterial` + discrete `DataTexture` ramp, NoToneMapping)
 * - Skinned inverted-hull anime ink outlines (`BackSide`, warm dark-indigo `#241d30`)
 * - Optional cel-outlined dual cyan-violet 3D prism halo attached to `mixamorig:Head`
 * - True 3/4 side-profile taskbar walking (`±1.22 rad`, ZERO crab-walk!), grounded dead-flush at `y = 0`
 * - Locks horizontal `Hips` X/Z root drift while keeping vertical stride bounce
 * - Smoothly stops, faces the viewer (`rotY -> 0`), tracks cursor gaze, and nuzzles when hovered/petted!
 */

import * as THREE from "three";
import { GLTFLoader } from "three/addons/GLTFLoader.js";

function clamp(v, lo, hi) {
  return v < lo ? lo : v > hi ? hi : v;
}

function makeToonGradientMap() {
  // Warm smooth-edge 2-tone anime cel ramp (32x1 LinearFilter):
  //   0..13: warm rose-lavender shadow [226, 214, 230]
  //   14..16: crisp 3-texel anti-aliased transition (eliminates polygon staircase facets!)
  //   17..31: warm luminous ivory lit [255, 253, 251]
  const W = 32;
  const data = new Uint8Array(W * 4);
  for (let i = 0; i < W; i++) {
    let t = 0;
    if (i >= 17) t = 1;
    else if (i >= 14) t = (i - 13) / 4;
    const o = i * 4;
    data[o] = Math.round(226 + (255 - 226) * t);
    data[o + 1] = Math.round(214 + (253 - 214) * t);
    data[o + 2] = Math.round(230 + (251 - 230) * t);
    data[o + 3] = 255;
  }
  const tex = new THREE.DataTexture(data, W, 1, THREE.RGBAFormat);
  tex.colorSpace = THREE.NoColorSpace;
  tex.minFilter = THREE.LinearFilter;
  tex.magFilter = THREE.LinearFilter;
  tex.wrapS = THREE.ClampToEdgeWrapping;
  tex.wrapT = THREE.ClampToEdgeWrapping;
  tex.generateMipmaps = false;
  tex.needsUpdate = true;
  return tex;
}

function makeGroundShadowTexture() {
  const cv = document.createElement("canvas");
  cv.width = 128;
  cv.height = 64;
  const ctx = cv.getContext("2d");
  const grad = ctx.createRadialGradient(64, 32, 4, 64, 32, 60);
  grad.addColorStop(0.0, "rgba(15, 20, 34, 0.28)");
  grad.addColorStop(0.55, "rgba(15, 20, 34, 0.14)");
  grad.addColorStop(1.0, "rgba(15, 20, 34, 0.0)");
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 128, 64);
  const tex = new THREE.CanvasTexture(cv);
  tex.needsUpdate = true;
  return tex;
}

function makeSkinnedOutlineMaterial(thickness = 0.0044, hexColor = 0x241d30) {
  const mat = new THREE.MeshBasicMaterial({
    color: hexColor,
    side: THREE.BackSide,
    depthWrite: true,
    polygonOffset: true,
    polygonOffsetFactor: 1,
    polygonOffsetUnits: 1,
  });
  mat.onBeforeCompile = (shader) => {
    shader.uniforms.uOutlineWidth = { value: thickness };
    shader.vertexShader = shader.vertexShader
      .replace(
        "#include <common>",
        "#include <common>\nuniform float uOutlineWidth;"
      )
      .replace(
        "#include <begin_vertex>",
        "#include <begin_vertex>\ntransformed += normalize(normal) * uOutlineWidth;"
      );
  };
  mat.customProgramCacheKey = () => `toon3d-outline-${thickness.toFixed(4)}-${hexColor}`;
  return mat;
}

function findBoneByNames(root, names) {
  let found = null;
  root.traverse((obj) => {
    if (found) return;
    if (names.includes(obj.name)) found = obj;
  });
  if (found) return found;
  root.traverse((obj) => {
    if (found) return;
    const lo = (obj.name || "").toLowerCase();
    for (const n of names) {
      if (lo.includes(n.toLowerCase())) {
        found = obj;
        return;
      }
    }
  });
  return found;
}

export class Toon3DController {
  constructor() {
    this.canvas = null;
    this.renderer = null;
    this.scene = null;
    this.camera = null;
    this.loader = new GLTFLoader();
    this.gradientMap = makeToonGradientMap();
    this.shadowTex = makeGroundShadowTexture();
    this.outlineMat = makeSkinnedOutlineMaterial(0.0052, 0x22192c);
    this.cache = new Map();
    this.current = null;
    this.active = false;
    this.rafId = null;
    this.lastTs = 0;

    this.viewW = 360;
    this.viewH = 540;
    this.mood = "happy";
    this.walking = true;
    this.walkDir = 1;
    this.isDragging = false;
    this.dragVX = 0;
    this.talking = false;
    this.totalTime = 0;

    this.ptrX = 0;
    this.ptrY = 0;
    this.smoothPX = 0;
    this.smoothPY = 0;
    this.petLevel = 0;
    this.petDir = 0;

    this.currentRotY = 0;
    this.currentTimeScale = 1.0;
    this.idleBlend = 0.0; // 0 = walking clip, 1 = standing idle rest pose
    this.poseIdx = 0;
    this.poseOrder = ["walk", "stand", "wave"];
    this._lastHeadZDeg = 0;
  }

  attach(canvasEl) {
    this.canvas = canvasEl;
  }

  _ensureRenderer(w = 360, h = 540) {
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
      this.camera = new THREE.PerspectiveCamera(24, w / h, 0.05, 30);
      this.camera.position.set(0, 0.86, 4.45);
      this.camera.lookAt(0, 0.83, 0);

      // Crisp bright anime lighting — flat front key + cool sky bounce!
      const hemi = new THREE.HemisphereLight(0xffffff, 0xeef2ff, 1.05);
      this.scene.add(hemi);
      const key = new THREE.DirectionalLight(0xffffff, 0.95);
      key.position.set(1.4, 2.6, 3.0);
      this.scene.add(key);
      const rim = new THREE.DirectionalLight(0xd8f3ff, 0.35);
      rim.position.set(-2.0, 1.8, -1.8);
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

  _createPrismHalo(headBone, headTopEndBone, normScale) {
    const group = new THREE.Group();
    group.name = "ToonPrismHalo";
    // Scaled in bone-local space (divide by normScale? No, bone world scale is normScale,
    // so radius ~0.13m in model meters fits cleanly above the head!)
    const inv = 1.0 / (Math.max(normScale, 0.001));
    const r = 0.135;
    const outer = new THREE.Mesh(
      new THREE.TorusGeometry(r, 0.0075, 14, 64),
      new THREE.MeshBasicMaterial({ color: 0x3ef0ff })
    );
    const inner = new THREE.Mesh(
      new THREE.TorusGeometry(r * 0.91, 0.006, 14, 64),
      new THREE.MeshBasicMaterial({ color: 0xa78bfa })
    );
    const outline = new THREE.Mesh(
      new THREE.TorusGeometry(r, 0.0115, 14, 64),
      new THREE.MeshBasicMaterial({ color: 0x241d30, side: THREE.BackSide })
    );
    const glow = new THREE.Mesh(
      new THREE.TorusGeometry(r * 0.96, 0.018, 10, 64),
      new THREE.MeshBasicMaterial({ color: 0x7dd3fc, transparent: true, opacity: 0.24, depthWrite: false })
    );
    group.add(glow, outline, outer, inner);
    group.rotation.x = Math.PI / 2 - 0.12;
    group.rotation.z = -0.04;

    // Position right above HeadTop_End (or fixed offset above Head)
    const baseY = headTopEndBone && headTopEndBone.parent === headBone
      ? Math.max(0.24, headTopEndBone.position.y + 0.045)
      : 0.30;
    group.position.set(0, baseY, 0);
    group._baseY = baseY;
    void inv;
    headBone.add(group);
    return group;
  }

  async _loadEntry(modelSpec) {
    const walkUrl = modelSpec.walkGlb;
    const rigUrl = modelSpec.rigGlb || null;
    const key = `${modelSpec.id}|${walkUrl}`;
    if (this.cache.has(key)) return this.cache.get(key);

    const gltf = await this.loader.loadAsync(walkUrl);
    const model = gltf.scene;
    const root = new THREE.Group();
    const spinPivot = new THREE.Group();
    spinPivot.add(model);
    root.add(spinPivot);

    // Replace PBR materials with bright discrete anime MeshToonMaterial + skinned ink outline!
    const outlinesToAdd = [];
    model.traverse((obj) => {
      if (!obj.isMesh) return;
      obj.frustumCulled = false;
      const srcMat = Array.isArray(obj.material) ? obj.material[0] : obj.material;
      const map = srcMat?.map || null;
      if (map) {
        map.colorSpace = THREE.SRGBColorSpace;
        map.needsUpdate = true;
      }
      const baseColor = srcMat?.color ? srcMat.color.clone() : new THREE.Color(0xffffff);
      // Slight brightening lift so cel-shaded anime colors stay fresh & vibrant
      obj.material = new THREE.MeshToonMaterial({
        name: srcMat?.name || "toon",
        color: baseColor,
        map,
        gradientMap: this.gradientMap,
        transparent: Boolean(srcMat?.transparent),
        alphaTest: srcMat?.alphaTest || 0,
        side: THREE.FrontSide,
      });

      if (obj.isSkinnedMesh && obj.geometry?.attributes?.normal) {
        const outMesh = new THREE.SkinnedMesh(obj.geometry, this.outlineMat);
        outMesh.frustumCulled = false;
        outMesh.name = `${obj.name || "mesh"}_outline`;
        outMesh.bindMode = obj.bindMode;
        outMesh.position.copy(obj.position);
        outMesh.rotation.copy(obj.rotation);
        outMesh.scale.copy(obj.scale);
        outlinesToAdd.push({ parent: obj.parent, outMesh, skeleton: obj.skeleton, bindMatrix: obj.bindMatrix });
      }
    });
    for (const item of outlinesToAdd) {
      item.outMesh.bind(item.skeleton, item.bindMatrix);
      item.parent.add(item.outMesh);
    }

    // Grab bones & save rest poses for smooth standing/wave/gaze blending
    const hips = findBoneByNames(model, ["mixamorig:Hips", "Hips"]);
    const head = findBoneByNames(model, ["mixamorig:Head", "Head"]);
    const neck = findBoneByNames(model, ["mixamorig:Neck", "Neck"]);
    const headTop = findBoneByNames(model, ["mixamorig:HeadTop_End", "HeadTop_End"]);
    const rightArm = findBoneByNames(model, ["mixamorig:RightArm", "RightArm"]);
    const rightFore = findBoneByNames(model, ["mixamorig:RightForeArm", "RightForeArm"]);
    const hipsRestPos = hips ? hips.position.clone() : new THREE.Vector3();

    // AnimationMixer for true Meshy bipedal walking clip!
    const mixer = new THREE.AnimationMixer(model);
    let walkAction = null;
    if (Array.isArray(gltf.animations) && gltf.animations.length > 0) {
      const clip = gltf.animations.find((a) => /walk/i.test(a.name)) || gltf.animations[0];
      walkAction = mixer.clipAction(clip);
      walkAction.play();
      mixer.update(0.016);
      if (hips) {
        hips.position.x = hipsRestPos.x;
        hips.position.z = hipsRestPos.z;
      }
    }

    // Optional separate standing rest pose from rig.glb (or snapshot from t=0)
    const restQuats = new Map();
    if (rigUrl) {
      try {
        const rigGltf = await this.loader.loadAsync(rigUrl);
        rigGltf.scene.traverse((b) => {
          if (b.isBone || b.name.startsWith("mixamorig:")) {
            restQuats.set(b.name, b.quaternion.clone());
          }
        });
      } catch (err) {
        console.warn("[Toon3D] rig.glb rest-pose load skipped:", err);
      }
    }
    const animBones = [];
    model.traverse((b) => {
      if (restQuats.has(b.name) && b !== hips) {
        animBones.push({ bone: b, restQ: restQuats.get(b.name) });
      }
    });

    // Normalize height to 1.66 units & ground feet dead-flush at y = 0!
    const yawOff = Number(modelSpec.yawOffset || 0);
    model.rotation.set(0, yawOff, 0);
    model.updateMatrixWorld(true);
    const box = new THREE.Box3().setFromObject(model);
    const size = new THREE.Vector3();
    const center = new THREE.Vector3();
    box.getSize(size);
    box.getCenter(center);
    const rawH = Math.max(0.01, size.y);
    const targetH = Number(modelSpec.targetHeight || 1.66);
    const normScale = targetH / rawH;
    model.scale.setScalar(normScale);
    model.position.set(-center.x * normScale, -box.min.y * normScale, -center.z * normScale);
    root.updateMatrixWorld(true);

    // Measure foot grounding across a few stride samples so boots never sink below taskbar!
    let minFootY = 0;
    if (walkAction) {
      const dur = walkAction.getClip().duration || 1.0;
      for (let i = 0; i < 6; i++) {
        mixer.setTime((dur * i) / 6);
        if (hips) {
          hips.position.x = hipsRestPos.x;
          hips.position.z = hipsRestPos.z;
        }
        model.updateMatrixWorld(true);
        const sb = new THREE.Box3().setFromObject(model);
        if (i === 0 || sb.min.y < minFootY) minFootY = sb.min.y;
      }
      mixer.setTime(0);
      if (hips) {
        hips.position.x = hipsRestPos.x;
        hips.position.z = hipsRestPos.z;
      }
    }
    model.position.y -= minFootY;

    // Attach optional 3D prism halo for antigravity-3d directly to Head bone
    let halo = null;
    if (modelSpec.hasPrismHalo && head) {
      halo = this._createPrismHalo(head, headTop, normScale);
    }

    // Soft ground contact shadow disc planted flush at taskbar level (`y = 0.003`)
    const shadowGeo = new THREE.PlaneGeometry(0.62, 0.30);
    const shadowMat = new THREE.MeshBasicMaterial({
      map: this.shadowTex,
      transparent: true,
      depthWrite: false,
    });
    const shadowDisc = new THREE.Mesh(shadowGeo, shadowMat);
    shadowDisc.rotation.x = -Math.PI / 2;
    shadowDisc.position.set(0, 0.003, 0);
    shadowDisc.name = "ToonGroundShadow";
    root.add(shadowDisc);

    const entry = {
      root, spinPivot, model, mixer, walkAction, shadowDisc,
      hips, hipsRestPos, head, neck, rightArm, rightFore,
      animBones, halo, normScale,
      headRestQ: head ? head.quaternion.clone() : null,
      neckRestQ: neck ? neck.quaternion.clone() : null,
      yawOff,
    };
    this.cache.set(key, entry);
    return entry;
  }

  async renderBustThumbDataURL(modelSpec, outW = 320, outH = 200) {
    // Render crisp transparent cel-shaded 3D bust portrait for Control Panel card!
    const prevActive = this.active;
    const prevCurrent = this.current;
    const prevW = this.viewW;
    const prevH = this.viewH;
    const prevFov = this.camera?.fov || 24;
    const prevPos = this.camera ? this.camera.position.clone() : null;
    this.stop();
    this._ensureRenderer(outW, outH);
    this.camera.fov = 22;
    const focusY = modelSpec.hasPrismHalo ? 1.48 : 1.43;
    this.camera.position.set(0, focusY + 0.02, modelSpec.hasPrismHalo ? 1.46 : 1.34);
    this.camera.lookAt(0, focusY - 0.02, 0);
    this.camera.updateProjectionMatrix();

    const entry = await this._loadEntry(modelSpec);
    if (entry.shadowDisc) entry.shadowDisc.visible = false;
    entry.spinPivot.rotation.set(0, 0.22, 0);
    for (const item of entry.animBones) {
      item.bone.quaternion.copy(item.restQ);
    }
    // Lower T-pose arms into a cute relaxed A-pose so card thumbnails match the 2D portraits!
    const lArm = findBoneByNames(entry.model, ["mixamorig:LeftArm", "LeftArm"]);
    const rArm = findBoneByNames(entry.model, ["mixamorig:RightArm", "RightArm"]);
    if (lArm) lArm.quaternion.multiply(new THREE.Quaternion().setFromEuler(new THREE.Euler(0, 0, -1.08)));
    if (rArm) rArm.quaternion.multiply(new THREE.Quaternion().setFromEuler(new THREE.Euler(0, 0, 1.08)));
    if (entry.hips) {
      entry.hips.position.copy(entry.hipsRestPos);
    }
    if (entry.halo) {
      entry.halo.position.y = entry.halo._baseY;
      entry.halo.rotation.z = -0.04;
    }
    this.scene.add(entry.root);
    entry.root.visible = true;
    this.renderer.render(this.scene, this.camera);
    const dataUrl = this.canvas.toDataURL("image/png");
    this.scene.remove(entry.root);
    if (entry.shadowDisc) entry.shadowDisc.visible = true;

    // Restore viewport size
    this._ensureRenderer(prevW, prevH);
    this.camera.fov = prevFov;
    if (prevPos) this.camera.position.copy(prevPos);
    this.camera.updateProjectionMatrix();
    if (prevActive && prevCurrent) {
      this.current = prevCurrent;
      this.scene.add(prevCurrent.root);
      this.active = true;
      this._startLoop();
    }
    return dataUrl;
  }

  async preload(modelSpec) {
    this._ensureRenderer(360, 540);
    const entry = await this._loadEntry(modelSpec);
    if (!this.active) {
      entry.root.visible = false;
      this.scene.add(entry.root);
      try { this.renderer.compile(this.scene, this.camera); } catch {}
      this.scene.remove(entry.root);
      entry.root.visible = true;
    }
  }

  async loadAndPlay(modelSpec, mood, motion, bubbleSide, anchor = "bottom", framingMode = "full") {
    const useFull = framingMode !== "bust";
    this._ensureRenderer(360, useFull ? 540 : 360);
    if (useFull) {
      this.camera.fov = 24;
      this.camera.position.set(0, 0.88, 4.55);
      this.camera.lookAt(0, 0.85, 0);
    } else {
      this.camera.fov = 24;
      this.camera.position.set(0, 1.38, 2.05);
      this.camera.lookAt(0, 1.33, 0);
    }
    this.camera.updateProjectionMatrix();

    const entry = await this._loadEntry(modelSpec);
    if (this.current && this.current !== entry) {
      this.scene.remove(this.current.root);
    }
    this.current = entry;
    this.scene.add(entry.root);
    entry.root.visible = true;

    this.mood = mood || "happy";
    this.walking = (motion === "taskbar_walk" || !motion) && useFull;
    this.walkDir = bubbleSide === "left" ? -1 : 1;
    this.isDragging = false;
    this.dragVX = 0;
    this.poseIdx = 0;
    this.currentRotY = this.walking ? (this.walkDir * 1.22) : 0;
    this.currentTimeScale = this.walking ? 1.05 : 0;
    this.idleBlend = this.walking ? 0 : 1;
    entry.spinPivot.rotation.set(0, this.currentRotY, 0);

    this.active = true;
    this.lastTs = performance.now();
    this._step(0.016);
    this.renderer.render(this.scene, this.camera);
    this._startLoop();
  }

  setWalkState(walking, dir = 1) {
    this.walking = Boolean(walking);
    if (dir !== 0) this.walkDir = dir > 0 ? 1 : -1;
  }

  setDragState(dragging, vx = 0) {
    this.isDragging = Boolean(dragging);
    this.dragVX = clamp(vx || 0, -60, 60);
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
    const p = this.poseOrder[this.poseIdx];
    this.walking = (p === "walk");
    return p;
  }

  stop() {
    this.active = false;
    this.talking = false;
    this.walking = false;
    this.isDragging = false;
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

    this.smoothPX += (this.ptrX - this.smoothPX) * Math.min(1, dt * 14);
    this.smoothPY += (this.ptrY - this.smoothPY) * Math.min(1, dt * 14);

    const isActivelyWalking = this.walking && !this.isDragging && this.petLevel < 0.08 && this.poseOrder[this.poseIdx] !== "stand" && this.poseOrder[this.poseIdx] !== "wave";

    // Smoothly turn between true 3/4 walking profile (±1.22 rad ≈ ±70°) and front-facing viewer (0 rad)!
    const targetRotY = isActivelyWalking ? (this.walkDir * 1.22) : 0.0;
    const rotK = 1 - Math.exp(-7.5 * dt);
    this.currentRotY += (targetRotY - this.currentRotY) * rotK;
    e.spinPivot.rotation.y = this.currentRotY;

    // Gentle sway when dragged
    const targetTiltZ = this.isDragging ? clamp(-this.dragVX * 0.006, -0.22, 0.22) : 0;
    e.spinPivot.rotation.z += (targetTiltZ - e.spinPivot.rotation.z) * Math.min(1, dt * 10);

    // Advance walking animation smoothly & lock horizontal Hips X/Z root motion
    const targetTS = isActivelyWalking ? 1.05 : 0.0;
    this.currentTimeScale += (targetTS - this.currentTimeScale) * (1 - Math.exp(-8.5 * dt));
    if (e.walkAction) {
      e.walkAction.timeScale = this.currentTimeScale;
    }
    e.mixer.update(dt);
    if (e.hips) {
      e.hips.position.x = e.hipsRestPos.x;
      e.hips.position.z = e.hipsRestPos.z;
    }

    // Blend smoothly toward standing neutral rest pose when stopped / hovered / petted
    const targetIdle = isActivelyWalking ? 0.0 : 1.0;
    this.idleBlend += (targetIdle - this.idleBlend) * (1 - Math.exp(-7.5 * dt));
    if (this.idleBlend > 0.01 && e.animBones.length > 0) {
      for (const item of e.animBones) {
        item.bone.quaternion.slerp(item.restQ, this.idleBlend * 0.92);
      }
      // Subtle breathing bob while standing still
      if (e.hips && this.idleBlend > 0.25) {
        e.hips.position.y = e.hipsRestPos.y + Math.sin(t * 2.4) * 0.012 * this.idleBlend;
      }
    }

    // Optional friendly right-arm wave in "wave" pose
    if (this.poseOrder[this.poseIdx] === "wave" && e.rightArm && e.rightFore && !isActivelyWalking) {
      e.rightArm.rotation.z += -0.65;
      e.rightFore.rotation.z += -0.45 + Math.sin(t * 6.0) * 0.25;
    }

    // Head gaze tracking & head-pat nuzzle (strongest when paused facing viewer)
    if (e.head) {
      const lookW = isActivelyWalking ? 0.25 : 0.90;
      const petNuzzle = this.petLevel > 0.02
        ? (this.petDir * 0.14 + Math.sin(t * 3.0) * 0.05) * this.petLevel
        : 0;
      const yaw = clamp(this.smoothPX * 0.26 * lookW, -0.34, 0.34);
      const pitch = clamp(this.smoothPY * 0.14 * lookW + (this.talking ? Math.sin(t * 10) * 0.03 : 0), -0.20, 0.20);
      const roll = petNuzzle + Math.sin(t * 1.8) * 0.02;
      this._lastHeadZDeg = (roll * 180) / Math.PI;
      const deltaQ = new THREE.Quaternion().setFromEuler(new THREE.Euler(pitch, yaw, roll, "YXZ"));
      e.head.quaternion.multiply(deltaQ);
    }

    // Subtle floating motion on antigravity-3d's 3D prism halo
    if (e.halo) {
      e.halo.position.y = e.halo._baseY + Math.sin(t * 2.6) * 0.012;
      e.halo.rotation.z = -0.04 + Math.sin(t * 1.5) * 0.04;
    }

    window.__TOON3D_STATE__ = {
      rotY: Math.round(this.currentRotY * 100) / 100,
      walkDir: this.walkDir,
      walking: isActivelyWalking,
      timeScale: Math.round(this.currentTimeScale * 100) / 100,
    };
  }
}
