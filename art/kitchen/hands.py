"""Hands for the Fridge Wars cast (a held object rides on a socket bone under the hand).

- A socket bone under each hand bone, `socket_hand.L` and `socket_hand.R`, flagged Deform (with Export Deformation
  Bones Only on, a bone without it is dropped), carrying no weights, at the grip centre of the palm and turned with
  the hand. What the hand holds is parented to it.
- Checks: every digit closes towards the palm by the same local rotation (about the bone's -X, the axis the posing
  helpers use), and the skeleton is one tree (only `root` has no parent; the hand under the forearm).
- Grips posed against the real prop: each finger is wrapped round a handle of the prop's real radius, joint by
  joint, each joint turning until its segment would touch the handle's surface (with the finger's own thickness),
  capped at the character's curl limit. The thumb closes over the handle from the other side. Grips are named and
  kept with the clips: knife, pan handle, spoon, fork (a pinch), open, relaxed and point.

Distances in metres, in Blender's frame (the character faces -y, z up).
"""

from __future__ import annotations

import math

from mathutils import Matrix, Vector

import render_character as rc

FINGERS = ("index", "middle", "ring", "pinky")
ALL = (*FINGERS, "thumb")
CURL_LIMIT = math.radians(85)        # per joint; chunky digits cut into themselves well before a real hand's 120


def palm_frame(rig, s: str) -> tuple[Vector, Vector, Vector, Vector]:
    """The hand's pose now: wrist (the hand bone's head), forward (along the fingers), back of the hand (its Z), and
    across (X)."""
    m = rc.bone_matrix(rig, f"hand.{s}")
    return m.translation.copy(), m.col[1].xyz.normalized(), m.col[2].xyz.normalized(), m.col[0].xyz.normalized()


def grip_centre(rig, s: str) -> Vector:
    """Where a handle sits in a closed hand: past the middle of the palm towards the knuckles, on the palm side."""
    wrist, fwd, back, _x = palm_frame(rig, s)
    knuckle = rc.bone_matrix(rig, f"middle_01.{s}").translation
    thick = 0.35 * (knuckle - wrist).length
    return wrist.lerp(knuckle, 0.7) - back * thick


def add_hand_sockets(rig) -> list[str]:
    """socket_hand.L and .R at the grip centre of each palm in the rest pose, turned with the hand bone."""
    import bpy  # noqa: PLC0415
    rest = {}
    for s in ("L", "R"):
        hand = rig.data.bones[f"hand.{s}"].matrix_local
        knuckle = rig.data.bones[f"middle_01.{s}"].head_local
        wrist = hand.translation
        back = hand.col[2].xyz.normalized()
        at = wrist.lerp(knuckle, 0.7) - back * (0.35 * (knuckle - wrist).length)
        m = hand.copy()
        m.translation = at
        rest[s] = m
    with bpy.context.temp_override(active_object=rig, object=rig):
        bpy.ops.object.mode_set(mode="EDIT")
        eb = rig.data.edit_bones
        for s, m in rest.items():
            b = eb.new(f"socket_hand.{s}")
            b.head, b.tail = (0, 0, 0), (0, 0.04, 0)
            b.matrix = m
            b.length = 0.04
            b.parent = eb[f"hand.{s}"]
            b.use_connect = False
            b.use_deform = True
            b.inherit_scale = "FULL"
        bpy.ops.object.mode_set(mode="OBJECT")
    return [f"socket_hand.{s}" for s in rest]


def check_tree(rig) -> dict:
    """Only `root` has no parent; each hand is under its forearm and each foot under its shin."""
    roots = [b.name for b in rig.data.bones if b.parent is None]
    chains = {f"{child}.{s}": (rig.data.bones[f"{child}.{s}"].parent.name if rig.data.bones[f"{child}.{s}"].parent
                                else None)
              for s in ("L", "R") for child in ("hand", "foot")}
    ok = roots == ["root"] and all(chains[f"hand.{s}"] == f"forearm.{s}" and chains[f"foot.{s}"] == f"shin.{s}"
                                   for s in ("L", "R"))
    return {"ok": ok, "parentless": roots, "parents": chains}


