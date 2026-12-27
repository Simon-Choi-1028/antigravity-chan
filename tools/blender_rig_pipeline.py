"""
Blender 5.1 Auto-Cleanup, Humanoid Auto-Rigging & Motion Baking Pipeline
(NIBKUNA Video Workflow: Pixal3D / AI Image-to-3D -> Blender Cleanup & Rigging -> GLB)

Usage:
  "C:/Program Files/Blender Foundation/Blender 5.1/blender.exe" --background ^
    --python tools/blender_rig_pipeline.py -- ^
    --input path/to/pixal3d_raw.glb ^
    --output models/custom-3d/model.glb
"""
import argparse
import math
import sys
from pathlib import Path
import bpy
from mathutils import Vector


def parse_args():
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    else:
        argv = []
    p = argparse.ArgumentParser(description="Auto-clean, rig, and animate a 3D character mesh for Antigravity-chan")
    p.add_argument("--input", required=True, help="Input .glb/.gltf/.obj/.fbx file (e.g., from Pixal3D)")
    p.add_argument("--output", required=True, help="Output rigged & animated .glb path")
    p.add_argument("--target-height", type=float, default=1.70, help="Normalized character height in meters")
    return p.parse_args(argv)


def import_model(path: Path):
    ext = path.suffix.lower()
    if ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=str(path))
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=str(path))
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=str(path))
    else:
        raise ValueError(f"Unsupported 3D format: {ext}")


def normalize_and_clean_meshes(target_height: float):
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    if not meshes:
        raise RuntimeError("No mesh objects found in input file.")

    # Join all meshes into one clean character mesh
    bpy.ops.object.select_all(action="DESELECT")
    for m in meshes:
        m.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    if len(meshes) > 1:
        bpy.ops.object.join()
    char_obj = bpy.context.active_object
    char_obj.name = "CharacterMesh"

    # Apply transforms, smooth shading, remove loose doubles
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.remove_doubles(threshold=0.0005)
    bpy.ops.mesh.normals_make_consistent(inside=False)
    bpy.ops.object.mode_set(mode="OBJECT")
    char_obj.data.polygons.foreach_set("use_smooth", [True] * len(char_obj.data.polygons))
    char_obj.data.update()

    # Compute bounding box and normalize feet to Z=0, centered at X=0, Y=0
    bbox = [char_obj.matrix_world @ Vector(corner) for corner in char_obj.bound_box]
    min_x = min(v.x for v in bbox)
    max_x = max(v.x for v in bbox)
    min_y = min(v.y for v in bbox)
    max_y = max(v.y for v in bbox)
    min_z = min(v.z for v in bbox)
    max_z = max(v.z for v in bbox)
    height = max(max_z - min_z, 1e-4)

    scale = target_height / height
    char_obj.location = (
        -((min_x + max_x) / 2.0) * scale,
        -((min_y + max_y) / 2.0) * scale,
        -min_z * scale,
    )
    char_obj.scale = (scale, scale, scale)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    return char_obj, target_height


