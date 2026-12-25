"""
Blender 5.1 Headless Script:
Builds a second distinct 3D model: "Cyber Mecha Antigravity-chan" (cyber-3d) —
a sleek holographic sci-fi chibi android mascot with glowing LED visor face,
orbital energy rings, holographic wings, full Armature rig, and 6 baked
AnimationClips exported to GLB.

Run:
  blender --background --python tools/build_cyber_3d.py
"""
import math
from pathlib import Path
import bpy
from mathutils import Matrix, Vector


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def make_material(name, base_color, roughness=0.28, metallic=0.35, emission=None, emission_strength=0.0):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*base_color, 1.0)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if emission is not None and emission_strength > 0:
        bsdf.inputs["Emission Color"].default_value = (*emission, 1.0)
        bsdf.inputs["Emission Strength"].default_value = emission_strength
    return mat


def set_smooth(obj):
    if obj.type == "MESH" and obj.data.polygons:
        obj.data.polygons.foreach_set("use_smooth", [True] * len(obj.data.polygons))
        obj.data.update()


def add_sphere(name, loc, scale, mat, segs=24, rings=16, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=segs, ring_count=rings, radius=1.0, location=loc, rotation=rot)
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = scale
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    obj.data.materials.append(mat)
    set_smooth(obj)
    return obj


def add_cylinder(name, loc, radius, depth, mat, verts=24, rot=(0, 0, 0), scale=(1, 1, 1)):
    bpy.ops.mesh.primitive_cylinder_add(vertices=verts, radius=radius, depth=depth, location=loc, rotation=rot)
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = scale
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    obj.data.materials.append(mat)
    set_smooth(obj)
    return obj


def add_torus(name, loc, major_r, minor_r, mat, rot=(0, 0, 0), scale=(1, 1, 1)):
    bpy.ops.mesh.primitive_torus_add(
        major_segments=36,
        minor_segments=14,
        major_radius=major_r,
        minor_radius=minor_r,
        location=loc,
        rotation=rot,
    )
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = scale
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    obj.data.materials.append(mat)
    set_smooth(obj)
    return obj


