"""Poses and loops for the staged show, authored on a built character's rig with the render script's posing
helpers and keyed as actions, one NLA track each, so export_merged.py exports them with the merged model as glTF
animations. The engine plays them and adds the small things on top (breath, blinks, head turns, face states).

The character stands at the origin facing -y, as built. Distances are in metres; the worktop's top is at 0.937 m and its
back edge just in front of the belly, where the renders' chef_at_station puts it. Timings are starting values, not
sourced (no source gives chopping or stirring rates), judged on
screen: chopping at 3 to 5 cuts a second, stirring at 1 to 1.5 turns a second.

Clips (30 frames a second):
- chef: `idle` (hands resting on the worktop), `chop` (four cuts in 32 frames, 3.75 a second: the right fist, thumb
  forward, lifts the knife 8 cm and brings it straight down on the board, the left hand flat on the food, elbows
  apart), `stir` (one turn in 24 frames, 1.25 a second: the left hand on the pan's handle, the right fist circling a
  spoon in it), `present` (both hands forward, palms up, holding the dish). The board and the pan are centred on him
  so the two hands never cross.
- nutritionist: `idle` (the clipboard held up at her chest, the other arm relaxed).
- critic: `idle` (his stance, hands clasped over the belly); `taste` (his fork from the dish on the desk to
  his mouth and back, 36 frames, played once).
- inspector: `idle` (her stance, the probe raised at her chest, the other arm relaxed).
"""

from __future__ import annotations

import math

import bpy
from mathutils import Matrix, Vector

import build_character as bc
import hands
import render_character as rc

V = Vector
FPS = 30
TOP = 0.937                  # the worktop, metres from the floor
CHOP = {"cuts": 4, "frames": 8, "up": 0.19, "down": 0.11}
# what the hands hold, at its real size (props.py): the handle's direction in the clip's pose and its radius. The
# props are placed on these same lines by export_merged.py, so the fingers close on the handle the prop shows.
KNIFE_DIR = Vector((-0.42, -0.87, -0.24)).normalized()   # forward over the board, a little to his right, tipped down
SPOON_DIR = Vector((0.0, -0.25, 1.0)).normalized()       # up the spoon's handle from the bowl
PAN_DIR = Vector((-1.0, -0.13, 0.0)).normalized()        # from his left hand along the handle to the pan
HANDLE = {"knife": 0.024, "spoon": 0.014, "pan": 0.02, "fork": 0.011}
FINGER = 0.014                                           # half a finger's thickness, the cartoon hands'
STIR = {"frames": 24, "keys": 8, "radius": 0.06, "height": 0.2}


def clear(rig) -> None:
    for pb in rig.pose.bones:
        pb.rotation_mode = "QUATERNION"
        pb.rotation_quaternion = (1, 0, 0, 0)
        pb.location = (0, 0, 0)
        pb.scale = (1, 1, 1)
    rc.update()


def key(rig, frame: int) -> None:
    for pb in rig.pose.bones:
        pb.keyframe_insert("rotation_quaternion", frame=frame)
        pb.keyframe_insert("location", frame=frame)


def clip(rig, name: str, poses: list[tuple[int, callable]], loop: bool = True) -> None:
    """One action from (frame, pose function) pairs, pushed to an NLA track named after the clip.

    Every pose is built from the rest pose with no animation playing (the action detached and the NLA switched off):
    the posing helpers update the scene, and an update with keys present would pose the bones from the keys first, so
    a relative turn (a finger curl) landed on top of an earlier key and doubled. The poses are captured first and keyed
    afterwards. Quaternion signs are kept continuous from key to key (q and -q are the same turn, but a curve between
    them swings through every angle). A loop's last key is its first pose exactly, and every curve gets a Cycles
    modifier, so the handles at the seam are computed across it and the speed matches there (the rule: loops close
    without a hitch). Babylon.js plays the clip from its first to its last key time, so the closing key is the seam
    itself and is never shown twice."""
    ad = rig.animation_data_create()
    use_nla = ad.use_nla
    ad.action = None
    ad.use_nla = False
    captured = []
    for frame, pose in poses:
        clear(rig)
        pose()
        rc.update()
        captured.append((frame, {pb.name: (pb.rotation_quaternion.copy(), pb.location.copy())
                                 for pb in rig.pose.bones}))
    if loop:
        captured[-1] = (captured[-1][0], {n: (q.copy(), loc.copy()) for n, (q, loc) in captured[0][1].items()})
    for i in range(1, len(captured)):
        before, now = captured[i - 1][1], captured[i][1]
        for n, (q, _loc) in now.items():
            if q.dot(before[n][0]) < 0:
                q.negate()
    if loop:
        first, last = captured[0][1], captured[-1][1]
        flipped = [n for n in first if first[n][0].dot(last[n][0]) < 0]
        assert not flipped, f"{name}: the loop turns these bones past half a turn: {flipped}"
    action = bpy.data.actions.new(name)
    ad.action = action
    for frame, pose in captured:
        for pb in rig.pose.bones:
            q, loc = pose[pb.name]
            pb.rotation_quaternion = q
            pb.location = loc
        key(rig, frame)
    if loop:
        for fc in action.fcurves:
            fc.modifiers.new("CYCLES")
            fc.update()
    ad.action = None
    track = ad.nla_tracks.new()
    track.name = name
    track.strips.new(name, int(action.frame_range[0]), action)
    ad.use_nla = use_nla
    clear(rig)


