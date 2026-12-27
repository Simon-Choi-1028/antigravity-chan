/**
 * Cartoon-Rendered 3D Walking & Expressive Controller (`Toon3DController` v2)
 *
 * Drives Meshy/Tripo/Blender biped-rigged `.glb` characters (`antigravity-3d`, `codex-3d`, `claude-3d`, custom 3D) with:
 * - Bright flat-hair / smooth-face anime cel-shading (`MeshToonMaterial` + bind-pose facial shader + skinned ink outlines)
 * - Real-time 3D facial expressions even on 0-morph-target meshes:
 *   natural blinking, head-pat / cheer happy `^ ^` eye-smile + cheek blush, Korean/English vowel lip-sync (A/I/U/E/O)
 * - Automatic morph-target driver for Blender/Tripo/VRM-style shape keys (`blink`, `happy`, `aa..oh`, `Corr_ShoulderUp/KneeBend`)
 * - Clavicle-coupled shoulder lifting (prevents shoulder pop-out during wave / cheer / dance)
 * - Real-time foot-contact grounding (`LeftFoot`/`LeftToeBase`/`RightFoot`/`RightToeBase`) + One-Euro jitter filter
 * - Clay preview mode (`setClayMode`) + deterministic 6-view yaw & joint trajectory telemetry (`__TOON3D_TELEMETRY__`)
 */

import * as THREE from "three";
import { GLTFLoader } from "three/addons/GLTFLoader.js";
import { OneEuroFilter } from "/facial_filter.js";

function clamp(v, lo, hi) {
  return v < lo ? lo : v > hi ? hi : v;
}

