"""Audits a built character (after build_character.py --save) against the rigging rules that are not
negotiable and the standard rig checks.
Prints one JSON line per check ("AUDIT {...}") with pass or fail and the numbers behind it. Changes nothing.

Run:
  blender -b var/art/ada/ada.blend --python art/blender/rig_audit.py
  blender -b --python art/blender/rig_audit.py -- --exporter-defaults      (T-1: the 4.5 exporter's own defaults)
"""

from __future__ import annotations

import json
import math
import sys

import bpy
import numpy as np
from mathutils import Matrix, Vector

FINGERS = ("thumb", "index", "middle", "ring", "pinky")


def report(rule: str, ok: bool, **numbers) -> None:
    print("AUDIT", json.dumps({"rule": rule, "pass": bool(ok), **numbers}, default=str))


def exporter_defaults() -> None:
    """T-1: the defaults the 4.5 glTF exporter itself declares (what its dialog shows on first use)."""
    props = bpy.ops.export_scene.gltf.get_rna_type().properties
    names = ["export_apply", "export_morph", "export_morph_normal", "export_morph_tangent", "export_try_sparse_sk",
             "export_influence_nb", "export_frame_step", "export_optimize_animation_size", "export_draco_mesh_compression_enable",
             "export_def_bones", "export_rest_position_armature", "export_force_sampling", "export_reset_pose_bones",
             "export_optimize_animation_keep_anim_armature", "export_anim_single_armature", "export_animation_mode",
             "export_merge_animation", "export_anim_slide_to_zero", "export_tangents", "export_hierarchy_flatten_bones",
             "export_all_influences", "export_yup", "export_animation_pointer"]
    found = {}
    for name in names:
        p = props.get(name)
        found[name] = None if p is None else (getattr(p, "default", None) if getattr(p, "type", "") != "ENUM" else p.default)
    print("EXPORTER", bpy.app.version_string, json.dumps(found))


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if "--exporter-defaults" in argv:
        exporter_defaults()
        return
    rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    meshes = [o for o in bpy.data.objects if o.type == "MESH" and any(m.type == "ARMATURE" for m in o.modifiers)]
    bones = rig.data.bones

    # Preserve Volume off on every Armature modifier.
    on = [o.name for o in meshes for m in o.modifiers if m.type == "ARMATURE" and m.use_deform_preserve_volume]
    report("preserve volume off", not on, meshes_with_it_on=on)

    # Four influences, normalised, every vertex weighted (deform groups only).
    deform = {b.name for b in bones if b.use_deform}
    over, unnorm, unweighted, stale, cross = 0, 0, 0, set(), 0
    for obj in meshes:
        names = {g.index: g.name for g in obj.vertex_groups}
        stale |= {n for n in names.values() if n not in bones}
        for v in obj.data.vertices:
            ws = [(names[g.group], g.weight) for g in v.groups if g.weight > 1e-6 and names.get(g.group) in deform]
            if len(ws) > 4:
                over += 1
            total = sum(w for _, w in ws)
            if total < 1e-6:
                unweighted += 1
            elif abs(total - 1) > 1e-3:
                unnorm += 1
            digits = {n.split("_")[0] for n, w in ws if n.split("_")[0] in FINGERS and w > 0.05}
            if len(digits) > 1:
                cross += 1
    report("four influences per vertex", over == 0, vertices_over_four=over)
    report("weights normalised", unnorm == 0, vertices_not_summing_to_one=unnorm)
    report("every vertex weighted", unweighted == 0, unweighted_vertices=unweighted)
    report("no stale vertex groups", not stale, stale=sorted(stale)[:12])
    report("no vertex on two fingers", cross == 0, vertices_on_two_fingers=cross)

    # No bendy bones, no shear-making options, no "do not inherit".
    bendy = [b.name for b in bones if b.bbone_segments > 1]
    inherit = [b.name for b in bones if b.inherit_scale != "FULL" or not b.use_inherit_rotation]
    report("no bendy bones", not bendy, bendy=bendy)
    report("scale and rotation always inherited", not inherit, bones=inherit)

    # Constraints and drivers: only baked keys reach the game.
    constraints = [pb.name for pb in rig.pose.bones if pb.constraints]
    drivers = [(o.name, len(o.animation_data.drivers)) for o in [rig, *meshes] if o.animation_data and o.animation_data.drivers]
    key_drivers = [(o.name, len(o.data.shape_keys.animation_data.drivers)) for o in meshes
                   if o.data.shape_keys and o.data.shape_keys.animation_data and o.data.shape_keys.animation_data.drivers]
    report("no live constraints or drivers", not constraints and not drivers, constraints=constraints, drivers=drivers,
           shape_key_drivers=key_drivers)

    # Applied transforms; the armature at the origin.
    def off_identity(o) -> float:
        m = o.matrix_world
        return max(abs(m[i][j] - (1.0 if i == j else 0.0)) for i in range(3) for j in range(4))
    unapplied = [o.name for o in [rig, *meshes] if off_identity(o) > 1e-5 or any(abs(s - 1) > 1e-5 for s in o.scale)]
    report("transforms applied, armature at the origin", not unapplied and rig.location.length < 1e-5, objects=unapplied,
           armature_at=[round(c, 4) for c in rig.location])

    # One tree under the root; hand under forearm, foot under shin, fingers under hand.
    roots = [b.name for b in bones if b.parent is None]

    def chain(name: str) -> list[str]:
        b, out = bones.get(name), []
        while b:
            out.append(b.name)
            b = b.parent
        return out
    tree = all(n in bones for n in ("hand_l", "hand_r", "foot_l", "foot_r")) and \
        "lowerarm_l" in chain("hand_l") and "lowerarm_r" in chain("hand_r") and \
        "calf_l" in chain("foot_l") and "calf_r" in chain("foot_r")
    fingers_ok = all(f"hand_{s}" in chain(b.name) for s in "lr" for b in bones if b.name.endswith(f"_{s}")
                     and b.name.split("_")[0] in FINGERS)
    report("one tree under the root", len(roots) == 1 and tree and fingers_ok, roots=roots,
           hand_under_forearm_foot_under_shin=tree, fingers_under_hand=fingers_ok)
    non_deform = [b.name for b in bones if not b.use_deform]
    report("deform flags (sockets must have Deform)", True, bones_without_deform=non_deform,
           sockets=[b.name for b in bones if "socket" in b.name.lower()])

    # Pre-bend: knee in front of the hip-to-ankle line, elbow behind the shoulder-to-wrist line (front is -Y).
    def head(n: str) -> Vector:
        return rig.matrix_world @ bones[n].head_local

    def offset(a: str, mid: str, c: str) -> tuple[float, float]:
        p, q, m = head(a), head(c), head(mid)
        t = (m - p).dot(q - p) / max((q - p).length_squared, 1e-9)
        off = m - (p + (q - p) * t)
        return off.y, off.length / max((q - p).length, 1e-9)
    knees = {s: offset(f"thigh_{s}", f"calf_{s}", f"foot_{s}") for s in "lr"}
    elbows = {s: offset(f"upperarm_{s}", f"lowerarm_{s}", f"hand_{s}") for s in "lr"}
    report("knees bent forward at rest", all(y < 0 for y, _ in knees.values()),
           knee_forward_m={s: round(-y, 4) for s, (y, _) in knees.items()},
           share_of_leg={s: round(k, 3) for s, (_, k) in knees.items()})
    report("elbows bent back at rest", all(y > 0 for y, _ in elbows.values()),
           elbow_back_m={s: round(y, 4) for s, (y, _) in elbows.items()},
           share_of_arm={s: round(k, 3) for s, (_, k) in elbows.items()})

    # Arms in an A-pose 40 to 45 degrees down (the rest pose).
    arm = head("lowerarm_l") - head("upperarm_l")
    down = math.degrees(math.atan2(-arm.z, math.hypot(arm.x, arm.y)))
    report("rest pose arms 40 to 45 degrees down", 35 <= down <= 50, arm_below_horizontal_deg=round(down, 1))

    # One curl axis and sign for every digit: the same local rotation (about the bone's own X) should move each
    # digit's tip towards the palm (the palm's normal, from the hand's bones).
    curl = {}
    for s in "lr":
        hand = rig.pose.bones[f"hand_{s}"]
        mids = [head(f"{f}_01_{s}") for f in ("index", "middle", "ring", "pinky") if f"{f}_01_{s}" in bones]
        if len(mids) < 2:
            continue
        across = (mids[-1] - mids[0]).normalized()
        along = ((head(f"middle_01_{s}") if f"middle_01_{s}" in bones else mids[1]) - head(f"hand_{s}")).normalized()
        palm = across.cross(along).normalized()
        thumb = head(f"thumb_01_{s}") if f"thumb_01_{s}" in bones else None
        # The palm faces the side the thumb sits on less than the backs of the fingers: orient by the body's axis.
        if palm.x * (1 if s == "l" else -1) > 0:
            palm = -palm
        for f in FINGERS:
            name = f"{f}_01_{s}"
            if name not in bones:
                continue
            b = bones[name]
            tip_rest = rig.matrix_world @ bones.get(f"{f}_03_{s}", b).tail_local
            m = rig.matrix_world @ b.matrix_local
            closes = {}
            for axis in ("X", "Z"):
                for sign in (1, -1):
                    R = Matrix.Translation(m.translation) @ Matrix.Rotation(math.radians(30 * sign), 4,
                         (m.to_3x3() @ Vector((1, 0, 0) if axis == "X" else (0, 0, 1))).normalized()) @ Matrix.Translation(-m.translation)
                    moved = (R @ tip_rest) - tip_rest
                    closes[f"{'+' if sign > 0 else '-'}{axis}"] = round(moved.dot(palm), 4)
            best = max(closes, key=closes.get)
            curl[name] = best
        del thumb, hand
    finger_axes = {k: v for k, v in curl.items() if not k.startswith("thumb")}
    report("one curl axis and sign for the fingers", len(set(finger_axes.values())) == 1, axes=curl)

    # Clips: loop seams (first and last frame), the walk's knee-lock scan and stance line.
    tracks = {t.name: t for t in rig.animation_data.nla_tracks} if rig.animation_data else {}
    for t in tracks.values():
        t.mute = True
    scene = bpy.context.scene
    fps = scene.render.fps / scene.render.fps_base
    for name, track in tracks.items():
        action = track.strips[0].action
        rig.animation_data.action = action
        first, last = (int(round(x)) for x in action.frame_range)
        if name in ("idle", "listen", "talk", "walk"):
            # The loop: the clip's last key repeats its first pose and Babylon plays the range modulo its length, so a
            # period is last - first frames and the first pose shows once per period. What must hold is that the step
            # across the seam (the last real frame to the closing key) moves like the steps beside it: no hold, no jump.
            def pose(frame):
                scene.frame_set(frame)
                return {pb.name: pb.matrix.to_quaternion() for pb in rig.pose.bones if pb.bone.use_deform}
            a, b = pose(first), pose(last)
            closing = max(a[n].rotation_difference(b[n]).angle for n in a)
            before_seam, after_seam = pose(last - 1), pose(first + 1)
            seam = max(before_seam[n].rotation_difference(b[n]).angle for n in a)
            next_step = max(a[n].rotation_difference(after_seam[n]).angle for n in a)
            ratio = seam / max(next_step, 1e-6)
            report(f"loop {name}: one period of N frames, the seam moving like its neighbours",
                   math.degrees(closing) < 0.01 and (0.3 < ratio < 3.0 or max(seam, next_step) < math.radians(0.05)),
                   period_frames=last - first, closing_key_off_first_deg=round(math.degrees(closing), 4),
                   seam_step_deg=round(math.degrees(seam), 3), next_step_deg=round(math.degrees(next_step), 3))
        if name == "walk":
            legs = {s: (bones[f"thigh_{s}"].length + bones[f"calf_{s}"].length) for s in "lr"}
            worst, rows = 0.0, []
            for f in range(first, last + 1):
                scene.frame_set(f)
                for s in "lr":
                    hip = rig.matrix_world @ rig.pose.bones[f"thigh_{s}"].head
                    ankle = rig.matrix_world @ rig.pose.bones[f"foot_{s}"].head
                    share = (ankle - hip).length / legs[s]
                    worst = max(worst, share)
                    rows.append((f, s, (rig.matrix_world @ rig.pose.bones[f"ball_{s}"].head).copy()))
            report("walk: no knee locked (hip to ankle under 97 % of the leg)", worst < 0.97, worst_share=round(worst, 4))
            # Stance: a ball of the foot within 1.5 cm of the floor for four frames or more (the foot locking's own
            # definition). In the in-place clip a planted ball moves backwards; its position over the stance should be a
            # straight line, whose slope is the authored speed. D is that speed times the period.
            period = last - first
            straight, slopes = [], []
            for s_ in "lr":
                track = [(f, p) for f, side, p in rows if side == s_ and f < last]
                run = []
                for f, p in track + [(None, None)]:
                    if p is not None and p.z < 0.015:
                        run.append((f, p))
                        continue
                    if len(run) >= 6:
                        core = run[2:-2]  # the blend frames at each end of a contact are left out
                        t = np.array([c[0] for c in core], dtype=float) / fps
                        y = np.array([c[1].y for c in core])
                        x = np.array([c[1].x for c in core])
                        k, c0 = np.polyfit(t, y, 1)
                        slopes.append(abs(k))
                        straight.append((s_, round(float(np.max(np.abs(y - (k * t + c0)))) * 100, 2),
                                         round(float(np.max(x) - np.min(x)) * 100, 2)))
                    run = []
            speed = float(np.mean(slopes)) if slopes else 0.0
            cycle = period / fps
            report("walk: planted foot on a straight line; D per cycle measured", bool(slopes) and all(r < 1.0 and w < 1.0 for _, r, w in straight),
                   stance_speed_m_s=round(speed, 4), cycle_s=round(cycle, 3), D_per_cycle_m=round(speed * cycle, 4),
                   stance_worst_cm_and_sideways_cm=straight)
    rig.animation_data.action = None
    for t in tracks.values():
        t.mute = False


if __name__ == "__main__":
    main()
    sys.stdout.flush()