def belly_front(p: bc.Proportions) -> float:
    return max(p.waist[2] + p.belly, 1.05 * p.chest[2]) * p.u


def relax(rig, p: bc.Proportions, s: str) -> None:
    """One arm down from the modelling pose, the elbow a little bent."""
    sgn = 1 if s == "L" else -1
    rc.rotate_bone(rig, f"upper_arm.{s}", Matrix.Rotation(math.radians(p.arm_angle - 12) * sgn, 3, V((0, 1, 0))))
    rc.rotate_bone(rig, f"forearm.{s}", Matrix.Rotation(-0.25, 3, V((1, 0, 0))))


def hand_on_worktop(rig, p: bc.Proportions, s: str) -> None:
    """The renders' resting hand: the wrist just over the worktop's back edge, the palm flat on the top."""
    u = p.u
    sx = 1 if s == "L" else -1
    sh = rc.bone_matrix(rig, f"upper_arm.{s}").translation
    right, fwd = V((sx, 0, 0)), V((0, -1, 0))
    wrist = V((sh.x + sx * 0.04 * u, -(belly_front(p) + 0.1), TOP + 0.13 * p.hand * u + 0.006))
    rc.reach(rig, s, wrist, right + V((0, 0, -0.7)) - fwd * 0.4)
    rc.orient_hand(rig, s, fwd * 0.9 - right * 0.3, V((0, 0, 1)))
    rc.curl_fingers(rig, s, 0.12, 0.2, thumb=0.1)


def grip(rig, s: str, wrist: Vector, fwd: Vector, back: Vector, pole: Vector, curl: float) -> None:
    rc.reach(rig, s, wrist, pole)
    rc.orient_hand(rig, s, fwd, back)
    rc.curl_fingers(rig, s, curl, curl * 1.2, thumb=curl * 0.6)


def look_down(rig, amount: float) -> None:
    rc.rotate_bone(rig, "neck", Matrix.Rotation(amount * 0.4, 3, V((1, 0, 0))))
    rc.rotate_bone(rig, "head", Matrix.Rotation(amount * 0.6, 3, V((1, 0, 0))))


def board_point(p: bc.Proportions) -> Vector:
    """The middle of the chopping board, straight in front of him (the board is centred on him, so his
    hands do two clear things with the elbows apart)."""
    return V((0.0, -(belly_front(p) + 0.32), TOP))


def pot_point(p: bc.Proportions) -> Vector:
    """The pan on the worktop in front of him, a little to his right; its handle runs to his left hand."""
    return V((-0.06, -(belly_front(p) + 0.3), TOP))


def pan_grip(p: bc.Proportions) -> Vector:
    """Where the left hand holds the pan's handle: 30 cm from the pot's centre towards his left, at the handle's height
    (the pot's base on the worktop, the handle 8 cm above it; props.pan)."""
    return pot_point(p) - PAN_DIR * 0.3 + V((0.0, 0.0, 0.08))


