"""Retargets CMU motion capture (Poser-friendly BVH conversion) onto an MPFB "game_engine" rig.

Method: world-space rotation transfer with rest alignment. Each limb bone is first turned so it points where the
source bone points in the source's rest pose (T-pose vs MPFB's A-pose), giving a fixed per-bone offset; the pelvis,
spine, neck and head keep their own rest shape and take the source's rotation away from its rest (see UPRIGHT). Every frame,
the target bone takes the source bone's world rotation times that offset, so the target ends up pointing where the
source points, whatever the two rest poses were. Basis rotations are then solved parent-first. The hips translate by
the source hip motion scaled to the target's leg length.

Root motion is then cleaned up in world space (the pelvis bone is tilted about 20 degrees, so its own axes mix
forward travel into height):
- heading: the capture subject's facing is turned to the rig's rest facing, either by one constant angle ("mean",
  for walking and talking) or by a smoothed per-frame angle ("lock", for idles and turns, where the game turns the
  character and the clip only supplies the stepping);
- horizontal: walking keeps only its sway around the straight path, turns and reaches stay over one spot, the rest
  is centred on the rig's rest position;
- vertical: every frame the lower foot is put on the floor (ball joint at its rest height), so nothing sinks into the
  floor or floats above it.
"""

from __future__ import annotations

from pathlib import Path

import json
import math

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

POSER_TO_GAME_ENGINE = {
    "pelvis": "hip", "spine_01": "abdomen", "spine_03": "chest", "neck_01": "neck", "head": "head",
    "clavicle_l": "lCollar", "upperarm_l": "lShldr", "lowerarm_l": "lForeArm", "hand_l": "lHand",
    "clavicle_r": "rCollar", "upperarm_r": "rShldr", "lowerarm_r": "rForeArm", "hand_r": "rHand",
    "thigh_l": "lThigh", "calf_l": "lShin", "foot_l": "lFoot",
    "thigh_r": "rThigh", "calf_r": "rShin", "foot_r": "rFoot",
}
# The upright chain keeps the target's own rest shape: each bone takes the source bone's rotation away from the
# source's rest pose (a world-space delta) on top of its own rest. Direction alignment would be wrong here: the BVH
# importer points the root "hip" bone at the average of its children (abdomen and both thighs), not up the spine, and
# aligning the pelvis to it tipped the whole upper body about 110 degrees forward at the hip joint (the stoop).
UPRIGHT = {"pelvis", "spine_01", "spine_03", "neck_01", "head"}
# The capture's T-pose rest is a straight spine, but a person standing naturally has a curve (head forward of the neck,
# chest forward of the lumbar spine). The butler's rest pose already has his own natural curve, so the capture's
# curve is measured once from a quiet standing stretch and taken out: a capture standing naturally then gives the
# butler standing naturally, instead of both curves stacked (the forward head and raised chin seen in review).
CURVED = ("spine_01", "spine_03", "neck_01", "head")


def natural_curve(path: Path, f0: int, f1: int) -> dict:
    """For each spine/neck/head bone: its average rotation away from the T-pose while standing naturally, measured in
    the capture's pelvis frame (so it applies whichever way the actor faces)."""
    source = _import_bvh(path)
    Sw = source.matrix_world
    scene = bpy.context.scene
    hip_rest = (Sw @ source.data.bones["hip"].matrix_local).to_3x3().normalized()
    sums = {tb: None for tb in CURVED}
    count = 0
    for frame in range(f0, f1 + 1, 2):
        scene.frame_set(frame)
        hip = (Sw @ source.pose.bones["hip"].matrix).to_3x3().normalized()
        for tb in CURVED:
            sb = POSER_TO_GAME_ENGINE[tb]
            rel = hip.inverted() @ (Sw @ source.pose.bones[sb].matrix).to_3x3().normalized()
            rest_rel = hip_rest.inverted() @ (Sw @ source.data.bones[sb].matrix_local).to_3x3().normalized()
            q = (rel @ rest_rel.inverted()).to_quaternion()
            if sums[tb] is None:
                sums[tb] = Vector((q.w, q.x, q.y, q.z))
            else:
                if Vector((q.w, q.x, q.y, q.z)).dot(sums[tb]) < 0:
                    q.negate()
                sums[tb] += Vector((q.w, q.x, q.y, q.z))
        count += 1
    action = source.animation_data.action
    bpy.data.objects.remove(source, do_unlink=True)
    if action and action.users == 0:
        bpy.data.actions.remove(action)
    # Normalise as a quaternion: mathutils Vector.normalized() leaves the 4th component of a 4D vector untouched.
    return {tb: Quaternion(tuple(v)).normalized().to_matrix() for tb, v in sums.items()}
# A relaxed hand (the captures have no fingers): each joint curls a little, more towards the little finger, the end
# joints least, so the fingers rest in a soft arc rather than a claw. Radians about the bone's local X.
FINGER_CURL = {"thumb_01": 0.1, "thumb_02": 0.12, "thumb_03": 0.1}
for finger, base in (("index", 0.15), ("middle", 0.22), ("ring", 0.3), ("pinky", 0.38)):
    FINGER_CURL.update({f"{finger}_01": base, f"{finger}_02": base + 0.18, f"{finger}_03": base * 0.6 + 0.05})


def _depth(bone) -> int:
    return len(bone.parent_recursive)


def _import_bvh(path: Path):
    before = set(bpy.data.objects)
    bpy.ops.import_anim.bvh(filepath=str(path), global_scale=1.0, frame_start=1, use_fps_scale=False,
                            update_scene_fps=False, update_scene_duration=False, rotate_mode="NATIVE",
                            axis_forward="-Z", axis_up="Y")
    return next(o for o in bpy.data.objects if o not in before)


