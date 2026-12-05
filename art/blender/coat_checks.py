"""Checks on a built character's clothes, run on the saved .blend (after build_character.py --save):

1. Weight table for the garment: for each bone, how many vertices it moves, how many sit in a blend (weight between
   0.1 and 0.9) and how far those lie from the joint. A good map is solid blocks with narrow blends at the joints.
2. Silhouettes: every surface flat black on white, front, side, three-quarter and back, in the rest pose and in each
   test pose. A tailcoat must read as a cut-away front with two tails, or it is still a suit.
3. A pose sheet, the hips test first: the pelvis lowered, pushed back and turned while inverse kinematics keeps the
   feet where they stand, so the knees bend; then a torso twist; then the arms raised with the elbows bent.

Run:
  blender -b var/art/graves/graves.blend --python art/blender/coat_checks.py -- --garment elegantsuit --out var/art/graves/checks
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector


def args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--garment", required=True)
    parser.add_argument("--out", required=True)
    return parser.parse_args(sys.argv[sys.argv.index("--") + 1:])


def rig_at_rest(rig) -> None:
    """No clip drives the bones: the poses below are set by hand from the rest pose."""
    if rig.animation_data:
        for track in rig.animation_data.nla_tracks:
            track.mute = True
        rig.animation_data.action = None
    rig.data.pose_position = "POSE"
    for bone in rig.pose.bones:
        bone.location = (0, 0, 0)
        bone.rotation_quaternion = (1, 0, 0, 0)
        bone.rotation_euler = (0, 0, 0)
        bone.scale = (1, 1, 1)
    bpy.context.view_layer.update()


def weight_table(garment, rig) -> None:
    me = garment.data
    co = np.array([v.co for v in me.vertices])
    names = {g.index: g.name for g in garment.vertex_groups}
    rows = []
    for gi, name in names.items():
        bone = rig.data.bones.get(name)
        if bone is None:
            continue
        idx, w = [], []
        for v in me.vertices:
            for g in v.groups:
                if g.group == gi and g.weight > 0.01:
                    idx.append(v.index)
                    w.append(g.weight)
        if not idx:
            continue
        w = np.array(w)
        blend = (w > 0.1) & (w < 0.9)
        head = np.array(rig.matrix_world @ bone.head_local)
        d = np.linalg.norm(co[np.array(idx)[blend]] - head, axis=1) if blend.any() else np.array([0.0])
        rows.append((name, len(idx), int(blend.sum()), float(np.median(d)), float(np.percentile(d, 90))))
    print("WEIGHTS bone, vertices moved, in a blend, blend distance from the joint: median / 90th percentile (m)")
    for name, n, b, med, p90 in sorted(rows, key=lambda r: -r[1]):
        print(f"WEIGHTS {name:12s} {n:6d} {b:6d}  {med:.3f} / {p90:.3f}")


def tails_profile(garment, rig) -> None:
    """How the tails' weights change from the hem to the bottom (they are meant to blend from pelvis to thigh)."""
    me = garment.data
    groups = {g.name: g.index for g in garment.vertex_groups}
    bands = {}
    for v in me.vertices:
        if v.co.y < 0.06 or v.co.z > 0.86:
            continue
        w = {g.group: g.weight for g in v.groups}
        thigh = w.get(groups["thigh_l"], 0) + w.get(groups["thigh_r"], 0)
        band = round(v.co.z, 1)
        bands.setdefault(band, []).append((w.get(groups["pelvis"], 0), thigh))
    for band in sorted(bands, reverse=True):
        p = np.array(bands[band])
        print(f"TAILS z {band:.1f} m: {len(p):4d} vertices, pelvis {p[:, 0].mean():.2f}, thighs {p[:, 1].mean():.2f}")


def turn_bone(rig, name: str, rotation: Matrix, move: Vector = Vector()) -> None:
    """Turns a bone about its own head by a rotation given in world axes (and moves it), children following."""
    pb = rig.pose.bones[name]
    head = pb.head.copy()
    pb.matrix = Matrix.Translation(head + move) @ rotation.to_4x4() @ Matrix.Translation(-head) @ pb.matrix
    bpy.context.view_layer.update()


def plant_feet(rig) -> list:
    """IK on each shin to an empty where the ankle is now, so the feet stay put when the pelvis moves."""
    made = []
    for side in ("l", "r"):
        calf = rig.pose.bones[f"calf_{side}"]
        target = bpy.data.objects.new(f"plant_{side}", None)
        bpy.context.scene.collection.objects.link(target)
        target.location = rig.matrix_world @ calf.tail
        ik = calf.constraints.new("IK")
        ik.target = target
        ik.chain_count = 2
        ik.use_stretch = False
        made.append((calf, ik, target))
    bpy.context.view_layer.update()
    return made