def hold_at(rig, s: str, at: Vector, fwd: Vector, back: Vector, pole: Vector, passes: int = 4) -> None:
    """Pose the hand so its grip centre lands on `at`: reach, measure where the grip centre fell, move the wrist by
    the miss, again."""
    wrist = at + back.normalized() * 0.03 - fwd.normalized() * 0.06
    for _ in range(passes):
        grip(rig, s, wrist, fwd, back, pole, 0.0)
        wrist = wrist + (at - hands.grip_centre(rig, s))
    grip(rig, s, wrist, fwd, back, pole, 0.0)


def author_chef(rig, p: bc.Proportions) -> None:
    def idle() -> None:
        for s in ("L", "R"):
            hand_on_worktop(rig, p, s)

    clip(rig, "idle", [(0, idle), (60, idle)])

    b = board_point(p)

    def chop(height: float) -> callable:
        def pose() -> None:
            look_down(rig, 0.35)
            # the left hand flat on the food at the board's left, fingers curled back a little, elbow out
            grip(rig, "L", V((b.x + 0.11, b.y + 0.02, TOP + 0.055)), V((-0.35, -0.94, -0.05)), V((0.05, 0.0, 1.0)),
                 V((1, 0.6, -0.4)), 0.3)
            # the right fist holds the knife thumb forward: the blade runs ahead of it, edge down; elbow out. The
            # fingers wrap the handle at its real size (the knife is placed on this grip by export_merged)
            grip(rig, "R", V((b.x - 0.1, b.y + 0.1, TOP + height)), V((0.12, -0.05, -1.0)), V((-1.0, 0.0, 0.1)),
                 V((-1, 0.6, -0.4)), 0.0)
            hands.wrap(rig, "R", hands.grip_centre(rig, "R"), KNIFE_DIR, HANDLE["knife"], FINGER, hands.ALL)
        return pose

    frames = []
    for cut in range(CHOP["cuts"]):
        f0 = cut * CHOP["frames"]
        frames += [(f0, chop(CHOP["up"])), (f0 + 3, chop(CHOP["down"])), (f0 + 4, chop(CHOP["down"]))]
    frames.append((CHOP["cuts"] * CHOP["frames"], chop(CHOP["up"])))
    clip(rig, "chop", frames)

    c = pot_point(p)

    def stir(t: float) -> callable:
        def pose() -> None:
            look_down(rig, 0.25)
            # the left hand holds the pan's handle overhand, fingers forward and down round it; the handle runs from
            # the pan to his left, through the palm. The pan stands on the worktop (pan_grip), and the
            # hand is moved until its grip centre is on the handle
            hold_at(rig, "L", pan_grip(p), V((0.1, -0.8, -0.6)), V((0.0, 0.3, 1.0)), V((1, 0.6, -0.4)))
            hands.wrap(rig, "L", hands.grip_centre(rig, "L"), PAN_DIR, HANDLE["pan"], FINGER, hands.ALL)
            # the right fist, thumb up, circles a spoon in the pan
            a = 2 * math.pi * t
            wrist = V((c.x + STIR["radius"] * math.cos(a), c.y + 0.05 + STIR["radius"] * math.sin(a),
                       TOP + STIR["height"]))
            grip(rig, "R", wrist, V((0.15, -1.0, -0.25)), V((-1.0, 0.0, 0.0)), V((-1, 0.6, -0.3)), 0.0)
            hands.wrap(rig, "R", hands.grip_centre(rig, "R"), SPOON_DIR, HANDLE["spoon"], FINGER, hands.ALL)
        return pose

    keys = STIR["keys"]
    clip(rig, "stir", [(round(i * STIR["frames"] / keys), stir(i / keys)) for i in range(keys + 1)])

    def present() -> None:
        for s, sx in (("L", 1), ("R", -1)):
            grip(rig, s, V((sx * 0.18, -(belly_front(p) + 0.32), TOP + 0.24)), V((-sx * 0.2, -0.97, 0.05)),
                 V((0, 0, -1)), V((sx, 0.3, -0.6)), 0.1)

    clip(rig, "present", [(0, present), (60, present)])


def author_nutritionist(rig, p: bc.Proportions) -> None:
    def idle() -> None:
        relax(rig, p, "R")
        # the clipboard (rigid to her left hand) held up in front of her chest, tilted towards her
        grip(rig, "L", V((0.09, -0.27, p.chest[0] * p.u + 0.02)), V((-0.55, -0.25, 0.8)), V((0.35, -0.9, 0.1)),
             V((1, 0.4, -0.6)), 0.35)

    clip(rig, "idle", [(0, idle), (60, idle)])