def _sample(source, target, f0: int, f1: int, natural: dict | None = None):
    """Target basis rotations (and pelvis location) for frames f0..f1, as arrays."""
    scene = bpy.context.scene
    Sw, Tw = source.matrix_world, target.matrix_world
    mapping = {tb: sb for tb, sb in POSER_TO_GAME_ENGINE.items() if sb in source.data.bones and tb in target.data.bones}
    offsets = {}
    for tb, sb in mapping.items():
        s_rest = (Sw @ source.data.bones[sb].matrix_local).to_3x3().normalized()
        t_rest = (Tw @ target.data.bones[tb].matrix_local).to_3x3().normalized()
        if tb in UPRIGHT:
            offsets[tb] = s_rest.inverted() @ t_rest
        else:
            # Limbs: first turn the target bone to point where the source bone points at rest (A-pose to T-pose).
            align = Vector(t_rest.col[1]).rotation_difference(Vector(s_rest.col[1])).to_matrix()
            offsets[tb] = s_rest.inverted() @ (align @ t_rest)
    # The BVH hip rests at the origin; its height and place in the capture room live in the animation. Measure from
    # the first sampled frame (standing) and convert units by hip height.
    scene.frame_set(f0)
    s_hip_ref = (Sw @ source.pose.bones["hip"].matrix).translation.copy()
    ground = min((Sw @ source.pose.bones[b].matrix).translation.z for b in ("lFoot", "rFoot"))
    t_pelvis_rest = (Tw @ target.data.bones["pelvis"].matrix_local).translation.copy()
    scale = t_pelvis_rest.z / max(1e-6, s_hip_ref.z - ground)
    s_hip_rest = s_hip_ref
    bones = sorted(target.data.bones, key=_depth)
    rest_local = {b.name: (b.parent.matrix_local.inverted() @ b.matrix_local) if b.parent else b.matrix_local.copy()
                  for b in bones}
    frames = list(range(f0, f1 + 1))
    rotations = {b.name: np.zeros((len(frames), 4)) for b in bones}
    pelvis_loc = np.zeros((len(frames), 3))
    hip_world = np.zeros((len(frames), 3))
    lfoot_z = np.zeros(len(frames))
    root = {"loc": np.zeros((len(frames), 3)), "rot": np.zeros((len(frames), 4)), "balls": np.zeros((len(frames), 2)),
            "facing": np.zeros(len(frames)), "reference": None, "pose": np.zeros((len(frames), 12))}
    for i, frame in enumerate(frames):
        scene.frame_set(frame)
        world: dict[str, Matrix] = {}
        for bone in bones:
            name = bone.name
            reference = (world[bone.parent.name] if bone.parent else Tw) @ rest_local[name]
            if name in mapping:
                s_world = Sw @ source.pose.bones[mapping[name]].matrix
                s_rot = s_world.to_3x3().normalized()
                if natural and name in natural:
                    hip = (Sw @ source.pose.bones["hip"].matrix).to_3x3().normalized()
                    s_rot = hip @ natural[name].inverted() @ hip.inverted() @ s_rot
                rot = (s_rot @ offsets[name]).to_quaternion()
                if name == "pelvis":
                    delta = (s_world.translation - s_hip_rest) * scale
                    loc = t_pelvis_rest + delta
                    hip_world[i] = s_world.translation
                else:
                    loc = reference.translation
                current = Matrix.LocRotScale(loc, rot, reference.to_scale())
            else:
                current = reference.copy()
                short = name.rsplit("_", 1)[0]
                if short in FINGER_CURL:
                    current = reference @ Matrix.Rotation(FINGER_CURL[short], 4, "X")
            world[name] = current
            if name == "pelvis":
                root["reference"] = reference.copy()
                root["loc"][i] = current.translation
                q = current.to_quaternion()
                root["rot"][i] = (q.w, q.x, q.y, q.z)
            basis = reference.inverted() @ current
            q = basis.to_quaternion()
            rotations[name][i] = (q.w, q.x, q.y, q.z)
            if name == "pelvis":
                pelvis_loc[i] = basis.translation
        lfoot_z[i] = (Sw @ source.pose.bones["lFoot"].matrix).translation.z
        root["balls"][i] = (world["ball_l"].translation.z, world["ball_r"].translation.z)
        # Feet and hands relative to the pelvis: what has to match where a loop joins its end to its start.
        hips = world["pelvis"].translation
        root["pose"][i] = np.concatenate([np.array(world[n].translation - hips) for n in ("ball_l", "ball_r", "hand_l", "hand_r")])
        root["facing"][i] = _facing(world["thigh_l"].translation, world["thigh_r"].translation)
    return frames, rotations, pelvis_loc, hip_world, lfoot_z, root


def _facing(left: Vector, right: Vector) -> float:
    """Heading of a body from its hip joints, in radians (0 = facing world +Y, positive towards +X)."""
    forward = Vector((0, 0, 1)).cross(right - left)
    return float(np.arctan2(forward.x, forward.y))


def _smooth(values: np.ndarray, window: int) -> np.ndarray:
    if window <= 1:
        return values
    pad = window // 2
    padded = np.pad(values, (pad, window - 1 - pad), mode="edge")
    return np.convolve(padded, np.ones(window) / window, mode="valid")


def _gaussian(sigma: float) -> tuple[np.ndarray, int]:
    reach = max(1, int(math.ceil(3 * sigma)))
    x = np.arange(-reach, reach + 1)
    kernel = np.exp(-(x ** 2) / (2 * sigma * sigma))
    return kernel / kernel.sum(), reach


