"""Walk-on clips for a Quiz Showdown character, written in Blender by script. Two actions on the armature:

- `walk`: one cycle of N frames (two steps), in place. The planted foot moves back on a straight line at one speed;
  the swing is low and curved, and leaves and lands with the ground speed of a planted foot (no hitch). Contact (heel
  strike, toe up), flat two frames later, heel rising to the other foot's contact, toe-off. Hips lowest about a third
  of a step after each contact (late and hard), highest after passing; pelvis turned and tilted, the body over the
  standing foot (furthest at passing), the chest opposed to the pelvis and 3 to 4 frames late, the delay ladder down
  each arm (shoulder, upper arm, elbow, wrist one frame apart), a small nod that lags the body's drop. The arms are
  not twins (one swings a little more). The second step is the first mirrored half a cycle on: the same formulas with
  the side's sign and phase.
- `walk_stop`: from the left foot's contact to the idle's feet (both under the hips, the rest pose), the body moving
  on over the planted foot while the back foot swings up beside it.

No locked knee: the hips are lowered until hip to ankle stays under 97 % of the straight leg on every frame. Every
rotation is computed in armature space relative to rest and written as local quaternion keys on the deform bones:
no constraint, no control bone, nothing left to bake. The loop stores N + 1 keys (the last equal to the first) so the
last frame has something to blend to; the game plays frames 0 to N and wraps at N, so the copy is never shown.
The numbers the game needs come back for the face sidecar: frames, fps, the stride D (measured by a straight-line fit
to the planted foot), the speed, and the stop's travel per frame. Checks run on every key: knee lock, seam, mirror.
"""

from __future__ import annotations

import math

import bpy
from mathutils import Matrix, Quaternion, Vector

FPS = 24
# The delay ladder, frames after the hips (at 24 fps): the sourced overlaps (torso to shoulders 1 to 2 frames,
# shoulders to elbows 2 to 3, elbows to hands 2 to 3). The video's frames 5 to 8 put the upper arm's extreme at
# passing on a 24-frame cycle and left both arms hanging at the sides on the contact frame in the review renders.
DELAY = {"chest": 2.5, "shoulder": 3.0, "upperarm": 3.5, "elbow": 5.5, "wrist": 7.5, "nod": 2.0}
UP = Vector((0.0, 0.0, 1.0))


def smooth(t: float) -> float:
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def hermite(p0: float, p1: float, m0: float, m1: float, s: float) -> float:
    s2, s3 = s * s, s * s * s
    return (2 * s3 - 3 * s2 + 1) * p0 + (s3 - 2 * s2 + s) * m0 + (-2 * s3 + 3 * s2) * p1 + (s3 - s2) * m1


def periodic(keys: list[tuple[float, float]], p: float) -> float:
    """A smooth periodic curve through (phase, value) keys on [0, 1) (Catmull-Rom, wrapping)."""
    p %= 1.0
    n = len(keys)
    i = max(k for k in range(n) if keys[k][0] <= p)
    t0, v0 = keys[i]
    t1, v1 = keys[(i + 1) % n]
    if i + 1 == n:
        t1 += 1.0
    tm, vm = keys[i - 1]
    if i == 0:
        tm -= 1.0
    t2, v2 = keys[(i + 2) % n]
    if i + 2 >= n:
        t2 += 1.0
    s = (p - t0) / (t1 - t0)
    m0 = (v1 - vm) / (t1 - tm) * (t1 - t0)
    m1 = (v2 - v0) / (t2 - t0) * (t1 - t0)
    return hermite(v0, v1, m0, m1, s)


def arc(a: Vector, b: Vector) -> Quaternion:
    """The shortest rotation taking direction a to direction b."""
    return a.normalized().rotation_difference(b.normalized())


