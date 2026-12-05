"""Builds the detective's first-person hands and forearms for the inspect view.

A full MPFB detective (art/characters/detective.json) is posed holding an object in front of his eyes: two-bone IK
puts each wrist beside the held point, the wrists roll so the palms face the object, and the fingers curl around it.
The posed body and jacket are frozen into plain meshes, everything behind the forearms is cut away, and the result is
exported relative to the held point, so the game can hang it on the same anchor as the inspected object.

Run headless:
  blender -b --python art/blender/build_hands.py -- --export var/art/detective_hands/detective_hands_raw.glb
      --preview var/art/detective_hands/preview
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_character import REPO, build, clear_scene, normalize_materials, stage  # noqa: E402

from bl_ext.user_default.mpfb.services.objectservice import ObjectService  # noqa: E402

# Pinch grip: radians of curl about each finger joint's local X axis (base, middle, tip). The fingers close lightly
# behind the held edge; the thumb stays fairly straight on the near face.
GRIP = {"index": (0.35, 0.45, 0.3), "middle": (0.45, 0.5, 0.35), "ring": (0.6, 0.6, 0.4), "pinky": (0.7, 0.65, 0.4),
        "thumb": (0.15, 0.2, 0.15)}


def _curl(armature, side: str, amount: float) -> None:
    for finger, curls in GRIP.items():
        for joint, curl in enumerate(curls, start=1):
            name = f"{finger}_{joint:02d}_{side}"
            if name in armature.pose.bones:
                bone = armature.pose.bones[name]
                bone.rotation_mode = "XYZ"
                bone.rotation_euler = (curl * amount, 0, 0)


def _palm_axis(armature, side: str) -> Vector:
    """The hand's local axis its palm faces: where the index fingertip goes when the finger curls."""
    tip = armature.pose.bones[f"index_03_{side}"]
    base = armature.pose.bones[f"index_01_{side}"]
    base.rotation_mode = "XYZ"
    base.rotation_euler = (0, 0, 0)
    bpy.context.view_layer.update()
    straight = tip.tail.copy()
    base.rotation_euler = (0.8, 0, 0)
    bpy.context.view_layer.update()
    moved = tip.tail - straight
    base.rotation_euler = (0, 0, 0)
    bpy.context.view_layer.update()
    hand = armature.pose.bones[f"hand_{side}"].matrix.to_3x3()
    local = hand.inverted() @ moved
    local.y = 0  # perpendicular to the hand's length
    axis = max(range(3), key=lambda k: abs(local[k]))
    return Vector([0.0 if k != axis else math.copysign(1.0, local[k]) for k in range(3)])


def orient_hand(armature, side: str, fingers: Vector, palm: Vector) -> None:
    """Turns the hand so its length points along `fingers` and its palm faces `palm` (armature space)."""
    bone = armature.pose.bones[f"hand_{side}"]
    palm_local = _palm_axis(armature, side)
    y = fingers.normalized()
    n = (palm - palm.dot(y) * y).normalized()
    world = Matrix((y, n, y.cross(n))).transposed()
    local = Matrix((Vector((0, 1, 0)), palm_local, Vector((0, 1, 0)).cross(palm_local))).transposed()
    rotation = world @ local.inverted()
    head = bone.matrix.translation.copy()
    bone.matrix = Matrix.Translation(head) @ rotation.to_4x4()
    bpy.context.view_layer.update()


def args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--export", help="write the hands .glb here")
    parser.add_argument("--preview", help="folder for a first-person preview render")
    parser.add_argument("--sweep", help="folder: render the grip with several wrist rolls and curls, then stop")
    return parser.parse_args(argv)


def eye_point() -> Vector:
    eyes = next(o for o in bpy.data.objects if o.type == "MESH" and "low-poly" in o.name.lower())
    corners = [eyes.matrix_world @ Vector(c) for c in eyes.bound_box]
    return sum(corners, Vector()) / 8


def empty(name: str, location: Vector):
    obj = bpy.data.objects.new(name, None)
    obj.location = location
    bpy.context.scene.collection.objects.link(obj)
    return obj