def _lowpass(rows: np.ndarray, sigma: float, loop: bool, flip: float = 1.0) -> np.ndarray:
    """Zero-phase Gaussian low-pass in time, column by column. A loop is padded with itself (its other end, times
    `flip` for a quaternion whose sign changed round the loop); a one-shot clip with an odd reflection, which keeps its
    first and last values and their trend."""
    if sigma <= 0 or len(rows) < 3:
        return rows
    kernel, reach = _gaussian(sigma)
    two_d = rows.reshape(len(rows), -1)
    if loop and len(rows) > reach:
        padded = np.concatenate([flip * two_d[-reach:], two_d, flip * two_d[:reach]])
    else:
        padded = np.pad(two_d, ((reach, reach), (0, 0)), mode="reflect", reflect_type="odd")
    out = np.stack([np.convolve(padded[:, c], kernel, mode="valid") for c in range(two_d.shape[1])], axis=1)
    return out.reshape(rows.shape)


def _lowpass_quaternions(rows: np.ndarray, sigma: float, loop: bool) -> np.ndarray:
    """The same low-pass for rotations (w, x, y, z rows): made sign-continuous first, renormalised after."""
    q = rows.copy()
    for i in range(1, len(q)):
        if np.dot(q[i], q[i - 1]) < 0:
            q[i] = -q[i]
    flip = -1.0 if loop and np.dot(q[-1], q[0]) < 0 else 1.0
    out = _lowpass(q, sigma, loop, flip)
    return out / np.linalg.norm(out, axis=1, keepdims=True)


def _smooth_clip(clip: dict, rotations: dict, pelvis_loc: np.ndarray, root: dict, loop: bool):
    """Capture tremor out, motion kept: the CMU stand-and-talk take (18_08) jitters at its own frame rate (the step
    between frames changes by more than the step itself and reverses at about half the frames); left in, the clips
    zig-zag at every key. `smooth` in the clip spec is one pass or a list of passes: {"sigma": frames, "bones": [...]
    (default all), "root": true (pelvis position and rotation, ground contact, heading) | "rotation" | false}."""
    passes = clip.get("smooth")
    if not passes:
        return rotations, pelvis_loc, root
    rotations = dict(rotations)
    for spec in passes if isinstance(passes, list) else [passes]:
        sigma = float(spec["sigma"])
        for name in spec.get("bones") or list(rotations):
            rotations[name] = _lowpass_quaternions(rotations[name], sigma, loop)
        mode = spec.get("root", True)
        if mode:
            # The pelvis's final rotation comes from root["rot"] (world), its position from root["loc"].
            root = {**root, "rot": _lowpass_quaternions(root["rot"].copy(), sigma, loop)}
        if mode is True:
            pelvis_loc = _lowpass(pelvis_loc, sigma, loop)
            root = {**root, "loc": _lowpass(root["loc"], sigma, loop), "balls": _lowpass(root["balls"], sigma, loop),
                    "facing": _lowpass(np.unwrap(root["facing"]), sigma, loop)}
    return rotations, pelvis_loc, root


# Each clip's mean pose per bone, after smoothing and before any calming (so a later clip can be calmed about an
# earlier one's pose: the talk gestures are scaled towards the idle's hanging arms, not towards their own mean).
_MEANS: dict[str, dict[str, Quaternion]] = {}


def _mean(q: np.ndarray) -> Quaternion:
    q = q.copy()
    for i in range(1, len(q)):
        if np.dot(q[i], q[i - 1]) < 0:
            q[i] = -q[i]
    return Quaternion(q.mean(axis=0)).normalized()


def _calm(clip: dict, rotations: dict) -> dict:
    """Scales chosen bones' movement about their mean pose (a formal butler stands more still than the actor did).
    Only bones above the pelvis: the feet are not locked in a standing clip, so scaling the legs would slide them.
    `calm` in the clip spec: {"scale": 0.5, "bones": [...]}, or a list of them; with "about": "<clip>" the movement
    is scaled towards that clip's mean pose instead of this clip's own."""
    _MEANS[clip["name"]] = {name: _mean(q) for name, q in rotations.items()}
    spec = clip.get("calm")
    if not spec:
        return rotations
    rotations = dict(rotations)
    for one in spec if isinstance(spec, list) else [spec]:
        for name in one["bones"]:
            q = rotations[name].copy()
            for i in range(1, len(q)):
                if np.dot(q[i], q[i - 1]) < 0:
                    q[i] = -q[i]
            mean = _MEANS[one["about"]][name] if one.get("about") else _mean(q)
            mean_inv = mean.inverted()
            out = np.zeros_like(q)
            for i, row in enumerate(q):
                deviation = mean_inv @ Quaternion(row)
                out[i] = tuple((mean @ Quaternion().slerp(deviation, float(one["scale"]))).normalized())
            rotations[name] = out
    return rotations


