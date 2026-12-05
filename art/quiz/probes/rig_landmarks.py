"""Reads a saved character .blend's skeleton for walk and hand authoring (read only): joint positions in armature
space, which way the character faces, the knee and elbow pre-bend (knee in
front of the hip-ankle line, elbow behind the shoulder-wrist line), the bones with no parent, and each finger bone's
local axes against its curl direction. Prints one JSON line. From the repository root:
  "C:/Program Files/Blender Foundation/Blender 4.5/blender.exe" -b var/quiz/art/pip/pip.blend --python art/quiz/probes/rig_landmarks.py
"""

import json

import bpy
from mathutils import Vector

arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
bones = arm.data.bones
P = {b.name: list(map(lambda v: round(v, 4), b.head_local)) for b in bones}
T = {b.name: list(map(lambda v: round(v, 4), b.tail_local)) for b in bones}
eyes = [o for o in bpy.data.objects if o.name.endswith(("_eye_l", "_eye_r"))]
head = bones["head"].head_local
eye_mid = sum((o.matrix_world.translation for o in eyes), Vector()) / max(1, len(eyes))
forward = (eye_mid - head)
forward.z = 0
forward.normalize()


def offset(a, b, c, along):
    """Signed distance of b from the line a-c, measured along `along`."""
    a, b, c = Vector(a), Vector(b), Vector(c)
    t = (b - a).dot(c - a) / (c - a).length_squared
    return round((b - (a + (c - a) * t)).dot(along), 4)


out = {"matrix_world_identity": arm.matrix_world == arm.matrix_world.copy().Identity(4) if hasattr(arm.matrix_world, "Identity") else str(arm.matrix_world.to_translation()),
       "forward": [round(v, 3) for v in forward], "fps": bpy.context.scene.render.fps,
       "no_parent": [b.name for b in bones if b.parent is None],
       "hand_parent": {s: bones[f"hand_{s}"].parent.name for s in "lr"}, "foot_parent": {s: bones[f"foot_{s}"].parent.name for s in "lr"}}
for s in "lr":
    out[f"knee_front_{s}"] = offset(P[f"thigh_{s}"], P[f"calf_{s}"], P[f"foot_{s}"], forward)
    out[f"elbow_front_{s}"] = offset(P[f"upperarm_{s}"], P[f"lowerarm_{s}"], P[f"hand_{s}"], forward)
for name in ("Root", "pelvis", "spine_01", "spine_02", "spine_03", "neck_01", "head", "thigh_l", "calf_l", "foot_l", "ball_l",
             "thigh_r", "calf_r", "foot_r", "ball_r", "clavicle_l", "upperarm_l", "lowerarm_l", "hand_l", "upperarm_r", "lowerarm_r", "hand_r"):
    out[name] = {"head": P.get(name), "tail": T.get(name)}
# fingers: local axes in armature space, and the curl direction (towards the palm) found from the rest pre-bend
fingers = {}
for s in "lr":
    for f in ("thumb", "index", "middle", "ring", "pinky"):
        h1, h2, t3 = Vector(P[f"{f}_01_{s}"]), Vector(P[f"{f}_02_{s}"]), Vector(T[f"{f}_03_{s}"])
        mid = (h1 + t3) / 2
        bow = h2 - mid  # the chain bows towards the back of the hand if it is curled towards the palm
        for k in ("01", "02", "03"):
            b = bones[f"{f}_{k}_{s}"]
            m = b.matrix_local.to_3x3()
            fingers[f"{f}_{k}_{s}"] = {"x": [round(v, 3) for v in m.col[0]], "y": [round(v, 3) for v in m.col[1]],
                                        "z": [round(v, 3) for v in m.col[2]], "roll": round(b.matrix_local.to_euler().y, 3)}
        fingers[f"{f}_{s}_bow"] = [round(v, 4) for v in bow]
out["fingers"] = fingers
out["hand_l_axes"] = {"x": [round(v, 3) for v in bones["hand_l"].matrix_local.to_3x3().col[0]], "z": [round(v, 3) for v in bones["hand_l"].matrix_local.to_3x3().col[2]]}
print("LANDMARKS " + json.dumps(out))
