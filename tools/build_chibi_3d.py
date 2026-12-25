"""
Blender 5.1 Headless Script:
Builds a stylized 3D Chibi Anime "Antigravity-chan" model, rigs it with a
full humanoid armature, and bakes 6 cute/expressive skeletal AnimationClips
exported to GLB for real-time WebGL/Three.js desktop rendering.

Run:
  blender --background --python tools/build_chibi_3d.py
"""
import math
import os
from pathlib import Path
import bpy
from mathutils import Euler, Vector


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def make_material(name, base_color, roughness=0.45, metallic=0.0, emission=None, emission_strength=0.0):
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


def add_cone(name, loc, r1, r2, depth, mat, verts=28, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cone_add(vertices=verts, radius1=r1, radius2=r2, depth=depth, location=loc, rotation=rot)
    obj = bpy.context.active_object
    obj.name = name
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


def parent_to_bone(obj, arm_obj, bone_name):
    obj.parent = arm_obj
    obj.parent_type = "BONE"
    obj.parent_bone = bone_name
    # Preserve world position relative to bone tail (Blender bone-parent uses bone tail)
    bone = arm_obj.data.bones[bone_name]
    obj.matrix_parent_inverse = (arm_obj.matrix_world @ bone.matrix_local).inverted()
    # Adjust for bone length offset along bone local Y
    tail_offset = Vector((0, bone.length, 0))
    from mathutils import Matrix
    obj.matrix_parent_inverse = (
        arm_obj.matrix_world @ bone.matrix_local @ Matrix.Translation(tail_offset)
    ).inverted()


def build_armature():
    bpy.ops.object.armature_add(enter_editmode=True, location=(0, 0, 0))
    arm_obj = bpy.context.active_object
    arm_obj.name = "AntigravityRig"
    arm = arm_obj.data
    arm.name = "AntigravityArmature"

    # Remove default bone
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

    # Ground at Z=0, total height ~1.75m (chibi proportions)
    make_bone("Root", (0, 0, 0.0), (0, 0, 0.20))
    make_bone("Hips", (0, 0, 0.62), (0, 0, 0.78), parent="Root")
    make_bone("Spine", (0, 0, 0.78), (0, 0, 1.05), parent="Hips", connect=True)
    make_bone("Head", (0, 0, 1.05), (0, 0, 1.58), parent="Spine", connect=True)
    make_bone("Halo", (0, 0, 1.66), (0, 0, 1.80), parent="Head")

    # Arms
    make_bone("UpperArm.L", (0.20, 0, 0.99), (0.42, 0, 0.85), parent="Spine")
    make_bone("Forearm.L", (0.42, 0, 0.85), (0.58, 0, 0.70), parent="UpperArm.L", connect=True)

    make_bone("UpperArm.R", (-0.20, 0, 0.99), (-0.42, 0, 0.85), parent="Spine")
    make_bone("Forearm.R", (-0.42, 0, 0.85), (-0.58, 0, 0.70), parent="UpperArm.R", connect=True)

    # Legs
    make_bone("Leg.L", (0.11, 0, 0.60), (0.12, 0, 0.14), parent="Hips")
    make_bone("Leg.R", (-0.11, 0, 0.60), (-0.12, 0, 0.14), parent="Hips")

    # Floating back wings
    make_bone("Wing.L", (0.14, 0.18, 0.92), (0.50, 0.28, 1.08), parent="Spine")
    make_bone("Wing.R", (-0.14, 0.18, 0.92), (-0.50, 0.28, 1.08), parent="Spine")

    bpy.ops.object.mode_set(mode="OBJECT")
    return arm_obj


def build_chibi_meshes(arm_obj):
    # Materials — vibrant anime chibi palette
    mat_skin = make_material("Skin", (1.0, 0.87, 0.80), roughness=0.52)
    mat_blush = make_material("Blush", (1.0, 0.45, 0.58), roughness=0.6)
    mat_hair = make_material("SilverHair", (0.86, 0.90, 0.98), roughness=0.35, metallic=0.05)
    mat_hair_tip = make_material("HairAccent", (0.52, 0.62, 0.98), roughness=0.32)
    mat_white = make_material("HoodieWhite", (0.95, 0.97, 1.0), roughness=0.45)
    mat_indigo = make_material("SpaceIndigo", (0.13, 0.16, 0.38), roughness=0.4)
    mat_violet = make_material("CosmicViolet", (0.48, 0.26, 0.92), roughness=0.3, emission=(0.48, 0.26, 0.92), emission_strength=0.6)
    mat_cyan = make_material("GlowCyan", (0.10, 0.88, 1.0), roughness=0.15, emission=(0.12, 0.90, 1.0), emission_strength=2.2)
    mat_eye_white = make_material("EyeWhite", (1.0, 1.0, 1.0), roughness=0.1)
    mat_eye_iris = make_material("EyeIris", (0.08, 0.72, 0.98), roughness=0.1, emission=(0.05, 0.55, 0.85), emission_strength=0.55)
    mat_eye_dark = make_material("EyeDark", (0.04, 0.05, 0.14), roughness=0.08)
    mat_mouth = make_material("Mouth", (0.92, 0.35, 0.45), roughness=0.4)
    mat_star = make_material("GoldStar", (1.0, 0.82, 0.22), roughness=0.2, metallic=0.4, emission=(1.0, 0.78, 0.18), emission_strength=1.2)

    parts = []  # list of (obj, bone_name)

    # --- HEAD (facing -Y in Blender so it faces +Z camera in glTF/Three.js!) ---
    # Note: glTF exports Blender -Y as +Z (front). Let's build facing -Y!
    head = add_sphere("HeadMesh", (0, 0, 1.32), (0.31, 0.29, 0.285), mat_skin, segs=32, rings=24)
    parts.append((head, "Head"))

    # Cute ears
    parts.append((add_sphere("EarL", (0.295, 0.01, 1.29), (0.055, 0.045, 0.065), mat_skin), "Head"))
    parts.append((add_sphere("EarR", (-0.295, 0.01, 1.29), (0.055, 0.045, 0.065), mat_skin), "Head"))

    # Anime Eyes (left & right on -Y face)
    for side, sgn in (("L", 1), ("R", -1)):
        ex = sgn * 0.115
        parts.append((add_sphere(f"EyeBase_{side}", (ex, -0.258, 1.31), (0.066, 0.032, 0.078), mat_eye_white), "Head"))
        parts.append((add_sphere(f"EyeIris_{side}", (ex * 0.96, -0.278, 1.305), (0.050, 0.026, 0.062), mat_eye_iris), "Head"))
        parts.append((add_sphere(f"EyePupil_{side}", (ex * 0.96, -0.292, 1.306), (0.028, 0.018, 0.036), mat_eye_dark), "Head"))
        # Sparkle catchlights
        parts.append((add_sphere(f"EyeSpark1_{side}", (ex + sgn * 0.018, -0.303, 1.335), (0.016, 0.010, 0.016), mat_eye_white), "Head"))
        parts.append((add_sphere(f"EyeSpark2_{side}", (ex - sgn * 0.015, -0.302, 1.282), (0.009, 0.008, 0.009), mat_eye_white), "Head"))
        # Upper lash
        parts.append((add_sphere(f"Eyelash_{side}", (ex, -0.275, 1.375), (0.070, 0.024, 0.016), mat_eye_dark, rot=(0, sgn * -0.12, 0)), "Head"))
        # Blush cheeks
        parts.append((add_sphere(f"Blush_{side}", (sgn * 0.165, -0.252, 1.235), (0.045, 0.016, 0.022), mat_blush), "Head"))

    # Cute tiny nose & cheerful smile
    parts.append((add_sphere("Nose", (0, -0.292, 1.258), (0.012, 0.012, 0.010), mat_skin), "Head"))
    parts.append((add_torus("Smile", (0, -0.275, 1.215), 0.038, 0.010, mat_mouth, rot=(math.radians(82), 0, 0), scale=(1.1, 0.7, 0.7)), "Head"))

    # --- HAIR (layered silver bob + bangs + side locks + ahoge!) ---
    parts.append((add_sphere("HairCap", (0, 0.035, 1.375), (0.345, 0.335, 0.315), mat_hair, segs=32, rings=24), "Head"))
    # Back bob volume
    parts.append((add_sphere("HairBack", (0, 0.12, 1.22), (0.33, 0.25, 0.26), mat_hair), "Head"))
    parts.append((add_sphere("HairBackTip", (0, 0.14, 1.07), (0.28, 0.19, 0.14), mat_hair_tip), "Head"))

    # Front bangs (5 sculpted strands)
    bang_specs = [
        (0.0, -0.26, 1.46, (0.085, 0.08, 0.16), (0.25, 0.0, 0.0)),
        (0.11, -0.23, 1.45, (0.08, 0.08, 0.17), (0.22, -0.18, 0.1)),
        (-0.11, -0.23, 1.45, (0.08, 0.08, 0.17), (0.22, 0.18, -0.1)),
        (0.22, -0.15, 1.39, (0.085, 0.09, 0.21), (0.12, -0.25, 0.25)),
        (-0.22, -0.15, 1.39, (0.085, 0.09, 0.21), (0.12, 0.25, -0.25)),
    ]
    for i, (bx, by, bz, bsc, brot) in enumerate(bang_specs):
        parts.append((add_sphere(f"Bang_{i}", (bx, by, bz), bsc, mat_hair, rot=brot), "Head"))

    # Side hair locks framing face
    for side, sgn in (("L", 1), ("R", -1)):
        parts.append((add_sphere(f"SideLock_{side}", (sgn * 0.29, -0.05, 1.18), (0.095, 0.11, 0.24), mat_hair, rot=(0.08, sgn * 0.14, 0)), "Head"))
        parts.append((add_sphere(f"SideTip_{side}", (sgn * 0.28, -0.06, 1.00), (0.065, 0.07, 0.10), mat_hair_tip), "Head"))

    # Cute Ahoge (floating cowlick!)
    parts.append((add_cone("Ahoge", (0.02, -0.02, 1.72), 0.045, 0.005, 0.16, mat_hair, rot=(0.25, 0.3, 0)), "Head"))

    # Cosmic Star Hairpin (on left temple)
    parts.append((add_sphere("HairpinCore", (0.23, -0.20, 1.48), (0.048, 0.024, 0.048), mat_cyan), "Head"))
    parts.append((add_torus("HairpinRing", (0.23, -0.21, 1.48), 0.058, 0.010, mat_star, rot=(math.radians(70), 0.3, 0)), "Head"))

    # --- ANTI-GRAVITY FLOATING HALO (on Halo bone) ---
    parts.append((add_torus("HaloMain", (0, 0.02, 1.78), 0.25, 0.018, mat_cyan, rot=(math.radians(12), 0, 0)), "Halo"))
    parts.append((add_torus("HaloInner", (0, 0.02, 1.78), 0.18, 0.010, mat_violet, rot=(math.radians(-14), 0.2, 0)), "Halo"))
    parts.append((add_sphere("HaloOrb1", (0.25, 0.02, 1.80), (0.032, 0.032, 0.032), mat_star), "Halo"))
    parts.append((add_sphere("HaloOrb2", (-0.25, 0.02, 1.76), (0.026, 0.026, 0.026), mat_cyan), "Halo"))

    # --- TORSO & FUTURISTIC HOODIE ---
    # Neck
    parts.append((add_cylinder("Neck", (0, 0, 1.05), 0.062, 0.10, mat_skin), "Spine"))
    # Hoodie Collar
    parts.append((add_torus("HoodieCollar", (0, 0.01, 1.03), 0.145, 0.048, mat_white, rot=(math.radians(10), 0, 0)), "Spine"))
    # Hoodie Torso
    parts.append((add_cone("HoodieTorso", (0, 0, 0.87), 0.22, 0.16, 0.32, mat_white), "Spine"))
    # Indigo chest stripe & glowing star emblem
    parts.append((add_cylinder("ChestBand", (0, -0.02, 0.88), 0.185, 0.08, mat_indigo, scale=(1.0, 0.92, 1.0)), "Spine"))
    parts.append((add_sphere("ChestCore", (0, -0.195, 0.89), (0.042, 0.018, 0.042), mat_cyan), "Spine"))
    # Hoodie drawstrings
    parts.append((add_cylinder("CordL", (0.055, -0.185, 0.93), 0.008, 0.13, mat_cyan), "Spine"))
    parts.append((add_cylinder("CordR", (-0.055, -0.185, 0.93), 0.008, 0.13, mat_cyan), "Spine"))

    # Flared Cosmic Skirt (parented to Hips)
    parts.append((add_cone("Skirt", (0, 0, 0.64), 0.28, 0.18, 0.22, mat_indigo), "Hips"))
    parts.append((add_torus("SkirtTrim", (0, 0, 0.54), 0.275, 0.016, mat_cyan), "Hips"))

    # --- ARMS & ANTI-GRAVITY WRIST RINGS ---
    for side, sgn in (("L", 1), ("R", -1)):
        # Upper sleeve
        parts.append((add_sphere(f"Shoulder_{side}", (sgn * 0.21, 0, 0.97), (0.085, 0.085, 0.085), mat_white), f"UpperArm.{side}"))
        parts.append((add_cylinder(f"UpperArmMesh_{side}", (sgn * 0.31, 0, 0.92), 0.068, 0.22, mat_white, rot=(0, sgn * math.radians(58), 0)), f"UpperArm.{side}"))
        # Forearm sleeve + cyan cuff + cute hand + floating ring
        parts.append((add_cylinder(f"ForearmMesh_{side}", (sgn * 0.48, 0, 0.79), 0.064, 0.20, mat_indigo, rot=(0, sgn * math.radians(48), 0)), f"Forearm.{side}"))
        parts.append((add_torus(f"WristRing_{side}", (sgn * 0.54, 0, 0.74), 0.095, 0.013, mat_cyan, rot=(0, sgn * math.radians(48), 0)), f"Forearm.{side}"))
        parts.append((add_sphere(f"Hand_{side}", (sgn * 0.58, 0, 0.70), (0.055, 0.050, 0.052), mat_skin), f"Forearm.{side}"))

    # --- LEGS & ANTI-GRAVITY BOOTS ---
    for side, sgn in (("L", 1), ("R", -1)):
        lx = sgn * 0.115
        parts.append((add_cylinder(f"Thigh_{side}", (lx, 0, 0.44), 0.064, 0.24, mat_skin), f"Leg.{side}"))
        parts.append((add_cylinder(f"Sock_{side}", (lx, 0, 0.27), 0.060, 0.16, mat_indigo), f"Leg.{side}"))
        parts.append((add_sphere(f"Boot_{side}", (lx, -0.03, 0.14), (0.072, 0.115, 0.078), mat_white), f"Leg.{side}"))
        parts.append((add_torus(f"BootGlow_{side}", (lx, -0.02, 0.09), 0.072, 0.012, mat_cyan), f"Leg.{side}"))

    # --- FLOATING ENERGY WINGS (back) ---
    for side, sgn in (("L", 1), ("R", -1)):
        parts.append((add_sphere(f"WingMain_{side}", (sgn * 0.34, 0.23, 0.98), (0.20, 0.025, 0.10), mat_cyan, rot=(0.1, sgn * -0.28, sgn * -0.35)), f"Wing.{side}"))
        parts.append((add_sphere(f"WingSub_{side}", (sgn * 0.29, 0.24, 0.85), (0.14, 0.022, 0.065), mat_violet, rot=(0.1, sgn * 0.22, sgn * -0.25)), f"Wing.{side}"))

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
            b.scale = (1, 1, 1)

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
            t = f / total_frames  # 0..1
            reset_pose()
            pose_fn(t)
            key_all(f)
        # Push into NLA track so glTF exports EVERY clip cleanly!
        track = arm_obj.animation_data.nla_tracks.new()
        track.name = name
        strip = track.strips.new(name, 0, action)
        strip.action_frame_start = 0
        strip.action_frame_end = total_frames
        arm_obj.animation_data.action = None

    # 1. IdleFloat — gentle zero-gravity bob + halo spin + soft wing flutter
    def anim_idle(t):
        ang = t * 2 * math.pi
        pb["Root"].location = (0, 0, 0.06 * math.sin(ang))
        pb["Spine"].rotation_euler = (0.04 * math.sin(ang), 0.03 * math.cos(ang), 0)
        pb["Head"].rotation_euler = (0.05 * math.sin(ang), 0.04 * math.sin(ang * 0.5), 0.08 * math.cos(ang))
        pb["Halo"].rotation_euler = (0, ang, 0)
        pb["Halo"].location = (0, 0.025 * math.sin(ang * 2), 0)
        pb["UpperArm.L"].rotation_euler = (0, 0, 0.14 + 0.08 * math.sin(ang))
        pb["UpperArm.R"].rotation_euler = (0, 0, -0.14 - 0.08 * math.sin(ang))
        pb["Wing.L"].rotation_euler = (0.18 * math.sin(ang * 2), 0, 0)
        pb["Wing.R"].rotation_euler = (0.18 * math.sin(ang * 2), 0, 0)
        pb["Leg.L"].rotation_euler = (0.08 * math.sin(ang), 0, 0)
        pb["Leg.R"].rotation_euler = (-0.08 * math.sin(ang), 0, 0)

    # 2. WaveHello — overlapping shoulder -> forearm -> head follow-through wave!
    def anim_wave(t):
        ang = t * 2 * math.pi
        pb["Root"].location = (0, 0, 0.06 * abs(math.sin(ang * 2)))
        pb["Spine"].rotation_euler = (0.03 * math.sin(ang * 2), 0, 0.09 * math.sin(ang))
        pb["Head"].rotation_euler = (-0.06, 0.06 * math.sin(ang - 0.35), 0.15 * math.sin(ang - 0.45))
        pb["Halo"].rotation_euler = (0.08 * math.sin(ang - 0.6), ang * 2, 0)
        # Raise Left arm (viewer's right) high and wave with elbow phase lag!
        pb["UpperArm.L"].rotation_euler = (0.2, 0, 1.38 + 0.12 * math.sin(ang * 4))
        pb["Forearm.L"].rotation_euler = (0.1, 0, 0.48 * math.sin(ang * 4 - 0.45))
        pb["UpperArm.R"].rotation_euler = (0, 0, -0.25 - 0.10 * math.sin(ang * 2 - 0.3))
        pb["Wing.L"].rotation_euler = (0.30 * math.sin(ang * 4 - 0.4), 0, 0)
        pb["Wing.R"].rotation_euler = (0.30 * math.sin(ang * 4 - 0.4), 0, 0)

    # 3. HappyJump — anticipation crouch -> stretch launch -> overshoot -> squash settle!
    def anim_jump(t):
        ang = t * 2 * math.pi
        if t < 0.22:
            p = math.sin((t / 0.22) * math.pi * 0.5)
            pb["Root"].location = (0, 0, -0.08 * p)
            pb["Spine"].rotation_euler = (0.14 * p, 0, 0)
            pb["UpperArm.L"].rotation_euler = (0.35 * p, 0, 0.25)
            pb["UpperArm.R"].rotation_euler = (0.35 * p, 0, -0.25)
        elif t < 0.72:
            p = (t - 0.22) / 0.50
            jump = math.sin(p * math.pi)
            lag = math.sin(max(0.0, p - 0.10) * math.pi)
            pb["Root"].location = (0, 0, 0.28 * jump)
            pb["Spine"].rotation_euler = (-0.14 * jump, 0, 0)
            pb["Head"].rotation_euler = (-0.12 * lag, 0, 0.10 * math.sin(ang))
            pb["UpperArm.L"].rotation_euler = (0, 0, 1.42 * jump + 0.2)
            pb["Forearm.L"].rotation_euler = (0, 0, 0.32 * lag)
            pb["UpperArm.R"].rotation_euler = (0, 0, -1.42 * jump - 0.2)
            pb["Forearm.R"].rotation_euler = (0, 0, -0.32 * lag)
            pb["Leg.L"].rotation_euler = (0.45 * jump, 0, 0.15 * jump)
            pb["Leg.R"].rotation_euler = (-0.35 * jump, 0, -0.15 * jump)
        else:
            p = math.sin(((t - 0.72) / 0.28) * math.pi)
            pb["Root"].location = (0, 0, -0.05 * p)
            pb["Spine"].rotation_euler = (0.10 * p, 0, 0)
        pb["Halo"].rotation_euler = (0.12 * math.sin(ang - 0.5), ang * 3, 0)
        pb["Wing.L"].rotation_euler = (0.45 * math.sin(ang * 4 - 0.4), 0, 0)
        pb["Wing.R"].rotation_euler = (0.45 * math.sin(ang * 4 - 0.4), 0, 0)

    # 4. ExplainPoint — leaning forward with overlapping gesture lag!
    def anim_explain(t):
        ang = t * 2 * math.pi
        pb["Root"].location = (0, 0, 0.04 * math.sin(ang * 2))
        pb["Spine"].rotation_euler = (0.10, 0.08 * math.sin(ang), 0)
        pb["Head"].rotation_euler = (-0.08 + 0.06 * math.sin(ang * 2 - 0.4), 0.06 * math.cos(ang - 0.35), 0.05)
        pb["Halo"].rotation_euler = (0, ang, 0)
        # Pointing/presenting hand with forearm lag
        pb["UpperArm.R"].rotation_euler = (-0.65, 0.2, -0.75 + 0.22 * math.sin(ang * 2))
        pb["Forearm.R"].rotation_euler = (-0.35, 0, -0.3 + 0.28 * math.sin(ang * 2 - 0.45))
        pb["UpperArm.L"].rotation_euler = (0.2, 0, 0.35 + 0.15 * math.cos(ang * 2 - 0.3))
        pb["Wing.L"].rotation_euler = (0.22 * math.sin(ang * 2 - 0.4), 0, 0)
        pb["Wing.R"].rotation_euler = (0.22 * math.sin(ang * 2 - 0.4), 0, 0)

    # 5. VictorySpin — 360-degree zero-gravity celebratory twirl!
    def anim_spin(t):
        ang = t * 2 * math.pi
        pb["Root"].location = (0, 0, 0.14 + 0.08 * math.sin(ang * 2))
        pb["Root"].rotation_euler = (0, 0, ang)
        pb["UpperArm.L"].rotation_euler = (0, 0, 1.05)
        pb["UpperArm.R"].rotation_euler = (0, 0, -1.05)
        pb["Head"].rotation_euler = (-0.08, 0, 0.12 * math.sin(ang * 2 - 0.4))
        pb["Halo"].rotation_euler = (0, -ang * 2, 0)
        pb["Leg.L"].rotation_euler = (0.22, 0, 0.12)
        pb["Leg.R"].rotation_euler = (-0.18, 0, -0.12)
        pb["Wing.L"].rotation_euler = (0.35 * math.sin(ang * 4 - 0.4), 0, 0)
        pb["Wing.R"].rotation_euler = (0.35 * math.sin(ang * 4 - 0.4), 0, 0)

    # 6. PanicShake — comical flustered error shake with overlapping flail!
    def anim_panic(t):
        ang = t * 2 * math.pi
        pb["Root"].location = (0.035 * math.sin(ang * 6), 0, 0.04 * abs(math.sin(ang * 4)))
        pb["Spine"].rotation_euler = (0.12, 0, 0.10 * math.sin(ang * 6))
        pb["Head"].rotation_euler = (0.08, 0.24 * math.sin(ang * 6 - 0.4), 0)
        pb["Halo"].rotation_euler = (0.3 * math.sin(ang * 4 - 0.5), ang * 4, 0.3 * math.cos(ang * 4))
        pb["UpperArm.L"].rotation_euler = (-0.8, 0, 1.2 + 0.25 * math.sin(ang * 6))
        pb["UpperArm.R"].rotation_euler = (-0.8, 0, -1.2 - 0.25 * math.sin(ang * 6))
        pb["Forearm.L"].rotation_euler = (-0.6, 0, 0.4 * math.cos(ang * 6 - 0.45))
        pb["Forearm.R"].rotation_euler = (-0.6, 0, -0.4 * math.cos(ang * 6 - 0.45))
        pb["Wing.L"].rotation_euler = (0.5 * math.sin(ang * 6 - 0.3), 0, 0)
        pb["Wing.R"].rotation_euler = (0.5 * math.sin(ang * 6 - 0.3), 0, 0)

    # 7. TaskbarClimb — peek up, anticipation dip, hoist push-up with overshoot settle!
    def anim_climb(t):
        if t < 0.35:
            p = math.sin((t / 0.35) * math.pi * 0.5)
            pb["Root"].location = (0, 0, -0.78 + 0.34 * p)
            pb["Head"].rotation_euler = (-0.08, 0.22 * math.sin(t * 20), 0)
            pb["UpperArm.L"].rotation_euler = (-0.9, 0, 1.15)
            pb["UpperArm.R"].rotation_euler = (-0.9, 0, -1.15)
        elif t < 0.50:
            p = (t - 0.35) / 0.15
            pb["Root"].location = (0, 0, -0.44 - 0.08 * p)
            pb["Spine"].rotation_euler = (0.14 * p, 0, 0)
            pb["UpperArm.L"].rotation_euler = (-1.0, 0, 1.3)
            pb["UpperArm.R"].rotation_euler = (-1.0, 0, -1.3)
        elif t < 0.84:
            p = (t - 0.50) / 0.34
            ease = 1 - (1 - p) ** 2
            overshoot = 0.08 * math.sin(p * math.pi)
            pb["Root"].location = (0, 0, -0.52 + 0.52 * ease + overshoot)
            pb["Spine"].rotation_euler = (-0.12 * math.sin(p * math.pi), 0, 0)
            pb["UpperArm.L"].rotation_euler = (-1.0 * (1 - ease), 0, 1.3 - 1.0 * ease)
            pb["UpperArm.R"].rotation_euler = (-1.0 * (1 - ease), 0, -1.3 + 1.0 * ease)
            pb["Leg.L"].rotation_euler = (0.35 * math.sin(p * math.pi), 0, 0)
            pb["Leg.R"].rotation_euler = (-0.30 * math.sin(p * math.pi), 0, 0)
        else:
            p = (t - 0.84) / 0.16
            settle = math.sin(p * math.pi)
            pb["Root"].location = (0, 0, -0.04 * settle)
            pb["Spine"].rotation_euler = (0.06 * settle, 0, 0)
            pb["UpperArm.L"].rotation_euler = (0, 0, 0.30)
            pb["UpperArm.R"].rotation_euler = (0, 0, -0.30)
        pb["Halo"].rotation_euler = (0.1, t * 2 * math.pi, 0)

    # 8. EdgePeek — playful lean-out sideways with welcoming overlapping wave!
    def anim_peek(t):
        ang = t * 2 * math.pi
        pb["Root"].location = (0.05 * math.sin(ang), 0, 0.04 * math.sin(ang * 2))
        pb["Spine"].rotation_euler = (0.05, 0, 0.18 + 0.06 * math.sin(ang))
        pb["Head"].rotation_euler = (-0.05, 0.10 * math.sin(ang - 0.35), 0.16 + 0.06 * math.sin(ang - 0.45))
        pb["UpperArm.L"].rotation_euler = (0.25, 0, 1.38 + 0.14 * math.sin(ang * 3))
        pb["Forearm.L"].rotation_euler = (0.1, 0, 0.42 * math.sin(ang * 3 - 0.45))
        pb["UpperArm.R"].rotation_euler = (-0.35, 0, -0.55)
        pb["Halo"].rotation_euler = (0, ang, 0)
        pb["Wing.L"].rotation_euler = (0.25 * math.sin(ang * 3 - 0.4), 0, 0)
        pb["Wing.R"].rotation_euler = (0.25 * math.sin(ang * 3 - 0.4), 0, 0)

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
    build_chibi_meshes(arm_obj)
    build_animations(arm_obj)

    out_path = Path(__file__).resolve().parent.parent / "models" / "chibi-3d" / "model.glb"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    bpy.ops.export_scene.gltf(
        filepath=str(out_path),
        export_format="GLB",
        export_animations=True,
        export_nla_strips=True,
        export_force_sampling=True,
        export_materials="EXPORT",
    )
    print(f"[OK] Exported chibi-3d GLB -> {out_path} ({out_path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