def _arms(target, clip: dict, rotations: dict) -> dict:
    """Standing clips: the actor held his arms out from his body, like a rest pose, and a butler stands with his hands
    hanging close to his sides. A constant correction on every frame (`arms` in the clip spec): the upper arms turn in
    about the body's forward axis, the elbows bend a little forward, and the forearm and hand turn the palms to the
    thighs. Measured in the live window on the built model: turned in 12 degrees with an 8 degree bend, the wrists
    come to 5 to 9 cm from the coat and trousers in the idle, and no hand point enters the cloth."""
    spec = clip.get("arms")
    if not spec:
        return rotations
    rotations = dict(rotations)
    to_armature = target.matrix_world.to_3x3().inverted()

    def turn(bone: str, axis: tuple, degrees: float) -> Quaternion:
        # A turn about a world axis at the rest pose, as a rotation in the bone's own (local) space.
        rest = target.data.bones[bone].matrix_local.to_quaternion()
        world = Quaternion((to_armature @ Vector(axis)).normalized(), math.radians(degrees))
        return rest.inverted() @ world @ rest

    for side, sign in (("l", 1), ("r", -1)):  # the left arm is on +X; he faces -Y
        half_twist = Quaternion((0, 1, 0), math.radians(spec["twist"] * sign / 2))  # about the bone's own length
        pre = {f"upperarm_{side}": turn(f"upperarm_{side}", (0, 1, 0), spec["turn_in"] * sign),
               f"lowerarm_{side}": turn(f"lowerarm_{side}", (1, 0, 0), -spec["bend"])}
        post = {f"lowerarm_{side}": half_twist, f"hand_{side}": half_twist}
        for name in set(pre) | set(post):
            out = np.zeros_like(rotations[name])
            for i, row in enumerate(rotations[name]):
                out[i] = tuple((pre.get(name, Quaternion()) @ Quaternion(row) @ post.get(name, Quaternion())).normalized())
            rotations[name] = out
    return rotations


def _clasp(target, clip: dict, rotations: dict) -> dict:
    """Hands clasped in front, at the apron (`clasp` in the clip spec): the housemaid's rest pose. Measured, not guessed:
    on the clip's mean pose (after `calm`, which keeps the arms nearly still) each arm is solved as a two-bone chain so
    the wrist reaches a point just in front of the clothes, `height` above the pelvis and `gap` from the other wrist,
    with the elbow towards `pole` (out to her side, x mirrored for the right arm; +Y behind her; Z up); the clothes'
    front is measured on the built model at that height. The upper and lower
    arm's change from the mean pose then applies to every frame (as `_arms` does), and the forearms and hands turn the
    palms in (`twist`)."""
    spec = clip.get("clasp")
    if not spec:
        return rotations
    pose = target.pose
    for pb in pose.bones:
        pb.rotation_mode = "QUATERNION"
        pb.location = (0, 0, 0)
    mean = {name: _mean(np.array(rows)) for name, rows in rotations.items()}
    for name, q in mean.items():
        pose.bones[name].rotation_quaternion = q
    bpy.context.view_layer.update()

    rest_pelvis = target.data.bones["pelvis"].matrix_local
    posed_pelvis = pose.bones["pelvis"].matrix.copy()
    z = (target.matrix_world @ rest_pelvis.translation).z + spec["height"]
    cloth = [o for o in bpy.data.objects if o.type == "MESH" and "suit" in o.name.lower()]
    front = min((o.matrix_world @ v.co).y for o in cloth for v in o.data.vertices
                if abs((o.matrix_world @ v.co).x) < 0.06 and abs((o.matrix_world @ v.co).z - z) < 0.03)
    to_rig = target.matrix_world.inverted()
    pre, solved = {}, {}
    for side, sign in (("l", 1), ("r", -1)):
        upper, lower = pose.bones[f"upperarm_{side}"], pose.bones[f"lowerarm_{side}"]
        goal = posed_pelvis @ rest_pelvis.inverted() @ (to_rig @ Vector((sign * spec["gap"] / 2, front - spec["clearance"], z)))
        shoulder = upper.head.copy()
        a, b = upper.bone.length, lower.bone.length
        reach = goal - shoulder
        d = min(reach.length, (a + b) * 0.999)
        u = reach.normalized()
        # The elbow points out to the side and back (+Y is behind her), in the plane of shoulder, wrist and that pole.
        px, py, pz = spec.get("pole", (1.0, 0.7, -0.2))
        # The pole is on her body (her side, behind, up), so it turns with the clip's pose as the goal does: left in the
        # rig's frame it pointed the elbows in and forward whenever the clip faced elsewhere than the rest pose.
        pole = (posed_pelvis @ rest_pelvis.inverted()).to_3x3() @ to_rig.to_3x3() @ Vector((sign * px, py, pz))
        v = (pole - u * pole.dot(u)).normalized()
        alpha = math.acos(max(-1.0, min(1.0, (a * a + d * d - b * b) / (2 * a * d))))
        elbow = shoulder + (u * math.cos(alpha) + v * math.sin(alpha)) * a
        before = {upper.name: upper.rotation_quaternion.copy(), lower.name: lower.rotation_quaternion.copy()}
        for bone, start, end in ((upper, shoulder, elbow), (lower, None, None)):
            if bone is lower:
                bpy.context.view_layer.update()
                start, end = lower.head.copy(), shoulder + u * d
            now = (bone.tail - bone.head).normalized()
            turn = now.rotation_difference((end - start).normalized())
            bone.matrix = Matrix.Translation(start) @ turn.to_matrix().to_4x4() @ Matrix.Translation(-bone.head) @ bone.matrix
            bpy.context.view_layer.update()
        for bone in (upper, lower):
            pre[bone.name] = (bone.rotation_quaternion @ before[bone.name].inverted()).normalized()
        solved[side] = {"wrist_miss_cm": round((lower.tail - goal).length * 100, 2),
                        "elbow_bend_deg": round(math.degrees((upper.tail - upper.head).angle(lower.tail - lower.head)), 1),
                        # where the elbow is on her body: back in the rest frame (the clip's pose may face elsewhere)
                        "elbow_xyz": [round(c, 3) for c in (target.matrix_world @ (rest_pelvis @ posed_pelvis.inverted() @ lower.head))]}
    gap = (pose.bones["hand_l"].head - pose.bones["hand_r"].head).length
    print("CLASP", clip["name"], json.dumps({**solved, "wrists_apart_cm": round(gap * 100, 1), "front_y": round(front, 3),
                                            "z": round(z, 3)}))
    for pb in pose.bones:
        pb.rotation_quaternion = (1, 0, 0, 0)
    bpy.context.view_layer.update()

    rotations = dict(rotations)
    for side, sign in (("l", 1), ("r", -1)):
        half_twist = Quaternion((0, 1, 0), math.radians(spec["twist"] * sign / 2))
        post = {f"lowerarm_{side}": half_twist, f"hand_{side}": half_twist}
        for name in (f"upperarm_{side}", f"lowerarm_{side}", f"hand_{side}"):
            out = np.zeros_like(rotations[name])
            for i, row in enumerate(rotations[name]):
                # The solved change, in the bone's own space, after its own captured motion (calm keeps that small).
                out[i] = tuple((Quaternion(row) @ (mean[name].inverted() @ pre.get(name, Quaternion()) @ mean[name])
                                @ post.get(name, Quaternion())).normalized())
            rotations[name] = out
    return rotations


