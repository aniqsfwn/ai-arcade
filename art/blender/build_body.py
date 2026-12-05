"""Builds a victim's body for the murder room: an MPFB character (art/characters/victim_*.json) posed as fallen on
its back (arms dropped outwards, one knee raised, head turned aside, fingers loose), frozen into plain meshes, laid
on the floor with the hips at the origin, and exported as a static glTF (no skeleton: a body does not move).
Alongside the model it writes landmarks (<id>.landmarks.json): where the head, the waistcoat pocket and each cuff
are on the posed body's surface, so the game can look at, and place things on, the right spot.

  blender -b --python art/blender/build_body.py -- --character victim_male
      --export var/art/victim_male/victim_male_raw.glb --preview var/art/victim_male/preview
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_character import REPO, build, clear_scene, normalize_materials, stage  # noqa: E402
from build_hands import freeze  # noqa: E402

from bl_ext.user_default.mpfb.services.objectservice import ObjectService  # noqa: E402

# Landmark name: (bone, fraction from the bone's head to its tail, on the surface seen from above?)
LANDMARKS = {
    "head": ("head", 0.45, True),
    "pocket": ("spine_01", 1.0, True),   # the waistcoat pocket, low on the chest
    "cuff_l": ("hand_l", 0.0, True),     # the wrist, where the sleeve ends
    "cuff_r": ("hand_r", 0.0, True),
    "elbow_l": ("lowerarm_l", 0.0, False),
    "elbow_r": ("lowerarm_r", 0.0, False),
}

LOOSE_FINGERS = {"index": (0.2, 0.35, 0.2), "middle": (0.25, 0.4, 0.22), "ring": (0.3, 0.45, 0.25),
                 "pinky": (0.35, 0.5, 0.28), "thumb": (0.1, 0.15, 0.1)}


def args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--character", required=True)
    parser.add_argument("--export")
    parser.add_argument("--preview")
    return parser.parse_args(argv)


def turn(armature, bone_name: str, axis: str, angle: float) -> None:
    """Turns a bone about a world axis through its own head (the joint), keeping its children attached."""
    bone = armature.pose.bones[bone_name]
    head = bone.matrix.translation.copy()
    bone.matrix = Matrix.Translation(head) @ Matrix.Rotation(angle, 4, axis) @ Matrix.Translation(-head) @ bone.matrix
    bpy.context.view_layer.update()


ARM_REST = 0.05  # height of the elbow and wrist joints above the floor once the body lies down (the arm's radius)


def back_plane(armature) -> float:
    """Where the floor will be while the body still stands facing -Y: the backmost point of the clothes over the torso
    (lying down turns the back onto the floor, as lay_down does)."""
    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    suit = next(o for o in bpy.data.objects if o.type == "MESH" and "suit" in o.name.lower())
    evaluated = suit.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    world = suit.matrix_world
    back = max((world @ v.co).y for v in mesh.vertices if abs((world @ v.co).x) < 0.18)
    evaluated.to_mesh_clear()
    return back


def rest_on_floor(armature, back: float, bone_name: str, child: str, height: float) -> None:
    """Turns a bone backwards or forwards (about world X, through its own joint) until its child's joint is `height`
    above the floor-to-be, by bisection. Turning about X keeps how far the arm is spread."""
    def gap(angle: float) -> float:
        turn(armature, bone_name, "X", angle)
        joint = armature.matrix_world @ armature.pose.bones[child].head
        turn(armature, bone_name, "X", -angle)
        return (back - joint.y) - height
    lo, hi = -1.2, 1.2  # turning towards +Y (backwards) lowers the joint towards the floor-to-be
    if gap(lo) * gap(hi) > 0:
        print("REST skipped", bone_name, round(gap(0.0), 3))
        return
    for _ in range(30):
        mid = (lo + hi) / 2
        if gap(lo) * gap(mid) <= 0:
            hi = mid
        else:
            lo = mid
    turn(armature, bone_name, "X", (lo + hi) / 2)
    print("REST", bone_name, "turned", round((lo + hi) / 2, 3), "gap", round(gap(0.0), 4))


def pose_fallen(armature, pose: dict) -> None:
    """Standing in the rest pose the character faces -Y with Z up; these turns are made before it is laid down."""
    bpy.context.view_layer.objects.active = armature
    bpy.ops.object.mode_set(mode="POSE")
    knee = pose["knee"]
    turn(armature, "thigh_r", "X", -knee)            # the right knee comes up (forward, before lying down)
    turn(armature, "calf_r", "X", knee * 1.7)          # and bends back at the knee
    turn(armature, "foot_r", "X", -knee * 0.5)
    turn(armature, "thigh_l", "Y", 0.08)              # legs a little apart
    for side, sign in (("l", -1), ("r", 1)):
        turn(armature, f"upperarm_{side}", "Y", sign * pose["arm_out"])   # arms fallen outwards
        turn(armature, f"upperarm_{side}", "X", 0.32)                     # back, so they lie on the floor
        turn(armature, f"lowerarm_{side}", "Y", sign * 0.25)              # elbows loosely bent
        turn(armature, f"lowerarm_{side}", "X", 0.2)                      # forearms flat too
    back = back_plane(armature)
    for side in ("l", "r"):                            # the arms lie on the floor, not above it
        rest_on_floor(armature, back, f"upperarm_{side}", f"lowerarm_{side}", ARM_REST)
        rest_on_floor(armature, back, f"lowerarm_{side}", f"hand_{side}", ARM_REST)
    turn(armature, "head", "Z", pose["head_turn"])     # head rolled to one side
    for side in ("l", "r"):
        for finger, curls in LOOSE_FINGERS.items():
            for joint, curl in enumerate(curls, start=1):
                name = f"{finger}_{joint:02d}_{side}"
                if name in armature.pose.bones:
                    armature.pose.bones[name].rotation_mode = "XYZ"
                    armature.pose.bones[name].rotation_euler = (curl, 0, 0)
    bpy.context.view_layer.update()
    bpy.ops.object.mode_set(mode="OBJECT")


def lifeless_face(basemesh) -> None:
    """Eyes mostly closed and the mouth shut, the lips slack, through the face shapes (they are frozen into the mesh
    with the pose). An open jaw showed the teeth in what read as a faint grin."""
    keys = basemesh.data.shape_keys.key_blocks if basemesh.data.shape_keys else {}
    for name, value in (("eyeBlinkLeft", 0.85), ("eyeBlinkRight", 0.8), ("jawOpen", 0.0), ("mouthPressLeft", 0.25),
                        ("mouthPressRight", 0.25), ("mouthFrownLeft", 0.08), ("mouthFrownRight", 0.08)):
        if name in keys:
            keys[name].value = value


def joints(armature) -> dict[str, Vector]:
    """The landmarks' joints in the posed skeleton, in world space (before the body is laid down)."""
    points = {}
    for name, (bone_name, along, _) in LANDMARKS.items():
        bone = armature.pose.bones[bone_name]
        points[name] = armature.matrix_world @ bone.head.lerp(bone.tail, along)
    return points