function makeToonGradientMap() {
  // Crisp bright 2-tone anime cel ramp (flatter hair shading, minimal lumpy mid-gradient!)
  const W = 32;
  const data = new Uint8Array(W * 4);
  for (let i = 0; i < W; i++) {
    let t = 0;
    if (i >= 16) t = 1;
    else if (i >= 14) t = (i - 13) / 3;
    const o = i * 4;
    data[o] = Math.round(230 + (255 - 230) * t);
    data[o + 1] = Math.round(218 + (253 - 218) * t);
    data[o + 2] = Math.round(234 + (251 - 234) * t);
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

function makeSkinnedOutlineMaterial(thickness = 0.0048, hexColor = 0x241d30) {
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

function createAnimeToonMaterial(srcMat, gradientMap, faceUniforms, modelId) {
  const map = srcMat?.map || null;
  if (map) {
    map.colorSpace = THREE.SRGBColorSpace;
    map.needsUpdate = true;
  }
  const baseColor = srcMat?.color ? srcMat.color.clone() : new THREE.Color(0xffffff);
  const mat = new THREE.MeshToonMaterial({
    name: srcMat?.name || "toon",
    color: baseColor,
    map,
    gradientMap,
    transparent: Boolean(srcMat?.transparent),
    alphaTest: srcMat?.alphaTest || 0,
    side: THREE.FrontSide,
  });
  mat.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, faceUniforms);
    shader.vertexShader = shader.vertexShader
      .replace(
        "#include <common>",
        `#include <common>
varying vec3 vRestPos;
varying vec3 vRestNormal;`
      )
      .replace(
        "#include <begin_vertex>",
        `#include <begin_vertex>
vRestPos = position;
vRestNormal = normal;`
      );

    shader.fragmentShader = shader.fragmentShader
      .replace(
        "#include <common>",
        `#include <common>
varying vec3 vRestPos;
varying vec3 vRestNormal;
uniform float uClayMode;
uniform float uHasFaceRig;
uniform float uBlink;
uniform float uSmile;
uniform float uBlush;
uniform float uMouthOpen;
uniform float uMouthWidth;
uniform float uPanic;
uniform vec2 uEyeCenter;
uniform vec2 uEyeRadius;
uniform vec2 uMouthPos;
uniform vec2 uMouthRadius;
uniform vec2 uCheekPos;
uniform vec3 uSkinColor;`
      )
      .replace(
        "#include <map_fragment>",
        `#include <map_fragment>
if (uClayMode > 0.5) {
  diffuseColor.rgb = vec3(0.77, 0.79, 0.82);
} else if (uHasFaceRig > 0.5 && vRestNormal.z > 0.30 && vRestPos.z > 0.05) {
  // Subtle skin/eye coordinate space in bind-pose meters
  vec2 eyeRel = vec2(abs(vRestPos.x) - uEyeCenter.x, vRestPos.y - uEyeCenter.y);
  vec2 en = eyeRel / max(uEyeRadius, vec2(0.004));
  float eyeEllipse = dot(en, en);

  // 1. Eyelid Blink (smooth upper curtain + crisp curved lash arc covering tall anime irises)
  float blinkAmt = clamp(uBlink * (1.0 - uSmile * 0.9), 0.0, 1.0);
  if (blinkAmt > 0.02 && eyeEllipse < 1.25) {
    float lidEdge = mix(1.05, -0.82, blinkAmt);
    float insideOval = 1.0 - smoothstep(0.88, 1.16, eyeEllipse);
    float aboveLid = smoothstep(lidEdge - 0.14, lidEdge + 0.10, en.y);
    float cover = insideOval * aboveLid;
    vec3 lidSkin = mix(uSkinColor, uSkinColor * 0.94, smoothstep(-0.2, 0.9, en.y));
    diffuseColor.rgb = mix(diffuseColor.rgb, lidSkin, cover * 0.98);

    float arcY = lidEdge - 0.10 * en.x * en.x;
    float lashDist = abs(en.y - arcY);
    float lashMask = insideOval * (1.0 - smoothstep(0.09, 0.24, lashDist)) * smoothstep(0.18, 0.45, blinkAmt);
    diffuseColor.rgb = mix(diffuseColor.rgb, vec3(0.16, 0.10, 0.14), lashMask * 0.94);
  }

  // 2. Happy Eye-Smile (^ ^ curved eyelash arc visible even at full-body scale)
  if (uSmile > 0.02 && eyeEllipse < 1.25) {
    float insideOval = 1.0 - smoothstep(0.88, 1.16, eyeEllipse);
    diffuseColor.rgb = mix(diffuseColor.rgb, uSkinColor, insideOval * uSmile * 0.98);
    float arcY = 0.20 - 0.62 * en.x * en.x;
    float arcDist = abs(en.y - arcY);
    float arcMask = insideOval * (1.0 - smoothstep(0.12, 0.28, arcDist)) * (1.0 - smoothstep(0.76, 0.98, abs(en.x)));
    diffuseColor.rgb = mix(diffuseColor.rgb, vec3(0.15, 0.09, 0.14), arcMask * uSmile * 0.96);
  }

  // 3. Rosy Cheek Blush
  if (uBlush > 0.02) {
    vec2 ck = vec2(abs(vRestPos.x) - uCheekPos.x, vRestPos.y - uCheekPos.y) / vec2(0.030, 0.018);
    float ckFall = exp(-dot(ck, ck) * 1.45) * clamp(uBlush, 0.0, 1.0);
    diffuseColor.rgb = mix(diffuseColor.rgb, vec3(0.98, 0.56, 0.60), ckFall * 0.36);
  }

  // 4. Vowel-Shaped Anime Mouth (A/I/U/E/O lip-sync & panic O-mouth)
  float mOpen = max(uMouthOpen, uPanic * 0.72);
  if (mOpen > 0.10) {
    float mw = uMouthRadius.x * clamp(uMouthWidth, 0.55, 1.38);
    float mh = uMouthRadius.y * (0.28 + 1.15 * mOpen);
    vec2 mRel = vec2(vRestPos.x - uMouthPos.x, (vRestPos.y - (uMouthPos.y - mh * 0.24)));
    vec2 mn = mRel / max(vec2(mw, mh), vec2(0.003));
    float mDist = dot(mn, mn);
    float mGain = smoothstep(0.10, 0.26, mOpen);
    float mFill = (1.0 - smoothstep(0.76, 1.02, mDist)) * mGain;
    float mRing = (1.0 - smoothstep(0.78, 1.18, mDist)) * smoothstep(0.60, 0.85, mDist) * mGain;
    float tongue = smoothstep(-0.95, -0.15, -mn.y) * smoothstep(-0.15, 0.45, -mn.y);
    vec3 mouthCol = mix(vec3(0.45, 0.15, 0.23), vec3(0.90, 0.48, 0.55), tongue * 0.75);
    diffuseColor.rgb = mix(diffuseColor.rgb, mouthCol, mFill * 0.94);
    diffuseColor.rgb = mix(diffuseColor.rgb, vec3(0.24, 0.12, 0.16), mRing * 0.65);
  }
}`
      );
  };
  mat.customProgramCacheKey = () => `toon3d-anime-face-v2-${modelId || "default"}`;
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
    this.outlineMat = makeSkinnedOutlineMaterial(0.0048, 0x22192c);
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

    // One-Euro filters for jitter-free gaze, foot grounding, and mouth shaping (Ch 8)
    this._gazeXFilter = new OneEuroFilter(2.2, 0.12, 1.0);
    this._gazeYFilter = new OneEuroFilter(2.2, 0.12, 1.0);
    this._groundFilter = new OneEuroFilter(4.5, 0.25, 1.5);
    this._mouthOpenFilter = new OneEuroFilter(5.0, 0.30, 1.5);
    this._mouthWidthFilter = new OneEuroFilter(5.0, 0.30, 1.5);

    // Blink & viseme state
    this.blinkTimer = 2.1;
    this.blinkPhase = 0;
    this.visemeName = "sil";
    this.visemeOpen = 0;
    this.visemeWidth = 1.0;
    this.clayMode = false;
    this.viewYawOverride = null;
    this.expressionOverride = null;

    this.currentRotY = 0;
    this.currentTimeScale = 1.0;
    this.idleBlend = 0.0; // 0 = walking clip, 1 = standing/procedural pose
    this.poseIdx = 0;
    this.poseOrder = ["walk", "stand", "wave", "cheer", "dance"];
    this._lastHeadZDeg = 0;
    this._tmpVec = new THREE.Vector3();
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
      const hemi = new THREE.HemisphereLight(0xffffff, 0xeef2ff, 1.12);
      this.scene.add(hemi);
      const key = new THREE.DirectionalLight(0xffffff, 0.90);
      key.position.set(1.2, 2.5, 3.2);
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

  _createPrismHalo(headBone, headTopEndBone) {
    const group = new THREE.Group();
    group.name = "ToonPrismHalo";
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

    const baseY = headTopEndBone && headTopEndBone.parent === headBone
      ? Math.max(0.24, headTopEndBone.position.y + 0.045)
      : 0.30;
    group.position.set(0, baseY, 0);
    group._baseY = baseY;
    headBone.add(group);
    return group;
  }

  async _loadEntry(modelSpec) {
    const walkUrl = modelSpec.walkGlb || modelSpec.glb;
    if (!walkUrl) throw new Error("Toon3D model missing walkGlb/glb URL");
    const rigUrl = modelSpec.rigGlb || null;
    const key = `${modelSpec.id}|${walkUrl}`;
    if (this.cache.has(key)) return this.cache.get(key);

    const gltf = await this.loader.loadAsync(walkUrl);
    const model = gltf.scene;
    const root = new THREE.Group();
    const spinPivot = new THREE.Group();
    spinPivot.add(model);
    root.add(spinPivot);

    const fr = modelSpec.faceRig || null;
    const skinArr = Array.isArray(fr?.skinRGB) && fr.skinRGB.length === 3 ? fr.skinRGB : [241, 206, 190];
    const skinCol = new THREE.Color(skinArr[0] / 255, skinArr[1] / 255, skinArr[2] / 255).convertSRGBToLinear();
    const faceUniforms = {
      uClayMode: { value: this.clayMode ? 1.0 : 0.0 },
      uHasFaceRig: { value: fr ? 1.0 : 0.0 },
      uBlink: { value: 0.0 },
      uSmile: { value: 0.0 },
      uBlush: { value: 0.0 },
      uMouthOpen: { value: 0.0 },
      uMouthWidth: { value: 1.0 },
      uPanic: { value: 0.0 },
      uEyeCenter: { value: new THREE.Vector2(fr?.eyeX ?? 0.055, fr?.eyeY ?? 1.695) },
      uEyeRadius: { value: new THREE.Vector2(fr?.eyeRX ?? 0.034, fr?.eyeRY ?? 0.023) },
      uMouthPos: { value: new THREE.Vector2(0.0, fr?.mouthY ?? 1.624) },
      uMouthRadius: { value: new THREE.Vector2(fr?.mouthRX ?? 0.017, fr?.mouthRY ?? 0.010) },
      uCheekPos: { value: new THREE.Vector2(fr?.cheekX ?? 0.060, fr?.cheekY ?? 1.660) },
      uSkinColor: { value: skinCol },
    };

    // Replace PBR materials with anime MeshToonMaterial + bind-pose facial shader + skinned ink outline!
    const outlinesToAdd = [];
    const morphMeshes = [];
    model.traverse((obj) => {
      if (!obj.isMesh) return;
      obj.frustumCulled = false;
      const srcMat = Array.isArray(obj.material) ? obj.material[0] : obj.material;
      obj.material = createAnimeToonMaterial(srcMat, this.gradientMap, faceUniforms, modelSpec.id);
      if (obj.morphTargetDictionary && obj.morphTargetInfluences) {
        morphMeshes.push(obj);
      }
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

    // Grab full humanoid skeleton including clavicles & feet for Ch 7/8 joint coupling & grounding!
    const hips = findBoneByNames(model, ["mixamorig:Hips", "Hips"]);
    const spine = findBoneByNames(model, ["mixamorig:Spine", "Spine"]);
    const spine1 = findBoneByNames(model, ["mixamorig:Spine1", "Spine1"]);
    const spine2 = findBoneByNames(model, ["mixamorig:Spine2", "Spine2"]);
    const head = findBoneByNames(model, ["mixamorig:Head", "Head"]);
    const neck = findBoneByNames(model, ["mixamorig:Neck", "Neck"]);
    const headTop = findBoneByNames(model, ["mixamorig:HeadTop_End", "HeadTop_End"]);
    const leftShoulder = findBoneByNames(model, ["mixamorig:LeftShoulder", "LeftShoulder", "Shoulder.L"]);
    const rightShoulder = findBoneByNames(model, ["mixamorig:RightShoulder", "RightShoulder", "Shoulder.R"]);
    const leftArm = findBoneByNames(model, ["mixamorig:LeftArm", "LeftArm", "UpperArm.L"]);
    const leftFore = findBoneByNames(model, ["mixamorig:LeftForeArm", "LeftForeArm", "Forearm.L"]);
    const leftHand = findBoneByNames(model, ["mixamorig:LeftHand", "LeftHand"]);
    const rightArm = findBoneByNames(model, ["mixamorig:RightArm", "RightArm", "UpperArm.R"]);
    const rightFore = findBoneByNames(model, ["mixamorig:RightForeArm", "RightForeArm", "Forearm.R"]);
    const rightHand = findBoneByNames(model, ["mixamorig:RightHand", "RightHand"]);
    const leftUpLeg = findBoneByNames(model, ["mixamorig:LeftUpLeg", "LeftUpLeg"]);
    const leftLeg = findBoneByNames(model, ["mixamorig:LeftLeg", "LeftLeg"]);
    const leftFoot = findBoneByNames(model, ["mixamorig:LeftFoot", "LeftFoot"]);
    const leftToe = findBoneByNames(model, ["mixamorig:LeftToeBase", "LeftToeBase", "mixamorig:LeftToe_End"]);
    const rightUpLeg = findBoneByNames(model, ["mixamorig:RightUpLeg", "RightUpLeg"]);
    const rightLeg = findBoneByNames(model, ["mixamorig:RightLeg", "RightLeg"]);
    const rightFoot = findBoneByNames(model, ["mixamorig:RightFoot", "RightFoot"]);
    const rightToe = findBoneByNames(model, ["mixamorig:RightToeBase", "RightToeBase", "mixamorig:RightToe_End"]);
    const hipsRestPos = hips ? hips.position.clone() : new THREE.Vector3();

    // AnimationMixer for bipedal walking clip!
    const mixer = new THREE.AnimationMixer(model);
    let walkAction = null;
    const animatedBoneNames = new Set();
    if (Array.isArray(gltf.animations) && gltf.animations.length > 0) {
      const clip = gltf.animations.find((a) => /walk/i.test(a.name)) || gltf.animations[0];
      if (Array.isArray(clip.tracks)) {
        for (const tr of clip.tracks) {
          const nm = String(tr.name || "").split(".")[0];
          if (nm) animatedBoneNames.add(nm);
        }
      }
      walkAction = mixer.clipAction(clip);
      walkAction.play();
      mixer.update(0.016);
      if (hips) {
        hips.position.x = hipsRestPos.x;
        hips.position.z = hipsRestPos.z;
      }
    }

    // Separate standing rest pose from rig.glb (or snapshot from t=0)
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

    // Normalize height & ground feet dead-flush at y = 0!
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

    // Measure baseline sole thickness between foot/toe bones and mesh bottom in rest pose!
    let minFootY = 0;
    const footBones = [leftToe, rightToe, leftFoot, rightFoot].filter(Boolean);
    if (walkAction) {
      const dur = walkAction.getClip().duration || 1.0;
      for (let i = 0; i < 8; i++) {
        mixer.setTime((dur * i) / 8);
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
    const baseModelY = model.position.y;

    // Measure foot bone baseline Y in rest pose so live foot-contact grounding stays exact!
    for (const item of animBones) item.bone.quaternion.copy(item.restQ);
    root.updateMatrixWorld(true);
    let footBoneBaseY = 0.04;
    if (footBones.length > 0) {
      const v = new THREE.Vector3();
      let lo = Infinity;
      for (const fb of footBones) {
        fb.getWorldPosition(v);
        if (v.y < lo) lo = v.y;
      }
      if (Number.isFinite(lo)) footBoneBaseY = lo;
    }

    // Attach optional 3D prism halo directly to Head bone
    let halo = null;
    if (modelSpec.hasPrismHalo && head) {
      halo = this._createPrismHalo(head, headTop);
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

    const restOf = (b) => (b ? (restQuats.get(b.name)?.clone() || b.quaternion.clone()) : null);
    const entry = {
      root, spinPivot, model, mixer, walkAction, shadowDisc,
      hips, spine, spine1, spine2, hipsRestPos, head, neck,
      leftShoulder, rightShoulder, leftArm, leftFore, leftHand, rightArm, rightFore, rightHand,
      leftUpLeg, leftLeg, leftFoot, leftToe, rightUpLeg, rightLeg, rightFoot, rightToe,
      footBones, footBoneBaseY, baseModelY,
      animBones, animatedBoneNames, halo, normScale, faceUniforms, morphMeshes,
      restQ: {
        spine: restOf(spine),
        spine1: restOf(spine1),
        spine2: restOf(spine2),
        head: restOf(head),
        neck: restOf(neck),
        leftShoulder: restOf(leftShoulder),
        rightShoulder: restOf(rightShoulder),
        leftArm: restOf(leftArm),
        leftFore: restOf(leftFore),
        rightArm: restOf(rightArm),
        rightFore: restOf(rightFore),
        leftUpLeg: restOf(leftUpLeg),
        leftLeg: restOf(leftLeg),
        rightUpLeg: restOf(rightUpLeg),
        rightLeg: restOf(rightLeg),
      },
      yawOff,
    };
    this.cache.set(key, entry);
    return entry;
  }

  _applyMorphTargets(entry, weights) {
    if (!entry?.morphMeshes?.length) return;
    for (const mesh of entry.morphMeshes) {
      const dict = mesh.morphTargetDictionary;
      const inf = mesh.morphTargetInfluences;
      for (const [aliasList, val] of weights) {
        for (const name of aliasList) {
          if (name in dict) {
            inf[dict[name]] = clamp(val, 0, 1);
            break;
          }
        }
      }
    }
  }

  setClayMode(enabled) {
    this.clayMode = Boolean(enabled);
    if (this.current?.faceUniforms) {
      this.current.faceUniforms.uClayMode.value = this.clayMode ? 1.0 : 0.0;
    }
    if (this.active && this.renderer && this.scene && this.camera) {
      this.renderer.render(this.scene, this.camera);
    }
  }

  setViewYaw(radOrNull) {
    this.viewYawOverride = typeof radOrNull === "number" && Number.isFinite(radOrNull) ? radOrNull : null;
    if (this.current && this.viewYawOverride !== null) {
      this.current.spinPivot.rotation.y = this.viewYawOverride;
      if (this.renderer && this.scene && this.camera) {
        this.renderer.render(this.scene, this.camera);
      }
    }
  }

  setExpressionOverride(opts) {
    this.expressionOverride = opts && typeof opts === "object" ? { ...opts } : null;
    if (this.active && this.current) {
      this._step(0.016);
      this.renderer.render(this.scene, this.camera);
    }
  }

  setPose(poseName) {
    const idx = this.poseOrder.indexOf(String(poseName || "").toLowerCase());
    if (idx >= 0) {
      this.poseIdx = idx;
      this.walking = (this.poseOrder[idx] === "walk");
      if (this.active && this.current) {
        this._step(0.016);
        this.renderer.render(this.scene, this.camera);
      }
    }
    return this.poseOrder[this.poseIdx];
  }

  async renderBustThumbDataURL(modelSpec, outW = 320, outH = 200) {
    this._capturingThumb = true;
    try {
      const entry = await this._loadEntry(modelSpec);
      const prevActive = this.active;
      const prevCurrent = this.current;
      const prevW = this.viewW;
      const prevH = this.viewH;
      const prevFov = this.camera?.fov || 24;
      const prevPos = this.camera ? this.camera.position.clone() : null;
      const prevQuat = this.camera ? this.camera.quaternion.clone() : null;
      const prevClay = entry.faceUniforms.uClayMode.value;
      this.stop();
      this._ensureRenderer(outW, outH);
      this.camera.fov = 22;
      const focusY = modelSpec.hasPrismHalo ? 1.48 : (modelSpec.id === "codex-3d" ? 1.46 : 1.43);
      const camZ = modelSpec.hasPrismHalo ? 1.46 : (modelSpec.id === "codex-3d" ? 1.54 : 1.34);
      this.camera.position.set(0, focusY + 0.02, camZ);
      this.camera.lookAt(0, focusY - 0.02, 0);
      this.camera.updateProjectionMatrix();

      entry.faceUniforms.uClayMode.value = 0.0;
      entry.faceUniforms.uBlink.value = 0.0;
      entry.faceUniforms.uSmile.value = 0.0;
      entry.faceUniforms.uMouthOpen.value = 0.0;
      if (entry.shadowDisc) entry.shadowDisc.visible = false;
      entry.spinPivot.rotation.set(0, 0.22, 0);
      for (const item of entry.animBones) {
        item.bone.quaternion.copy(item.restQ);
      }
      const lArm = entry.leftArm;
      const rArm = entry.rightArm;
      const prevLArmQ = lArm ? lArm.quaternion.clone() : null;
      const prevRArmQ = rArm ? rArm.quaternion.clone() : null;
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
      if (lArm && prevLArmQ) lArm.quaternion.copy(prevLArmQ);
      if (rArm && prevRArmQ) rArm.quaternion.copy(prevRArmQ);
      if (entry.shadowDisc) entry.shadowDisc.visible = true;
      entry.faceUniforms.uClayMode.value = prevClay;

      this._ensureRenderer(prevW, prevH);
      this.camera.fov = prevFov;
      if (prevPos) this.camera.position.copy(prevPos);
      if (prevQuat) this.camera.quaternion.copy(prevQuat);
      this.camera.updateProjectionMatrix();
      if (prevActive && prevCurrent) {
        this.current = prevCurrent;
        this.scene.add(prevCurrent.root);
        this.active = true;
        this._startLoop();
      }
      return dataUrl;
    } finally {
      this._capturingThumb = false;
    }
  }

  async preload(modelSpec) {
    if (!this._capturingThumb) {
      this._ensureRenderer(this.active ? this.viewW : 360, this.active ? this.viewH : 540);
    }
    const entry = await this._loadEntry(modelSpec);
    if (!this.active && !this._capturingThumb && this.renderer && this.scene) {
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
    entry.faceUniforms.uClayMode.value = this.clayMode ? 1.0 : 0.0;

    this.mood = mood || "happy";
    this.walking = (motion === "taskbar_walk" || !motion) && useFull;
    this.walkDir = bubbleSide === "left" ? -1 : 1;
    this.isDragging = false;
    this.dragVX = 0;
    this.poseIdx = 0;
    this.viewYawOverride = null;
    this.expressionOverride = null;
    this._gazeXFilter.reset(0);
    this._gazeYFilter.reset(0);
    this._groundFilter.reset(0);
    this._mouthOpenFilter.reset(0);
    this._mouthWidthFilter.reset(1);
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
    if (!this.talking) {
      this.visemeName = "sil";
      this.visemeOpen = 0;
      this.visemeWidth = 1.0;
    }
  }

  setViseme(viseme = "sil", open = 0, width = 1.0) {
    this.visemeName = String(viseme || "sil");
    this.visemeOpen = clamp(Number(open) || 0, 0, 1);
    this.visemeWidth = clamp(Number(width) || 1.0, 0.55, 1.38);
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

  _mulBoneEuler(bone, restQ, rx, ry, rz, resetFirst = false) {
    if (!bone) return;
    if (resetFirst && restQ) bone.quaternion.copy(restQ);
    bone.quaternion.multiply(new THREE.Quaternion().setFromEuler(new THREE.Euler(rx, ry, rz, "XYZ")));
  }

  _step(dt) {
    const e = this.current;
    if (!e) return;
    this.totalTime += dt;
    const t = this.totalTime;

    // One-Euro jitter-filtered gaze (Ch 8)
    this.smoothPX = this._gazeXFilter.filter(this.ptrX, dt);
    this.smoothPY = this._gazeYFilter.filter(this.ptrY, dt);

    const poseName = this.poseOrder[this.poseIdx] || "walk";
    const isActivelyWalking = this.walking && !this.isDragging && this.petLevel < 0.08 && poseName === "walk";

    // Smoothly turn between true 3/4 walking profile (±1.22 rad) and front-facing viewer (0 rad) — or QA yaw override!
    if (this.viewYawOverride !== null) {
      this.currentRotY = this.viewYawOverride;
    } else {
      const targetRotY = isActivelyWalking ? (this.walkDir * 1.22) : 0.0;
      const rotK = 1 - Math.exp(-7.5 * dt);
      this.currentRotY += (targetRotY - this.currentRotY) * rotK;
    }
    e.spinPivot.rotation.y = this.currentRotY;

    // Gentle sway when dragged
    const targetTiltZ = this.isDragging ? clamp(-this.dragVX * 0.006, -0.22, 0.22) : 0;
    e.spinPivot.rotation.z += (targetTiltZ - e.spinPivot.rotation.z) * Math.min(1, dt * 10);

    // Advance walking animation smoothly & lock horizontal Hips X/Z root drift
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

    // Blend smoothly toward standing neutral rest pose when stopped / posing
    const targetIdle = isActivelyWalking ? 0.0 : 1.0;
    this.idleBlend += (targetIdle - this.idleBlend) * (1 - Math.exp(-8.5 * dt));
    if (this.idleBlend > 0.01 && e.animBones.length > 0) {
      const blendK = (poseName === "dance" || poseName === "cheer") ? 1.0 : this.idleBlend * 0.94;
      for (const item of e.animBones) {
        item.bone.quaternion.slerp(item.restQ, blendK);
      }
      if (e.hips && this.idleBlend > 0.25 && poseName !== "dance") {
        e.hips.position.y = e.hipsRestPos.y + Math.sin(t * 2.4) * 0.010 * this.idleBlend;
      }
    }

    // Natural relaxed A-pose arms when standing still (with gentle clavicle drop!)
    let leftArmLift = 0;
    let rightArmLift = 0;
    let kneeBendL = 0;
    let kneeBendR = 0;

    if (!isActivelyWalking) {
      const relaxW = this.idleBlend;
      if (poseName === "stand") {
        this._mulBoneEuler(e.leftArm, e.restQ.leftArm, 0.04, 0, -0.96 * relaxW, true);
        this._mulBoneEuler(e.rightArm, e.restQ.rightArm, 0.04, 0, 0.96 * relaxW, true);
        this._mulBoneEuler(e.leftFore, e.restQ.leftFore, 0.14 * relaxW, 0, 0.08 * relaxW, true);
        this._mulBoneEuler(e.rightFore, e.restQ.rightFore, 0.14 * relaxW, 0, -0.08 * relaxW, true);
      } else if (poseName === "wave") {
        // Left arm relaxed; right arm raised with clavicle coupling so shoulder NEVER pops out (Ch 7)!
        this._mulBoneEuler(e.leftArm, e.restQ.leftArm, 0.04, 0, -0.95, true);
        this._mulBoneEuler(e.leftFore, e.restQ.leftFore, 0.14, 0, 0.06, true);
        rightArmLift = 0.72;
        this._mulBoneEuler(e.rightShoulder, e.restQ.rightShoulder, 0, 0, -0.24 * rightArmLift, true);
        this._mulBoneEuler(e.rightArm, e.restQ.rightArm, -0.18, 0.22, -0.42, true);
        this._mulBoneEuler(e.rightFore, e.restQ.rightFore, 0.08, 0.18, -0.58 + Math.sin(t * 6.0) * 0.24, true);
      } else if (poseName === "cheer") {
        // Double-arm cheer with clavicle elevation & subtle bounce!
        const ch = Math.sin(t * 5.2);
        leftArmLift = 0.88;
        rightArmLift = 0.88;
        this._mulBoneEuler(e.spine1, e.restQ.spine1, -0.06, 0, ch * 0.04, true);
        this._mulBoneEuler(e.leftShoulder, e.restQ.leftShoulder, 0, 0, 0.28 * leftArmLift, true);
        this._mulBoneEuler(e.rightShoulder, e.restQ.rightShoulder, 0, 0, -0.28 * rightArmLift, true);
        this._mulBoneEuler(e.leftArm, e.restQ.leftArm, -0.22, -0.20, 0.45 + ch * 0.12, true);
        this._mulBoneEuler(e.rightArm, e.restQ.rightArm, -0.22, 0.20, -0.45 - ch * 0.12, true);
        this._mulBoneEuler(e.leftFore, e.restQ.leftFore, 0.15, -0.15, 0.48 + ch * 0.16, true);
        this._mulBoneEuler(e.rightFore, e.restQ.rightFore, 0.15, 0.15, -0.48 - ch * 0.16, true);
        if (e.hips) e.hips.position.y = e.hipsRestPos.y + Math.abs(ch) * 0.032;
      } else if (poseName === "dance") {
        // Ch 8 Idol Dance Joint Stress-Test: exercises clavicle, shoulders, elbows, spine, hips & knees smoothly!
        const beat = t * 4.4;
        const s1 = Math.sin(beat);
        const c1 = Math.cos(beat);
        const s2 = Math.sin(beat * 2.0);
        const swayX = s1 * 0.038;
        const hipBounce = -Math.abs(s1) * 0.035;
        if (e.hips) {
          e.hips.position.x = e.hipsRestPos.x + swayX;
          e.hips.position.y = e.hipsRestPos.y + hipBounce;
        }
        this._mulBoneEuler(e.spine, e.restQ.spine, 0.04 + s2 * 0.03, s1 * 0.14, -s1 * 0.08, true);
        this._mulBoneEuler(e.spine2, e.restQ.spine2, -0.04, -s1 * 0.10, s1 * 0.06, true);

        // Alternating expressive arms with clavicle lift coupling (tucked cleanly inside 360px canvas!)
        leftArmLift = clamp(0.45 + s1 * 0.45, 0, 1);
        rightArmLift = clamp(0.45 - s1 * 0.45, 0, 1);
        this._mulBoneEuler(e.leftShoulder, e.restQ.leftShoulder, 0, 0, 0.26 * leftArmLift, true);
        this._mulBoneEuler(e.rightShoulder, e.restQ.rightShoulder, 0, 0, -0.26 * rightArmLift, true);
        this._mulBoneEuler(e.leftArm, e.restQ.leftArm, -0.32 - s1 * 0.20, -0.28, -0.68 + s1 * 0.46, true);
        this._mulBoneEuler(e.rightArm, e.restQ.rightArm, -0.32 + s1 * 0.20, 0.28, 0.68 + s1 * 0.46, true);
        this._mulBoneEuler(e.leftFore, e.restQ.leftFore, 0.36, -0.30, 0.82 + c1 * 0.28, true);
        this._mulBoneEuler(e.rightFore, e.restQ.rightFore, 0.36, 0.30, -0.82 + c1 * 0.28, true);

        // Knee bounce & alternating step
        kneeBendL = clamp(0.18 + Math.max(0, s1) * 0.32, 0, 0.6);
        kneeBendR = clamp(0.18 + Math.max(0, -s1) * 0.32, 0, 0.6);
        this._mulBoneEuler(e.leftUpLeg, e.restQ.leftUpLeg, -kneeBendL * 0.55, 0, -s1 * 0.07, true);
        this._mulBoneEuler(e.leftLeg, e.restQ.leftLeg, kneeBendL, 0, 0, true);
        this._mulBoneEuler(e.rightUpLeg, e.restQ.rightUpLeg, -kneeBendR * 0.55, 0, -s1 * 0.07, true);
        this._mulBoneEuler(e.rightLeg, e.restQ.rightLeg, kneeBendR, 0, 0, true);
      }
    }

    // Head gaze tracking & head-pat nuzzle
    let headYawApplied = 0;
    const headDrivenByAnim = e.animatedBoneNames?.has(e.head?.name) || e.animBones.some((i) => i.bone === e.head);
    if (e.head) {
      if (e.restQ.head && (!headDrivenByAnim || !e.walkAction || e.animBones.length === 0)) {
        e.head.quaternion.copy(e.restQ.head);
      }
      const lookW = isActivelyWalking ? 0.25 : 0.88;
      const petNuzzle = this.petLevel > 0.02
        ? (this.petDir * 0.14 + Math.sin(t * 3.0) * 0.05) * this.petLevel
        : 0;
      const danceTilt = poseName === "dance" ? Math.sin(t * 4.4) * 0.12 : 0;
      const danceYaw = poseName === "dance" ? Math.sin(t * 2.2) * 0.14 : 0;
      const yaw = clamp(this.smoothPX * 0.26 * lookW + danceYaw, -0.34, 0.34);
      const pitch = clamp(this.smoothPY * 0.14 * lookW + (this.talking ? Math.sin(t * 10) * 0.025 : 0), -0.20, 0.20);
      const roll = petNuzzle + danceTilt + Math.sin(t * 1.8) * 0.02;
      headYawApplied = yaw;
      this._lastHeadZDeg = (roll * 180) / Math.PI;
      e.head.quaternion.multiply(new THREE.Quaternion().setFromEuler(new THREE.Euler(pitch, yaw, roll, "YXZ")));
    }

    // Real-time Foot-Contact Grounding (Ch 8: keep planted foot flush on y=0 without floating or sinking!)
    e.model.position.y = e.baseModelY;
    e.root.updateMatrixWorld(true);
    let footMinY = e.footBoneBaseY;
    let groundDelta = 0;
    if (e.footBones.length > 0 && !this.isDragging) {
      let lo = Infinity;
      for (const fb of e.footBones) {
        fb.getWorldPosition(this._tmpVec);
        if (this._tmpVec.y < lo) lo = this._tmpVec.y;
      }
      if (Number.isFinite(lo)) {
        footMinY = lo;
        const desiredShift = clamp(e.footBoneBaseY - lo, -0.14, 0.14);
        groundDelta = this._groundFilter.filter(desiredShift, dt);
        e.model.position.y = e.baseModelY + groundDelta;
        e.root.updateMatrixWorld(true);
      }
    }
    const footFloatY = Math.abs((footMinY + groundDelta) - e.footBoneBaseY);

    // 3D Facial Expression & Vowel Lip-Sync (Ch 2, 5, 6, 9)
    this.blinkTimer -= dt;
    if (this.blinkTimer <= 0) {
      this.blinkPhase = 0.14;
      this.blinkTimer = 2.4 + Math.random() * 2.4;
    } else if (this.blinkPhase > 0) {
      this.blinkPhase = Math.max(0, this.blinkPhase - dt);
    }
    const autoBlink = this.blinkPhase > 0 ? Math.sin((this.blinkPhase / 0.14) * Math.PI) : 0;
    const petSt = clamp((this.petLevel - 0.12) / 0.32, 0, 1);
    const autoSmile = Math.max(petSt * petSt * (3 - 2 * petSt), (poseName === "cheer" || poseName === "dance") ? 1.0 : 0);
    const autoBlush = Math.max(this.petLevel * 0.95, (poseName === "cheer" || poseName === "dance") ? 0.55 : 0.12);
    const rawOpen = this.talking
      ? (this.visemeOpen > 0.01 ? this.visemeOpen : Math.max(0, Math.sin(t * 16.0)) * 0.72)
      : 0;
    const rawWidth = this.talking ? this.visemeWidth : 1.0;
    const smoothOpen = this._mouthOpenFilter.filter(rawOpen, dt);
    const smoothWidth = this._mouthWidthFilter.filter(rawWidth, dt);

    const ov = this.expressionOverride || {};
    const finalBlink = typeof ov.blink === "number" ? clamp(ov.blink, 0, 1) : autoBlink;
    const finalSmile = typeof ov.smile === "number" ? clamp(ov.smile, 0, 1) : autoSmile;
    const finalBlush = typeof ov.blush === "number" ? clamp(ov.blush, 0, 1) : autoBlush;
    const finalMouthOpen = typeof ov.mouthOpen === "number" ? clamp(ov.mouthOpen, 0, 1) : smoothOpen;
    const finalMouthWidth = typeof ov.mouthWidth === "number" ? clamp(ov.mouthWidth, 0.55, 1.38) : smoothWidth;
    const finalPanic = typeof ov.panic === "number" ? clamp(ov.panic, 0, 1) : (this.mood === "panic" ? 1.0 : 0.0);

    e.faceUniforms.uClayMode.value = this.clayMode ? 1.0 : 0.0;
    e.faceUniforms.uBlink.value = finalBlink;
    e.faceUniforms.uSmile.value = finalSmile;
    e.faceUniforms.uBlush.value = finalBlush;
    e.faceUniforms.uMouthOpen.value = finalMouthOpen;
    e.faceUniforms.uMouthWidth.value = finalMouthWidth;
    e.faceUniforms.uPanic.value = finalPanic;

    // Also drive native GLTF / Tripo / Blender morph targets when present!
    this._applyMorphTargets(e, [
      [["blink", "Blink", "eyeBlink", "Fcl_EYE_Close"], finalBlink],
      [["happy", "joy", "smile", "Fcl_EYE_Joy"], finalSmile],
      [["aa", "A", "Fcl_MTH_A", "mouthOpen"], this.visemeName === "aa" ? finalMouthOpen : finalMouthOpen * 0.45],
      [["ih", "I", "Fcl_MTH_I"], this.visemeName === "ih" ? finalMouthOpen : 0],
      [["ou", "U", "Fcl_MTH_U"], this.visemeName === "ou" ? finalMouthOpen : 0],
      [["ee", "E", "Fcl_MTH_E"], this.visemeName === "ee" ? finalMouthOpen : 0],
      [["oh", "O", "Fcl_MTH_O"], this.visemeName === "oh" ? finalMouthOpen : 0],
      [["Corr_ShoulderUp.L", "Corr_ShoulderUp_L"], leftArmLift],
      [["Corr_ShoulderUp.R", "Corr_ShoulderUp_R"], rightArmLift],
      [["Corr_KneeBend.L", "Corr_KneeBend_L"], kneeBendL],
      [["Corr_KneeBend.R", "Corr_KneeBend_R"], kneeBendR],
    ]);

    // Subtle floating motion on antigravity-3d's 3D prism halo
    if (e.halo) {
      e.halo.position.y = e.halo._baseY + Math.sin(t * 2.6) * 0.012;
      e.halo.rotation.z = -0.04 + Math.sin(t * 1.5) * 0.04;
    }

    const posOf = (b) => {
      if (!b) return null;
      b.getWorldPosition(this._tmpVec);
      return [
        Math.round(this._tmpVec.x * 10000) / 10000,
        Math.round(this._tmpVec.y * 10000) / 10000,
        Math.round(this._tmpVec.z * 10000) / 10000,
      ];
    };

    window.__TOON3D_STATE__ = {
      rotY: Math.round(this.currentRotY * 100) / 100,
      walkDir: this.walkDir,
      walking: isActivelyWalking,
      pose: poseName,
      timeScale: Math.round(this.currentTimeScale * 100) / 100,
      clayMode: this.clayMode,
      blink: Math.round(finalBlink * 1000) / 1000,
      smile: Math.round(finalSmile * 1000) / 1000,
      mouthOpen: Math.round(finalMouthOpen * 1000) / 1000,
      mouthWidth: Math.round(finalMouthWidth * 1000) / 1000,
      groundDelta: Math.round(groundDelta * 10000) / 10000,
    };

    window.__TOON3D_TELEMETRY__ = {
      pose: poseName,
      t: Math.round(t * 1000) / 1000,
      footBoneBaseY: Math.round(e.footBoneBaseY * 10000) / 10000,
      footMinY: Math.round(footMinY * 10000) / 10000,
      footFloatY: Math.round(footFloatY * 10000) / 10000,
      groundDelta: Math.round(groundDelta * 10000) / 10000,
      clavicleL: Math.round(0.26 * leftArmLift * 10000) / 10000,
      clavicleR: Math.round(0.26 * rightArmLift * 10000) / 10000,
      headYaw: Math.round(headYawApplied * 10000) / 10000,
      joints: {
        hips: posOf(e.hips),
        head: posOf(e.head),
        shoulderL: posOf(e.leftShoulder),
        shoulderR: posOf(e.rightShoulder),
        handL: posOf(e.leftHand),
        handR: posOf(e.rightHand),
        kneeL: posOf(e.leftLeg),
        kneeR: posOf(e.rightLeg),
        footL: posOf(e.leftToe || e.leftFoot),
        footR: posOf(e.rightToe || e.rightFoot),
      },
    };
  }
}