def _hands(target, clip: dict, rotations: dict) -> dict:
    """A hand pose baked into the clip by script ("hands" in the clip spec), not the rest shape's flat hand: each
    digit's three joints turned about the digit's own +X (one curl axis for every digit, build_character's
    align_thumb_roll), `curl` degrees for the fingers' three joints and `thumb` for the thumb's, on top of whatever the
    capture gave (the captured fingers are ignored, so that is the rest pose). The same on every frame."""
    spec = clip.get("hands")
    if not spec:
        return rotations
    rotations = dict(rotations)
    count = len(next(iter(rotations.values())))
    for side in "lr":
        for digit in ("thumb", "index", "middle", "ring", "pinky"):
            angles = spec["thumb"] if digit == "thumb" else spec["curl"]
            for k, degrees in enumerate(angles, start=1):
                name = f"{digit}_0{k}_{side}"
                if name not in target.pose.bones:
                    continue
                turn = Quaternion((1, 0, 0), math.radians(degrees))
                rows = rotations.get(name)
                if rows is None:
                    rows = np.tile(np.array([1.0, 0.0, 0.0, 0.0]), (count, 1))
                rotations[name] = np.array([tuple((Quaternion(r) @ turn).normalized()) for r in rows])
    return rotations


def _clean_root(target, clip: dict, rotations: dict, root: dict) -> tuple[np.ndarray, dict]:
    """World-space heading, horizontal and ground clean-up of the pelvis; returns its basis location and rotation."""
    Tw = target.matrix_world
    bones = target.data.bones
    rest_facing = _facing((Tw @ bones["thigh_l"].matrix_local).translation, (Tw @ bones["thigh_r"].matrix_local).translation)
    rest_pelvis = (Tw @ bones["pelvis"].matrix_local).translation
    ball_rest = min((Tw @ bones[b].matrix_local).translation.z for b in ("ball_l", "ball_r"))
    loc, rot, balls = root["loc"].copy(), root["rot"].copy(), root["balls"]
    count = len(loc)

    heading = np.unwrap(root["facing"]) - rest_facing
    if clip.get("heading", "mean") == "lock":
        turn = _smooth(heading, int(clip.get("heading_window", 31)))
    else:
        turn = np.full(count, np.arctan2(np.sin(heading).mean(), np.cos(heading).mean()))
    pivot = loc[:, :2].mean(axis=0)
    for i in range(count):
        spin = Matrix.Rotation(float(turn[i]), 3, "Z")  # turning by +turn takes the heading back by turn
        rot[i] = tuple((spin.to_quaternion() @ Quaternion(rot[i])).normalized())
        xy = spin @ Vector((loc[i, 0] - pivot[0], loc[i, 1] - pivot[1], 0))
        loc[i, 0], loc[i, 1] = pivot[0] + xy.x, pivot[1] + xy.y

    mode = clip.get("in_place")
    if mode and mode != "pin":
        # The travel the in-place clip stands for: the game moves the character at this speed, along `forward`.
        travel = Vector((loc[-1, 0] - loc[0, 0], loc[-1, 1] - loc[0, 1], 0))
        root["speed"] = travel.length / max(1, count - 1) * 30
        root["forward"] = Vector((math.sin(rest_facing), math.cos(rest_facing), 0))
    for axis in (0, 1):
        if mode == "pin":
            loc[:, axis] = rest_pelvis[axis]
        elif mode:
            loc[:, axis] = rest_pelvis[axis] + loc[:, axis] - np.linspace(loc[0, axis], loc[-1, axis], count)
        else:
            loc[:, axis] = rest_pelvis[axis] + loc[:, axis] - loc[:, axis].mean()
    loc[:, 2] += _smooth(ball_rest - balls.min(axis=1), 5)

    reference_inv = root["reference"].inverted()
    scale = root["reference"].to_scale()
    basis_loc = np.zeros((count, 3))
    rotations = dict(rotations)
    pelvis_rows = np.zeros((count, 4))
    for i in range(count):
        basis = reference_inv @ Matrix.LocRotScale(Vector(loc[i]), Quaternion(rot[i]), scale)
        basis_loc[i] = basis.translation
        q = basis.to_quaternion()
        pelvis_rows[i] = (q.w, q.x, q.y, q.z)
    rotations["pelvis"] = pelvis_rows
    return basis_loc, rotations


def _slerp_rows(a: np.ndarray, b: np.ndarray, t: float) -> np.ndarray:
    return np.array([tuple(Quaternion(x).slerp(Quaternion(y), t)) for x, y in zip(a, b)])


