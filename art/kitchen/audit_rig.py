"""Audit a built Fridge Wars character against the project's rig and export rules: Preserve Volume off, four
normalised weights on every vertex, no bendy bones or non-Full inherit scale, constraints only as baked keys, loops
that close. Reads the build; changes nothing, saves nothing.

    blender -b var/kitchen/characters/<variant>.blend --factory-startup -P art/kitchen/audit_rig.py -- --variant chef

Checks, per character:
- every Armature modifier has Preserve Volume off (it does not export);
- every vertex of every skinned part carries 1 to 4 deform-bone weights summing to 1 (glTF's portable count; a vertex
  with no weight is not allowed);
- no bendy-bone segments, every bone inheriting scale in Full mode (glTF has no other mode), no constraints and no
  drivers (only baked keys reach the game);
- the loop clips' first and last keys hold the same pose (the seam), and whether each loop's curves are cyclic.
It also records the 4.5 glTF exporter's own defaults for the options those rules depend on.
Writes var/kitchen/characters/audit_<variant>.json and prints a one-line summary.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "var" / "kitchen" / "characters"
EXPORTER_OPTIONS = ("export_apply", "export_morph", "export_morph_normal", "export_morph_tangent",
                    "export_try_sparse_sk", "export_tangents", "export_influence_nb", "export_def_bones",
                    "export_rest_position_armature", "export_force_sampling", "export_frame_step",
                    "export_optimize_animation_size", "export_anim_slide_to_zero", "export_reset_pose_bones",
                    "export_anim_single_armature", "export_merge_animation", "export_leaf_bone",
                    "export_draco_mesh_compression_enable", "export_skins", "export_all_influences")


def exporter_defaults() -> dict:
    props = bpy.ops.export_scene.gltf.get_rna_type().properties
    out = {}
    for name in EXPORTER_OPTIONS:
        if name in props:
            p = props[name]
            out[name] = getattr(p, "default", None) if p.type != "ENUM" else p.default
        else:
            out[name] = "(not in this version)"
    return out


def weights(obj: bpy.types.Object, deform: set[str]) -> dict:
    names = {g.index: g.name for g in obj.vertex_groups}
    unweighted = over = off_sum = 0
    most = 0
    for v in obj.data.vertices:
        ws = [g.weight for g in v.groups if names.get(g.group) in deform and g.weight > 0.0]
        most = max(most, len(ws))
        if not ws:
            unweighted += 1
            continue
        if len(ws) > 4:
            over += 1
        if abs(sum(ws) - 1.0) > 1e-3:
            off_sum += 1
    return {"vertices": len(obj.data.vertices), "unweighted": unweighted, "over_4": over, "sum_not_1": off_sum,
            "most_influences": most}


def loops(rig: bpy.types.Object) -> dict:
    out = {}
    if not rig.animation_data:
        return out
    for track in rig.animation_data.nla_tracks:
        action = track.strips[0].action
        f0, f1 = action.frame_range
        seam = 0.0
        cyclic = 0
        curves = list(action.fcurves) if hasattr(action, "fcurves") else []
        for fc in curves:
            seam = max(seam, abs(fc.evaluate(f0) - fc.evaluate(f1)))
            cyclic += any(m.type == "CYCLES" for m in fc.modifiers)
        out[track.name] = {"frames": [f0, f1], "curves": len(curves), "seam_max_difference": round(seam, 6),
                           "cyclic_curves": cyclic}
    return out


def motion(rig: bpy.types.Object) -> dict:
    """Each loop played frame by frame: the largest rotation of any bone between the first and last frame (the seam),
    and the largest rotation between two neighbouring frames (a spin from a quaternion sign flip shows here)."""
    import math  # noqa: PLC0415
    out = {}
    if not rig.animation_data:
        return out
    tracks = list(rig.animation_data.nla_tracks)
    for track in tracks:
        track.mute = True
    for track in tracks:
        action = track.strips[0].action
        rig.animation_data.action = action
        f0, f1 = (int(round(f)) for f in action.frame_range)
        frames = []
        for f in range(f0, f1 + 1):
            bpy.context.scene.frame_set(f)
            frames.append({pb.name: pb.matrix.to_quaternion() for pb in rig.pose.bones})
        def turn(q1, q2) -> float:          # the rotation between two orientations, 0 to 180 degrees (q and -q agree)
            return math.degrees(2 * math.acos(min(1.0, abs(q1.dot(q2)))))
        def angle(a, b):
            return max(turn(a[n], b[n]) for n in a)
        def worst(a, b):
            return max(a, key=lambda n: turn(a[n], b[n]))
        steps = [angle(frames[i - 1], frames[i]) for i in range(1, len(frames))]
        i_max = max(range(len(steps)), key=lambda i: steps[i])
        out[track.name] = {"seam_degrees": round(angle(frames[0], frames[-1]), 3),
                           "seam_worst_bone": worst(frames[0], frames[-1]),
                           "largest_step_degrees": round(steps[i_max], 2), "at_frame": f0 + i_max + 1,
                           "step_worst_bone": worst(frames[i_max], frames[i_max + 1])}
    rig.animation_data.action = None
    for track in tracks:
        track.mute = False
    bpy.context.scene.frame_set(0)
    return out


def prebend(rig) -> dict:
    """The rest pose's knee offset in front of the hip-ankle line and elbow offset behind the shoulder-wrist line, as a
    share of the limb's length (the character faces -y: in front is -y)."""
    out = {}
    for s in ("L", "R"):
        for top, mid, end, front in (("thigh", "shin", "foot", -1.0), ("upper_arm", "forearm", "hand", 1.0)):
            a = rig.data.bones[f"{top}.{s}"].head_local
            b = rig.data.bones[f"{mid}.{s}"].head_local
            c = rig.data.bones[f"{end}.{s}"].head_local
            line = (c - a).normalized()
            off = (b - a) - line * (b - a).dot(line)
            length = rig.data.bones[f"{top}.{s}"].length + rig.data.bones[f"{mid}.{s}"].length
            out[f"{mid}.{s}"] = round(off.y * front / length, 4)      # positive: the right way (knee forward, elbow back)
    return out


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", required=True)
    args = ap.parse_args(argv)
    rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    bones = rig.data.bones
    deform = {b.name for b in bones if b.use_deform}
    parts = [o for o in bpy.data.objects if o.type == "MESH" and o.parent == rig]
    report = {
        "variant": args.variant,
        "blender": bpy.app.version_string,
        "bones": len(bones), "deform_bones": len(deform),
        "non_deform_bones": sorted(b.name for b in bones if not b.use_deform),
        "bendy_bones": sorted(b.name for b in bones if b.bbone_segments > 1),
        "inherit_scale_not_full": sorted(f"{b.name}:{b.inherit_scale}" for b in bones if b.inherit_scale != "FULL"),
        "constraints": sorted(f"{pb.name}:{c.type}" for pb in rig.pose.bones for c in pb.constraints),
        "drivers": sorted(f"{o.name}:{d.data_path}" for o in [rig, *parts]
                          for ad in [o.animation_data, getattr(getattr(o.data, "shape_keys", None), "animation_data", None)]
                          if ad for d in ad.drivers),
        "preserve_volume_on": sorted(f"{o.name}:{m.name}" for o in parts for m in o.modifiers
                                     if m.type == "ARMATURE" and m.use_deform_preserve_volume),
        "parts_without_armature_modifier": sorted(o.name for o in parts
                                                  if not any(m.type == "ARMATURE" for m in o.modifiers)),
        "weights": {o.name: weights(o, deform) for o in parts},
        "loops_before_clips": loops(rig),
        "exporter_defaults_4_5": exporter_defaults(),
    }
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import clips  # noqa: PLC0415
    import hands  # noqa: PLC0415
    # rig checks: one tree under the root; every digit closes by the same local rotation;
    # knees bent forward and elbows back in the rest pose (the sign tells any solver which way the joint folds)
    report["tree"] = hands.check_tree(rig)
    report["curl_axes"] = hands.check_curl_axes(rig)
    report["prebend"] = prebend(rig)
    report["heights"] = {name: round(rig.data.bones[name].head_local.z, 3) for name in
                         ("hips", "chest", "neck", "head", "eye.L", "hand.L", "hand.R", "upper_arm.R", "forearm.R")
                         if name in rig.data.bones}
    report["arm_lengths"] = {name: round(rig.data.bones[name].length, 3) for name in
                             ("upper_arm.R", "forearm.R", "hand.R") if name in rig.data.bones}
    clips.author(args.variant, rig)
    report["loops"] = loops(rig)
    report["motion"] = motion(rig)
    totals = {k: sum(w[k] for w in report["weights"].values()) for k in ("unweighted", "over_4", "sum_not_1")}
    report["weight_totals"] = totals
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"audit_{args.variant}.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print("AUDIT", args.variant, json.dumps({"tree": report["tree"]["ok"], "curl": report["curl_axes"],
                                            "prebend": report["prebend"], "heights": report["heights"],
                                            "bendy": len(report["bendy_bones"]),
                                            "inherit": len(report["inherit_scale_not_full"]),
                                            "constraints": len(report["constraints"]),
                                            "drivers": len(report["drivers"]),
                                            "preserve_volume": len(report["preserve_volume_on"]), **totals,
                                            "motion": report["motion"]}))


if __name__ == "__main__":
    main()