def pose_arms(armature, hold: Vector, spec: dict) -> dict:
    """IK each forearm to its wrist target; pick the pole angle that drops the elbow lowest (a natural hold)."""
    bpy.context.view_layer.objects.active = armature
    bpy.ops.object.mode_set(mode="POSE")
    chosen = {}
    for side, cfg in spec["hands"].items():
        sign = 1 if side == "l" else -1
        target = empty(f"wrist_{side}", hold + Vector(cfg["offset"]))
        pole = empty(f"elbow_{side}", hold + Vector((sign * 0.45, 0.35, -0.55)))
        constraint = armature.pose.bones[f"lowerarm_{side}"].constraints.new("IK")
        constraint.target, constraint.pole_target, constraint.chain_count = target, pole, 2
        best = None
        for degrees in range(-180, 180, 15):
            constraint.pole_angle = math.radians(degrees)
            bpy.context.view_layer.update()
            elbow = armature.matrix_world @ armature.pose.bones[f"lowerarm_{side}"].head
            wrist = armature.matrix_world @ armature.pose.bones[f"hand_{side}"].head
            reach = (wrist - target.location).length
            score = elbow.z + 0.5 * abs(elbow.x - sign * 0.3) + 5 * reach
            if best is None or score < best[0]:
                best = (score, degrees)
        constraint.pole_angle = math.radians(best[1])
        bpy.context.view_layer.update()
        wrist = armature.matrix_world @ armature.pose.bones[f"hand_{side}"].head
        chosen[side] = {"pole": best[1], "miss_cm": round((wrist - target.location).length * 100, 1)}
        bpy.context.view_layer.update()
        to_world = armature.matrix_world.to_3x3().inverted()
        orient_hand(armature, side, to_world @ Vector(cfg["fingers"]), to_world @ Vector((-sign, cfg.get("palm_forward", 0.0), 0)))
        _curl(armature, side, cfg.get("curl", 1.0))
    bpy.context.view_layer.update()
    bpy.ops.object.mode_set(mode="OBJECT")
    return chosen


PAPER = {"half_width": 0.105, "half_height": 0.14}


def _tip(armature, name: str) -> Vector:
    return armature.matrix_world @ armature.pose.bones[name].tail


def _wrist_bend(armature, side: str) -> float:
    """Degrees between the hand and the forearm directions (a straight wrist is 0)."""
    hand = armature.pose.bones[f"hand_{side}"]
    fore = armature.pose.bones[f"lowerarm_{side}"]
    a = (hand.tail - hand.head).normalized()
    b = (fore.tail - fore.head).normalized()
    return math.degrees(a.angle(b))


def grip_sheet(armature, hold: Vector, spec: dict) -> dict:
    """
    A pinch at each lower corner of a sheet: the thumb pad on the front face (towards the eyes, +Y), the index and
    middle fingertips on the back face opposite it, ring and little fingers curled loosely below. Each finger chain
    solves to its contact with IK (joints beyond the knuckle bend only like hinges); the wrist goes where the pinch
    lands best with a comfortable wrist; then the fingers are checked against the sheet.
    """
    bpy.context.view_layer.objects.active = armature
    bpy.ops.object.mode_set(mode="POSE")
    report = {}
    plane_y = hold.y
    for side in ("l", "r"):
        sign = 1 if side == "l" else -1
        pinch = hold + Vector((sign * (PAPER["half_width"] - 0.025), 0, -PAPER["half_height"] + 0.045))
        contacts = {"thumb": pinch + Vector((0, 0.008, 0.004)),
                    "index": pinch + Vector((sign * 0.004, -0.008, 0.024)),
                    "middle": pinch + Vector((sign * 0.014, -0.008, -0.002))}
        targets = {finger: empty(f"{finger}_tip_{side}", where) for finger, where in contacts.items()}
        for finger, target in targets.items():
            for joint in (1, 2, 3):
                bone = armature.pose.bones[f"{finger}_{joint:02d}_{side}"]
                bone.lock_ik_y = True  # no twisting along the finger
                if joint > 1 and finger != "thumb":
                    bone.lock_ik_z = True  # middle and end joints are hinges
            c = armature.pose.bones[f"{finger}_03_{side}"].constraints.new("IK")
            c.target, c.chain_count = target, 3
        for finger, curls in (("ring", (0.75, 0.9, 0.55)), ("pinky", (0.85, 0.95, 0.6))):
            for joint, curl in enumerate(curls, start=1):
                bone = armature.pose.bones[f"{finger}_{joint:02d}_{side}"]
                bone.rotation_mode = "XYZ"
                bone.rotation_euler = (curl, 0, 0)
        wrist = bpy.data.objects[f"wrist_{side}"]
        best = None
        for dx in (0.03, 0.05, 0.07, 0.09):
            for dy in (-0.06, -0.04, -0.02, 0.0):
                for dz in (-0.10, -0.08, -0.06, -0.04):
                    for palm_forward in (0.3, 0.6, 0.9):
                        wrist.location = pinch + Vector((sign * dx, dy, dz))
                        bpy.context.view_layer.update()
                        to_arm = armature.matrix_world.to_3x3().inverted()
                        orient_hand(armature, side, to_arm @ Vector((-sign * 0.5, -0.15, 1.0)),
                                    to_arm @ Vector((-sign, palm_forward, 0)))
                        error = sum((_tip(armature, f"{f}_03_{side}") - t.location).length for f, t in targets.items())
                        bend = _wrist_bend(armature, side)
                        miss = (armature.matrix_world @ armature.pose.bones[f"hand_{side}"].head - wrist.location).length
                        score = error * 10 + max(0, bend - 35) * 0.01 + miss * 10
                        if best is None or score < best[0]:
                            best = (score, dx, dy, dz, palm_forward, round(error * 1000, 1), round(bend), round(miss * 1000, 1))
        _, dx, dy, dz, palm_forward, *_ = best
        wrist.location = pinch + Vector((sign * dx, dy, dz))
        bpy.context.view_layer.update()
        to_arm = armature.matrix_world.to_3x3().inverted()
        orient_hand(armature, side, to_arm @ Vector((-sign * 0.5, -0.15, 1.0)), to_arm @ Vector((-sign, palm_forward, 0)))
        # Which side of the sheet each fingertip is on, where it lies over the sheet.
        sides = {}
        for finger in ("thumb", "index", "middle", "ring", "pinky"):
            tip = _tip(armature, f"{finger}_03_{side}")
            over = abs(tip.x - hold.x) < PAPER["half_width"] and abs(tip.z - hold.z) < PAPER["half_height"]
            sides[finger] = {"over_sheet": over, "front_mm": round((tip.y - plane_y) * 1000, 1)}
        report[side] = {"wrist": [dx, dy, dz], "palm_forward": palm_forward, "contact_error_mm": best[5],
                        "wrist_bend_deg": best[6], "wrist_miss_mm": best[7], "tips": sides}
    bpy.context.view_layer.update()
    bpy.ops.object.mode_set(mode="OBJECT")
    return report