def _write_action(target, name: str, rotations: dict, pelvis_loc: np.ndarray):
    action = bpy.data.actions.new(name)
    action.use_fake_user = True
    target.animation_data_create()
    target.animation_data.action = action
    count = len(pelvis_loc)
    frames = np.arange(1, count + 1, dtype=np.float32)
    for bone, rows in rotations.items():
        target.pose.bones[bone].rotation_mode = "QUATERNION"
        for index in range(4):
            target.pose.bones[bone].keyframe_insert("rotation_quaternion", index=index, frame=1)
    target.pose.bones["pelvis"].keyframe_insert("location", frame=1)
    curves = {(fc.data_path, fc.array_index): fc for fc in _fcurves(action)}
    for bone, rows in rotations.items():
        for index in range(4):
            _fill(curves[(f'pose.bones["{bone}"].rotation_quaternion', index)], frames, rows[:, index])
    for index in range(3):
        _fill(curves[('pose.bones["pelvis"].location', index)], frames, pelvis_loc[:, index])
    target.animation_data.action = None
    track = target.animation_data.nla_tracks.new()
    track.name = name
    track.strips.new(name, 1, action)
    return action


def lock_feet(target, action, speed: float, forward: Vector, cfg: dict | None = None) -> dict:
    """
    Foot locking for an in-place walk that the game moves at `speed` along `forward`. In that moving frame each planted
    ball of the foot should stay put; retargeted legs on other proportions drift a few centimetres instead. For every
    contact (ball within 1.5 cm of the floor) the ball is pinned where the contact began, and two-bone IK on the leg
    (thigh and calf, the knee kept forward by a pole) moves the ankle by the same correction, with a three-frame blend in
    and out. The result is baked back into the clip. Returns the worst slide before and after, in centimetres.

    With `cfg` ("lock_feet": {"crouch": metres, "straightest": share}) the pelvis is also lowered by `crouch` through the
    whole clip and both legs are solved on every frame so the feet stay where they were, the hip-to-ankle distance
    kept under `straightest` of the leg: no knee locked straight in any frame (the rule; the
    capture straightened them to 99.6 percent).
    """
    cfg = cfg if isinstance(cfg, dict) else {}
    crouch = float(cfg.get("crouch", 0.0))
    straightest = float(cfg.get("straightest", 0.985))
    capped = "straightest" in cfg
    scene = bpy.context.scene
    tracks = list(target.animation_data.nla_tracks)
    muted = [t.mute for t in tracks]
    for t in tracks:
        t.mute = True
    target.animation_data.action = action
    if getattr(action, "slots", None):
        target.animation_data.action_slot = action.slots[0]
    W = target.matrix_world
    count = int(action.frame_range[1])
    step = speed / 30

    def sample():
        out = {"ball_l": [], "ball_r": [], "foot_l": [], "foot_r": [], "calf_l": [], "calf_r": [], "thigh_l": [], "thigh_r": []}
        for frame in range(1, count + 1):
            scene.frame_set(frame)
            for name in out:
                out[name].append((W @ target.pose.bones[name].head).copy())
        return out

    def slides(pos, side):
        """Worst slide (cm) of the planted ball over all contacts, in the frame that moves with the character."""
        worst, start = 0.0, None
        for i in range(2 * count):  # two loops, so a contact across the join is measured whole
            p = pos[f"ball_{side}"][i % count] + forward * step * i
            if p.z < 0.015:
                start = start or p
                worst = max(worst, math.hypot(p.x - start.x, p.y - start.y))
            else:
                start = None
        return round(worst * 100, 1)

    before = sample()
    report = {"before_cm": {s: slides(before, s) for s in ("l", "r")}}
    if crouch:
        # The pelvis lower by `crouch` (world), written into its location keys (in the pelvis bone's rest frame).
        rest = target.data.bones["pelvis"].matrix_local.to_3x3()
        down = rest.inverted() @ (W.to_3x3().inverted() @ Vector((0, 0, -crouch)))
        for fc in _fcurves(action):
            if fc.data_path == 'pose.bones["pelvis"].location':
                for kp in fc.keyframe_points:
                    kp.co.y += down[fc.array_index]
                    kp.handle_left.y += down[fc.array_index]
                    kp.handle_right.y += down[fc.array_index]
                fc.update()
        report["crouch_cm"] = round(crouch * 100, 1)
    lowered = Vector((0, 0, crouch))
    bones = target.data.bones
    reach = {s: bones[f"thigh_{s}"].length + bones[f"calf_{s}"].length for s in ("l", "r")}
    targets, poles, toes = {}, {}, {}
    for side in ("l", "r"):
        ankle = bpy.data.objects.new(f"lock_ankle_{side}", None)
        pole = bpy.data.objects.new(f"lock_pole_{side}", None)
        toe = bpy.data.objects.new(f"lock_ball_{side}", None)
        for obj in (ankle, pole, toe):
            scene.collection.objects.link(obj)
        # Moving-frame ball positions over two loops; contacts are found there and pinned.
        moving = [before[f"ball_{side}"][i % count] + forward * step * i for i in range(2 * count)]
        def planted(i: int) -> bool:
            return moving[i].z < 0.015
        weight = [0.0] * (2 * count)
        pin = [None] * (2 * count)
        i = 0
        while i < 2 * count:
            if planted(i):
                j = i
                while j < 2 * count and planted(j):
                    j += 1
                if j - i < 4:  # a toe scuffing the floor for a frame or two is not a step: pinning it snapped the knee
                    i = j
                    continue
                anchor = moving[i].copy()
                for k in range(i, j):
                    edge = min(k - i + 1, j - k)  # three-frame blend at both ends of the contact
                    weight[k] = min(1.0, edge / 3)
                    pin[k] = anchor
                i = j
            else:
                i += 1
        corrections = np.zeros((count, 3))
        for frame in range(1, count + 1):
            f = frame - 1
            k = f + count if pin[f + count] is not None and pin[f] is None else f  # contacts that start before the join
            if pin[k] is not None:
                wanted = pin[k] - forward * step * k
                delta = wanted - before[f"ball_{side}"][f]
                corrections[f] = (delta.x * weight[k], delta.y * weight[k], 0)
        # The pin eases on and off over a few frames instead of switching: let go at toe-off in one key and the knee
        # caught up with the swing in one key (29.5 degrees, against the capture's 15 a frame).
        corrections = _lowpass(corrections, 1.5, loop=True)
        for frame in range(1, count + 1):
            f = frame - 1
            correction = Vector(corrections[f])
            ankle.location = _within_reach(before[f"thigh_{side}"][f] - lowered, before[f"foot_{side}"][f], correction, reach[side],
                                           straightest, capped)
            ankle.keyframe_insert("location", frame=frame)
            # The ball of the foot goes where the pin wants it; where the ankle had to rise, the foot turns to reach it,
            # heel up and toes down, as a foot rolls off its ball (otherwise the whole foot floated).
            toe.location = before[f"ball_{side}"][f] + correction
            toe.keyframe_insert("location", frame=frame)
            pole.location = before[f"calf_{side}"][f] + forward * 0.5
            pole.keyframe_insert("location", frame=frame)
        constraint = target.pose.bones[f"calf_{side}"].constraints.new("IK")
        constraint.target, constraint.pole_target, constraint.chain_count = ankle, pole, 2
        # The pole angle that leaves the knee where the animation had it (checked on the first frame).
        best = None
        scene.frame_set(1)
        for degrees in range(-180, 180, 10):
            constraint.pole_angle = math.radians(degrees)
            bpy.context.view_layer.update()
            knee = W @ target.pose.bones[f"calf_{side}"].head
            error = (knee - before[f"calf_{side}"][0]).length
            if best is None or error < best[0]:
                best = (error, degrees)
        constraint.pole_angle = math.radians(best[1])
        roll = target.pose.bones[f"foot_{side}"].constraints.new("IK")
        roll.target, roll.chain_count = toe, 1
        targets[side], poles[side], toes[side] = ankle, pole, toe
    # Bake the constrained legs into the clip.
    bpy.context.view_layer.objects.active = target
    bpy.ops.object.mode_set(mode="POSE")
    for bone in target.pose.bones:
        bone.bone.select = bone.name.split("_")[0] in {"thigh", "calf", "foot", "ball"}
    bpy.ops.nla.bake(frame_start=1, frame_end=count, only_selected=True, visual_keying=True, clear_constraints=True,
                     use_current_action=True, bake_types={"POSE"})
    bpy.ops.object.mode_set(mode="OBJECT")
    for side in ("l", "r"):
        bpy.data.objects.remove(targets[side], do_unlink=True)
        bpy.data.objects.remove(poles[side], do_unlink=True)
        bpy.data.objects.remove(toes[side], do_unlink=True)
    after = sample()
    report["after_cm"] = {s: slides(after, s) for s in ("l", "r")}
    target.animation_data.action = None
    for t, m in zip(tracks, muted):
        t.mute = m
    return report


