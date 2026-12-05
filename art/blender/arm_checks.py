"""Checks the standing clips' arms on a built character (after build_character.py --save): for every second frame of
idle, listen and talk, how far the wrists and hands stand off the coat, tails and trousers, and whether any hand or
cuff point is inside that cloth. The clips' arm correction (`arms` in the spec, retarget.py) brings the hands in to
the thighs; this is the check that they do not go through the coat.

Run:
  blender -b var/art/graves/graves.blend --python art/blender/arm_checks.py -- --clips idle listen talk
"""

from __future__ import annotations

import argparse
import sys

import math

import bpy
from mathutils import Matrix
from mathutils.bvhtree import BVHTree

LEG_GROUPS = ("pelvis", "thigh_l", "thigh_r", "spine_01", "spine_02")
FINGERS = ("hand", "thumb", "index", "middle", "ring", "pinky")


def args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--clips", nargs="+", default=["idle", "listen", "talk"])
    parser.add_argument("--step", type=int, default=2)
    parser.add_argument("--sweep", nargs="*", type=float, default=[],
                        help="also try the idle with the upper arms turned back out by these degrees (to find a clearance)")
    return parser.parse_args(sys.argv[sys.argv.index("--") + 1:])


def dominant(obj) -> list[str]:
    names = {g.index: g.name for g in obj.vertex_groups}
    return [names.get(max(v.groups, key=lambda g: g.weight).group, "") if v.groups else "" for v in obj.data.vertices]


def evaluated(obj):
    ev = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    me = ev.to_mesh()
    verts = [ev.matrix_world @ v.co for v in me.vertices]
    polys = [tuple(p.vertices) for p in me.polygons]
    ev.to_mesh_clear()
    return verts, polys


def main() -> None:
    options = args()
    rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    body = next(o for o in bpy.data.objects if o.type == "MESH" and o.name == "Human")
    suit = next(o for o in bpy.data.objects if o.type == "MESH" and "suit" in o.name.lower())
    body_group, suit_group = dominant(body), dominant(suit)
    hand = {s: [i for i, g in enumerate(body_group) if g.endswith(f"_{s}") and g.split("_")[0] in FINGERS] for s in "lr"}
    cuff = {s: [i for i, g in enumerate(suit_group) if g in (f"lowerarm_{s}", f"hand_{s}")] for s in "lr"}
    tracks = {t.name: t for t in rig.animation_data.nla_tracks}
    for track in tracks.values():
        track.mute = True
    scene = bpy.context.scene
    worst = {}
    for clip in options.clips:
        action = tracks[clip].strips[0].action
        rig.animation_data.action = action
        first, last = (int(round(x)) for x in action.frame_range)
        rows = []
        for frame in range(first, last + 1, options.step):
            scene.frame_set(frame)
            sverts, spolys = evaluated(suit)
            cloth = BVHTree.FromPolygons(sverts, [p for p in spolys if all(suit_group[i] in LEG_GROUPS for i in p)])
            bverts, _ = evaluated(body)
            for side in "lr":
                gap, inside = 9.0, 0
                for p in [bverts[i] for i in hand[side]] + [sverts[i] for i in cuff[side]]:
                    loc, normal, _, d = cloth.find_nearest(p)
                    if loc is None:
                        continue
                    gap = min(gap, d)
                    if (p - loc).dot(normal) < 0 and d < 0.04:
                        inside += 1
                wrist = cloth.find_nearest(rig.matrix_world @ rig.pose.bones[f"hand_{side}"].head)[3]
                apart = (rig.pose.bones["hand_l"].head - rig.pose.bones["hand_r"].head).length
                rows.append((frame, side, wrist, gap, inside, apart))
        for side in "lr":
            mine = [r for r in rows if r[1] == side]
            worst[(clip, side)] = mine
            print(f"ARMS {clip:6s} {side}: wrist to cloth {min(r[2] for r in mine) * 100:.1f} to "
                  f"{max(r[2] for r in mine) * 100:.1f} cm, nearest hand or cuff point {min(r[3] for r in mine) * 100:.1f} cm, "
                  f"points inside the cloth: {max(r[4] for r in mine)} (frames with any: "
                  f"{[r[0] for r in mine if r[4]][:12]}); wrists apart {min(r[5] for r in mine) * 100:.1f} to "
                  f"{max(r[5] for r in mine) * 100:.1f} cm")
    for back in options.sweep:
        action = tracks["idle"].strips[0].action
        rows = []
        first, last = (int(round(x)) for x in action.frame_range)
        for frame in range(first, last + 1, 6):
            rig.animation_data.action = action
            scene.frame_set(frame)
            held = {n: rig.pose.bones[n].matrix.copy() for n in ("upperarm_l", "upperarm_r")}
            rig.animation_data.action = None
            for side, sign in (("l", 1), ("r", -1)):
                pb = rig.pose.bones[f"upperarm_{side}"]
                head = pb.head.copy()
                turn = Matrix.Rotation(math.radians(-back * sign), 4, (0, 1, 0))
                pb.matrix = Matrix.Translation(head) @ turn @ Matrix.Translation(-head) @ held[pb.name]
            bpy.context.view_layer.update()
            sverts, spolys = evaluated(suit)
            cloth = BVHTree.FromPolygons(sverts, [p for p in spolys if all(suit_group[i] in LEG_GROUPS for i in p)])
            bverts, _ = evaluated(body)
            for side in "lr":
                counts = []
                for points in ([bverts[i] for i in hand[side]], [sverts[i] for i in cuff[side]]):
                    n = 0
                    for p in points:
                        loc, normal, _, d = cloth.find_nearest(p)
                        if loc is not None and (p - loc).dot(normal) < 0 and d < 0.04:
                            n += 1
                    counts.append(n)
                wrist = cloth.find_nearest(rig.matrix_world @ rig.pose.bones[f"hand_{side}"].head)[3]
                rows.append((side, wrist, *counts))
        for side in "lr":
            mine = [r for r in rows if r[0] == side]
            print(f"SWEEP idle turned back out {back:4.1f} deg {side}: wrist {min(r[1] for r in mine) * 100:.1f} to "
                  f"{max(r[1] for r in mine) * 100:.1f} cm, hand points inside {max(r[2] for r in mine)}, "
                  f"cuff points inside {max(r[3] for r in mine)}")
    rig.animation_data.action = None


if __name__ == "__main__":
    main()