# The judges stand on a riser behind their desk: its top is DESK_TOP above their feet, its near edge
# DESK_NEAR in front of them, and the plate the dish travels to sits PLATE_AT in front of Montague (his own frame).
RISER = 0.24
DESK_TOP = 0.86 - RISER
DESK_NEAR = 0.245
PLATE_AT = V((0.0, -(DESK_NEAR + 0.2), DESK_TOP + 0.03))


def author_critic(rig, p: bc.Proportions, look) -> None:
    def clasp(s: str, sx: int) -> None:
        grip(rig, s, V((sx * 0.06, -(belly_front(p) + 0.05), p.waist[0] * p.u + 0.02)),
             V((-sx * 0.9, -0.15, -0.35)), V((sx * 0.1, -1, 0.15)), V((sx, 0.4, -0.5)), 0.35)

    def idle() -> None:
        rc.stance(rig, look)
        for s, sx in (("L", 1), ("R", -1)):
            clasp(s, sx)

    clip(rig, "idle", [(0, idle), (60, idle)])

    # tasting: the right hand pinches his fork, dips it into the dish on the desk, lifts it to his mouth,
    # holds there for the first bite, and goes back to the clasp; about 1.2 s, played once. The engine adds the chew
    # and the reaction to the score.
    mouth = V((0.0, -(p.u * 0.5), rig.data.bones["eye.L"].head_local.z - 0.13))

    def taste(wrist: Vector, fwd: Vector, down: float) -> callable:
        def pose() -> None:
            rc.stance(rig, look)
            clasp("L", 1)
            look_down(rig, down)
            grip(rig, "R", wrist, fwd, V((-1.0, 0.0, 0.0)), V((-1, 0.5, -0.5)), 0.0)
            hands.pinch(rig, "R")
        return pose

    at_plate = taste(PLATE_AT + V((-0.04, 0.12, 0.17)), V((0.05, -0.5, -0.85)), 0.3)
    lifting = taste(V((-0.1, -0.33, (DESK_TOP + mouth.z) / 2 + 0.05)), V((0.15, -0.75, 0.3)), 0.12)
    at_mouth = taste(mouth + V((-0.13, -0.17, -0.06)), V((0.45, 0.8, 0.35)), -0.05)
    chewing = taste(mouth + V((-0.15, -0.2, -0.1)), V((0.4, 0.75, 0.25)), -0.02)
    clip(rig, "taste", [(0, idle), (7, at_plate), (13, lifting), (20, at_mouth), (28, chewing), (36, idle)],
         loop=False)


def author_inspector(rig, p: bc.Proportions, look) -> None:
    def idle() -> None:
        rc.stance(rig, look)
        relax(rig, p, "L")
        # the probe (along her fingers) raised at her chest, pointing up and forward
        grip(rig, "R", V((-0.13, -0.3, p.chest[0] * p.u + 0.05)), V((0.15, -0.45, 0.88)), V((-1, 0.0, 0.1)),
             V((-1, 0.4, -0.6)), 0.6)

    clip(rig, "idle", [(0, idle), (60, idle)])


def author(variant: str, rig) -> list[str]:
    """Author the variant's clips on the rig; returns their names."""
    bpy.context.scene.render.fps = FPS
    p = bc.PROPORTIONS[variant]
    look = bc.cast.CAST[variant]
    if variant == "chef":
        author_chef(rig, p)
    elif variant == "nutritionist":
        author_nutritionist(rig, p)
    elif variant == "critic":
        author_critic(rig, p, look)
    elif variant == "inspector":
        author_inspector(rig, p, look)
    return [t.name for t in rig.animation_data.nla_tracks] if rig.animation_data else []


def pose_at(rig, name: str, frame: int) -> None:
    """Show one clip's pose at a frame (for the check renders): the other tracks muted, this clip's action active."""
    for track in rig.animation_data.nla_tracks:
        track.mute = True
    rig.animation_data.action = rig.animation_data.nla_tracks[name].strips[0].action
    bpy.context.scene.frame_set(frame)
    rc.update()


def unpose(rig) -> None:
    rig.animation_data.action = None
    for track in rig.animation_data.nla_tracks:
        track.mute = False
    bpy.context.scene.frame_set(0)
    clear(rig)