class Rig:
    """The skeleton's rest geometry in armature space, and conversion of armature-space rotations (relative to rest)
    to the local keys Blender stores."""

    def __init__(self, rig) -> None:
        self.obj = rig
        self.bones = rig.data.bones
        self.rest = {b.name: b.matrix_local.to_3x3() for b in self.bones}
        self.head = {b.name: b.head_local.copy() for b in self.bones}
        self.tail = {b.name: b.tail_local.copy() for b in self.bones}

    def local(self, name: str, absolute: dict[str, Quaternion]) -> Quaternion:
        parent = self.bones[name].parent
        rp = absolute.get(parent.name, Quaternion()) if parent else Quaternion()
        rel = (rp.inverted() @ absolute.get(name, Quaternion())).to_matrix()
        m = self.rest[name]
        return (m.inverted() @ rel @ m).to_quaternion()


class Walker:
    def __init__(self, rig, frames: int, forward: Vector, style: dict) -> None:
        self.r = Rig(rig)
        self.N = frames
        self.F = forward.normalized()
        self.L = UP.cross(self.F).normalized()  # the character's left
        self.style = style
        h, t = self.r.head, self.r.tail
        self.leg = {s: (h[f"calf_{s}"] - h[f"thigh_{s}"]).length + (h[f"foot_{s}"] - h[f"calf_{s}"]).length for s in "lr"}
        self.l1 = {s: (h[f"calf_{s}"] - h[f"thigh_{s}"]).length for s in "lr"}
        self.l2 = {s: (h[f"foot_{s}"] - h[f"calf_{s}"]).length for s in "lr"}
        self.height = max(v.z for v in t.values())
        foot_len = abs((t[f"ball_l"] - h["foot_l"]).dot(self.F))
        # the heel: on the floor, behind the ankle by a quarter of the foot's length
        self.heel = {s: Vector((h[f"foot_{s}"].x, h[f"foot_{s}"].y, 0.0)) - self.F * (0.27 * foot_len) for s in "lr"}
        leg = sum(self.leg.values()) / 2
        self.step = style.get("step", 0.72) * leg          # one step; the stride D is two
        self.D = 2 * self.step
        self.lead = 0.55 * self.step                       # the front heel's lead over the hips at contact
        self.lift = style.get("lift", 0.09) * leg          # how high the swinging ankle rises (low)
        self.toe_up = math.radians(style.get("toe_up", 15))
        self.heel_up = math.radians(style.get("heel_up", 45))  # at toe-off; about two thirds of it at the other contact
        self.drop = style.get("drop", 0.02) * self.height  # mean lowering of the hips while walking
        self.bob = style.get("bob", 0.012) * self.height   # half the hips' rise and fall
        self.sway = style.get("sway", 0.012) * self.height
        self.yaw = math.radians(style.get("yaw", 5))
        self.tilt = math.radians(style.get("tilt", 3))
        self.swing = math.radians(style.get("swing", 14))
        self.elbow = style.get("elbow", 14)  # extra elbow bend at the front of the swing, degrees
        self.nod = math.radians(style.get("nod", 2.5))
        # the feet walk closer to the centre line than they stand (the rest stance is hip-wide; a walk's step width is
        # nearer 8 cm): each foot moves this fraction of its rest offset inwards, and the stop steps back out to rest
        narrow = style.get("narrow", 0.4)
        centre = (h["foot_l"] + h["foot_r"]).dot(self.L) / 2
        self.inward = {s: -self.L * (narrow * (h[f"foot_{s}"].dot(self.L) - centre)) for s in "lr"}

    # ------------------------------------------------------------------------------------------------ the feet
    def foot(self, s: str, u: float) -> tuple[Vector, float, float]:
        """Ankle position (armature space, in place), foot pitch (+: heel up, toes down) and toe pitch (absolute)
        for side s at phase u of its own cycle (0: its heel strike)."""
        u %= 1.0
        h = self.r.head
        A0, B0 = h[f"foot_{s}"], h[f"ball_{s}"]
        heel0 = self.heel[s]
        # flat two frames after contact, flat until about a quarter of the cycle, the heel rising
        # through the other foot's contact (the back foot is on its ball then), toe-off
        flat_at, off_at, toe_off = 0.08, 0.3, 0.62
        def at(shift: float, pitch: float, pivot: str) -> Vector:
            p0 = heel0 if pivot == "heel" else B0
            rot = Quaternion(self.L, pitch)
            return p0 + self.inward[s] + self.F * shift + rot @ (A0 - p0)
        def stance(uu: float) -> tuple[Vector, float, float]:
            shift = self.lead - self.D * uu
            if uu < flat_at:
                pitch = -self.toe_up * (1 - smooth(uu / flat_at))
                return at(shift, pitch, "heel"), pitch, pitch
            if uu < off_at:
                return at(shift, 0.0, "heel"), 0.0, 0.0
            pitch = self.heel_up * smooth((uu - off_at) / (toe_off - off_at))
            return at(shift, pitch, "ball"), pitch, 0.0  # the toes stay flat on the floor
        if u < toe_off:
            return stance(u)
        # the swing: from the toe-off state to the next heel strike, leaving and arriving with the planted foot's
        # in-place speed (no ground speed at either end), low, toe down early and up before contact
        e = 1e-3
        a0, p0, _ = stance(toe_off - 1e-6)
        a0b, p0b, _ = stance(toe_off - e)
        a1, p1, _ = stance(1e-6)
        a1b, p1b, _ = stance(e)
        span = 1.0 - toe_off
        sp = (u - toe_off) / span
        v0 = (a0 - a0b) / e * span
        v1 = (a1b - a1) / e * span
        x = Vector([hermite(a0[i], a1[i], v0[i], v1[i], sp) for i in range(3)])
        x += UP * (self.lift * math.sin(math.pi * sp) ** 2)
        pitch = hermite(p0, p1, (p0 - p0b) / e * span, (p1b - p1) / e * span, sp)
        toe = pitch * smooth(sp / 0.4) if sp < 0.4 else pitch  # the toes come back into line after toe-off
        return x, pitch, toe

    # ------------------------------------------------------------------------------------------------ one frame
    def pose(self, u: float, settle: float = 0.0, stop: dict | None = None, hips: float | None = None) -> tuple[dict, Vector]:
        """Absolute rotations (armature space, relative to rest) and the pelvis offset for phase u of the cycle.
        `stop` overrides the feet and blends the body to rest by `settle` (0 to 1) and the hips' height by `hips`
        (default `settle`), for walk_stop."""
        N, F, L = self.N, self.F, self.L
        step = (u * 2) % 1.0
        keep = 1.0 - settle
        keep_h = 1.0 - (settle if hips is None else hips)
        # hips: lowest a third of a step after contact (late and hard), highest after passing
        bob = periodic([(0.0, -0.45), (0.3, -1.0), (0.62, 1.0)], step) * self.bob
        pelvis_off = UP * ((bob - self.drop) * keep_h) + L * (self.sway * math.sin(2 * math.pi * u) * keep)
        yaw = -self.yaw * math.cos(2 * math.pi * u) * keep
        tilt = self.tilt * math.sin(2 * math.pi * (u + 0.1)) * keep
        R = {}
        R["pelvis"] = Quaternion(UP, yaw) @ Quaternion(F, tilt)
        # chest opposed to the pelvis, a little forward lean; up the spine each bone a frame later than the one below
        # (the delays here and down the arms are frames at 24 fps, so a slower cycle has a smaller phase lag)
        def chest_at(d: float) -> Quaternion:
            yaw_c = 0.85 * self.yaw * math.cos(2 * math.pi * (u - d / N)) * keep
            return Quaternion(UP, yaw_c) @ Quaternion(L, math.radians(3) * keep)
        chest = chest_at(DELAY["chest"])
        R["spine_01"] = R["pelvis"].slerp(chest_at(DELAY["chest"] - 1.5), 0.35)
        R["spine_02"] = R["pelvis"].slerp(chest_at(DELAY["chest"] - 0.75), 0.7)
        R["spine_03"] = chest
        # head: a small nod lagging the drop by two frames
        nod_phase = (((u - DELAY["nod"] / N) * 2) % 1.0)
        nod = -periodic([(0.0, -0.45), (0.3, -1.0), (0.62, 1.0)], nod_phase) * self.nod * keep
        head = Quaternion(L, nod) @ chest
        R["neck_01"] = chest.slerp(head, 0.5)
        R["head"] = head
        # arms: the arm opposite the forward leg swings forward; shoulder, upper arm, elbow, wrist one frame apart
        h = self.r.head
        for s, sign, amount in (("l", 1.0, 0.92), ("r", -1.0, 1.0)):
            out = L * sign
            phase = lambda d: math.cos(2 * math.pi * (u - d / N))  # noqa: E731
            # the right arm is forward when the left foot strikes (u = 0)
            fwd = lambda d: -sign * phase(d)  # noqa: E731  (+1: arm forward)
            clav = Quaternion(UP, -sign * math.radians(3) * fwd(DELAY["shoulder"]) * keep) @ chest
            R[f"clavicle_{s}"] = clav
            rest_dir = h[f"lowerarm_{s}"] - h[f"upperarm_{s}"]
            hang = arc(rest_dir, out * 0.2 + F * 0.04 - UP)
            swing = Quaternion(L, -self.swing * amount * fwd(DELAY["upperarm"]) * keep)  # about the left axis: negative is forward
            R[f"upperarm_{s}"] = clav @ swing @ hang
            fore_dir = h[f"hand_{s}"] - h[f"lowerarm_{s}"]
            hinge = rest_dir.cross(fore_dir).normalized()  # the elbow's own plane: turning about it bends the elbow
            rest_bend = rest_dir.angle(fore_dir)  # the A-pose already bends the elbow (45 degrees on Pip)
            # the elbow bends more at the front and straightens at the back (total flexion, not added to the rest's)
            total = math.radians(16 + (4 if s == "l" else 0)) + math.radians(self.elbow) * max(0.0, fwd(DELAY["elbow"])) * amount
            bend = total * keep + math.radians(12) * (1 - keep)  # settling: a relaxed arm, slightly bent
            R[f"lowerarm_{s}"] = R[f"upperarm_{s}"] @ Quaternion(hinge, bend - rest_bend)
            wrist = Quaternion(hinge, math.radians(-6) * fwd(DELAY["wrist"]) * keep)  # the hand drags behind the forearm
            R[f"hand_{s}"] = R[f"lowerarm_{s}"] @ wrist
            self.fingers(s, R)
        # legs: ankle targets, then two-bone IK with the knee forward
        hip_shift = pelvis_off
        prot = R["pelvis"]
        pelvis_head = h["pelvis"]
        for s in "lr":
            if stop is None:
                ankle, pitch, toe = self.foot(s, u if s == "l" else u + 0.5)
            else:
                ankle, pitch, toe = stop[s]
            hip = pelvis_head + hip_shift + prot @ (h[f"thigh_{s}"] - pelvis_head)
            self.leg_ik(s, hip, ankle, R)
            R[f"foot_{s}"] = Quaternion(L, pitch)
            R[f"ball_{s}"] = Quaternion(L, toe)
        return R, pelvis_off

    def fingers(self, s: str, R: dict) -> None:
        """A relaxed hand: each finger curls a little towards the palm about its own hinge."""
        h, t = self.r.head, self.r.tail
        for f, base in (("thumb", 10), ("index", 17), ("middle", 22), ("ring", 26), ("pinky", 30)):
            parent = f"hand_{s}"
            for k, scale in (("01", 1.0), ("02", 1.1), ("03", 0.8)):
                name = f"{f}_{k}_{s}"
                axis = self.curl_axis(s, f, name)
                R[name] = R[parent] @ Quaternion(axis, math.radians(base * scale))
                parent = name

    def curl_axis(self, s: str, f: str, name: str) -> Vector:
        """The axis (rest, armature space) that curls this finger bone towards the palm: across the bone, at right
        angles to the direction the rest pose bows the finger in (towards the back of the hand)."""
        h, t = self.r.head, self.r.tail
        mid = (h[f"{f}_01_{s}"] + t[f"{f}_03_{s}"]) / 2
        palm = (mid - h[f"{f}_02_{s}"])
        d = (t[name] - h[name]).normalized()
        palm -= d * palm.dot(d)
        if palm.length < 1e-6:
            return self.L
        return d.cross(palm.normalized()).normalized()

    def leg_ik(self, s: str, hip: Vector, ankle: Vector, R: dict) -> None:
        h = self.r.head
        l1, l2 = self.l1[s], self.l2[s]
        to = ankle - hip
        d = min(to.length, (l1 + l2) * 0.999)
        x = (d * d + l1 * l1 - l2 * l2) / (2 * d)
        y = math.sqrt(max(0.0, l1 * l1 - x * x))
        along = to.normalized()
        bend = self.F - along * self.F.dot(along)  # the knee goes forward
        bend.normalize()
        knee = hip + along * x + bend * y
        thigh_rest = h[f"calf_{s}"] - h[f"thigh_{s}"]
        R[f"thigh_{s}"] = arc(thigh_rest, knee - hip)
        calf_rest = h[f"foot_{s}"] - h[f"calf_{s}"]
        carried = R[f"thigh_{s}"] @ calf_rest
        R[f"calf_{s}"] = arc(carried, ankle - knee) @ R[f"thigh_{s}"]
        self.reach[s] = to.length / (l1 + l2)

    # ------------------------------------------------------------------------------------------------ actions
    def key(self, action_name: str, frames: list[tuple[dict, Vector]]) -> bpy.types.Action:
        rig = self.r.obj
        rig.animation_data_create()
        action = bpy.data.actions.new(action_name)
        rig.animation_data.action = action
        names = [b.name for b in self.r.bones if b.name in frames[0][0]]
        pelvis_rest = self.r.rest["pelvis"]
        prev: dict[str, Quaternion] = {}
        for f, (R, off) in enumerate(frames):
            for name in names:
                pb = rig.pose.bones[name]
                pb.rotation_mode = "QUATERNION"
                q = self.r.local(name, R)
                if name in prev and prev[name].dot(q) < 0:
                    q.negate()  # stay in one hemisphere, so no key interpolates the long way round
                prev[name] = q
                pb.rotation_quaternion = q
                pb.keyframe_insert("rotation_quaternion", frame=f)
            pb = rig.pose.bones["pelvis"]
            pb.location = pelvis_rest.inverted() @ off
            pb.keyframe_insert("location", frame=f)
        for fc in action.fcurves:
            for kp in fc.keyframe_points:
                kp.interpolation = "LINEAR"  # every frame is keyed: no easing between them
        track = rig.animation_data.nla_tracks.new()
        track.name = action_name
        track.strips.new(action_name, 0, action)
        rig.animation_data.action = None
        return action

    def author(self) -> dict:
        self.reach = {}
        # lower the hips until no frame locks a knee (hip to ankle under 97 % of the straight leg)
        for _ in range(40):
            worst = 0.0
            for f in range(self.N):
                self.pose(f / self.N)
                worst = max(worst, *self.reach.values())
            if worst <= 0.965:
                break
            self.drop += 0.004 * self.height
        frames = [self.pose(f / self.N) for f in range(self.N + 1)]  # N + 1: the last equals the first
        walk = self.key("walk", frames)
        stop, travel = self.author_stop()
        return {"fps": FPS, "frames": self.N, "stride": round(self.D, 5), "step": round(self.step, 5),
                "speed": round(self.D / (self.N / FPS), 5), "lead": round(self.lead, 5), "drop": round(self.drop, 5),
                "worst_reach": round(worst, 4), "stop_frames": len(travel) - 1,
                "stop_travel": [[round(a, 5), round(b, 5)] for a, b in travel],
                "actions": [walk.name, stop.name]}

    def author_stop(self) -> tuple[bpy.types.Action, list[list[float]]]:
        """From the left contact (the walk's frame 0) to the rest stance, M frames. The planted left foot moves back
        (the body moves on over it) on an ease-out that starts at the walking speed, and out to its rest offset (the
        body steps sideways over it, since the walk puts the feet nearer the centre line than the stance); the right
        foot swings up beside it and lands flat at rest; the hips rise as the body comes over the foot; everything
        else settles to rest. Returns the action and the root's travel per frame, [forward, left] in metres, which the
        game adds so the planted foot stays put."""
        M = max(10, round(self.N * 0.55))
        h = self.r.head
        total = self.lead  # the left heel's lead over the hips at contact: the body moves on by that much
        lat = self.inward["l"].dot(self.L)  # the left foot's inward offset while walking (negative: towards the right)
        v = self.D / self.N  # walking speed, metres per frame
        r0, rp0, _ = self.foot("r", 0.5)  # the back foot at the left contact: on its ball, heel up
        travel = []
        frames = []
        for f in range(M + 1):
            t = f / M
            e = hermite(0.0, 1.0, v * M / total, 0.0, t)  # leaves at the walking speed, stops gently
            g = smooth(t / 0.85)  # the sideways step and the right foot's swing, done a little before the end
            travel.append([total * e, lat * g])
            # left: planted; heel strike roll finishing as in the walk, then flat; in place it moves back and out
            uu = min(t * M / self.N, 0.08)
            pitch_l = -self.toe_up * (1 - smooth(uu / 0.08))
            heel = self.heel["l"] + self.inward["l"] * (1 - g) + self.F * (self.lead - total * e)
            ankle_l = heel + Quaternion(self.L, pitch_l) @ (h["foot_l"] - self.heel["l"])
            # right: from its heel-off moment to the rest place, a low arc
            ankle_r = r0.lerp(h["foot_r"], g) + UP * (self.lift * 0.8 * math.sin(math.pi * g) ** 2)
            pitch_r = (rp0 + math.radians(10) * math.sin(math.pi * min(1.0, t / 0.85))) * (1 - g)
            toe_r = pitch_r * smooth(t / 0.4)  # the toes leave the floor and come into line with the foot
            R, off = self.pose(0.0, settle=smooth(t), hips=max(smooth(t), e),
                               stop={"l": (ankle_l, pitch_l, pitch_l), "r": (ankle_r, pitch_r, toe_r)})
            frames.append((R, off))
        self.stop_frames = frames
        return self.key("walk_stop", frames), travel

    # ------------------------------------------------------------------------------------------------ checks
    def checks(self, info: dict) -> dict:
        """On the keyed actions, evaluated by Blender: the knee-lock scan (both clips), the seam, the mirror (right leg
        = left leg mirrored half a cycle on), the stance line (the planted foot's straight-line fit gives the stride D),
        and the stop's planted foot with the root's travel added (it must not move)."""
        rig = self.r.obj
        scene = bpy.context.scene
        for track in rig.animation_data.nla_tracks:
            track.mute = True

        def sample(action_name: str, count: int) -> tuple[dict, list[float]]:
            rig.animation_data.action = bpy.data.actions[action_name]
            pos, reach = {s: [] for s in "lr"}, []
            for f in range(count):
                scene.frame_set(f)
                worst = 0.0
                for s in "lr":
                    hip = rig.pose.bones[f"thigh_{s}"].head
                    ankle = rig.pose.bones[f"foot_{s}"].head
                    pos[s].append(ankle.copy())
                    pos[f"ball_{s}"] = pos.get(f"ball_{s}", []) + [rig.pose.bones[f"ball_{s}"].head.copy()]
                    worst = max(worst, (ankle - hip).length / (self.l1[s] + self.l2[s]))
                reach.append(worst)
            return pos, reach

        pos, reach = sample("walk", self.N + 1)
        walk = bpy.data.actions["walk"]
        # seam: frame N equals frame 0 on every channel; and the turn the curve takes across the seam (its second
        # difference there, which is arrival slope minus departure slope) is no sharper than its sharpest turn inside
        # the cycle, so the loop point is no different from any other frame
        seam, kink, kink_raw, kink_at = 0.0, 0.0, 0.0, ""
        for fc in walk.fcurves:
            v = [fc.evaluate(k) for k in range(self.N + 1)]
            seam = max(seam, abs(v[0] - v[self.N]))
            at_seam = abs(v[1] - 2 * v[0] + v[self.N - 1])
            inside = max(abs(v[k + 1] - 2 * v[k] + v[k - 1]) for k in range(1, self.N))
            if at_seam > kink_raw:
                kink_raw, kink_at = at_seam, f"{fc.data_path}[{fc.array_index}]"
            kink = max(kink, at_seam - inside)
        half = self.N // 2
        mirror = 0.0
        foot_l_m = self.r.head["foot_l"] - self.L * (2 * self.r.head["foot_l"].dot(self.L))
        for f in range(self.N):
            l = pos["l"][f]
            r = pos["r"][(f + half) % self.N]
            mirrored_l = l - self.L * (2 * l.dot(self.L))
            # the right ankle against the mirrored left half a cycle on, each as an offset from its own rest place
            mirror = max(mirror, ((r - self.r.head["foot_r"]) - (mirrored_l - foot_l_m)).length)
        # stance line: the left foot's ball (the planted point from flat to toe-off, u 0.1 to 0.6) on a straight line;
        # its slope is the stride
        stance = [(f, pos["ball_l"][f].dot(self.F)) for f in range(self.N + 1) if 0.1 <= f / self.N <= 0.6]
        n = len(stance)
        mf = sum(f for f, _ in stance) / n
        mx = sum(x for _, x in stance) / n
        k = sum((f - mf) * (x - mx) for f, x in stance) / sum((f - mf) ** 2 for f, _ in stance)
        resid = max(abs(x - (mx + k * (f - mf))) for f, x in stance)
        # the stop: knee reach per frame, and the left ankle in the world (in place plus the root's travel) from the
        # frame its heel roll ends; it must stay where it landed
        M = info["stop_frames"]
        spos, sreach = sample("walk_stop", M + 1)
        travel = info["stop_travel"]
        world = [spos["l"][f] + self.F * travel[f][0] + self.L * travel[f][1] for f in range(M + 1)]
        flat = math.ceil(0.08 * self.N)
        drift = max((world[f] - world[flat]).length for f in range(flat, M + 1))
        rig.animation_data.action = None
        for track in rig.animation_data.nla_tracks:
            track.mute = False
        over = [f for f, r in enumerate(sreach) if r > 0.97]
        return {"knee_reach_max": round(max(reach), 4), "seam_max": round(seam, 6),
                "seam_kink_excess": round(kink, 7), "seam_turn": round(kink_raw, 5), "seam_turn_channel": kink_at,
                "mirror_max_m": round(mirror, 5), "stride_measured": round(-k * self.N, 5),
                "stance_line_residual_m": round(resid, 6), "stride_designed": info["stride"],
                "stop_knee_reach_max": round(max(sreach), 4), "stop_frames_over_97": over,
                "stop_reach_by_frame": [round(r, 3) for r in sreach], "stop_planted_drift_m": round(drift, 5)}