def freeze(keep_names: tuple[str, ...]) -> list:
    """Evaluated, posed copies of the body and jacket as plain meshes; everything else is deleted."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    frozen = []
    for obj in [o for o in bpy.data.objects if o.type == "MESH"]:
        if not any(k in obj.name.lower() for k in keep_names):
            continue
        mesh = bpy.data.meshes.new_from_object(obj.evaluated_get(depsgraph), preserve_all_data_layers=False,
                                               depsgraph=depsgraph)
        mesh.transform(obj.matrix_world)
        copy = bpy.data.objects.new(f"{obj.name}_hands", mesh)
        bpy.context.scene.collection.objects.link(copy)
        frozen.append(copy)
    for obj in list(bpy.data.objects):
        if obj not in frozen and obj.type in {"MESH", "ARMATURE", "EMPTY"}:
            bpy.data.objects.remove(obj, do_unlink=True)
    return frozen


def cut(objects: list, eye: Vector, ahead: float) -> None:
    """Keeps what is more than `ahead` metres in front of the eyes (the detective faces -Y) and above the waist."""
    for obj in objects:
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        doomed = [v for v in bm.verts if (eye.y - v.co.y) < ahead or v.co.z < eye.z - 0.75]
        bmesh.ops.delete(bm, geom=doomed, context="VERTS")
        bm.to_mesh(obj.data)
        bm.free()


def preview(folder: Path, eye: Vector, hold: Vector) -> None:
    """First-person view at the game's field of view, plus close-ups of each hand from front, side and below."""
    folder.mkdir(parents=True, exist_ok=True)
    stage()
    scene = bpy.context.scene
    sheet = bpy.data.meshes.new("letter")
    w, h, t = PAPER["half_width"], PAPER["half_height"], 0.0003
    sheet.from_pydata([(-w, -t, -h), (w, -t, -h), (w, -t, h), (-w, -t, h), (-w, t, -h), (w, t, -h), (w, t, h), (-w, t, h)], [],
                      [(0, 1, 2, 3), (7, 6, 5, 4), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)])
    letter = bpy.data.objects.new("letter", sheet)
    letter.location = hold
    paper = bpy.data.materials.new("paper")
    paper.use_nodes = True
    paper.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.82, 0.77, 0.66, 1)
    sheet.materials.append(paper)
    scene.collection.objects.link(letter)
    cam = scene.camera
    cam.data.sensor_fit = "VERTICAL"
    cam.data.clip_start = 0.01
    shots = {"eye": (eye, hold, 72, (1400, 790)),
             "left_hand_front": (hold + Vector((0.16, 0.22, -0.06)), hold + Vector((0.08, 0, -0.1)), 30, (800, 800)),
             "right_hand_front": (hold + Vector((-0.16, 0.22, -0.06)), hold + Vector((-0.08, 0, -0.1)), 30, (800, 800)),
             "left_hand_side": (hold + Vector((0.32, 0.0, -0.08)), hold + Vector((0.08, 0, -0.1)), 30, (800, 800)),
             "left_hand_back": (hold + Vector((0.1, -0.3, -0.05)), hold + Vector((0.08, 0, -0.1)), 30, (800, 800)),
             "below": (hold + Vector((0.0, 0.1, -0.45)), hold + Vector((0, 0, -0.1)), 45, (1000, 800))}
    for name, (location, target, fov, (rx, ry)) in shots.items():
        scene.render.resolution_x, scene.render.resolution_y = rx, ry
        cam.data.angle_y = math.radians(fov)
        cam.location = location
        cam.rotation_euler = (target - location).to_track_quat("-Z", "Y").to_euler()
        scene.render.filepath = str(folder / f"{name}.png")
        bpy.ops.render.render(write_still=True)
    bpy.data.objects.remove(letter, do_unlink=True)