def create_auto_rig(char_obj, h: float):
    bpy.ops.object.armature_add(enter_editmode=True, location=(0, 0, 0))
    arm_obj = bpy.context.active_object
    arm_obj.name = "AutoHumanoidRig"
    arm = arm_obj.data
    for b in list(arm.edit_bones):
        arm.edit_bones.remove(b)

    def b(name, head, tail, parent=None, connect=False):
        eb = arm.edit_bones.new(name)
        eb.head = Vector(head)
        eb.tail = Vector(tail)
        if parent:
            eb.parent = arm.edit_bones[parent]
            eb.use_connect = connect
        return eb

    b("Root", (0, 0, 0), (0, 0, h * 0.12))
    b("Hips", (0, 0, h * 0.45), (0, 0, h * 0.54), "Root")
    b("Spine", (0, 0, h * 0.54), (0, 0, h * 0.64), "Hips", True)
    b("Chest", (0, 0, h * 0.64), (0, 0, h * 0.74), "Spine", True)
    b("Neck", (0, 0, h * 0.74), (0, 0, h * 0.79), "Chest", True)
    b("Head", (0, 0, h * 0.79), (0, 0, h * 0.96), "Neck", True)

    # Clavicle + upper arm + forearm + twist helper so raising arms lifts shoulders naturally (Ch 7)
    b("Shoulder.L", (h * 0.03, 0, h * 0.71), (h * 0.11, 0, h * 0.70), "Chest")
    b("UpperArm.L", (h * 0.11, 0, h * 0.70), (h * 0.25, 0, h * 0.62), "Shoulder.L", True)
    b("Forearm.L", (h * 0.25, 0, h * 0.62), (h * 0.36, 0, h * 0.50), "UpperArm.L", True)
    b("ForearmTwist.L", (h * 0.30, 0, h * 0.56), (h * 0.36, 0, h * 0.50), "Forearm.L")

    b("Shoulder.R", (-h * 0.03, 0, h * 0.71), (-h * 0.11, 0, h * 0.70), "Chest")
    b("UpperArm.R", (-h * 0.11, 0, h * 0.70), (-h * 0.25, 0, h * 0.62), "Shoulder.R", True)
    b("Forearm.R", (-h * 0.25, 0, h * 0.62), (-h * 0.36, 0, h * 0.50), "UpperArm.R", True)
    b("ForearmTwist.R", (-h * 0.30, 0, h * 0.56), (-h * 0.36, 0, h * 0.50), "Forearm.R")

    # Articulated legs + feet so knees bend cleanly and feet stay flush at Z=0
    b("UpperLeg.L", (h * 0.08, 0, h * 0.44), (h * 0.08, 0, h * 0.24), "Hips")
    b("LowerLeg.L", (h * 0.08, 0, h * 0.24), (h * 0.08, 0, h * 0.05), "UpperLeg.L", True)
    b("Foot.L", (h * 0.08, 0, h * 0.05), (h * 0.08, -h * 0.09, h * 0.01), "LowerLeg.L", True)

    b("UpperLeg.R", (-h * 0.08, 0, h * 0.44), (-h * 0.08, 0, h * 0.24), "Hips")
    b("LowerLeg.R", (-h * 0.08, 0, h * 0.24), (-h * 0.08, 0, h * 0.05), "UpperLeg.R", True)
    b("Foot.R", (-h * 0.08, 0, h * 0.05), (-h * 0.08, -h * 0.09, h * 0.01), "LowerLeg.R", True)

    bpy.ops.object.mode_set(mode="OBJECT")

    # Parent with automatic heat weights (fallback to envelope weights if complex non-manifold mesh)
    bpy.ops.object.select_all(action="DESELECT")
    char_obj.select_set(True)
    arm_obj.select_set(True)
    bpy.context.view_layer.objects.active = arm_obj
    try:
        bpy.ops.object.parent_set(type="ARMATURE_AUTO")
    except Exception:
        bpy.ops.object.parent_set(type="ARMATURE_ENVELOPE")

    return arm_obj


