"""Face checks on a built character (lessons 8.4 to 8.6), rendered from the saved .blend:
  blender -b var/quiz/art/pip/pip.blend --python art/quiz/probes/face_checks.py -- --out var/quiz/art/pip/checks
- checks: neutral, blink, jawOpen, mouthClose alone (looks wrong by design), jawOpen + mouthClose, tongueOut with
  the jaw open, the eyes turned four ways about their own centres, lids following the eyes;
- speech: the five mouth shapes over two expressions (happy and frustrated) and over neutral;
- every_shape: each face shape at 1, one picture each (the test action as stills);
- pivots: a see-through side view with the jaw hinge, the lid pivots (eye centres) and the lip-roll lines marked.
All with a 100 mm lens.
"""

import argparse
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import bpy  # noqa: E402
import numpy as np  # noqa: E402
from mathutils import Euler, Matrix, Vector  # noqa: E402

import blendkit as bk  # noqa: E402
import headbuild as hb  # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--out", required=True)
ap.add_argument("--character", default="pip")
opt, _ = ap.parse_known_args(argv)
out = Path(opt.out).resolve()
repo = Path(__file__).resolve().parents[3]
sheet = json.loads((repo / "var" / "quiz" / "art" / opt.character / f"{opt.character}.face.json").read_text())
body = bpy.data.objects[f"{opt.character}_body"]
keys = body.data.shape_keys.key_blocks
eyes = [bpy.data.objects[f"{opt.character}_eye_{s}"] for s in ("l", "r")]
J = np.array(sheet["measure"]["head_joint"])
face_z = sheet["measure"]["face_z"]
# the face test action is on an NLA track; mute it so the key values set here are what is rendered
if body.data.shape_keys.animation_data:
    for track in body.data.shape_keys.animation_data.nla_tracks:
        track.mute = True


bpy.context.scene.render.image_settings.file_format = "JPEG"  # review stills: JPEG keeps drive C from filling
bpy.context.scene.render.image_settings.quality = 90


def pose(weights: dict) -> None:
    for kb in keys[1:]:
        kb.value = weights.get(kb.name, 0.0)


def shot(name: str, weights: dict, view: str = "front", size=(460, 520)) -> None:
    pose(weights)
    if view == "front":
        loc, target = (0.0, -1.45, face_z + 0.02), (0.0, J[1] - 0.04, face_z - 0.012)
    elif view == "three_quarter":
        loc, target = (-0.95, -1.1, face_z + 0.05), (0.0, J[1] - 0.04, face_z - 0.012)
    else:
        loc, target = (1.45, J[1] - 0.03, face_z), (0.0, J[1] - 0.03, face_z - 0.012)
    bk.render(out / f"{name}.jpg", loc, target, 100, size)


# --- 8.4 checks
shot("check_neutral", {})
shot("check_blink", {"eyeBlinkLeft": 1.0, "eyeBlinkRight": 1.0})
shot("check_jawOpen", {"jawOpen": 1.0})
shot("check_mouthClose_alone", {"mouthClose": 1.0})
shot("check_jawOpen_plus_mouthClose", {"jawOpen": 1.0, "mouthClose": 1.0})
shot("check_tongueOut", {"jawOpen": 0.45, "tongueOut": 1.0})
shot("check_tongueOut_side", {"jawOpen": 0.45, "tongueOut": 1.0}, view="side")
shot("check_jawOpen_side", {"jawOpen": 1.0}, view="side")
rest = {eye.name: eye.matrix_world.copy() for eye in eyes}
for label, (yaw, pitch) in {"left": (24, 0), "right": (-24, 0), "up": (0, -16), "down": (0, 16)}.items():
    for eye in eyes:  # turn each eyeball about its own centre (its origin), in world axes
        m0 = rest[eye.name]
        c = m0.to_translation()
        turn = Euler((math.radians(pitch), 0.0, math.radians(yaw))).to_matrix().to_4x4()
        eye.matrix_world = Matrix.Translation(c) @ turn @ Matrix.Translation(-c) @ m0
    look = {"up": {"eyeLookUpLeft": 1.0, "eyeLookUpRight": 1.0},
            "down": {"eyeLookDownLeft": 1.0, "eyeLookDownRight": 1.0}}.get(label, {})
    shot(f"check_eyes_{label}", look)
for eye in eyes:
    eye.matrix_world = rest[eye.name]

# --- 8.6 speech over two expressions and over neutral
for base in ("neutral", "happy", "frustrated"):
    expression = hb.EXPRESSIONS[base]
    shot(f"speech_{base}", expression)
    for viseme in hb.VISEMES:
        shot(f"speech_{base}_{viseme}", hb.speak(expression, viseme))

# OO from the side: the lips must come clearly forward; and the resting mouth from the side to compare
shot("speech_neutral_side", {}, view="side")
shot("speech_neutral_OO_side", hb.speak({}, "OO"), view="side")

# --- the test action as stills: every shape at 1
for kb in keys[1:]:
    shot(f"every_{kb.name}", {kb.name: 1.0}, size=(300, 340))

# --- pivots: skin see-through, markers at the jaw hinge, the eye centres (lid pivots) and the lip-roll lines
pose({})
markers = []
mat = bpy.data.materials.new("marker")
mat.use_nodes = True
emit = mat.node_tree.nodes.new("ShaderNodeEmission")
emit.inputs["Color"].default_value = (1.0, 0.2, 0.6, 1.0)
emit.inputs["Strength"].default_value = 4.0
mat.node_tree.links.new(emit.outputs[0], mat.node_tree.nodes["Material Output"].inputs["Surface"])
points = [sheet["jaw_hinge"]] + [e["centre"] for e in sheet["eyes"].values()]
for p in points:
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.004, location=Vector(p))
    bpy.context.object.data.materials.append(mat)
    markers.append(bpy.context.object)
for slot in body.material_slots:
    m = slot.material
    if hasattr(m, "surface_render_method"):
        m.surface_render_method = "BLENDED"
    m.blend_method = "BLEND"
    m.node_tree.nodes["Principled BSDF"].inputs["Alpha"].default_value = 0.35
for o in bpy.data.objects:
    if "hair" in o.name or "casualsuit" in o.name:
        o.hide_render = True
bk.render(out / "pivots_side.jpg", (1.45, J[1] - 0.03, face_z - 0.02), (0.0, J[1] - 0.03, face_z - 0.03), 100, (520, 560))
print("DONE", len(list(out.glob("*.jpg"))), "pictures")
