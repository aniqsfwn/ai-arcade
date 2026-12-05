"""Source-versus-target pose comparison for one retargeted clip.

Loads the built character (.blend), imports the clip's BVH, and for a few timestamps measures the same landmarks on
both skeletons in world space: each segment's forward lean in the side view (degrees), the head's height and forward
offset relative to the pelvis, all scaled to the same pelvis height. Writes JSON for draw_compare.py and prints the
segment where the target first departs from the source.

  blender -b var/art/graves/graves.blend --python art/blender/compare_pose.py -- --clip idle --out var/art/compare
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from retarget import POSER_TO_GAME_ENGINE, _import_bvh  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
# Landmarks: target bone -> source bone (heads of bones, i.e. joint positions).
LANDMARKS = {
    "pelvis": "hip", "spine_01": "abdomen", "spine_03": "chest", "neck_01": "neck", "head": "head",
    "clavicle_l": "lCollar", "clavicle_r": "rCollar",
    "upperarm_l": "lShldr", "lowerarm_l": "lForeArm", "hand_l": "lHand",
    "upperarm_r": "rShldr", "lowerarm_r": "rForeArm", "hand_r": "rHand",
    "thigh_l": "lThigh", "calf_l": "lShin", "foot_l": "lFoot",
    "thigh_r": "rThigh", "calf_r": "rShin", "foot_r": "rFoot",
}
CHAIN = ["pelvis", "spine_01", "spine_03", "neck_01", "head"]


def args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--clip", default="idle")
    parser.add_argument("--out", default=str(REPO / "var" / "art" / "compare"))
    return parser.parse_args(argv)


def facing(left: Vector, right: Vector) -> Vector:
    f = Vector((0, 0, 1)).cross(right - left)
    f.z = 0
    return f.normalized()


def measure(points: dict[str, Vector]) -> dict:
    """Side-view numbers in the body's own frame (forward from the hips, up = world Z)."""
    fwd = facing(points["thigh_l"], points["thigh_r"])
    pelvis = points["pelvis"]
    out = {"segments": {}}
    for a, b in zip(CHAIN, CHAIN[1:]):
        d = points[b] - points[a]
        out["segments"][f"{a}->{b}"] = round(math.degrees(math.atan2(d.dot(fwd), d.z)), 1)
    head = points["head"] - pelvis
    out["head_forward_m"] = round(head.dot(fwd), 3)
    out["head_up_m"] = round(head.z, 3)
    out["pelvis_height_m"] = round(pelvis.z - min(points["foot_l"].z, points["foot_r"].z), 3)
    return out, fwd


def main():
    options = args()
    spec = json.loads((REPO / "art" / "characters" / "graves.json").read_text(encoding="utf-8"))
    clip = next(c for c in spec["animations"] if c["name"] == options.clip)
    target = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    for track in target.animation_data.nla_tracks:
        track.mute = True
    action = target.animation_data.nla_tracks[options.clip].strips[0].action
    target.animation_data.action = action
    if getattr(action, "slots", None):
        target.animation_data.action_slot = action.slots[0]
    source = _import_bvh(REPO / "var" / "downloads" / "cmu" / "bvh" / f"{clip['file']}.bvh")
    f0 = clip.get("range", [1, 1])[0] + clip.get("loop_blend", 0)  # retarget drops the first loop_blend frames
    log = REPO / "var" / "art" / spec["id"] / "build.log"
    for line in log.read_text(encoding="utf-8", errors="replace").splitlines() if log.exists() else []:
        if line.startswith("CLIP ") and json.loads(line[5:]).get("name") == options.clip and "cycle" in json.loads(line[5:]):
            f0 += json.loads(line[5:])["cycle"][0]  # a walk is cut to one stride starting at this sampled frame
    scene = bpy.context.scene
    Tw, Sw = target.matrix_world, source.matrix_world

    def target_points():
        return {t: Tw @ target.pose.bones[t].head for t in LANDMARKS}

    def source_points():
        return {t: Sw @ source.pose.bones[s].head for t, s in LANDMARKS.items()}

    results = {"clip": options.clip, "frames": []}
    # Rest poses (no animation).
    target.animation_data.action = None
    for b in target.pose.bones:
        b.matrix_basis.identity()
    bpy.context.view_layer.update()
    rest_t = {t: Tw @ target.data.bones[t].head_local for t in LANDMARKS}
    rest_s = {t: Sw @ source.data.bones[s].head_local for t, s in LANDMARKS.items()}
    results["rest"] = {"target": measure(rest_t)[0], "source": measure(rest_s)[0]}
    target.animation_data.action = action
    span = int(action.frame_range[1])
    for k in (1, span // 3, 2 * span // 3):
        scene.frame_set(f0 + k - 1)  # source timeline
        src = source_points()
        scene.frame_set(k)  # target action frame k = source frame f0 + k - 1 (both evaluated on one timeline)
        # The source and target share the scene timeline, so re-read the source at its own frame:
        tgt = target_points()
        scene.frame_set(f0 + k - 1)
        src = source_points()
        ms, fs = measure(src)
        mt, ft = measure(tgt)
        scale = mt["pelvis_height_m"] / max(1e-6, ms["pelvis_height_m"])
        ms_scaled = {**ms, "head_forward_m": round(ms["head_forward_m"] * scale, 3), "head_up_m": round(ms["head_up_m"] * scale, 3)}
        def side(points, fwd, base):
            right = fwd.cross(Vector((0, 0, 1)))  # Blender: forward x up = right
            return {n: [round((p - base).dot(right), 3), round((p - base).dot(fwd), 3), round(p.z - base.z, 3)]
                    for n, p in points.items()}
        floor_s = Vector((src["pelvis"].x, src["pelvis"].y, min(src["foot_l"].z, src["foot_r"].z)))
        floor_t = Vector((tgt["pelvis"].x, tgt["pelvis"].y, min(tgt["foot_l"].z, tgt["foot_r"].z)))
        results["frames"].append({
            "target_frame": k, "source_frame": f0 + k - 1, "source": ms_scaled, "target": mt, "source_scale": round(scale, 4),
            "source_side": {n: [c * scale for c in v] for n, v in side(src, fs, floor_s).items()},
            "target_side": side(tgt, ft, floor_t),
        })
    out = Path(options.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{options.clip}.json").write_text(json.dumps(results, indent=1))
    print("COMPARE " + json.dumps({k: v for k, v in results.items() if k != "frames"}))
    for f in results["frames"]:
        print("FRAME", f["target_frame"], "source", json.dumps(f["source"]), "\n      target", json.dumps(f["target"]))


if __name__ == "__main__":
    main()