def add_corrective_shape_keys(char_obj, arm_obj, h: float):
    """
    Create angle-driven corrective shape keys (Corr_ShoulderUp.L/R, Corr_KneeBend.L/R)
    that preserve deltoid/axilla and knee volume under extreme arm raises and dance bends (Ch 7).
    Exported as GLTF morph targets so runtime Toon3DController can also drive them directly.
    """
    if not char_obj.data.shape_keys:
        char_obj.shape_key_add(name="Basis", from_mix=False)

    specs = [
        ("Corr_ShoulderUp.L", (h * 0.11, 0.0, h * 0.70), h * 0.10, (0.0, 0.0, h * 0.018), "UpperArm.L", "ROT_Z", "clamp(var / 1.1, 0.0, 1.0)"),
        ("Corr_ShoulderUp.R", (-h * 0.11, 0.0, h * 0.70), h * 0.10, (0.0, 0.0, h * 0.018), "UpperArm.R", "ROT_Z", "clamp(-var / 1.1, 0.0, 1.0)"),
        ("Corr_KneeBend.L", (h * 0.08, 0.0, h * 0.24), h * 0.09, (0.0, -h * 0.014, 0.0), "LowerLeg.L", "ROT_X", "clamp(var / 1.4, 0.0, 1.0)"),
        ("Corr_KneeBend.R", (-h * 0.08, 0.0, h * 0.24), h * 0.09, (0.0, -h * 0.014, 0.0), "LowerLeg.R", "ROT_X", "clamp(var / 1.4, 0.0, 1.0)"),
    ]

    basis = char_obj.data.shape_keys.key_blocks["Basis"]
    for sk_name, center, radius, delta, bone_name, transform_type, expr in specs:
        sk = char_obj.shape_key_add(name=sk_name, from_mix=False)
        cx, cy, cz = center
        dx, dy, dz = delta
        inv_r2 = 1.0 / max(2.0 * radius * radius, 1e-6)
        for i, v in enumerate(basis.data):
            dist2 = (v.co.x - cx) ** 2 + (v.co.y - cy) ** 2 + (v.co.z - cz) ** 2
            w = math.exp(-dist2 * inv_r2)
            if w > 0.02:
                sk.data[i].co.x = v.co.x + dx * w
                sk.data[i].co.y = v.co.y + dy * w
                sk.data[i].co.z = v.co.z + dz * w

        # Attach Blender rotation driver so corrective morph fires automatically during animation bake
        fcurve = sk.driver_add("value")
        drv = fcurve.driver
        drv.type = "SCRIPTED"
        drv.expression = expr
        var = drv.variables.new()
        var.name = "var"
        var.type = "TRANSFORMS"
        tgt = var.targets[0]
        tgt.id = arm_obj
        tgt.bone_target = bone_name
        tgt.transform_type = transform_type
        tgt.transform_space = "LOCAL_SPACE"


