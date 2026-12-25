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
    b("Hips", (0, 0, h * 0.45), (0, 0, h * 0.56), "Root")
    b("Spine", (0, 0, h * 0.56), (0, 0, h * 0.72), "Hips", True)
    b("Head", (0, 0, h * 0.72), (0, 0, h * 0.96), "Spine", True)
    b("UpperArm.L", (h * 0.11, 0, h * 0.68), (h * 0.26, 0, h * 0.60), "Spine")
    b("Forearm.L", (h * 0.26, 0, h * 0.60), (h * 0.36, 0, h * 0.48), "UpperArm.L", True)
    b("UpperArm.R", (-h * 0.11, 0, h * 0.68), (-h * 0.26, 0, h * 0.60), "Spine")
    b("Forearm.R", (-h * 0.26, 0, h * 0.60), (-h * 0.36, 0, h * 0.48), "UpperArm.R", True)
    b("Leg.L", (h * 0.08, 0, h * 0.44), (h * 0.08, 0, h * 0.04), "Hips")
    b("Leg.R", (-h * 0.08, 0, h * 0.44), (-h * 0.08, 0, h * 0.04), "Hips")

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
        setattr(pb["Root"], "location", (0, 0, 0.06 * math.sin(t * 2 * math.pi))),
        setattr(pb["Head"], "rotation_euler", (0.05 * math.sin(t * 2 * math.pi), 0, 0.08 * math.cos(t * 2 * math.pi))),
    ))
    add_clip("WaveHello", 48, lambda t: (
        setattr(pb["Root"], "location", (0, 0, 0.06 * abs(math.sin(t * 4 * math.pi)))),
        setattr(pb["UpperArm.L"], "rotation_euler", (0.2, 0, 1.3)),
        setattr(pb["Forearm.L"], "rotation_euler", (0, 0, 0.4 * math.sin(t * 8 * math.pi))),
    ))
    add_clip("HappyJump", 40, lambda t: (
        setattr(pb["Root"], "location", (0, 0, 0.22 * max(0.0, math.sin(t * 4 * math.pi)))),
        setattr(pb["UpperArm.L"], "rotation_euler", (0, 0, 1.1 * max(0.0, math.sin(t * 4 * math.pi)))),
        setattr(pb["UpperArm.R"], "rotation_euler", (0, 0, -1.1 * max(0.0, math.sin(t * 4 * math.pi)))),
    ))
    add_clip("ExplainPoint", 48, lambda t: (
        setattr(pb["Spine"], "rotation_euler", (0.08, 0.06 * math.sin(t * 2 * math.pi), 0)),
        setattr(pb["UpperArm.R"], "rotation_euler", (-0.5, 0.2, -0.7 + 0.2 * math.sin(t * 4 * math.pi))),
    ))
    add_clip("VictorySpin", 48, lambda t: (
        setattr(pb["Root"], "location", (0, 0, 0.12)),
        setattr(pb["Root"], "rotation_euler", (0, 0, t * 2 * math.pi)),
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
    bake_standard_animations(arm_obj)

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=str(out_path),
        export_format="GLB",
        export_animations=True,
        export_nla_strips=True,
        export_force_sampling=True,
    )
    print(f"[OK] Auto-rigged & animated GLB saved to {out_path}")


if __name__ == "__main__":
    main()