def prepare_rig(rig) -> dict:
    """Before any clip: every finger and thumb bone rolled so the same local axis and sign (+X) curls it towards the
    palm (MPFB's thumb curls about -Z), then the rig checks:
    the knee in front of the hip-ankle line and the elbow behind the shoulder-wrist line, only `Root` without a
    parent, hand under forearm and foot under shin. Raises if a check fails. Returns what it found."""
    bpy.context.view_layer.objects.active = rig
    for o in bpy.context.view_layer.objects:
        o.select_set(o == rig)
    bones = rig.data.bones
    F = Vector((0.0, -1.0, 0.0))
    report = {"rolled": [], "curl_axis_dot_min": 1.0}
    bpy.ops.object.mode_set(mode="EDIT")
    eb = rig.data.edit_bones
    for s in "lr":
        for f in ("thumb", "index", "middle", "ring", "pinky"):
            h1, h2, t3 = eb[f"{f}_01_{s}"].head, eb[f"{f}_02_{s}"].head, eb[f"{f}_03_{s}"].tail
            bow = h2 - (h1 + t3) / 2  # the rest pose bows the finger towards the back of the hand
            for k in ("01", "02", "03"):
                b = eb[f"{f}_{k}_{s}"]
                d = (b.tail - b.head).normalized()
                palm = -bow + d * bow.dot(d)
                curl = d.cross(palm.normalized()).normalized()  # +angle about it bends towards the palm
                if b.x_axis.dot(curl) < 0.98:
                    report["rolled"].append(b.name)
                b.align_roll(curl.cross(d))  # Z = X x Y, so X becomes the curl axis
    bpy.ops.object.mode_set(mode="OBJECT")
    for s in "lr":
        for f in ("thumb", "index", "middle", "ring", "pinky"):
            for k in ("01", "02", "03"):
                b = bones[f"{f}_{k}_{s}"]
                h1, h2, t3 = bones[f"{f}_01_{s}"].head_local, bones[f"{f}_02_{s}"].head_local, bones[f"{f}_03_{s}"].tail_local
                bow = h2 - (h1 + t3) / 2
                d = (b.tail_local - b.head_local).normalized()
                curl = d.cross((-bow + d * bow.dot(d)).normalized()).normalized()
                report["curl_axis_dot_min"] = min(report["curl_axis_dot_min"], b.matrix_local.col[0].to_3d().normalized().dot(curl))
    h = {b.name: b.head_local for b in bones}

    def ahead(a, b, c):
        t = (b - a).dot(c - a) / (c - a).length_squared
        return (b - (a + (c - a) * t)).dot(F)
    report["knee_ahead_m"] = {s: round(ahead(h[f"thigh_{s}"], h[f"calf_{s}"], h[f"foot_{s}"]), 4) for s in "lr"}
    report["elbow_ahead_m"] = {s: round(ahead(h[f"upperarm_{s}"], h[f"lowerarm_{s}"], h[f"hand_{s}"]), 4) for s in "lr"}
    report["no_parent"] = [b.name for b in bones if b.parent is None]
    problems = []
    if any(v <= 0 for v in report["knee_ahead_m"].values()):
        problems.append("a knee is not in front of its hip-ankle line")
    if any(v >= 0 for v in report["elbow_ahead_m"].values()):
        problems.append("an elbow is not behind its shoulder-wrist line")
    if report["no_parent"] != ["Root"]:
        problems.append(f"bones without a parent: {report['no_parent']}")
    for s in "lr":
        if bones[f"hand_{s}"].parent.name != f"lowerarm_{s}" or bones[f"foot_{s}"].parent.name != f"calf_{s}":
            problems.append(f"hand or foot {s} not under its limb")
    if report["curl_axis_dot_min"] < 0.98:
        problems.append(f"a digit does not curl about +X (worst {report['curl_axis_dot_min']:.3f})")
    if problems:
        raise RuntimeError("rig checks failed: " + "; ".join(problems))
    report["curl_axis_dot_min"] = round(report["curl_axis_dot_min"], 4)
    print("RIG", report)
    return report


def author_walk(rig, spec: dict) -> dict:
    """Writes the two actions onto the character's armature; returns the numbers for the sidecar and the checks."""
    style = spec.get("walk", {})
    scene = bpy.context.scene
    scene.render.fps = FPS
    eyes = [o for o in bpy.data.objects if o.name.endswith(("_eye_l", "_eye_r"))]
    head = rig.data.bones["head"].head_local
    mid = sum((o.matrix_world.translation for o in eyes), Vector()) / max(1, len(eyes))
    forward = Vector((mid.x - head.x, mid.y - head.y, 0.0))
    walker = Walker(rig, style.get("frames", 26), forward, style)
    info = walker.author()
    info["checks"] = walker.checks(info)
    print("WALK", info["checks"], {k: v for k, v in info.items() if k not in ("stop_travel", "checks")})
    return info