def bake_standard_animations(arm_obj):
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="POSE")
    pb = arm_obj.pose.bones
    for b in pb:
        b.rotation_mode = "XYZ"

    def reset_pose():
        for b in pb:
            b.location = (0, 0, 0)
            b.rotation_euler = (0, 0, 0)

    def key_all(f):
        for b in pb:
            b.keyframe_insert("location", frame=f)
            b.keyframe_insert("rotation_euler", frame=f)

    def add_clip(name, frames, fn):
        act = bpy.data.actions.new(name=name)
        if not arm_obj.animation_data:
            arm_obj.animation_data_create()
        arm_obj.animation_data.action = act
        for f in range(0, frames + 1, 2):
            reset_pose()
            fn(f / frames)
            key_all(f)
        trk = arm_obj.animation_data.nla_tracks.new()
        trk.name = name
        st = trk.strips.new(name, 0, act)
        st.action_frame_start = 0
        st.action_frame_end = frames
        arm_obj.animation_data.action = None

    add_clip("IdleFloat", 48, lambda t: (
        setattr(pb["Root"], "location", (0, 0, 0.04 * math.sin(t * 2 * math.pi))),
        setattr(pb["Head"], "rotation_euler", (0.05 * math.sin(t * 2 * math.pi), 0, 0.08 * math.cos(t * 2 * math.pi))),
    ))
    add_clip("WaveHello", 48, lambda t: (
        setattr(pb["Root"], "location", (0, 0, 0.04 * abs(math.sin(t * 4 * math.pi)))),
        setattr(pb["Shoulder.L"], "rotation_euler", (0, 0, 0.24)),
        setattr(pb["UpperArm.L"], "rotation_euler", (0.2, 0, 1.15)),
        setattr(pb["Forearm.L"], "rotation_euler", (0, 0, 0.4 * math.sin(t * 8 * math.pi))),
    ))
    add_clip("HappyJump", 40, lambda t: (
        setattr(pb["Root"], "location", (0, 0, 0.18 * max(0.0, math.sin(t * 4 * math.pi)))),
        setattr(pb["Shoulder.L"], "rotation_euler", (0, 0, 0.26 * max(0.0, math.sin(t * 4 * math.pi)))),
        setattr(pb["Shoulder.R"], "rotation_euler", (0, 0, -0.26 * max(0.0, math.sin(t * 4 * math.pi)))),
        setattr(pb["UpperArm.L"], "rotation_euler", (0, 0, 1.05 * max(0.0, math.sin(t * 4 * math.pi)))),
        setattr(pb["UpperArm.R"], "rotation_euler", (0, 0, -1.05 * max(0.0, math.sin(t * 4 * math.pi)))),
    ))
    add_clip("ExplainPoint", 48, lambda t: (
        setattr(pb["Spine"], "rotation_euler", (0.08, 0.06 * math.sin(t * 2 * math.pi), 0)),
        setattr(pb["Shoulder.R"], "rotation_euler", (0, 0, -0.16)),
        setattr(pb["UpperArm.R"], "rotation_euler", (-0.5, 0.2, -0.7 + 0.2 * math.sin(t * 4 * math.pi))),
    ))
    add_clip("DanceStressTest", 64, lambda t: (
        setattr(pb["Hips"], "location", (0.05 * math.sin(t * 4 * math.pi), 0, -0.04 * abs(math.sin(t * 4 * math.pi)))),
        setattr(pb["Spine"], "rotation_euler", (0.04, 0.14 * math.sin(t * 4 * math.pi), 0.10 * math.cos(t * 2 * math.pi))),
        setattr(pb["Shoulder.L"], "rotation_euler", (0, 0, 0.24 * max(0.0, math.sin(t * 4 * math.pi)))),
        setattr(pb["Shoulder.R"], "rotation_euler", (0, 0, -0.24 * max(0.0, -math.sin(t * 4 * math.pi)))),
        setattr(pb["UpperArm.L"], "rotation_euler", (0.15, 0, 0.95 * math.sin(t * 4 * math.pi))),
        setattr(pb["UpperArm.R"], "rotation_euler", (0.15, 0, 0.95 * math.sin(t * 4 * math.pi))),
        setattr(pb["UpperLeg.L"], "rotation_euler", (-0.42 * max(0.0, math.sin(t * 4 * math.pi)), 0, 0)),
        setattr(pb["LowerLeg.L"], "rotation_euler", (0.72 * max(0.0, math.sin(t * 4 * math.pi)), 0, 0)),
        setattr(pb["UpperLeg.R"], "rotation_euler", (-0.42 * max(0.0, -math.sin(t * 4 * math.pi)), 0, 0)),
        setattr(pb["LowerLeg.R"], "rotation_euler", (0.72 * max(0.0, -math.sin(t * 4 * math.pi)), 0, 0)),
    ))
    add_clip("PanicShake", 36, lambda t: (
        setattr(pb["Root"], "location", (0.03 * math.sin(t * 12 * math.pi), 0, 0)),
        setattr(pb["Head"], "rotation_euler", (0.05, 0.22 * math.sin(t * 12 * math.pi), 0)),
    ))
    bpy.ops.object.mode_set(mode="OBJECT")


def main():
    args = parse_args()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    import_model(Path(args.input))
    char_obj, h = normalize_and_clean_meshes(args.target_height)
    arm_obj = create_auto_rig(char_obj, h)
    add_corrective_shape_keys(char_obj, arm_obj, h)
    bake_standard_animations(arm_obj)

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=str(out_path),
        export_format="GLB",
        export_animations=True,
        export_nla_strips=True,
        export_morph=True,
        export_force_sampling=True,
    )
    print(f"[OK] Auto-rigged & animated GLB (with clavicle + corrective shape keys) saved to {out_path}")


if __name__ == "__main__":
    main()