def unplant(made: list) -> None:
    for calf, ik, target in made:
        calf.constraints.remove(ik)
        bpy.data.objects.remove(target)
    bpy.context.view_layer.update()


POSES = {
    "1-hips": "pelvis down 14 cm, back 6 cm, turned 25 degrees and tipped forward 10, feet planted, knees bending",
    "2-twist": "chest turned 35 degrees against the hips",
    "3-arms": "arms raised to the side, elbows bent 70 degrees",
}


def set_pose(rig, name: str) -> list:
    rig_at_rest(rig)
    planted = []
    if name == "1-hips":
        planted = plant_feet(rig)
        turn = Matrix.Rotation(math.radians(25), 3, "Z") @ Matrix.Rotation(math.radians(-10), 3, "X")
        turn_bone(rig, "pelvis", turn, Vector((0, 0.06, -0.14)))
    elif name == "2-twist":
        turn_bone(rig, "spine_02", Matrix.Rotation(math.radians(20), 3, "Z"))
        turn_bone(rig, "spine_03", Matrix.Rotation(math.radians(15), 3, "Z"))
    elif name == "3-arms":
        for side, sign in (("l", 1), ("r", -1)):
            turn_bone(rig, f"upperarm_{side}", Matrix.Rotation(math.radians(40 * sign), 3, "Y"))
            turn_bone(rig, f"lowerarm_{side}", Matrix.Rotation(math.radians(-70), 3, "X"))
    return planted


VIEWS = {"front": (0, -4.2, 1.0), "three_quarter": (2.9, -2.9, 1.05), "side": (4.2, 0.2, 1.0), "back": (0.2, 4.2, 1.0)}


def stage(silhouette: bool, materials: dict) -> None:
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE_NEXT"
    scene.render.resolution_x, scene.render.resolution_y = 520, 820
    scene.render.film_transparent = False
    world = scene.world or bpy.data.worlds.new("check")
    scene.world = world
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (1, 1, 1, 1) if silhouette else (0.05, 0.05, 0.06, 1)
    world.node_tree.nodes["Background"].inputs[1].default_value = 1.0
    black = bpy.data.materials.get("check_black") or bpy.data.materials.new("check_black")
    black.use_nodes = True
    nodes = black.node_tree.nodes
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    emit = nodes.new("ShaderNodeEmission")
    emit.inputs["Color"].default_value = (0, 0, 0, 1)
    black.node_tree.links.new(emit.outputs[0], out.inputs[0])
    for obj, slots in materials.items():
        for i, slot in enumerate(obj.material_slots):
            slot.material = black if silhouette else slots[i]
    for light in [o for o in bpy.data.objects if o.type == "LIGHT"]:
        light.hide_render = silhouette


def render(folder: Path, name: str) -> None:
    scene = bpy.context.scene
    cam = scene.camera
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 2.2
    for view, location in VIEWS.items():
        cam.location = location
        cam.rotation_euler = (Vector((0, 0, 0.95)) - Vector(location)).to_track_quat("-Z", "Y").to_euler()
        scene.render.filepath = str(folder / f"{name}-{view}.png")
        bpy.ops.render.render(write_still=True)


def main() -> None:
    options = args()
    folder = Path(options.out).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    garment = next(o for o in bpy.data.objects if o.type == "MESH" and options.garment in o.name.lower())
    if bpy.context.scene.camera is None:
        cam = bpy.data.objects.new("camera", bpy.data.cameras.new("camera"))
        bpy.context.scene.collection.objects.link(cam)
        bpy.context.scene.camera = cam
    rig_at_rest(rig)
    weight_table(garment, rig)
    tails_profile(garment, rig)
    materials = {o: [s.material for s in o.material_slots] for o in bpy.data.objects if o.type == "MESH"}
    for pose in ["0-rest", *POSES]:
        planted = set_pose(rig, pose) if pose in POSES else (rig_at_rest(rig) or [])
        if pose in POSES:
            print("POSE", pose, POSES[pose])
        for silhouette in (True, False):
            stage(silhouette, materials)
            render(folder, f"{pose}-{'silhouette' if silhouette else 'shaded'}")
        unplant(planted)
    stage(False, materials)


if __name__ == "__main__":
    main()