def check_curl_axes(rig, angle: float = 0.6) -> dict:
    """Pose each digit by the same local rotation (about each bone's -X) and check its tip moves to the palm side.
    Returns, per digit, the tip's move towards the palm (positive closes) and whether every digit closed."""
    out = {}
    for s in ("L", "R"):
        for digit in (*FINGERS, "thumb"):
            names = [n for n in (f"{digit}_01.{s}", f"{digit}_02.{s}", f"{digit}_03.{s}") if n in rig.pose.bones]
            rc_clear(rig)
            _wrist, _fwd, back, _x = palm_frame(rig, s)
            tip_before = rc.bone_matrix(rig, names[-1]).translation + rc.bone_matrix(rig, names[-1]).col[1].xyz * \
                rig.data.bones[names[-1]].length
            for name in names:
                axis = -rc.bone_matrix(rig, name).col[0].xyz
                rc.rotate_bone(rig, name, Matrix.Rotation(angle, 3, axis))
            tip_after = rc.bone_matrix(rig, names[-1]).translation + rc.bone_matrix(rig, names[-1]).col[1].xyz * \
                rig.data.bones[names[-1]].length
            out[f"{digit}.{s}"] = round((tip_after - tip_before).dot(-back), 4)
    rc_clear(rig)
    return {"ok": all(v > 0 for v in out.values()), "towards_palm": out}


def rc_clear(rig) -> None:
    for pb in rig.pose.bones:
        pb.rotation_mode = "QUATERNION"
        pb.rotation_quaternion = (1, 0, 0, 0)
        pb.location = (0, 0, 0)
    rc.update()


def _segment_distance(a: Vector, b: Vector, p0: Vector, d: Vector) -> float:
    """Shortest distance between the segment a-b and the infinite line through p0 along unit d."""
    best = 1e9
    for i in range(9):
        q = a.lerp(b, i / 8)
        v = q - p0
        best = min(best, (v - d * v.dot(d)).length)
    return best


def wrap(rig, s: str, axis_point: Vector, axis_dir: Vector, radius: float, finger_radius: float,
         digits=FINGERS, limit: float = CURL_LIMIT, step: float = math.radians(3)) -> dict:
    """Close each digit round a handle (a line through axis_point along axis_dir, of the given radius): each joint
    turns, knuckle first, until its segment would touch the surface (handle radius plus the finger's own half
    thickness) or reaches the curl limit. Returns each joint's angle in degrees."""
    d = axis_dir.normalized()
    reach = radius + finger_radius
    angles = {}
    for digit in digits:
        names = [n for n in (f"{digit}_01.{s}", f"{digit}_02.{s}", f"{digit}_03.{s}") if n in rig.pose.bones]
        for i, name in enumerate(names):
            turned = 0.0
            while turned < limit:
                m = rc.bone_matrix(rig, name)
                tail = m.translation + m.col[1].xyz * rig.data.bones[name].length
                if _segment_distance(m.translation, tail, axis_point, d) <= reach:
                    break
                rc.rotate_bone(rig, name, Matrix.Rotation(step, 3, -m.col[0].xyz))
                turned += step
            angles[name] = round(math.degrees(turned), 1)
    return angles


def pinch(rig, s: str, amount: float = 0.55) -> None:
    """A fork held between thumb and the bent index and middle fingers; ring and pinky tucked."""
    rc.curl_fingers(rig, s, 0.0, 0.0, thumb=0.0)
    for name, ang in ((f"index_01.{s}", 0.55), (f"index_02.{s}", 0.7), (f"index_03.{s}", 0.35),
                      (f"middle_01.{s}", 0.6), (f"middle_02.{s}", 0.8), (f"middle_03.{s}", 0.4),
                      (f"ring_01.{s}", 1.0), (f"ring_02.{s}", 1.1), (f"ring_03.{s}", 0.6),
                      (f"pinky_01.{s}", 1.05), (f"pinky_02.{s}", 1.1), (f"pinky_03.{s}", 0.6),
                      (f"thumb_01.{s}", 0.35), (f"thumb_02.{s}", 0.45)):
        if name in rig.pose.bones:
            m = rc.bone_matrix(rig, name)
            rc.rotate_bone(rig, name, Matrix.Rotation(ang * amount / 0.55, 3, -m.col[0].xyz))


def open_hand(rig, s: str) -> None:
    rc.curl_fingers(rig, s, -0.05, 0.0, thumb=0.0)


def relaxed(rig, s: str) -> None:
    rc.curl_fingers(rig, s, 0.25, 0.35, thumb=0.15, middle=0.4)


def point(rig, s: str) -> None:
    """The index straight, the others curled in."""
    for f in ("middle", "ring", "pinky"):
        for name, ang in ((f"{f}_01.{s}", 1.1), (f"{f}_02.{s}", 1.2), (f"{f}_03.{s}", 0.7)):
            m = rc.bone_matrix(rig, name)
            rc.rotate_bone(rig, name, Matrix.Rotation(ang, 3, -m.col[0].xyz))
    for name, ang in ((f"thumb_01.{s}", 0.5), (f"thumb_02.{s}", 0.5)):
        m = rc.bone_matrix(rig, name)
        rc.rotate_bone(rig, name, Matrix.Rotation(ang, 3, -m.col[0].xyz))