def _within_reach(hip: Vector, ankle: Vector, correction: Vector, leg: float, straightest: float = 0.985,
                  capped: bool = False) -> Vector:
    """The corrected ankle target, kept where the leg reaches it with a bend. Late in a step the pinned foot is further
    behind the hip than the straight leg reaches: pulling the target in straightened the knee and then let it snap
    (35 degrees in one key at toe-off). Instead the ankle rises, as a heel does when the foot rolls onto its ball, until
    it is no further from the hip than the capture had it, give or take 1 percent of the leg (and never past
    `straightest`, where two-bone IK turns small moves into large knee turns)."""
    wanted = ankle + correction
    captured = (ankle - hip).length
    # Never much straighter than the capture had the knee: at toe-off the capture bends it fast (15 degrees a frame),
    # and holding it near straight there is what made it snap when the pin let go.
    limit = min(max(captured, straightest * leg), captured + 0.01 * leg)
    if capped:  # never straighter than `straightest`, whatever the capture did (the knee-lock rule)
        limit = min(captured + 0.01 * leg, straightest * leg)
    if (wanted - hip).length <= limit:
        return wanted
    flat = math.hypot(wanted.x - hip.x, wanted.y - hip.y)
    if flat >= limit:  # out of reach even at the hip's height: pull it in after all
        return hip + (wanted - hip).normalized() * limit
    return Vector((wanted.x, wanted.y, hip.z - math.sqrt(limit * limit - flat * flat)))


def _close_loop(action) -> None:
    """A looping clip ends on its own first pose, one key after its last frame. Without it the player wraps from the
    last frame straight to the first, and the step between them, which should take a key's time, happens in one
    rendered frame (a 1.7 mm jump of the head at every loop of the idle)."""
    first, last = (int(v) for v in action.frame_range)
    for fc in _fcurves(action):
        fc.keyframe_points.insert(last + 1, fc.evaluate(first), options={"FAST"}).interpolation = "LINEAR"
        fc.update()


def _fcurves(action):
    if hasattr(action, "layers") and action.layers:  # Blender 4.4+ layered actions
        return [fc for layer in action.layers for strip in layer.strips for bag in strip.channelbags for fc in bag.fcurves]
    return list(action.fcurves)