def sweep(folder: Path, armature, eye: Vector, hold: Vector, spec: dict) -> None:
    """Renders the eye view for a grid of wrist rolls and finger curls, to choose the grip by eye."""
    folder.mkdir(parents=True, exist_ok=True)
    stage()
    scene = bpy.context.scene
    scene.render.resolution_x, scene.render.resolution_y = 700, 395
    card = bpy.data.meshes.new("letter")
    card.from_pydata([(-0.105, 0, -0.14), (0.105, 0, -0.14), (0.105, 0, 0.14), (-0.105, 0, 0.14)], [], [(0, 1, 2, 3)])
    letter = bpy.data.objects.new("letter", card)
    letter.location = hold
    scene.collection.objects.link(letter)
    cam = scene.camera
    cam.data.sensor_fit, cam.data.angle_y, cam.data.clip_start = "VERTICAL", math.radians(72), 0.04
    cam.location = eye
    cam.rotation_euler = (hold - eye).to_track_quat("-Z", "Y").to_euler()
    for roll in (0.0, 0.8, 1.6, 2.4, -0.8):
        for bend in (0.0, 0.6):
            for side in ("l", "r"):
                sign = 1 if side == "l" else -1
                hand = armature.pose.bones[f"hand_{side}"]
                hand.rotation_euler = (bend, roll * sign, 0.0)
            bpy.context.view_layer.update()
            scene.render.filepath = str(folder / f"roll{roll:+.1f}_bend{bend:.1f}.png")
            bpy.ops.render.render(write_still=True)


def main() -> None:
    options = args()
    spec = json.loads((REPO / "art" / "characters" / "detective.json").read_text(encoding="utf-8"))
    spec["eye_texture_path"] = str(next(Path(bpy.utils.resource_path("USER")).rglob(f"eyes/materials/{spec.get('eye_colour', 'brown')}_eye.png")))
    clear_scene()
    basemesh = build(spec)
    normalize_materials(spec, REPO / "var" / "art" / "detective_hands" / "textures")
    armature = ObjectService.find_object_of_type_amongst_nearest_relatives(basemesh, "Skeleton")
    eye = eye_point()
    hold = eye + Vector(spec["hold"]["point"])
    print("EYE", tuple(round(v, 3) for v in eye), "HOLD", tuple(round(v, 3) for v in hold))
    print("POLE", pose_arms(armature, hold, spec["hold"]))
    print("GRIP " + json.dumps(grip_sheet(armature, hold, spec["hold"])))
    if options.sweep:
        sweep(Path(options.sweep), armature, eye, hold, spec["hold"])
        return
    parts = freeze(("human", "suit"))
    cut(parts, eye, spec["hold"]["cut"])
    parts = [p for p in parts if len(p.data.vertices)]
    print("PARTS", [(p.name, len(p.data.vertices)) for p in parts])
    if options.preview:
        preview(Path(options.preview), eye, hold)
    if options.export:
        for obj in parts:
            obj.data.transform(Matrix.Translation(-hold))
        bpy.ops.object.select_all(action="DESELECT")
        for obj in parts:
            obj.select_set(True)
        path = Path(options.export)
        path.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", use_selection=True, export_skins=False,
                                  export_morph=False, export_animations=False, export_yup=True)
        print("EXPORTED", path)


if __name__ == "__main__":
    main()