def on_surface(points: dict[str, Vector], parts: list) -> dict[str, Vector]:
    """Lifts the surface landmarks from the joint inside the body to the first surface straight above it (the face,
    the waistcoat, the top of the cuff). The ray is cast against the frozen meshes' own data (a BVH tree), not the
    scene, so nothing depends on the dependency graph having caught up with the edits."""
    verts, polys = [], []
    for obj in parts:
        base = len(verts)
        verts.extend(v.co.copy() for v in obj.data.vertices)
        polys.extend([base + i for i in poly.vertices] for poly in obj.data.polygons)
    tree = BVHTree.FromPolygons(verts, polys)
    lifted = {}
    for name, point in points.items():
        lifted[name] = point
        if LANDMARKS[name][2]:
            location, *_ = tree.ray_cast(Vector((point.x, point.y, 2.0)), Vector((0, 0, -1)))
            if location is not None:
                lifted[name] = location
        print("LANDMARK", name, "joint", tuple(round(c, 3) for c in point), "->", tuple(round(c, 3) for c in lifted[name]))
    return lifted


def lay_down(parts: list, points: dict[str, Vector]) -> dict[str, Vector]:
    """Onto the back: -90 degrees about X turns up (+Z) into +Y and the front (-Y) into up. Then down to the floor
    (resting on the clothes: the back, buttocks and calves; the shoe heels may press a few millimetres into the
    boards), hips over the origin. The landmarks are moved with the body."""
    turn_down = Matrix.Rotation(-math.pi / 2, 4, "X")
    for obj in parts:
        obj.data.transform(turn_down)
    points = {name: turn_down @ p for name, p in points.items()}
    clothes = [o for o in parts if "suit" in o.name.lower()] or parts
    lowest = min((v.co.z for obj in clothes for v in obj.data.vertices), default=0.0)
    body = next(o for o in parts if o.name.lower().startswith("human_") or o.name == "Human_hands") if parts else None
    xs = [v.co.x for v in body.data.vertices] if body else [0]
    ys = [v.co.y for v in body.data.vertices] if body else [0]
    centre = Vector(((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, 0))
    shift = Vector((-centre.x, -centre.y, -lowest + 0.004))
    for obj in parts:
        obj.data.transform(Matrix.Translation(shift))
    return {name: p + shift for name, p in points.items()}


def write_landmarks(points: dict[str, Vector], path: Path) -> None:
    """In glTF coordinates (metres, Y up, right-handed: Blender's (x, y, z) is glTF's (x, z, -y)), relative to the
    model's origin, so the game can parent them to the loaded model and let the loader convert them."""
    data = {"space": "gltf", "points": {name: [round(p.x, 4), round(p.z, 4), round(-p.y, 4)] for name, p in points.items()}}
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    print("LANDMARKS", data["points"])


def preview(folder: Path, points: dict[str, Vector]) -> None:
    """Three views of the body on a floor, with a small red marker on each landmark (the markers are not exported)."""
    folder.mkdir(parents=True, exist_ok=True)
    stage()
    scene = bpy.context.scene
    marker = bpy.data.materials.new("landmark")
    marker.diffuse_color = (1, 0, 0, 1)
    marker.use_nodes = True
    marker.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (1, 0.02, 0.02, 1)
    marker.node_tree.nodes["Principled BSDF"].inputs["Emission Color"].default_value = (1, 0, 0, 1)
    marker.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"].default_value = 2.0
    for name, point in points.items():
        mesh = bpy.data.meshes.new(f"landmark_{name}")
        sphere = bmesh.new()
        bmesh.ops.create_uvsphere(sphere, u_segments=12, v_segments=8, radius=0.018)
        sphere.to_mesh(mesh)
        sphere.free()
        mesh.materials.append(marker)
        obj = bpy.data.objects.new(f"landmark_{name}", mesh)
        obj.location = point
        scene.collection.objects.link(obj)
    floor = bpy.data.meshes.new("floor")
    floor.from_pydata([(-2, -2, 0), (2, -2, 0), (2, 2, 0), (-2, 2, 0)], [], [(0, 1, 2, 3)])
    scene.collection.objects.link(bpy.data.objects.new("floor", floor))
    cam = scene.camera
    scene.render.resolution_x, scene.render.resolution_y = 1000, 700
    for name, location, target in (("standing_over", (1.3, -1.4, 1.65), (0, 0, 0.1)), ("side", (2.4, 0, 0.5), (0, 0, 0.15)),
                                   ("face", (0.35, 0.95, 0.75), (0, 0.75, 0.1))):
        cam.location = Vector(location)
        cam.rotation_euler = (Vector(target) - Vector(location)).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = 35
        scene.render.filepath = str(folder / f"{name}.png")
        bpy.ops.render.render(write_still=True)


def main() -> None:
    options = args()
    spec = json.loads((REPO / "art" / "characters" / f"{options.character}.json").read_text(encoding="utf-8"))
    spec["eye_texture_path"] = str(next(Path(bpy.utils.resource_path("USER")).rglob(f"eyes/materials/{spec.get('eye_colour', 'brown')}_eye.png")))
    clear_scene()
    basemesh = build(spec)
    normalize_materials(spec, REPO / "var" / "art" / spec["id"] / "textures")
    armature = ObjectService.find_object_of_type_amongst_nearest_relatives(basemesh, "Skeleton")
    pose_fallen(armature, spec["pose"])
    lifeless_face(basemesh)
    points = joints(armature)
    parts = freeze(("",))  # every mesh: body, clothes, hair, eyes, brows, lashes, teeth
    parts = [p for p in parts if len(p.data.vertices)]
    points = on_surface(lay_down(parts, points), parts)
    print("PARTS", [(p.name, len(p.data.vertices)) for p in parts])
    if options.export:
        bpy.ops.object.select_all(action="DESELECT")
        for obj in parts:
            obj.select_set(True)
        path = Path(options.export)
        path.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", use_selection=True, export_skins=False,
                                  export_morph=False, export_animations=False, export_yup=True)
        print("EXPORTED", path)
        write_landmarks(points, path.parent / f"{spec['id']}.landmarks.json")
    if options.preview:  # after the export: the markers it adds are for the pictures only
        preview(Path(options.preview).resolve(), points)


if __name__ == "__main__":
    main()