def _fill(fcurve, frames: np.ndarray, values: np.ndarray) -> None:
    fcurve.keyframe_points.clear()
    fcurve.keyframe_points.add(len(frames))
    fcurve.keyframe_points.foreach_set("co", np.column_stack([frames, values]).astype(np.float32).ravel())
    fcurve.keyframe_points.foreach_set("interpolation", np.full(len(frames), 2, dtype=np.int32))  # LINEAR
    fcurve.update()


def retarget_clip(target, bvh: Path, clip: dict, natural: dict | None = None) -> dict:
    source = _import_bvh(bvh)
    start, end = (int(v) for v in source.animation_data.action.frame_range)
    f0, f1 = clip.get("range", [start, end])
    frames, rotations, pelvis_loc, hip_world, lfoot_z, root = _sample(source, target, max(start, f0), min(end, f1), natural)
    info = {"name": clip["name"], "source": bvh.stem, "frames": len(frames)}
    closed = False
    if clip.get("cycle"):
        # One full stride that loops without a seam: the pair of frames 0.8 to 1.5 s apart whose poses (feet and hands
        # relative to the hips) and pose velocities match best. (An earlier lift-off detector cut half strides: the foot
        # crosses a height threshold at both heel and toe, so each loop swapped the planted foot.) The end frame b is
        # kept for the root clean-up, so the hips continue across the join, and dropped afterwards.
        pose = root["pose"]
        n = len(pose)
        best = None
        for a in range(0, n - 25):
            for b in range(a + 24, min(n - 1, a + 46)):
                cost = float(np.sum((pose[a] - pose[b]) ** 2)) + 4 * float(np.sum(((pose[a + 1] - pose[a]) - (pose[b + 1] - pose[b])) ** 2))
                if best is None or cost < best[0]:
                    best = (cost, a, b)
        _, a, b = best
        rotations = {k: v[a:b + 1] for k, v in rotations.items()}
        pelvis_loc, hip_world = pelvis_loc[a:b + 1], hip_world[a:b + 1]
        root = {**root, **{k: root[k][a:b + 1] for k in ("loc", "rot", "balls", "facing", "pose")}}
        info["cycle"] = [a, b]
        info["loop_error_cm"] = round(float(np.sqrt(best[0] / 4)) * 100, 1)
        closed = True
    blend = clip.get("loop_blend", 0)
    if blend and len(pelvis_loc) > 3 * blend:
        # Seamless loop: cross-fade the last frames into the first ones, then drop the first ones.
        for name, rows in rotations.items():
            tail = rows[-blend:]
            head = rows[:blend]
            mixed = np.array([_slerp_rows(tail[i:i + 1], head[i:i + 1], (i + 1) / (blend + 1))[0] for i in range(blend)])
            rotations[name] = np.vstack([rows[blend:-blend], mixed])
        def mix(rows: np.ndarray) -> np.ndarray:
            weights = [(i + 1) / (blend + 1) for i in range(blend)]
            mixed = np.array([rows[-blend + i] * (1 - w) + rows[i] * w for i, w in enumerate(weights)])
            return np.concatenate([rows[blend:-blend], mixed], axis=0)
        pelvis_loc = mix(pelvis_loc)
        tail, head = root["rot"][-blend:], root["rot"][:blend]
        mixed_rot = np.array([_slerp_rows(tail[i:i + 1], head[i:i + 1], (i + 1) / (blend + 1))[0] for i in range(blend)])
        facing = np.unwrap(root["facing"])
        root = {**root, "loc": mix(root["loc"]), "balls": mix(root["balls"]), "facing": mix(facing),
                "rot": np.vstack([root["rot"][blend:-blend], mixed_rot])}
    # Tremor out before the root clean-up and the foot locking (which re-plants the feet on the smoothed motion). A
    # walk cycle still carries its closing frame here: the loop is everything before it.
    looping = closed or bool(blend)
    if closed:
        body = {k: v[:-1] for k, v in rotations.items()}
        body_root = {**root, **{k: root[k][:-1] for k in ("loc", "rot", "balls", "facing")}}
        body, body_loc, body_root = _smooth_clip(clip, body, pelvis_loc[:-1], body_root, looping)
        rotations = {k: np.vstack([v, v[:1]]) for k, v in body.items()}
        pelvis_loc = np.vstack([body_loc, body_loc[:1]])
        root = {**root, **{k: np.concatenate([body_root[k], root[k][-1:]]) for k in ("loc", "rot", "balls", "facing")}}
    else:
        rotations, pelvis_loc, root = _smooth_clip(clip, rotations, pelvis_loc, root, looping)
    rotations = _calm(clip, rotations)
    rotations = _arms(target, clip, rotations)
    rotations = _clasp(target, clip, rotations)
    rotations = _hands(target, clip, rotations)
    pelvis_loc, rotations = _clean_root(target, clip, rotations, root)
    if closed:  # the end frame equals the start frame: keep it out of the clip so the loop does not hold a frame
        pelvis_loc = pelvis_loc[:-1]
        rotations = {k: v[:-1] for k, v in rotations.items()}
    action = _write_action(target, clip["name"], rotations, pelvis_loc)
    info["seconds"] = round(len(pelvis_loc) / 30, 2)
    if clip.get("lock_feet") and "speed" in root:
        info["speed"] = round(root["speed"], 3)
        info["foot_lock"] = lock_feet(target, action, root["speed"], root["forward"], clip.get("lock_feet"))
    if looping:
        _close_loop(action)
    source_action = source.animation_data.action
    bpy.data.objects.remove(source, do_unlink=True)
    if source_action and source_action.users == 0:
        bpy.data.actions.remove(source_action)
    return info