def add_cone(name, loc, r1, r2, depth, mat, verts=6, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cone_add(vertices=verts, radius1=r1, radius2=r2, depth=depth, location=loc, rotation=rot)
    obj = bpy.context.active_object
    obj.name = name
    obj.data.materials.append(mat)
    return obj


def parent_to_bone(obj, arm_obj, bone_name):
    obj.parent = arm_obj
    obj.parent_type = "BONE"
    obj.parent_bone = bone_name
    bone = arm_obj.data.bones[bone_name]
    tail_offset = Vector((0, bone.length, 0))
    obj.matrix_parent_inverse = (
        arm_obj.matrix_world @ bone.matrix_local @ Matrix.Translation(tail_offset)
    ).inverted()


def build_armature():
    bpy.ops.object.armature_add(enter_editmode=True, location=(0, 0, 0))
    arm_obj = bpy.context.active_object
    arm_obj.name = "CyberRig"
    arm = arm_obj.data
    for b in list(arm.edit_bones):
        arm.edit_bones.remove(b)

    def make_bone(name, head, tail, parent=None, connect=False):
        b = arm.edit_bones.new(name)
        b.head = Vector(head)
        b.tail = Vector(tail)
        if parent is not None:
            b.parent = arm.edit_bones[parent]
            b.use_connect = connect
        return b

    make_bone("Root", (0, 0, 0.0), (0, 0, 0.20))
    make_bone("Body", (0, 0, 0.55), (0, 0, 1.00), parent="Root")
    make_bone("Head", (0, 0, 1.00), (0, 0, 1.56), parent="Body", connect=True)
    make_bone("OrbitRing", (0, 0, 0.90), (0, 0, 1.10), parent="Body")
    make_bone("Arm.L", (0.26, 0, 0.92), (0.56, 0, 0.72), parent="Body")
    make_bone("Arm.R", (-0.26, 0, 0.92), (-0.56, 0, 0.72), parent="Body")
    make_bone("Wing.L", (0.18, 0.16, 0.94), (0.62, 0.28, 1.24), parent="Body")
    make_bone("Wing.R", (-0.18, 0.16, 0.94), (-0.62, 0.28, 1.24), parent="Body")

    bpy.ops.object.mode_set(mode="OBJECT")
    return arm_obj


def build_cyber_meshes(arm_obj):
    mat_pearl = make_material("PearlArmor", (0.94, 0.96, 1.0), roughness=0.22, metallic=0.25)
    mat_dark = make_material("CyberGraphite", (0.10, 0.12, 0.20), roughness=0.25, metallic=0.55)
    mat_visor = make_material("VisorGlass", (0.04, 0.06, 0.14), roughness=0.05, metallic=0.8)
    mat_cyan = make_material("NeonCyan", (0.05, 0.95, 1.0), roughness=0.1, emission=(0.05, 0.95, 1.0), emission_strength=3.0)
    mat_magenta = make_material("NeonPink", (1.0, 0.18, 0.72), roughness=0.1, emission=(1.0, 0.18, 0.72), emission_strength=2.6)
    mat_gold = make_material("AccentGold", (1.0, 0.80, 0.20), roughness=0.2, metallic=0.7)

    parts = []

    # --- SLEEK CYBER HELMET HEAD ---
    parts.append((add_sphere("Helmet", (0, 0.01, 1.31), (0.33, 0.30, 0.29), mat_pearl, segs=32, rings=24), "Head"))
    parts.append((add_sphere("Visor", (0, -0.09, 1.30), (0.28, 0.24, 0.20), mat_visor, segs=32, rings=20), "Head"))

    # Cute glowing ^ ^ LED Eyes on visor!
    for side, sgn in (("L", 1), ("R", -1)):
        ex = sgn * 0.105
        parts.append((add_torus(f"LedEye_{side}", (ex, -0.315, 1.31), 0.050, 0.013, mat_cyan, rot=(math.radians(82), 0, 0), scale=(1.0, 0.7, 1.0)), "Head"))
        # Cyber cat-ear / bunny-sensor antennae!
        parts.append((add_cone(f"EarOuter_{side}", (sgn * 0.22, 0.02, 1.66), 0.085, 0.015, 0.24, mat_pearl, verts=6, rot=(0.05, sgn * -0.22, 0)), "Head"))
        parts.append((add_cone(f"EarGlow_{side}", (sgn * 0.22, -0.02, 1.65), 0.045, 0.008, 0.18, mat_magenta, verts=6, rot=(0.05, sgn * -0.22, 0)), "Head"))
        # Headphone pods
        parts.append((add_cylinder(f"Pod_{side}", (sgn * 0.34, 0.0, 1.31), 0.09, 0.06, mat_dark, rot=(0, math.radians(90), 0)), "Head"))
        parts.append((add_torus(f"PodGlow_{side}", (sgn * 0.37, 0.0, 1.31), 0.075, 0.012, mat_cyan, rot=(0, math.radians(90), 0)), "Head"))

    # Glowing cute digital smile
    parts.append((add_torus("LedSmile", (0, -0.31, 1.22), 0.036, 0.009, mat_magenta, rot=(math.radians(85), 0, 0)), "Head"))

    # --- HOVERING CHIBI ANDROID BODY ---
    parts.append((add_sphere("TorsoUpper", (0, 0, 0.86), (0.21, 0.17, 0.20), mat_pearl), "Body"))
    parts.append((add_cone("TorsoLower", (0, 0, 0.61), 0.08, 0.19, 0.28, mat_dark, verts=16), "Body"))
    parts.append((add_sphere("CoreReactor", (0, -0.17, 0.87), (0.055, 0.022, 0.055), mat_cyan), "Body"))
    parts.append((add_torus("CoreRing", (0, -0.175, 0.87), 0.072, 0.009, mat_magenta, rot=(math.radians(90), 0, 0)), "Body"))
    # Anti-gravity bottom thruster glow
    parts.append((add_torus("ThrusterRing1", (0, 0, 0.44), 0.14, 0.016, mat_cyan), "Body"))
    parts.append((add_torus("ThrusterRing2", (0, 0, 0.34), 0.09, 0.012, mat_magenta), "Body"))

    # --- FLOATING ORBITAL RINGS (OrbitRing bone) ---
    parts.append((add_torus("OrbitalA", (0, 0, 0.90), 0.44, 0.011, mat_cyan, rot=(math.radians(28), math.radians(15), 0)), "OrbitRing"))
    parts.append((add_torus("OrbitalB", (0, 0, 0.90), 0.48, 0.009, mat_magenta, rot=(math.radians(-30), math.radians(-20), 0)), "OrbitRing"))
    parts.append((add_sphere("Satellite1", (0.44, 0, 0.96), (0.036, 0.036, 0.036), mat_gold), "OrbitRing"))
    parts.append((add_sphere("Satellite2", (-0.44, 0, 0.84), (0.030, 0.030, 0.030), mat_cyan), "OrbitRing"))

    # --- FLOATING RAYMAN-STYLE CYBER HANDS ---
    for side, sgn in (("L", 1), ("R", -1)):
        parts.append((add_sphere(f"ShoulderOrb_{side}", (sgn * 0.28, 0, 0.90), (0.065, 0.065, 0.065), mat_dark), f"Arm.{side}"))
        parts.append((add_torus(f"ArmRing_{side}", (sgn * 0.41, 0, 0.81), 0.075, 0.011, mat_cyan, rot=(0, sgn * 0.9, 0)), f"Arm.{side}"))
        parts.append((add_sphere(f"CyberHand_{side}", (sgn * 0.52, -0.04, 0.74), (0.075, 0.070, 0.072), mat_pearl), f"Arm.{side}"))

    # --- HOLOGRAPHIC ENERGY WINGS ---
    for side, sgn in (("L", 1), ("R", -1)):
        parts.append((add_cone(f"HoloWing1_{side}", (sgn * 0.42, 0.24, 1.08), 0.09, 0.015, 0.44, mat_cyan, verts=4, rot=(0.15, sgn * -1.05, sgn * -0.2)), f"Wing.{side}"))
        parts.append((add_cone(f"HoloWing2_{side}", (sgn * 0.36, 0.25, 0.88), 0.065, 0.012, 0.32, mat_magenta, verts=4, rot=(0.1, sgn * -1.3, sgn * -0.15)), f"Wing.{side}"))

    for obj, bone_name in parts:
        parent_to_bone(obj, arm_obj, bone_name)


def build_animations(arm_obj):
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="POSE")
    pb = arm_obj.pose.bones
    for b in pb:
        b.rotation_mode = "XYZ"

    def reset_pose():
        for b in pb:
            b.location = (0, 0, 0)
            b.rotation_euler = (0, 0, 0)

    def key_all(frame):
        for b in pb:
            b.keyframe_insert(data_path="location", frame=frame)
            b.keyframe_insert(data_path="rotation_euler", frame=frame)

    def make_clip(name, total_frames, pose_fn):
        action = bpy.data.actions.new(name=name)
        if not arm_obj.animation_data:
            arm_obj.animation_data_create()
        arm_obj.animation_data.action = action
        for f in range(0, total_frames + 1, 2):
            t = f / total_frames
            reset_pose()
            pose_fn(t)
            key_all(f)
        track = arm_obj.animation_data.nla_tracks.new()
        track.name = name
        strip = track.strips.new(name, 0, action)
        strip.action_frame_start = 0
        strip.action_frame_end = total_frames
        arm_obj.animation_data.action = None

    def anim_idle(t):
        a = t * 2 * math.pi
        pb["Root"].location = (0, 0, 0.09 * math.sin(a))
        pb["Head"].rotation_euler = (0.05 * math.sin(a), 0.06 * math.cos(a), 0.08 * math.sin(a))
        pb["OrbitRing"].rotation_euler = (0.15 * math.sin(a), a, 0.15 * math.cos(a))
        pb["Arm.L"].rotation_euler = (0, 0, 0.15 * math.sin(a))
        pb["Arm.R"].rotation_euler = (0, 0, -0.15 * math.sin(a))
        pb["Wing.L"].rotation_euler = (0.2 * math.sin(a * 2), 0, 0)
        pb["Wing.R"].rotation_euler = (0.2 * math.sin(a * 2), 0, 0)

    def anim_wave(t):
        a = t * 2 * math.pi
        pb["Root"].location = (0, 0, 0.08 * math.sin(a * 2))
        pb["OrbitRing"].rotation_euler = (0.12 * math.sin(a - 0.4), a * 2, 0)
        pb["Head"].rotation_euler = (-0.06, 0.06 * math.sin(a - 0.35), 0.14 * math.sin(a - 0.45))
        pb["Arm.L"].rotation_euler = (0.2, 0, 1.35 + 0.35 * math.sin(a * 4))
        pb["Arm.R"].rotation_euler = (0, 0, -0.25 - 0.10 * math.sin(a * 2 - 0.35))
        pb["Wing.L"].rotation_euler = (0.35 * math.sin(a * 4 - 0.4), 0, 0)
        pb["Wing.R"].rotation_euler = (0.35 * math.sin(a * 4 - 0.4), 0, 0)

    def anim_jump(t):
        a = t * 2 * math.pi
        if t < 0.22:
            p = math.sin((t / 0.22) * math.pi * 0.5)
            pb["Root"].location = (0, 0, -0.09 * p)
            pb["Body"].rotation_euler = (0.12 * p, 0, 0)
        elif t < 0.72:
            p = (t - 0.22) / 0.50
            j = math.sin(p * math.pi)
            lag = math.sin(max(0.0, p - 0.10) * math.pi)
            pb["Root"].location = (0, 0, 0.30 * j)
            pb["Body"].rotation_euler = (-0.12 * j, 0, 0)
            pb["Head"].rotation_euler = (-0.10 * lag, 0, 0.10 * math.sin(a))
            pb["Arm.L"].rotation_euler = (0, 0, 1.35 * j + 0.2)
            pb["Arm.R"].rotation_euler = (0, 0, -1.35 * j - 0.2)
        else:
            p = math.sin(((t - 0.72) / 0.28) * math.pi)
            pb["Root"].location = (0, 0, -0.05 * p)
        pb["OrbitRing"].rotation_euler = (0.3 * math.sin(a - 0.4), a * 3, 0)
        pb["Wing.L"].rotation_euler = (0.5 * math.sin(a * 4 - 0.4), 0, 0)
        pb["Wing.R"].rotation_euler = (0.5 * math.sin(a * 4 - 0.4), 0, 0)

    def anim_explain(t):
        a = t * 2 * math.pi
        pb["Root"].location = (0, 0, 0.06 * math.sin(a * 2))
        pb["Body"].rotation_euler = (0.12, 0.08 * math.sin(a), 0)
        pb["Head"].rotation_euler = (-0.08, 0.06 * math.cos(a - 0.35), 0.04 * math.sin(a - 0.45))
        pb["OrbitRing"].rotation_euler = (0.1 * math.sin(a - 0.4), a * 2, 0)
        pb["Arm.R"].rotation_euler = (-0.6, 0.2, -0.8 + 0.25 * math.sin(a * 2))
        pb["Arm.L"].rotation_euler = (0.15, 0, 0.3 + 0.15 * math.cos(a * 2 - 0.35))

    def anim_spin(t):
        a = t * 2 * math.pi
        pb["Root"].location = (0, 0, 0.15 + 0.08 * math.sin(a * 2))
        pb["Root"].rotation_euler = (0, 0, a)
        pb["OrbitRing"].rotation_euler = (0.4 * math.sin(a), -a * 3, 0)
        pb["Arm.L"].rotation_euler = (0, 0, 1.0)
        pb["Arm.R"].rotation_euler = (0, 0, -1.0)

    def anim_panic(t):
        a = t * 2 * math.pi
        pb["Root"].location = (0.04 * math.sin(a * 6), 0, 0.05 * math.cos(a * 6))
        pb["Head"].rotation_euler = (0.1, 0.28 * math.sin(a * 6 - 0.4), 0)
        pb["OrbitRing"].rotation_euler = (0.5 * math.sin(a * 6 - 0.3), a * 5, 0.5 * math.cos(a * 6))
        pb["Arm.L"].rotation_euler = (-0.7, 0, 1.2 + 0.3 * math.sin(a * 6))
        pb["Arm.R"].rotation_euler = (-0.7, 0, -1.2 - 0.3 * math.sin(a * 6))

    def anim_climb(t):
        if t < 0.35:
            p = math.sin((t / 0.35) * math.pi * 0.5)
            pb["Root"].location = (0, 0, -0.80 + 0.35 * p)
            pb["Head"].rotation_euler = (-0.08, 0.24 * math.sin(t * 20), 0)
            pb["Arm.L"].rotation_euler = (-0.85, 0, 1.15)
            pb["Arm.R"].rotation_euler = (-0.85, 0, -1.15)
        elif t < 0.50:
            p = (t - 0.35) / 0.15
            pb["Root"].location = (0, 0, -0.45 - 0.08 * p)
            pb["Body"].rotation_euler = (0.14 * p, 0, 0)
            pb["Arm.L"].rotation_euler = (-1.0, 0, 1.32)
            pb["Arm.R"].rotation_euler = (-1.0, 0, -1.32)
        elif t < 0.84:
            p = (t - 0.50) / 0.34
            ease = 1 - (1 - p) ** 2
            overshoot = 0.09 * math.sin(p * math.pi)
            pb["Root"].location = (0, 0, -0.53 + 0.53 * ease + overshoot)
            pb["Body"].rotation_euler = (-0.12 * math.sin(p * math.pi), 0, 0)
            pb["Arm.L"].rotation_euler = (-1.0 * (1 - ease), 0, 1.32 - 1.02 * ease)
            pb["Arm.R"].rotation_euler = (-1.0 * (1 - ease), 0, -1.32 + 1.02 * ease)
        else:
            p = (t - 0.84) / 0.16
            settle = math.sin(p * math.pi)
            pb["Root"].location = (0, 0, -0.04 * settle)
            pb["Arm.L"].rotation_euler = (0, 0, 0.30)
            pb["Arm.R"].rotation_euler = (0, 0, -0.30)
        pb["OrbitRing"].rotation_euler = (0.2, t * 4 * math.pi, 0)

    def anim_peek(t):
        a = t * 2 * math.pi
        pb["Root"].location = (0.05 * math.sin(a), 0, 0.05 * math.sin(a * 2))
        pb["Body"].rotation_euler = (0.05, 0, 0.18 + 0.06 * math.sin(a))
        pb["Head"].rotation_euler = (-0.05, 0.10 * math.sin(a - 0.35), 0.16 + 0.06 * math.sin(a - 0.45))
        pb["Arm.L"].rotation_euler = (0.2, 0, 1.35 + 0.25 * math.sin(a * 3))
        pb["Arm.R"].rotation_euler = (-0.35, 0, -0.55)
        pb["OrbitRing"].rotation_euler = (0.15 * math.sin(a - 0.4), a * 2, 0)

    make_clip("IdleFloat", 48, anim_idle)
    make_clip("WaveHello", 48, anim_wave)
    make_clip("HappyJump", 48, anim_jump)
    make_clip("ExplainPoint", 48, anim_explain)
    make_clip("VictorySpin", 48, anim_spin)
    make_clip("PanicShake", 36, anim_panic)
    make_clip("TaskbarClimb", 56, anim_climb)
    make_clip("EdgePeek", 48, anim_peek)

    bpy.ops.object.mode_set(mode="OBJECT")


def main():
    clear_scene()
    arm_obj = build_armature()
    build_cyber_meshes(arm_obj)
    build_animations(arm_obj)

    out_path = Path(__file__).resolve().parent.parent / "models" / "cyber-3d" / "model.glb"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=str(out_path),
        export_format="GLB",
        export_animations=True,
        export_nla_strips=True,
        export_force_sampling=True,
        export_materials="EXPORT",
    )
    print(f"[OK] Exported cyber-3d GLB -> {out_path} ({out_path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
