"""Body, costume and rig of the Fridge Wars prototype chef (see build_character.py for the head and face).

All positions come from the Proportions of the chosen option, in head units, so option "a" (about 4.75 heads) and
option "b" (about 3.3 heads) are the same character built to different measurements.

Forms: one simple volume per part with the joints as landmarks; every limb
segment a spindle, thickest in its upper third and tapering to the joint below, so neighbours never meet at one
thickness (7.1); straight against curve (the thigh curved in front and straighter behind, the lower leg the reverse,
the upper arm's mass the triceps at the back); the cartoon twist of 7.2: forearms widening towards big hands and
shins widening towards big clogs; rounded knees and elbows; real shoulders (trapezius sloping from the neck, a
deltoid capping the joint); a chest that is a barrel widest at the top, leaning back over a smaller waist. The jacket and trousers are those volumes as cloth, with a few folds that each have a cause (the armpit, the
inner elbow above the rolled sleeve, the waist where the apron tie pulls). Hands start from boxes.
"""

from __future__ import annotations

import math

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.kdtree import KDTree

import build_character as bc
import charlib as c

V = Vector


# ---------------------------------------------------------------- landmarks


def landmarks(ch: bc.Chef) -> dict[str, Vector]:
    p = ch.p
    u = p.u
    L: dict[str, Vector] = {}
    L["pelvis"] = V((0, 0.01 * u, p.pelvis[0] * u))
    L["waist"] = V((0, 0.0, p.waist[0] * u))
    L["chest"] = V((0, 0.0, p.chest[0] * u))
    L["neck"] = V((0, 0.08 * u, (p.shoulder_z - 0.06) * u))
    L["head"] = ch.H(0, 0.07, 0.3)
    L["crown"] = ch.H(0, 0.07, 1.0)
    ang = math.radians(p.arm_angle)
    for sx, s in ((1, "L"), (-1, "R")):
        sh = V((p.shoulder_half * u * sx, 0.0, (p.shoulder_z - 0.7 * p.sleeve_r) * u))
        up_dir = V((math.sin(ang) * sx, -0.08, -math.cos(ang))).normalized()
        elbow = sh + up_dir * (p.upper_arm * u)
        fore_dir = V((math.sin(ang - 0.12) * sx, -0.32, -math.cos(ang - 0.12))).normalized()
        wrist = elbow + fore_dir * (p.forearm * u)
        L[f"clavicle.{s}"] = V((0.18 * p.shoulder_half * u * sx, 0.02 * u, (p.shoulder_z - 0.05) * u))
        L[f"shoulder.{s}"] = sh
        L[f"elbow.{s}"] = elbow
        L[f"wrist.{s}"] = wrist
        hip = V((p.hip_half * u * sx, 0.02 * u, p.crotch_z * u + 0.07 * u))
        knee = V(((p.hip_half + 0.01) * u * sx, -0.04 * u, p.knee_z * u))      # thigh forward, shin back (7.1)
        ankle = V(((p.hip_half + 0.02) * u * sx, 0.0, p.ankle_z * u))
        L[f"hip.{s}"] = hip
        L[f"knee.{s}"] = knee
        L[f"ankle.{s}"] = ankle
        foot = p.foot * u
        L[f"ball.{s}"] = V((ankle.x, ankle.y - 0.5 * foot, 0.3 * p.shoe_h * u))
        L[f"toe.{s}"] = V((ankle.x, ankle.y - 0.72 * foot, 0.3 * p.shoe_h * u))
    return L


def hand_frame(ch: bc.Chef, sx: int) -> tuple[Vector, Vector, Vector, Vector]:
    """Wrist position and (fwd along the fingers, thumb side, back of the hand)."""
    s = "L" if sx > 0 else "R"
    L = ch.landmarks
    fore = (L[f"wrist.{s}"] - L[f"elbow.{s}"]).normalized()
    fwd = (fore + V((0, -0.08, 0))).normalized()
    up_hint = V((sx, 0.0, 0.0))                         # back of the hand faces out, palm towards the thigh
    f, side, up = c.frame(fwd, up_hint)
    if side.dot(V((0, -1, 0))) < 0:                     # the thumb side faces forwards
        side = -side
    return L[f"wrist.{s}"], f, side, up


def axes_euler(x: Vector, y: Vector) -> tuple:
    """Euler rotation whose local x and y follow the given directions (z completes a right-handed frame)."""
    a0, a1 = x.normalized(), y.normalized()
    a2 = a0.cross(a1).normalized()
    a1 = a2.cross(a0).normalized()
    return tuple(Matrix((a0, a1, a2)).transposed().to_euler())


def ell_along(centre: Vector, side: Vector, along: Vector, semi, s: float = 2.5) -> dict:
    """An ellipsoid with semi-axes (across, along, the third axis)."""
    return c.ell(centre, semi, rot=axes_euler(side, along), s=s)


def limb_frame(a: Vector, b: Vector, hint: Vector) -> tuple[Vector, Vector, Vector]:
    """(along, toward hint, across) for a limb from a to b."""
    along = (b - a).normalized()
    toward = (hint - along * hint.dot(along)).normalized()
    across = along.cross(toward).normalized()
    return along, toward, across


# ---------------------------------------------------------------- the mannequin


def mannequin_pieces(ch: bc.Chef) -> dict[str, list[dict]]:
    """The body before any clothes, as separate smooth pieces: a chest barrel widest at the top and leaning back, an
    abdomen bean tipped forward under it, a pelvis wedge narrowing downward, a cap on each shoulder, and limbs that
    are spindles thickest in their upper third and tapering to the joint below; the cartoon forearm narrow at the
    elbow and widening into the big hand, the shin widening into the big shoe. From the side nothing is stacked: the
    head sits forward of the chest, the thigh runs forward to the knee and the shin back to the ankle."""
    p = ch.p
    u = p.u
    L = ch.landmarks
    cz, cw, cd, chh = p.chest
    wz, ww, wd, wh = p.waist
    pz, pw, pd, ph = p.pelvis
    out: dict[str, list[dict]] = {
        "chest": [c.ell((0, 0.05 * u, cz * u), (cw * 0.9 * u, cd * 0.9 * u, chh * u), rot=(-0.12, 0, 0), s=2.5),
                  c.ell((0, 0.08 * u, (cz + 0.27) * u), (cw * 0.97 * u, cd * 0.78 * u, chh * 0.42 * u),
                        rot=(-0.12, 0, 0), s=2.5)],
        "abdomen": [c.ell((0, -(0.03 + p.belly / 2) * u, wz * u), (ww * 0.9 * u, (wd * 0.95 + p.belly / 2) * u, wh * u),
                          rot=(0.12, 0, 0), s=2.5)],
        "pelvis": [c.ell((0, 0.02 * u, (pz + 0.05) * u), (pw * 0.95 * u, pd * 0.9 * u, ph * 0.62 * u),
                         rot=(0.2, 0, 0), s=2.5),
                   c.ell((0, 0.0, (pz - 0.13) * u), (pw * 0.62 * u, pd * 0.72 * u, ph * 0.55 * u), rot=(0.2, 0, 0),
                         s=2.5)],
        "neck": [c.cap(L["neck"] - V((0, 0, 0.12 * u)), ch.H(0, 0.07, 0.25), p.neck_r * 0.9 * u, s=2.5)],
    }
    for sx, s in ((1, "L"), (-1, "R")):
        sh, el, wr = L[f"shoulder.{s}"], L[f"elbow.{s}"], L[f"wrist.{s}"]
        r = p.sleeve_r * 0.82 * u
        out[f"shoulder.{s}"] = [c.ell(sh + V((0.02 * u * sx, 0, 0.02 * u)), (r * 1.15, r * 1.1, r * 1.05), s=2.5)]
        along, back, across = limb_frame(sh, el, V((0, 1, 0)))
        n = (el - sh).length
        out[f"upper_arm.{s}"] = [ell_along(sh.lerp(el, 0.36), across, along, (r, 0.5 * n, r * 0.95)),
                                 c.cap(sh.lerp(el, 0.5), el, r * 0.62, s=2.5)]
        fr_ = p.forearm_r * 0.9 * u
        along, thumbward, across = limb_frame(el, wr, V((0, -1, 0)))
        n = (wr - el).length
        out[f"forearm.{s}"] = [c.cap(el, el.lerp(wr, 0.4), fr_ * 0.66, s=2.5),
                               ell_along(el.lerp(wr, 0.64), across, along, (fr_, 0.4 * n, fr_ * 0.82))]
        wrist, fwd, side, up = hand_frame(ch, sx)
        Lh = p.hand * u
        out[f"hand.{s}"] = [c.box(wrist + fwd * (0.3 * Lh), (0.17 * Lh, 0.17 * Lh, 0.05 * Lh),
                                  rot=axes_euler(side, fwd), rounding=0.07 * Lh, s=2.5),
                            c.box(wrist + fwd * (0.7 * Lh) - up * (0.04 * Lh), (0.16 * Lh, 0.17 * Lh, 0.04 * Lh),
                                  rot=axes_euler(side, fwd), rounding=0.05 * Lh, s=2.5),
                            ell_along(wrist + fwd * (0.3 * Lh) + side * (0.22 * Lh), side, fwd,
                                      (0.07 * Lh, 0.2 * Lh, 0.07 * Lh), s=3.0)]
        hip, knee, ankle = L[f"hip.{s}"], L[f"knee.{s}"], L[f"ankle.{s}"]
        tr = p.thigh_r * 0.9 * u
        along, front, across = limb_frame(hip, knee, V((0, -1, 0)))
        n = (knee - hip).length
        out[f"thigh.{s}"] = [ell_along(hip.lerp(knee, 0.34), across, along, (tr, 0.52 * n, tr * 0.95)),
                             ell_along(hip.lerp(knee, 0.48) + front * (0.3 * tr), across, along,
                                       (tr * 0.7, 0.36 * n, tr * 0.55)),
                             c.cap(hip.lerp(knee, 0.5), knee, tr * 0.62, s=2.5)]
        cr = p.calf_r * 0.9 * u
        along, back, across = limb_frame(knee, ankle, V((0, 1, 0)))
        n = (ankle - knee).length
        out[f"shin.{s}"] = [ell_along(knee.lerp(ankle, 0.3) + back * (0.3 * cr), across, along, (cr, 0.34 * n, cr)),
                            c.cap(knee, ankle, cr * 0.58, s=2.5),
                            c.cap(knee.lerp(ankle, 0.72), ankle, cr * 0.78, s=2.5)]
        F, S = p.foot * u, p.shoe_h * u
        out[f"foot.{s}"] = [c.box(V((ankle.x, ankle.y - 0.2 * F, 0.5 * S)), (0.16 * F, 0.4 * F, 0.35 * S),
                                  rounding=0.14 * F, s=2.5)]
    return out


def build_mannequin(ch: bc.Chef) -> None:
    """Each piece its own object in plain clay, so the forms read separately; the head is the real one, bald."""
    ch.landmarks = landmarks(ch)
    clay = (c.mat("clay_a", "#B9B1A8", rough=0.65), c.mat("clay_b", "#A39A90", rough=0.65))
    pieces = []
    for i, (name, blobs) in enumerate(mannequin_pieces(ch).items()):
        me = c.metaball_mesh(f"mq_{name}_mb", blobs, resolution=0.012 * ch.p.u)
        obj = c.new_object(f"mq_{name}", me, [clay[i % 2]], ch.col)
        c.remesh(obj, voxel=0.01 * ch.p.u, relax=4, faces=1600)
        pieces.append(obj)
    for name in ("hair", "hat", "glasses", "hairband", "monocle"):
        if name in ch.parts:
            ch.parts[name].hide_render = True
    ch.parts["mannequin"] = pieces


# ---------------------------------------------------------------- skin: forearms and hands built from boxes

FINGERS = (  # name, side offset, length, forward offset, up offset, splay, rest curl at the three joints
    ("index", 0.195, 0.37, 0.0, 0.0, 0.07, (0.14, 0.16, 0.1)),
    ("middle", 0.065, 0.4, 0.03, 0.006, 0.02, (0.17, 0.19, 0.12)),
    ("ring", -0.065, 0.37, 0.01, -0.004, -0.03, (0.2, 0.22, 0.13)),
    ("pinky", -0.19, 0.31, -0.04, -0.02, -0.09, (0.22, 0.24, 0.15)),
)
FINGER_W, FINGER_T = 0.116, 0.106        # finger width and thickness, as shares of the hand length (chunky)
FINGER_WIDTH = {"index": 1.0, "middle": 1.04, "ring": 0.98, "pinky": 0.9}
SEGMENTS = (0.45, 0.31, 0.24)            # phalanx lengths, as shares of the finger


def finger_points(base: Vector, fwd: Vector, side: Vector, palm: Vector, length: float, splay: float,
                  curls: tuple) -> list[Vector]:
    """Knuckle, two middle joints and the tip: splayed towards the thumb side, each joint curled towards the palm
    (a rotation about d x palm turns d towards the palm)."""
    d = c.rot_about(fwd, fwd.cross(side), splay)
    pts = [base]
    for share, curl in zip(SEGMENTS, curls, strict=True):
        d = c.rot_about(d, d.cross(palm), curl)
        pts.append(pts[-1] + d * (length * share))
    return pts


def hand_points(ch: bc.Chef, sx: int) -> dict[str, list[Vector]]:
    wrist, fwd, side, up = hand_frame(ch, sx)
    Lh = ch.p.hand * ch.p.u
    pts = {}
    for name, off, length, fo, uo, splay, curls in FINGERS:
        # the knuckle line follows the palm's curve: the middle knuckle furthest forward, the pinky lower and back
        base = wrist + fwd * ((0.5 + fo) * Lh) + side * (off * Lh) + up * (uo * Lh)
        pts[name] = finger_points(base, fwd, side, -up, length * Lh, splay, curls)
    tb = wrist + fwd * (0.16 * Lh) + side * (0.18 * Lh) - up * (0.07 * Lh)
    td = (fwd * 0.85 + side * 0.4 - up * 0.36).normalized()          # resting along the index finger
    t1 = tb + td * (0.2 * Lh)
    td2 = c.rot_about(td, td.cross(-up), 0.25)
    t2 = t1 + td2 * (0.17 * Lh)
    pts["thumb"] = [tb, t1, t2]
    return pts


def phalanx_boxes(chain: list[Vector], up: Vector, width: float, thick: float, rounding: float) -> list[dict]:
    """One rounded box per segment, flat on top (a flat for the nail at the tip), overlapping at the joints."""
    blobs = []
    for i in range(len(chain) - 1):
        a, b = chain[i], chain[i + 1]
        d = (b - a).normalized()
        dorsal = (up - d * up.dot(d)).normalized()
        across = d.cross(dorsal).normalized()
        taper = 1.0 - 0.06 * i
        half = (max(width * taper / 2 - rounding, 1e-4), (b - a).length / 2, max(thick * taper / 2 - rounding, 1e-4))
        blobs.append(c.box((a + b) / 2, half, rot=axes_euler(across, d), rounding=rounding, s=2.5))
    return blobs


def build_arms(ch: bc.Chef) -> bpy.types.Object:
    p = ch.p
    u = p.u
    L = ch.landmarks
    meshes = []
    for sx in (1, -1):
        s = "L" if sx > 0 else "R"
        wrist, fwd, side, up = hand_frame(ch, sx)
        Lh = p.hand * u
        elbow = L[f"elbow.{s}"]
        along, thumbward, across = limb_frame(elbow, wrist, side)
        length = (wrist - elbow).length
        arm = [
            # the cartoon forearm: narrow at the elbow, widening towards the wrist and the big hand
            c.cap(elbow, elbow.lerp(wrist, 0.45), p.forearm_r * 0.72 * u, s=2.5),
            c.cap(elbow.lerp(wrist, 0.45), wrist - fwd * (0.03 * Lh), p.forearm_r * 0.92 * u, s=2.5),
            c.cap(wrist - fwd * (0.08 * Lh), wrist + fwd * (0.1 * Lh), p.wrist_r * u, s=2.5),
            # flatter underneath, a little fuller on the thumb side
            ell_along(elbow.lerp(wrist, 0.62) + thumbward * (0.3 * p.forearm_r * u), across, along,
                      (0.7 * p.forearm_r * u, 0.3 * length, 0.68 * p.forearm_r * u)),
            # the palm: a rounded box, a little cupped, with the thumb's pad at its base
            c.box(wrist + fwd * (0.3 * Lh) - up * (0.01 * Lh), (0.18 * Lh, 0.15 * Lh, 0.05 * Lh),
                  rot=axes_euler(side, fwd), rounding=0.075 * Lh, s=2.5),
            ell_along(wrist + fwd * (0.22 * Lh) + side * (0.15 * Lh) - up * (0.05 * Lh), side, fwd,
                      (0.11 * Lh, 0.15 * Lh, 0.08 * Lh), s=3.0),
        ]
        meshes.append(c.metaball_mesh(f"arm_{s}_mb", arm, resolution=0.01 * u))
        fw = ch.look.finger_width
        for name, chain in hand_points(ch, sx).items():
            w = (0.13 if name == "thumb" else FINGER_W * FINGER_WIDTH[name]) * Lh * fw
            t = (0.12 if name == "thumb" else FINGER_T) * Lh * fw
            blobs = phalanx_boxes(chain, up, w, t, rounding=min(w, t) * 0.42)
            meshes.append(c.metaball_mesh(f"finger_{s}_{name}_mb", blobs, resolution=0.005 * u))
    me = c.join_meshes("chef_arms", meshes)
    obj = c.new_object("chef_arms", me, [c.mat("skin", "#FFFFFF", rough=0.6, vertex_colour=True, spec=0.3)], ch.col)
    c.remesh(obj, voxel=0.0045 * u, smooth=0.4, smooth_iter=2, faces=bc.BUDGET["arms"])
    base = np.array(c.srgb_to_linear(bc.SKIN)) ** (1 / 2.2)
    c.paint_vertex_colours(obj, lambda _p, _n: tuple(base))
    ch.parts["arms"] = obj
    return obj


# ---------------------------------------------------------------- jacket


def jacket_blobs(ch: bc.Chef) -> list[dict]:
    p = ch.p
    u = p.u
    L = ch.landmarks
    cz, cw, cd, chh = p.chest
    wz, ww, wd, wh = p.waist
    pz, pw, pd, ph = p.pelvis
    blobs = [
        c.ell((0, 0.04 * u, cz * u), (cw * u, cd * u, chh * u), s=2.5),                         # rib cage, leaning back
        c.ell((0, 0.03 * u, (cz + 0.28) * u), (cw * 0.98 * u, cd * 0.85 * u, chh * 0.42 * u), s=3.0),  # widest at the top
        c.ell((0, -cd * 0.42 * u, (cz + 0.12) * u), (cw * 0.72 * u, cd * 0.6 * u, chh * 0.5 * u), s=3.0),  # chest
        c.ell((0, -(0.01 + p.belly / 2) * u, wz * u), (ww * u, (wd + p.belly / 2) * u, wh * u), s=2.5),  # the abdomen: a bean, a small belly
        c.ell((0, -0.01 * u, pz * u), (pw * 1.06 * u, pd * 1.1 * u, ph * 1.5 * u), s=2.5),       # over the hips
    ]
    for sx, s in ((1, "L"), (-1, "R")):
        sh, el, wr = L[f"shoulder.{s}"], L[f"elbow.{s}"], L[f"wrist.{s}"]
        r = p.sleeve_r * u
        # trapezius sloping from the neck to the shoulder, a deltoid capping the joint
        blobs.append(c.ell((sx * p.shoulder_half * 0.5 * u, 0.04 * u, (p.shoulder_z - 0.08) * u),
                           (p.shoulder_half * 0.55 * u, cd * 0.55 * u, 0.12 * u), rot=(0, 0.3 * sx, 0), s=3.0))
        blobs.append(c.ell(sh + V((0.02 * u * sx, 0, 0.02 * u)), (r * 1.15, r * 1.1, r * 1.12), s=3.0))
        # the sleeve: straight in front, the triceps' mass behind, a rounded elbow, then the roll
        along, back, across = limb_frame(sh, el, V((0, 1, 0)))
        blobs.append(c.cap(sh, sh.lerp(el, 0.4), r * 1.06, s=2.5))         # a spindle: thick above, tapering
        blobs.append(c.cap(sh.lerp(el, 0.4), el, r * 0.84, s=2.5))
        blobs.append(ell_along(sh.lerp(el, 0.45) + back * (0.38 * r), across, along,
                               (0.78 * r, 0.34 * (el - sh).length, 0.7 * r)))
        blobs.append(c.ell(el + back * (0.4 * r), (0.55 * r, 0.55 * r, 0.55 * r), s=3.0))
        blobs.append(c.cap(el, el.lerp(wr, 0.28), r * 0.95, s=2.5))
        if ch.look.costume in ("coat", "velvet", "boiler"):   # a long sleeve to the wrist, roomy over the forearm
            blobs.append(c.cap(el.lerp(wr, 0.28), wr - (wr - el).normalized() * (0.02 * u), r * 1.0, s=2.5))
    return blobs


def fold_blobs(ch: bc.Chef, bvh) -> list[dict]:
    """Shallow grooves where the cloth is pulled or pushed: from each armpit across the chest (tension), round the
    inner elbow above the rolled sleeve (compression), and above the apron tie at the waist (the tie pulls it in).
    Each groove follows the plain jacket's surface: points are cast onto it, then joined by thin negative capsules."""
    p = ch.p
    u = p.u
    L = ch.landmarks
    rf = 0.02 * u
    out = []

    def groove(points: list[Vector], dirs: list[Vector]) -> None:
        hits = []
        for q, d in zip(points, dirs, strict=True):
            h, n = c.hit(bvh, q - d * (1.5 * u), d)
            if h is not None:
                hits.append(h + n * (0.25 * rf))
        for a, b in zip(hits[:-1], hits[1:], strict=False):
            out.append(c.cap(a, b, rf, s=2.0, neg=True))

    front = V((0, 1, 0))                     # cast from in front, towards +y
    for sx, s in ((1, "L"), (-1, "R")):
        sh = L[f"shoulder.{s}"]
        for k, (start, end) in enumerate(((0.92, 0.5), (0.95, 0.62))):
            z0 = sh.z - (0.12 + 0.13 * k) * u
            pts = [V((sx * p.shoulder_half * u * start, 0, z0)),
                   V((sx * p.shoulder_half * u * (start + end) / 2, 0, z0 - 0.1 * u)),
                   V((sx * p.shoulder_half * u * end, 0, z0 - 0.17 * u))]
            groove(pts, [front] * 3)
        el = L[f"elbow.{s}"]
        along, inside, across = limb_frame(sh, el, V((-sx * 0.6, -1, 0)))
        r = p.sleeve_r * u
        for t in (0.8, 0.92):
            centre = sh.lerp(el, t)
            pts = [centre + across * (0.5 * r), centre + across * (0.15 * r) + along * (0.03 * r),
                   centre - across * (0.25 * r)]
            groove(pts, [-inside] * 3)
    if ch.look.costume in ("velvet", "boiler"):
        return out                           # no apron tie pulls in the jacket
    z_tie = p.waist[0] * u
    for th0 in (-0.75, -0.2, 0.35):
        pts, dirs = [], []
        for dth in (0.0, 0.17, 0.34):
            th = th0 + dth
            radial = V((math.sin(th), -math.cos(th), 0))
            pts.append(V((0, 0, z_tie + 0.07 * u + 0.015 * u * math.sin(dth * 9))))
            dirs.append(-radial)
        groove(pts, dirs)
    return out


def build_jacket(ch: bc.Chef) -> bpy.types.Object:
    p = ch.p
    u = p.u
    blobs = jacket_blobs(ch)
    plain = c.metaball_mesh("jacket_plain_mb", blobs, resolution=0.014 * u)
    tmp = c.new_object("jacket_plain_tmp", plain, [], ch.col)
    bvh = c.bvh_of([tmp])
    bpy.data.objects.remove(tmp)
    me = c.metaball_mesh("jacket_mb", blobs + fold_blobs(ch, bvh), resolution=0.01 * u)
    obj = c.new_object("chef_jacket", me, [c.mat("jacket", bc.JACKET, rough=0.82, spec=0.3)], ch.col)
    c.remesh(obj, voxel=0.0075 * u, relax=3, faces=bc.BUDGET["jacket"])
    c.bisect_keep_above(obj, (p.crotch_z + 0.07) * u)
    if ch.look.costume in ("coat", "velvet"):
        coat_v_neck(ch, obj)
    ch.parts["jacket"] = obj
    return obj


V_NECK = {"half": 0.24, "front_y": -0.15, "drop": 0.0}   # half width at the top (head units), how far forward
# it reaches, and how far below Juniper's its bottom is (heads). Montague's is wider and deeper, for the cravat and
# the waistcoat over his belly.
V_NECK_VELVET = {"half": 0.3, "front_y": -0.15, "drop": 0.2}


def v_neck(ch: bc.Chef) -> dict:
    return V_NECK_VELVET if ch.look.costume == "velvet" else V_NECK


def v_neck_planes(ch: bc.Chef) -> tuple[float, float, float]:
    """The V's bottom and top heights (world) and its slope: |x| < slope * (z - bottom) at the front."""
    p = ch.p
    u = p.u
    vn = v_neck(ch)
    top_z = (p.shoulder_z + 0.1) * u
    bottom_z = (p.chest[0] + 0.12 - vn["drop"]) * u
    return bottom_z, top_z, vn["half"] * u / (top_z - bottom_z)


def coat_v_neck(ch: bc.Chef, obj: bpy.types.Object) -> None:
    """The coat is open in a V at the neck, showing the top underneath. The mesh is cut along the V's two planes and
    a plane across the front first, so the colours meet on straight edges, never on a row of triangles."""
    u = ch.p.u
    obj.data.materials.append(c.mat("top", bc.TOP, rough=0.75, spec=0.3))
    bottom_z, top_z, slope = v_neck_planes(ch)
    front_y = v_neck(ch)["front_y"] * u
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    for co, no in (((0, 0, bottom_z), (1, 0, -slope)), ((0, 0, bottom_z), (-1, 0, -slope)),
                   ((0, front_y, 0), (0, 1, 0))):
        geom = bm.verts[:] + bm.edges[:] + bm.faces[:]
        bmesh.ops.bisect_plane(bm, geom=geom, plane_co=co, plane_no=no, clear_inner=False, clear_outer=False)
    for f in bm.faces:
        q = f.calc_center_median()
        inside = q.y < front_y and bottom_z < q.z < top_z and abs(q.x) < slope * (q.z - bottom_z)
        f.material_index = 1 if inside else 0
    bm.to_mesh(obj.data)
    bm.free()
    c.smooth_shade(obj.data)


# ---------------------------------------------------------------- trousers and shoes


def leg_blobs(ch: bc.Chef, s: str) -> list[dict]:
    """Thigh curved in front and straighter behind, a rounded knee, the calf curved behind (the outer bulge higher
    than the inner) and straight in front, as cloth over them."""
    p = ch.p
    u = p.u
    L = ch.landmarks
    hip, knee, ankle = L[f"hip.{s}"], L[f"knee.{s}"], L[f"ankle.{s}"]
    out_dir = V((1 if s == "L" else -1, 0, 0))
    tr, cr = p.thigh_r * u, p.calf_r * u
    along, front, across = limb_frame(hip, knee, V((0, -1, 0)))
    blobs = [c.cap(hip, hip.lerp(knee, 0.4), tr * 1.04, s=2.5), c.cap(hip.lerp(knee, 0.4), knee, tr * 0.8, s=2.5),
             ell_along(hip.lerp(knee, 0.42) + front * (0.32 * tr), across, along,
                       (0.85 * tr, 0.36 * (knee - hip).length, 0.62 * tr)),
             c.ell(knee + front * (0.5 * cr), (0.55 * cr, 0.5 * cr, 0.6 * cr), s=3.0)]
    along2, back, across2 = limb_frame(knee, ankle, V((0, 1, 0)))
    lower = ankle + V((0, 0, 0.1 * u))
    length = (ankle - knee).length
    blobs += [c.cap(knee, knee.lerp(lower, 0.5), cr * 0.9, s=2.5), c.cap(knee.lerp(lower, 0.5), lower, cr * 0.92, s=2.5),
              ell_along(knee.lerp(ankle, 0.27) + back * (0.42 * cr) + out_dir * (0.14 * cr), across2, along2,
                        (0.62 * cr, 0.28 * length, 0.6 * cr)),
              ell_along(knee.lerp(ankle, 0.36) + back * (0.38 * cr) - out_dir * (0.14 * cr), across2, along2,
                        (0.58 * cr, 0.26 * length, 0.55 * cr)),
              c.cap(lower, ankle - V((0, 0, 0.1 * u)), cr * 1.08, s=2.5)]      # widening into the clog
    return blobs


def build_trousers_and_shoes(ch: bc.Chef) -> None:
    p = ch.p
    u = p.u
    L = ch.landmarks
    pz, pw, pd, ph = p.pelvis
    blobs = [c.ell(L["pelvis"], (pw * u, pd * u, ph * u), s=2.5)]
    for s in ("L", "R"):
        blobs += leg_blobs(ch, s)
    me = c.metaball_mesh("trousers_mb", blobs, resolution=0.012 * u)
    obj = c.new_object("chef_trousers", me, [c.mat("trousers", bc.TROUSERS, rough=0.85, spec=0.3)], ch.col)
    c.remesh(obj, voxel=0.008 * u, relax=3, faces=bc.BUDGET["trousers"])
    c.bisect_keep_above(obj, p.shoe_h * u * 0.75)
    # above the jacket's hem the trousers are never seen; cut there so they cannot poke through the jacket's back
    c.bisect_keep_above(obj, (p.crotch_z + 0.07 + 0.02) * u, keep_below=True)   # hidden behind the hem roll
    drop_loose(obj)
    ch.parts["trousers"] = obj

    shoes, soles = [], []
    for s in ("L", "R"):
        a = L[f"ankle.{s}"]
        F = p.foot * u
        S = p.shoe_h * u
        sole_h = 0.22 * S
        x, y = a.x, a.y
        blobs = [
            c.ell((x, y - 0.42 * F, 0.5 * S), (0.215 * F, 0.32 * F, 0.5 * S), s=2.5),        # round toe box
            c.ell((x, y - 0.12 * F, 0.55 * S), (0.2 * F, 0.32 * F, 0.55 * S), s=2.5),        # instep
            c.ell((x, y + 0.13 * F, 0.55 * S), (0.18 * F, 0.2 * F, 0.55 * S), s=2.5),        # heel
            c.ell((x, y + 0.02 * F, 0.95 * S), (0.16 * F, 0.18 * F, 0.28 * S), s=2.5),       # collar
        ]
        me = c.metaball_mesh(f"shoe_{s}_mb", blobs, resolution=0.01 * u)
        sh = c.new_object(f"shoe_{s}", me, [], ch.col)
        c.remesh(sh, voxel=0.007 * u, faces=bc.BUDGET["shoe"])
        c.bisect_keep_above(sh, sole_h, fill=True)
        bm = bmesh.new()
        bm.from_mesh(sh.data)
        ring = [v.co.copy() for v in bm.verts if abs(v.co.z - sole_h) < 1e-4]
        bm.free()
        centre = sum(ring, V()) / max(1, len(ring))
        ring.sort(key=lambda q: math.atan2(q.y - centre.y, q.x - centre.x))
        n = 40
        idx = np.linspace(0, len(ring), n, endpoint=False).astype(int)
        outline = [ring[i] for i in idx]
        verts = []
        for z in (0.0, 0.25 * sole_h, sole_h * 1.05):
            grow = 0.006 * u if z < sole_h else 0.004 * u
            for q in outline:
                d = V((q.x - centre.x, q.y - centre.y, 0))
                verts.append(V((q.x, q.y, z)) + d.normalized() * grow)
        faces = [tuple(reversed(f)) for f in c.grid_faces(3, n, closed_cols=True)]
        bottom = len(verts)
        verts.append(V((centre.x, centre.y, 0.0)))
        topc = len(verts)
        verts.append(V((centre.x, centre.y, sole_h * 1.05)))
        for j in range(n):
            faces.append((bottom, (j + 1) % n, j))
            faces.append((topc, 2 * n + j, 2 * n + (j + 1) % n))
        soles.append(c.mesh_from(f"sole_{s}", verts, faces, [c.mat("sole", bc.SOLE, rough=0.8, spec=0.3)], None,
                                 ch.col, smooth=False))
        sh.data.materials.append(c.mat("shoe", bc.SHOE, rough=0.4, spec=0.5))
        shoes.append(sh)
    ch.parts["shoes"] = join_objects("chef_shoes", shoes + soles)


def drop_loose(obj: bpy.types.Object) -> int:
    """Edges with no face and lone vertices that a cut can leave (the exporter calls such a mesh invalid)."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    edges = [e for e in bm.edges if not e.link_faces]
    bmesh.ops.delete(bm, geom=edges, context="EDGES")
    verts = [v for v in bm.verts if not v.link_edges]
    bmesh.ops.delete(bm, geom=verts, context="VERTS")
    bm.to_mesh(obj.data)
    bm.free()
    return len(edges)


def join_objects(name: str, objs: list[bpy.types.Object]) -> bpy.types.Object:
    """One mesh from several objects, keeping each face's own material."""
    mats: list = []
    for obj in objs:
        for m in obj.data.materials:
            if m not in mats:
                mats.append(m)
    bm = bmesh.new()
    for obj in objs:
        remap = [mats.index(m) for m in obj.data.materials] or [0]
        tmp = bmesh.new()
        tmp.from_mesh(obj.data)
        for f in tmp.faces:
            f.material_index = remap[min(f.material_index, len(remap) - 1)]
        me = bpy.data.meshes.new("tmp")
        tmp.to_mesh(me)
        tmp.free()
        bm.from_mesh(me)
        bpy.data.meshes.remove(me)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    col = objs[0].users_collection[0]
    for obj in objs:
        bpy.data.objects.remove(obj)
    out = c.new_object(name, me, mats, col)
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    return out


# ---------------------------------------------------------------- costume details on the surfaces


def build_details(ch: bc.Chef) -> None:
    if ch.look.costume == "coat":
        build_coat_details(ch)
        return
    if ch.look.costume == "velvet":
        build_velvet_details(ch)
        return
    if ch.look.costume == "boiler":
        build_boiler_details(ch)
        return
    p = ch.p
    u = p.u
    L = ch.landmarks
    jacket = ch.parts["jacket"]
    bvh_j = c.bvh_of([jacket])
    cz, cw, cd, chh = p.chest
    wz, ww, wd, wh = p.waist
    hem = (p.crotch_z + 0.07) * u
    neck_c = V((0, ch.head_origin.y + 0.15 * u, 0))
    nr = p.neck_r * u * 1.3                              # the neck's width at its base (build_character)
    white = c.mat("jacket", bc.JACKET, rough=0.82, spec=0.3)
    red = c.mat("tomato", bc.TOMATO, rough=0.45)
    red_soft = c.mat("tomato_cloth", bc.TOMATO, rough=0.75, spec=0.3)
    pieces = []

    # the collar stands on the jacket where the neck comes out of it: find that height on the jacket itself
    q, _n = c.hit(bvh_j, V((0, neck_c.y - nr * 1.25, p.height)), (0, 0, -1))
    z_jacket = q.z if q is not None else p.shoulder_z * u
    z_top = min(max(p.shoulder_z * u + 0.2 * u, z_jacket + 0.13 * u), p.chin_z - 0.03 * u)
    z_bot = z_jacket - 0.06 * u
    gap = 0.32                                          # half the opening, radians either side of the front
    arc = np.linspace(gap, 2 * math.pi - gap, 33)
    prof = ((1.2, z_bot), (1.17, z_top - 0.012 * u), (1.12, z_top), (1.04, z_top - 0.01 * u), (1.02, z_bot))

    def drop(a: float) -> float:                         # the collar sits lower at the front, under the chin
        return 0.07 * u * ((1 + math.cos(a)) / 2) ** 2

    verts = []
    for a in arc:
        d = V((math.sin(a), -math.cos(a), 0))
        for rr, z in prof:
            verts.append(neck_c + d * (nr * rr) + V((0, 0, z if z == z_bot else z - drop(a))))
    k = len(prof)
    faces = c.grid_faces(len(arc), k, closed_cols=True)
    faces.append(tuple(range(k)))
    faces.append(tuple((len(arc) - 1) * k + i for i in reversed(range(k))))
    pieces.append(c.mesh_from("collar", verts, faces, [white], None, ch.col))
    edge = [neck_c + V((math.sin(a), -math.cos(a), 0)) * (nr * 1.15) + V((0, 0, z_top - 0.004 * u - drop(a)))
            for a in arc]
    pieces.append(polyline_tube("collar_piping", edge, 0.016 * u, red, ch.col))
    # double-breasted front: the flap edge on the wearer's left with red piping, two columns of large red buttons
    edge_x = 0.48 * cw * u
    path = []
    for t in np.linspace(0, 1, 20):
        z = z_bot - 0.02 * u + (hem + 0.01 * u - (z_bot - 0.02 * u)) * t
        x = edge_x * (0.55 + 0.45 * c.smoothstep(0.0, 0.25, t))
        q, _n = c.hit(bvh_j, (x, -2.0, z), (0, 1, 0), offset=0.004 * u)
        if q is not None:
            path.append(q)
    pieces.append(polyline_tube("placket_piping", path, 0.022 * u, red, ch.col))
    for i, z in enumerate(np.linspace((cz + 0.32) * u, (wz + 0.2) * u, 3)):
        for x in (-0.28 * cw * u, 0.28 * cw * u):
            q, n = c.hit(bvh_j, (x, -2.0, float(z)), (0, 1, 0), offset=0.01 * u)
            if q is not None:
                pieces.append(button(f"button_{i}_{x > 0}", q, n, 0.14 * u, red, ch.col))
    # the hem: one closed rolled loop at constant height (like the sleeves' rolls), the red piping just above it
    pieces.append(hem_loop(ch, bvh_j, hem + 0.012 * u, 0.028 * u, 0.012 * u, white, "hem_roll"))
    pieces.append(hem_loop(ch, bvh_j, hem + 0.044 * u, 0.014 * u, 0.006 * u, red, "hem_piping"))
    # rolled sleeves: a thick roll of cloth where the sleeve ends, then red piping on its edge
    for s in ("L", "R"):
        el, wr = L[f"elbow.{s}"], L[f"wrist.{s}"]
        axis = (wr - el).normalized()
        end = el.lerp(wr, 0.28)
        r_sleeve = p.sleeve_r * 0.95 * u
        pieces.append(ring_tube(f"cuff_{s}", end - axis * (0.03 * u), r_sleeve * 0.98, 0.075 * u, axis, white,
                                ch.col, squash=0.75))
        pieces.append(ring_tube(f"cuff_piping_{s}", end + axis * (0.035 * u), r_sleeve * 0.82, 0.02 * u, axis, red,
                                ch.col))
    # neckerchief knot at the throat
    knot_c = neck_c + V((0, -nr * 1.08, z_top - 0.035 * u - drop(0.0)))
    pieces.append(c.mesh_from("knot", *uv_sphere(knot_c, (0.07 * u, 0.045 * u, 0.06 * u)), [red_soft], None, ch.col))
    for sx in (-1, 1):
        tail = [knot_c + V((0.03 * u * sx, -0.01 * u, -0.03 * u)), knot_c + V((0.07 * u * sx, -0.03 * u, -0.1 * u))]
        pieces.append(polyline_tube(f"knot_tail_{sx}", tail, 0.03 * u, red_soft, ch.col))
    ch.parts["details"] = pieces
    build_apron(ch)


def build_coat_details(ch: bc.Chef) -> None:
    """The long coat: a soft collar open wide at the front, the front edge, three buttons, a breast pocket with two
    pens, cuffs at the wrists; then the tails to the knee and the clipboard."""
    p = ch.p
    u = p.u
    L = ch.landmarks
    jacket = ch.parts["jacket"]
    bvh_j = c.bvh_of([jacket])
    cz = p.chest[0]
    wz = p.waist[0]
    seam = c.mat("coat_seam", "#D9DED9", rough=0.8, spec=0.3)
    accent = c.mat("tomato", bc.TOMATO, rough=0.45)
    trim = c.mat("coat_trim", bc.TOMATO, rough=0.7, spec=0.3)     # the teal that trims her white coat
    pieces = []
    # the collar: a soft band round the back of the neck, open wide at the front
    neck_c = V((0, ch.head_origin.y + 0.15 * u, 0))
    nr = p.neck_r * u * 1.3
    q, _n = c.hit(bvh_j, V((0, neck_c.y + nr * 1.1, p.height)), (0, 0, -1))
    z_jacket = q.z if q is not None else p.shoulder_z * u
    arc = np.linspace(0.75, 2 * math.pi - 0.75, 29)
    prof = ((1.25, z_jacket - 0.05 * u), (1.22, z_jacket + 0.06 * u), (1.16, z_jacket + 0.075 * u),
            (1.08, z_jacket + 0.06 * u), (1.05, z_jacket - 0.05 * u))
    verts = [neck_c + V((math.sin(a), -math.cos(a), 0)) * (nr * rr) + V((0, 0, z)) for a in arc for rr, z in prof]
    k = len(prof)
    faces = c.grid_faces(len(arc), k, closed_cols=True)
    faces.append(tuple(range(k)))
    faces.append(tuple((len(arc) - 1) * k + i for i in reversed(range(k))))
    pieces.append(c.mesh_from("collar", verts, faces, [trim], None, ch.col))
    # the neckline: a rolled teal edge along both sides of the V, from one end of the collar down and up again
    bottom_z, top_z, slope = v_neck_planes(ch)
    front_y = v_neck(ch)["front_y"] * u
    edge = []
    for sx in (1, -1):
        side = []
        for z in np.linspace(bottom_z, top_z, 24):
            q, _n = c.hit(bvh_j, (sx * slope * (z - bottom_z), -2.0, float(z)), (0, 1, 0), offset=0.006 * u)
            if q is None or q.y > front_y:
                break
            side.append(q)
        edge.append(side)
    path = list(reversed(edge[0])) + edge[1][1:]
    if len(path) > 3:
        pieces.append(polyline_tube("coat_neckline", path, 0.016 * u, trim, ch.col))
    # the front edge: from the bottom of the V down to the jacket's hem, just to her left of the middle
    top_v = (cz + 0.12) * u
    hem = (p.crotch_z + 0.07) * u
    path = []
    for t in np.linspace(0, 1, 16):
        z = top_v + (hem - top_v) * t
        q, _n = c.hit(bvh_j, (0.03 * u, -2.0, z), (0, 1, 0), offset=0.004 * u)
        if q is not None:
            path.append(q)
    pieces.append(polyline_tube("coat_edge", path, 0.013 * u, trim, ch.col))
    for i, z in enumerate(np.linspace(top_v - 0.06 * u, (wz + 0.05) * u, 3)):
        q, n = c.hit(bvh_j, (0.09 * u, -2.0, float(z)), (0, 1, 0), offset=0.008 * u)
        if q is not None:
            pieces.append(button(f"coat_button_{i}", q, n, 0.08 * u, accent, ch.col))
    # a breast pocket on her left with two pens
    q, n = c.hit(bvh_j, (0.3 * u, -2.0, (cz + 0.05) * u), (0, 1, 0), offset=0.006 * u)
    if q is not None:
        f, side_, up_ = c.frame(n, V((0, 0, 1)))
        pocket = c.box(q, (0.07 * u, 0.06 * u, 0.006 * u), rot=axes_euler(up_.cross(f), up_), rounding=0.012 * u, s=2.6)
        me = c.metaball_mesh("pocket_mb", [pocket], resolution=0.004 * u)
        pieces.append(c.new_object("pocket", me, [seam], ch.col))
        across = up_.cross(f).normalized()                           # a teal band along the pocket's top
        top_ = q + up_ * (0.058 * u) + f * (0.004 * u)
        pieces.append(polyline_tube("pocket_band", [top_ - across * (0.072 * u), top_, top_ + across * (0.072 * u)],
                                    0.011 * u, trim, ch.col))
        for k_, (dx, colour) in enumerate(((-0.03, bc.TOMATO), (0.025, "#E2412E"))):
            base_ = q + V((dx * u, 0, 0.05 * u)) + n * (0.012 * u)
            pen = [c.cap(base_ - V((0, 0, 0.05 * u)), base_ + V((0, 0, 0.05 * u)), 0.011 * u, s=2.6)]
            me = c.metaball_mesh(f"pen_{k_}_mb", pen, resolution=0.003 * u)
            pieces.append(c.new_object(f"pen_{k_}", me, [c.mat(f"pen_{k_}", colour, rough=0.4)], ch.col))
    # teal cuffs at the wrists: a band that covers the sleeve's end
    for s_ in ("L", "R"):
        el, wr = L[f"elbow.{s_}"], L[f"wrist.{s_}"]
        axis = (wr - el).normalized()
        pieces.append(ring_tube(f"cuff_{s_}", wr - axis * (0.045 * u), p.sleeve_r * 0.98 * u, 0.026 * u, axis, trim,
                                ch.col, squash=1.7))
    for obj in pieces:
        if obj.type == "MESH":
            c.smooth_shade(obj.data)
    ch.parts["details"] = pieces
    build_coat_tails(ch)
    build_clipboard(ch)


def recalc_normals(obj: bpy.types.Object) -> None:
    """Faces of a closed piece turned to point outwards, whichever way its sheet was laid out."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.to_mesh(obj.data)
    bm.free()


def build_velvet_details(ch: bc.Chef) -> None:
    """The critic's short velvet jacket: a collar band round the back of the neck and wide shawl lapels down the V,
    both in a darker satin plum piped in gold; a big ivory cravat puffed at the throat with a gold pin; the front
    closing below the V with two gold buttons; a gold pocket square; a rolled hem with gold piping; gold-piped cuffs
    over ivory shirt cuffs. Then the monocle's chain and the tasting spoon."""
    p = ch.p
    u = p.u
    L = ch.landmarks
    o = ch.look.outfit
    jacket = ch.parts["jacket"]
    bvh_j = c.bvh_of([jacket])
    cz = p.chest[0]
    wz = p.waist[0]
    plum = c.mat("jacket", bc.JACKET, rough=0.82, spec=0.3)
    satin = c.mat("lapel", o["lapel"], rough=0.45, spec=0.5)
    gold = c.mat("gold", bc.TOMATO, rough=0.35, metal=0.6, spec=0.5)
    ivory = c.mat("cravat", o["cravat"], rough=0.7, spec=0.3)
    pieces = []
    # the collar band round the back of the neck, in the lapels' satin
    neck_c = V((0, ch.head_origin.y + 0.15 * u, 0))
    nr = p.neck_r * u * 1.3
    q, _n = c.hit(bvh_j, V((0, neck_c.y + nr * 1.1, p.height)), (0, 0, -1))
    z_jacket = q.z if q is not None else p.shoulder_z * u
    arc = np.linspace(0.85, 2 * math.pi - 0.85, 29)
    prof = ((1.25, z_jacket - 0.05 * u), (1.22, z_jacket + 0.07 * u), (1.15, z_jacket + 0.085 * u),
            (1.07, z_jacket + 0.07 * u), (1.04, z_jacket - 0.05 * u))
    verts = [neck_c + V((math.sin(a), -math.cos(a), 0)) * (nr * rr) + V((0, 0, z)) for a in arc for rr, z in prof]
    k = len(prof)
    faces = c.grid_faces(len(arc), k, closed_cols=True)
    faces.append(tuple(range(k)))
    faces.append(tuple((len(arc) - 1) * k + i for i in reversed(range(k))))
    pieces.append(c.mesh_from("collar", verts, faces, [satin], None, ch.col))
    # the shawl lapels: a sheet on the jacket outside each edge of the V, widest on the chest, gold on its outer edge
    bottom_z, top_z, slope = v_neck_planes(ch)
    front_y = v_neck(ch)["front_y"] * u
    cols = 6
    for sx in (1, -1):
        grid, norms = [], []
        for z in np.linspace(bottom_z, top_z, 24):
            tz = (z - bottom_z) / (top_z - bottom_z)
            w = 0.17 * u * c.smoothstep(0.0, 0.45, tz) * (1 - 0.3 * c.smoothstep(0.65, 1.0, tz)) + 0.012 * u
            row_p, row_n = [], []
            for t in np.linspace(0, 1, cols):
                x = sx * (slope * (z - bottom_z) - 0.004 * u + w * t)
                q, n = c.hit(bvh_j, (x, -2.0, float(z)), (0, 1, 0))
                if q is None or q.y > front_y + 0.05 * u:
                    break
                row_p.append(tuple(q + n * (0.006 * u)))
                row_n.append(tuple(n))
            if len(row_p) < cols:
                break
            grid.append(row_p)
            norms.append(row_n)
        if len(grid) < 3:
            continue
        outer, normals = np.array(grid), np.array(norms)
        verts, faces = c.solid_sheet(outer, normals, 0.008 * u)
        lapel = c.mesh_from(f"lapel_{sx}", verts, faces, [satin], None, ch.col)
        recalc_normals(lapel)
        pieces.append(lapel)
        edge = [V(outer[r, -1]) + V(normals[r, -1]) * (0.002 * u) for r in range(len(outer))]
        pieces.append(polyline_tube(f"lapel_piping_{sx}", edge, 0.011 * u, gold, ch.col))
    # the cravat: a knot at the throat and a puff over the waistcoat in the top of the V, with a gold pin
    bvh_h = c.bvh_of([ch.parts["head"]])
    q, _n = c.hit(bvh_h, (0, -2.0, (p.shoulder_z + 0.05) * u), (0, 1, 0))
    throat = q if q is not None else V((0, neck_c.y - nr, (p.shoulder_z + 0.05) * u))

    def front_at(z: float) -> Vector:
        q, _n = c.hit(bvh_j, (0, -2.0, z), (0, 1, 0))
        return q if q is not None else V((0, throat.y, z))

    knot = throat + V((0, -0.045 * u, 0))
    top_puff = front_at((p.shoulder_z - 0.1) * u) + V((0, -0.06 * u, 0))
    low_puff = front_at((p.shoulder_z - 0.3) * u) + V((0, -0.04 * u, 0))
    blobs = [c.ell(knot, (0.1 * u, 0.07 * u, 0.07 * u), s=2.4),
             c.cap(knot, top_puff, 0.075 * u, s=2.4),              # the knot runs into the puff: one piece of cloth
             c.ell(top_puff, (0.18 * u, 0.095 * u, 0.12 * u), s=2.4),
             c.ell(low_puff, (0.1 * u, 0.065 * u, 0.11 * u), s=2.4)]
    for sx in (-1, 1):                                   # the puff falls in two soft folds either side
        blobs.append(c.ell(top_puff.lerp(low_puff, 0.5) + V((0.085 * u * sx, -0.01 * u, 0)),
                           (0.085 * u, 0.065 * u, 0.13 * u), rot=(0, 0.35 * sx, 0), s=2.4))
    me = c.metaball_mesh("cravat_mb", blobs, resolution=0.008 * u)
    cravat = c.new_object("cravat", me, [ivory], ch.col)
    c.remesh(cravat, voxel=0.007 * u, relax=3, faces=700)
    pieces.append(cravat)
    pin_at = c.hit(c.bvh_of([cravat]), (0, -2.0, top_puff.z), (0, 1, 0))[0]
    if pin_at is not None:
        pieces.append(c.mesh_from("cravat_pin", *uv_sphere(pin_at, (0.022 * u, 0.016 * u, 0.022 * u)), [gold], None,
                                  ch.col))
    # the front closes below the V: the edge of the right panel, and two gold buttons
    hem = (p.crotch_z + 0.07) * u
    path = []
    for t in np.linspace(0, 1, 14):
        z = bottom_z + (hem - bottom_z) * t
        q, _n = c.hit(bvh_j, (0.05 * u, -2.0, z), (0, 1, 0), offset=0.004 * u)
        if q is not None:
            path.append(q)
    if len(path) > 3:
        pieces.append(polyline_tube("front_edge", path, 0.012 * u, satin, ch.col))
    for i, z in enumerate(np.linspace(bottom_z - 0.1 * u, (wz - 0.05) * u, 2)):
        q, n = c.hit(bvh_j, (-0.01 * u, -2.0, float(z)), (0, 1, 0), offset=0.008 * u)
        if q is not None:
            pieces.append(button(f"button_{i}", q, n, 0.11 * u, gold, ch.col))
    # a gold pocket square peeking out of the breast pocket on his left, over a satin welt
    q, n = c.hit(bvh_j, (0.47 * p.chest[1] * u + 0.12 * u, -2.0, (cz + 0.04) * u), (0, 1, 0), offset=0.004 * u)
    if q is not None:
        f, side_, up_ = c.frame(n, V((0, 0, 1)))
        across = up_.cross(f).normalized()
        pieces.append(polyline_tube("pocket_welt", [q - across * (0.07 * u), q, q + across * (0.07 * u)], 0.01 * u,
                                    satin, ch.col))
        tips = [c.ell(q + across * (dx * u) + up_ * (0.035 * u) + f * (0.004 * u), (0.022 * u, 0.008 * u, 0.04 * u),
                      rot=(0, tilt, 0), s=2.4)
                for dx, tilt in ((-0.035, 0.35), (0.0, 0.0), (0.035, -0.35))]
        me = c.metaball_mesh("pocket_square_mb", tips, resolution=0.004 * u)
        sq = c.new_object("pocket_square", me, [gold], ch.col)
        c.remesh(sq, voxel=0.004 * u, faces=160)
        pieces.append(sq)
    # the hem: a rolled velvet loop with gold piping above it
    pieces.append(hem_loop(ch, bvh_j, hem + 0.012 * u, 0.026 * u, 0.012 * u, plum, "hem_roll"))
    pieces.append(hem_loop(ch, bvh_j, hem + 0.042 * u, 0.012 * u, 0.006 * u, gold, "hem_piping"))
    # cuffs: gold piping round the sleeve's end, an ivory shirt cuff showing past it
    for s_ in ("L", "R"):
        el, wr = L[f"elbow.{s_}"], L[f"wrist.{s_}"]
        axis = (wr - el).normalized()
        pieces.append(ring_tube(f"cuff_piping_{s_}", wr - axis * (0.05 * u), p.sleeve_r * 0.98 * u, 0.014 * u, axis,
                                gold, ch.col))
        pieces.append(ring_tube(f"shirt_cuff_{s_}", wr + axis * (0.01 * u), p.wrist_r * 1.55 * u, 0.026 * u, axis,
                                ivory, ch.col, squash=1.5))
    for obj in pieces:
        if obj.type == "MESH":
            c.smooth_shade(obj.data)
    ch.parts["details"] = pieces
    build_monocle_chain(ch)
    build_spoon(ch)


VEST = {"gap": 0.045, "v_half": 0.22, "v_drop": 0.1, "bands": ((0.02, 0.1), (-0.27, 0.1)), "braces": (0.22, 0.33)}
# head units: how far the vest stands off the suit, the V's half width at the top and how far below the chest line
# it ends, the two reflective bands (centre against the waist line, width) and the braces' inner and outer x


def vest_blobs(ch: bc.Chef) -> list[dict]:
    """The jacket's torso (jacket_blobs without the arms), each form a little larger: the vest over the suit."""
    p = ch.p
    u = p.u
    g = VEST["gap"]
    cz, cw, cd, chh = p.chest
    wz, ww, wd, wh = p.waist
    pz, pw, pd, ph = p.pelvis
    blobs = [
        c.ell((0, 0.04 * u, cz * u), ((cw + g) * u, (cd + g) * u, (chh + g) * u), s=2.5),
        c.ell((0, 0.03 * u, (cz + 0.28) * u), ((cw * 0.98 + g) * u, (cd * 0.85 + g) * u, (chh * 0.42 + g) * u), s=3.0),
        c.ell((0, -cd * 0.42 * u, (cz + 0.12) * u), ((cw * 0.72 + g) * u, (cd * 0.6 + g) * u, (chh * 0.5 + g) * u),
              s=3.0),
        c.ell((0, -(0.01 + p.belly / 2) * u, wz * u), ((ww + g) * u, (wd + p.belly / 2 + g) * u, (wh + g) * u), s=2.5),
        c.ell((0, -0.01 * u, pz * u), ((pw * 1.06 + g) * u, (pd * 1.1 + g) * u, (ph * 1.5 + g) * u), s=2.5),
    ]
    for sx in (1, -1):
        blobs.append(c.ell((sx * p.shoulder_half * 0.5 * u, 0.04 * u, (p.shoulder_z - 0.08) * u),
                           ((p.shoulder_half * 0.55 + g) * u, (cd * 0.55 + g) * u, (0.12 + g) * u),
                           rot=(0, 0.3 * sx, 0), s=3.0))
    return blobs


def build_vest(ch: bc.Chef) -> bpy.types.Object:
    """The hi-vis vest: the torso a little larger, cut level at the hip, round the neck, open in a V at the front and
    round each arm; two silver reflective bands round the body and two braces over the shoulders, front and back.
    Every colour edge and the armholes are cut along planes first, so they are straight."""
    p = ch.p
    u = p.u
    me = c.metaball_mesh("vest_mb", vest_blobs(ch), resolution=0.012 * u)
    obj = c.new_object("vest", me, [c.mat("vest", bc.TOMATO, rough=0.7, spec=0.3, emission=0.15),
                                    c.mat("reflect", ch.look.outfit["reflect"], rough=0.3, metal=0.4, spec=0.6)],
                       ch.col)
    c.remesh(obj, voxel=0.008 * u, relax=3, faces=2600)
    c.bisect_keep_above(obj, (p.crotch_z + 0.02) * u)
    wz = p.waist[0]
    v_bottom = (p.chest[0] - VEST["v_drop"]) * u
    v_top = (p.shoulder_z + 0.1) * u
    slope = VEST["v_half"] * u / (v_top - v_bottom)
    neck_c = V((0, ch.head_origin.y + 0.15 * u, 0))
    neck_r = p.neck_r * u * 1.3 * 1.25
    bands = [((wz + c0 - w / 2) * u, (wz + c0 + w / 2) * u) for c0, w in VEST["bands"]]
    x_in, x_out = VEST["braces"][0] * u, VEST["braces"][1] * u
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    planes = [((0, 0, v_bottom), (1, 0, -slope)), ((0, 0, v_bottom), (-1, 0, -slope))]
    planes += [((0, 0, z), (0, 0, 1)) for lo, hi in bands for z in (lo, hi)]
    planes += [((x, 0, 0), (1, 0, 0)) for x in (-x_out, -x_in, x_in, x_out)]
    arm_x = p.shoulder_half * 0.82 * u                 # the armholes: straight down from the shoulder to the armpit
    armpit_z = (p.shoulder_z - 0.55) * u
    planes += [((x, 0, 0), (1, 0, 0)) for x in (-arm_x, arm_x)] + [((0, 0, armpit_z), (0, 0, 1))]
    for co, no in planes:
        geom = bm.verts[:] + bm.edges[:] + bm.faces[:]
        bmesh.ops.bisect_plane(bm, geom=geom, plane_co=co, plane_no=no, clear_inner=False, clear_outer=False)
    drop = []
    for f in bm.faces:
        q = f.calc_center_median()
        in_v = q.y < 0 and q.z > v_bottom and abs(q.x) < slope * (q.z - v_bottom)
        in_neck = V((q.x - neck_c.x, q.y - neck_c.y, 0)).length < neck_r and q.z > (p.shoulder_z - 0.2) * u
        in_arm = abs(q.x) > arm_x and q.z > armpit_z
        if in_v or in_neck or in_arm:
            drop.append(f)
            continue
        on_band = any(lo < q.z < hi for lo, hi in bands)
        on_brace = q.z > bands[0][1] and x_in < abs(q.x) < x_out
        f.material_index = 1 if (on_band or on_brace) else 0
    bmesh.ops.delete(bm, geom=drop, context="FACES")
    bm.to_mesh(obj.data)
    bm.free()
    c.smooth_shade(obj.data)
    return obj


def build_boiler_details(ch: bc.Chef) -> None:
    """The inspector's one-piece boiler suit (the jacket and trousers in one blue): a turned-down collar with
    pointed ends, a zip down the front, elastic cuffs; over it the hi-vis vest; then the probe thermometer in her right
    hand on a coiled lead from a reader clipped at her right hip."""
    p = ch.p
    u = p.u
    L = ch.landmarks
    o = ch.look.outfit
    jacket = ch.parts["jacket"]
    bvh_j = c.bvh_of([jacket])
    blue = c.mat("jacket", bc.JACKET, rough=0.82, spec=0.3)
    zip_mat = c.mat("zip", o["zip"], rough=0.3, metal=0.7, spec=0.6)
    pieces = [build_vest(ch)]
    # the collar: a band standing round the neck that turns down over itself, its two front ends long points
    neck_c = V((0, ch.head_origin.y + 0.15 * u, 0))
    nr = p.neck_r * u * 1.3
    q, _n = c.hit(bvh_j, V((0, neck_c.y + nr * 1.1, p.height)), (0, 0, -1))
    z_jacket = q.z if q is not None else p.shoulder_z * u
    gap = 0.22
    arc = np.linspace(gap, 2 * math.pi - gap, 41)
    prof = ((1.0, -0.05), (1.03, 0.05), (1.07, 0.1), (1.16, 0.095), (1.3, 0.04), (1.42, -0.03))
    outer = np.zeros((len(prof), len(arc), 3))
    normals = np.zeros((len(prof), len(arc), 3))
    for j, a in enumerate(arc):
        d = V((math.sin(a), -math.cos(a), 0))
        end = max(0.0, math.cos(a)) ** 6                 # 1 at the front ends
        drop = 0.05 * u * ((1 + math.cos(a)) / 2) ** 2    # lower at the front, under the chin
        for i, (rr, dz) in enumerate(prof):
            fall = i / (len(prof) - 1)
            reach = 1.0 + 0.25 * end * fall
            z = z_jacket + dz * u - drop - 0.14 * u * end * fall ** 2
            outer[i, j] = neck_c + d * (nr * rr * reach) + V((0, 0, z))
            up = c.smoothstep(0.3, 0.6, fall)
            normals[i, j] = (d * (1 - 0.6 * up) + V((0, 0, 1)) * up).normalized()
    verts, faces = c.solid_sheet(outer, normals, 0.014 * u)
    collar = c.mesh_from("collar", verts, faces, [blue], None, ch.col)
    recalc_normals(collar)
    pieces.append(collar)
    # the zip: down the front from the collar into the vest's V and on under the vest
    path = []
    for z in np.linspace(z_jacket - 0.04 * u, p.waist[0] * u, 14):
        q, _n = c.hit(bvh_j, (0, -2.0, float(z)), (0, 1, 0), offset=0.006 * u)
        if q is not None:
            path.append(q)
    if len(path) > 1:
        pieces.append(polyline_tube("zip", path, 0.009 * u, zip_mat, ch.col))
    # elastic cuffs gathering the sleeves at the wrists
    for s_ in ("L", "R"):
        el, wr = L[f"elbow.{s_}"], L[f"wrist.{s_}"]
        axis = (wr - el).normalized()
        pieces.append(ring_tube(f"cuff_{s_}", wr - axis * (0.04 * u), p.sleeve_r * 0.9 * u, 0.03 * u, axis, blue,
                                ch.col, squash=1.4))
    for obj in pieces:
        if obj.type == "MESH":
            c.smooth_shade(obj.data)
    ch.parts["details"] = pieces
    build_probe(ch)


PROBE = {"handle": 0.27, "handle_r": 0.032, "spike": 0.3, "coil_r": 0.022, "pitch": 0.045, "wire_r": 0.0055}
# head units: the probe's handle length and radius, the steel spike's length, the lead's coil radius and pitch, the
# wire's radius


def build_probe(ch: bc.Chef) -> None:
    """A probe thermometer: a dark handle held along her right palm, a yellow collar, a steel spike past the
    fingertips; a coiled lead from the handle's end to a reader clipped at her right hip, sagging between them."""
    p = ch.p
    u = p.u
    o = ch.look.outfit
    P = PROBE
    wrist, fwd, side, up = hand_frame(ch, -1)
    Lh = p.hand * u
    h0 = wrist + fwd * (0.22 * Lh) - up * (0.12 * Lh)
    h1 = h0 + fwd * (P["handle"] * u)
    tip = h1 + fwd * (P["spike"] * u)
    dark = c.mat("probe", o["probe"], rough=0.5, spec=0.4)
    steel = c.mat("steel", o["steel"], rough=0.25, metal=0.9, spec=0.6)
    yellow = c.mat("probe_collar", bc.TOMATO, rough=0.5, spec=0.4)
    handle = c.metaball_mesh("probe_handle_mb", [c.cap(h0, h1, P["handle_r"] * u, s=2.4)], resolution=0.005 * u)
    handle_obj = c.new_object("probe_handle", handle, [dark], ch.col)
    c.remesh(handle_obj, voxel=0.005 * u, faces=240)
    collar = ring_tube("probe_collar", h1, P["handle_r"] * 0.75 * u, P["handle_r"] * 0.45 * u, fwd, yellow, ch.col,
                       seg=16, ring=6)
    spike_path = [h1 + fwd * (P["spike"] * u * t) for t in np.linspace(0, 1, 6)]
    radii = [0.011 * u * (1 - 0.8 * t ** 2) for t in np.linspace(0, 1, 6)]
    sv, sf = c.sweep(spike_path, [up] * 6, radii, radii, ring=8)
    spike = c.mesh_from("probe_spike", sv, sf, [steel], None, ch.col)
    probe = join_objects("chef_probe", [handle_obj, collar, spike])
    c.smooth_shade(probe.data)
    ch.parts["probe"] = probe
    # the reader on the right hip: a rounded box with a pale screen, clipped to the vest's hem
    bvh = c.bvh_of([ch.parts["jacket"]])
    z = (p.pelvis[0] - 0.02) * u
    q, n = c.hit(bvh, V((-2.0, -0.04 * u, z)), (1, 0, 0))
    q = q if q is not None else V((-(p.pelvis[1] + 0.1) * u, -0.04 * u, z))
    centre = q + V((-1, 0, 0)) * ((VEST["gap"] + 0.06) * u)
    body = c.metaball_mesh("probe_reader_mb", [c.box(centre, (0.035 * u, 0.075 * u, 0.12 * u), rounding=0.025 * u,
                                                     s=2.5)], resolution=0.006 * u)
    reader = c.new_object("probe_reader_body", body, [dark], ch.col)
    c.remesh(reader, voxel=0.006 * u, faces=300)
    screen = c.mesh_from("probe_screen", *uv_sphere(centre + V((-0.036 * u, 0, 0.035 * u)),
                                                   (0.006 * u, 0.05 * u, 0.04 * u), rings=4, seg=10),
                         [c.mat("screen", "#B8D8C2", rough=0.3, emission=0.3, spec=0.5)], None, ch.col)
    clip = polyline_tube("probe_clip", [centre + V((0.03 * u, 0, 0.1 * u)), centre + V((0.05 * u, 0, 0.15 * u))],
                         0.01 * u, steel, ch.col)
    reader_obj = join_objects("chef_probe_reader", [reader, screen, clip])
    c.smooth_shade(reader_obj.data)
    ch.parts["probe_reader"] = reader_obj
    # the coiled lead: a helix round a sagging curve from the reader's foot to the handle's end
    a = centre + V((0, 0, -0.12 * u))
    b = h0 - fwd * (0.02 * u)
    ctrl = (a + b) / 2 + V((0, -0.05 * u, -0.38 * u))
    pts = [a * (1 - t) ** 2 + ctrl * (2 * t * (1 - t)) + b * t * t for t in np.linspace(0, 1, 200)]
    lengths = np.concatenate([[0.0], np.cumsum([(q2 - q1).length for q1, q2 in zip(pts[:-1], pts[1:])])])
    total = float(lengths[-1])
    turns = max(4, int(total / (P["pitch"] * u)))
    n = turns * 8
    path = []
    for k in range(n + 1):
        s_ = total * k / n
        i = min(int(np.searchsorted(lengths, s_)), len(pts) - 1)
        i = max(i, 1)
        t_dir = (pts[i] - pts[i - 1]).normalized()
        nrm = t_dir.cross(V((0, 0, 1)))
        nrm = nrm.normalized() if nrm.length > 1e-6 else V((1, 0, 0))
        bi = t_dir.cross(nrm).normalized()
        ang = 2 * math.pi * k / 8
        ramp = c.smoothstep(0.0, 0.04, s_ / total) * c.smoothstep(1.0, 0.96, s_ / total)   # straight at both ends
        path.append(pts[i] + (nrm * math.cos(ang) + bi * math.sin(ang)) * (P["coil_r"] * u * ramp))
    ups = [V((0, 0, 1))] * len(path)
    rad = [P["wire_r"] * u] * len(path)
    lv, lf = c.sweep(path, ups, rad, rad, ring=6)
    lead = c.mesh_from("chef_probe_lead", lv, lf, [dark], None, ch.col)
    c.smooth_shade(lead.data)
    ch.parts["probe_lead"] = lead
    ch.lead_ends = (a, b)


def lead_weights(ch: bc.Chef, rig: bpy.types.Object, obj: bpy.types.Object) -> None:
    """The lead follows the hips at the reader and the right hand at the probe, blended along its length, so the
    coil stretches when the arm moves."""
    a, b = ch.lead_ends
    ab = b - a
    groups = {n: obj.vertex_groups.new(name=n) for n in ("hips", "hand.R")}
    for v in obj.data.vertices:
        t = min(max((v.co - a).dot(ab) / ab.length_squared, 0.0), 1.0)
        w = c.smoothstep(0.1, 0.9, t)
        if 1 - w > 1e-4:
            groups["hips"].add([v.index], 1 - w, "REPLACE")
        if w > 1e-4:
            groups["hand.R"].add([v.index], w, "REPLACE")
    bind(rig, obj)


def build_monocle_chain(ch: bc.Chef) -> None:
    """A thin gold chain from the monocle's ring: it hangs down in front of the cheek and curves in to a gold clip on
    his right lapel. Kept a little off the skin and the jacket; it casts no shadow."""
    u = ch.p.u
    p = ch.p
    a = bc.monocle_anchor(ch)
    bvh_j = c.bvh_of([ch.parts["jacket"]])
    q, n = c.hit(bvh_j, (-0.27 * u, -2.0, (p.chest[0] + 0.18) * u), (0, 1, 0))
    end = q + n * (0.012 * u) if q is not None else a + V((0, 0, -0.6 * u))
    ctrl = V((a.x, a.y - 0.02 * u, end.z + 0.08 * u))          # straight down under the ring, then in to the lapel
    bvh = c.bvh_of([ch.parts["head"], ch.parts["jacket"]])
    path = []
    for t in np.linspace(0, 1, 22):
        pt = a * (1 - t) ** 2 + ctrl * (2 * t * (1 - t)) + end * (t * t)
        hit_co, normal, _i, d = bvh.find_nearest(pt)
        if hit_co is not None and 0.0 < t < 1.0:
            inside = (pt - hit_co).dot(normal) < 0
            if inside or d < 0.02 * u:
                pt = hit_co + normal * (0.02 * u)
        path.append(pt)
    gold = c.mat("monocle", ch.look.monocle, rough=0.3, metal=0.8, spec=0.5)
    pieces = [polyline_tube("monocle_chain_link", path, 0.0055 * u, gold, ch.col),
              c.mesh_from("monocle_clip", *uv_sphere(end, (0.018 * u, 0.012 * u, 0.026 * u)), [gold], None, ch.col)]
    chain = join_objects("chef_monocle_chain", pieces)
    c.smooth_shade(chain.data)
    chain.visible_shadow = False
    ch.parts["monocle_chain"] = chain


def chain_weights(ch: bc.Chef, rig: bpy.types.Object, obj: bpy.types.Object) -> None:
    """The chain follows the head above the jaw and the chest at the lapel, with the neck between."""
    u = ch.p.u
    top, low = ch.p.chin_z + 0.25 * u, (ch.p.shoulder_z - 0.05) * u
    groups = {n: obj.vertex_groups.new(name=n) for n in ("head", "neck", "chest")}
    for v in obj.data.vertices:
        t = c.smoothstep(low, top, v.co.z)                   # 1 high on the face, 0 at the lapel
        head, chest = max(0.0, 2 * t - 1), max(0.0, 1 - 2 * t)
        neck = 1.0 - head - chest
        for name, w in (("head", head), ("neck", neck), ("chest", chest)):
            if w > 1e-4:
                groups[name].add([v.index], w, "REPLACE")
    bind(rig, obj)


def build_spoon(ch: bc.Chef) -> None:
    """His silver tasting spoon, held in the right hand: the handle along the palm, the bowl past the fingertips."""
    u = ch.p.u
    wrist, fwd, side, up = hand_frame(ch, -1)
    Lh = ch.p.hand * u
    h0 = wrist + fwd * (0.3 * Lh) - up * (0.12 * Lh)
    h1 = wrist + fwd * (Lh + 0.06 * u) - up * (0.12 * Lh)
    bowl = h1 + fwd * (0.07 * u)
    blobs = [c.cap(h0, h1, 0.013 * u, s=2.4),
             c.ell(bowl, (0.045 * u, 0.072 * u, 0.017 * u), rot=axes_euler(side, fwd), s=2.4)]
    me = c.metaball_mesh("spoon_mb", blobs, resolution=0.004 * u)
    spoon = c.new_object("chef_spoon", me, [c.mat("spoon", "#C9CCD2", rough=0.22, metal=0.9, spec=0.6)], ch.col)
    c.remesh(spoon, voxel=0.004 * u, faces=300)
    ch.parts["spoon"] = spoon


def build_coat_tails(ch: bc.Chef) -> None:
    """The coat below the waist: hanging from the widest point above, open at the front, flaring a little and
    ending just below the knee, with a few soft folds."""
    p = ch.p
    u = p.u
    bvh = c.bvh_of([ch.parts["jacket"], ch.parts["trousers"]])
    top = (p.waist[0] - 0.05) * u
    bottom = (p.knee_z + 0.06) * u
    hem = (p.crotch_z + 0.07) * u                                       # the jacket's hem, under the tails
    cols, rows = 49, 15
    zs = np.linspace(top, bottom, rows)
    # the front opening: almost closed down to the jacket's hem, then opening to the knee (0 = straight ahead)
    opening = 0.07 + 0.38 * np.clip((hem - zs) / (hem - bottom), 0, 1) ** 0.8
    thetas = opening[:, None] + (2 * math.pi - 2 * opening[:, None]) * np.linspace(0, 1, cols)[None, :]
    radii = np.zeros((rows, cols))
    reach = 1.2 * max(p.chest[1], p.waist[1], p.pelvis[1]) * u
    for k, z in enumerate(zs):
        for j in range(cols):
            th = float(thetas[k, j])
            d = V((math.sin(th), -math.cos(th), 0))
            q, _n = c.hit(bvh, V((0, 0.0, z)) + d * (1.5 * u), -d)
            rad = (V((q.x, q.y, 0))).length if q is not None else 0.0
            radii[k, j] = rad if rad < reach else 0.0
    radii = np.maximum.accumulate(radii, axis=0)
    depth = np.linspace(0, 1, rows)[:, None]
    radii = radii + 0.02 * u + depth ** 1.4 * 0.13 * u                  # flaring a little more towards the knee
    radii = radii + depth ** 1.2 * 0.012 * u * np.cos(thetas * 6.0)
    for _ in range(2):
        radii[:, 1:-1] = (radii[:, :-2] + 2 * radii[:, 1:-1] + radii[:, 2:]) / 4
    outer = np.zeros((rows, cols, 3))
    normals = np.zeros((rows, cols, 3))
    for k in range(rows):
        for j in range(cols):
            th = float(thetas[k, j])
            d = np.array((math.sin(th), -math.cos(th), 0.0))
            outer[k, j] = d * radii[k, j] + np.array((0, 0, zs[k]))
            normals[k, j] = d
    verts, faces = c.solid_sheet(outer, normals, 0.012 * u)
    tails = c.mesh_from("chef_coat_tails", verts, faces, [c.mat("jacket", bc.JACKET, rough=0.82, spec=0.3)], None,
                        ch.col)
    # the two front edges and the hem trimmed in teal
    trim = c.mat("coat_trim", bc.TOMATO, rough=0.7, spec=0.3)
    pieces = [tails]
    for j in (0, cols - 1):
        path = [V(outer[k, j] - normals[k, j] * 0.006 * u) for k in range(rows)]
        pieces.append(polyline_tube(f"coat_front_{j}", path, 0.014 * u, trim, ch.col))
    hem_path = [V(outer[rows - 1, j] - normals[rows - 1, j] * 0.006 * u) for j in range(cols)]
    pieces.append(polyline_tube("coat_hem", hem_path, 0.012 * u, trim, ch.col))
    ch.parts["apron"] = join_objects("chef_coat_tails", pieces)


def build_clipboard(ch: bc.Chef) -> None:
    """Her clipboard, held by its top edge in the left hand against the palm: a board, a sheet of paper, a clip."""
    u = ch.p.u
    wrist, fwd, side, up = hand_frame(ch, 1)
    Lh = ch.p.hand * u
    centre = wrist + fwd * (0.45 * Lh + 0.3 * u) - up * (0.09 * Lh)
    rot = axes_euler(side, fwd)
    board = c.box(centre, (0.2 * u, 0.28 * u, 0.008 * u), rot=rot, rounding=0.015 * u, s=2.6)
    paper = c.box(centre - up * (0.014 * u) + fwd * (0.02 * u), (0.17 * u, 0.23 * u, 0.002 * u), rot=rot,
                  rounding=0.004 * u, s=2.6)
    clip = c.box(centre - fwd * (0.27 * u) - up * (0.018 * u), (0.07 * u, 0.025 * u, 0.012 * u), rot=rot,
                 rounding=0.008 * u, s=2.6)
    parts = []
    for name, blob, colour, rough in (("board", board, "#7DBFA9", 0.6), ("paper", paper, "#FBFAF5", 0.9),
                                      ("clip", clip, "#9AA3A8", 0.3)):
        me = c.metaball_mesh(f"clipboard_{name}_mb", [blob], resolution=0.004 * u)
        o = c.new_object(f"clipboard_{name}", me, [c.mat(f"clipboard_{name}", colour, rough=rough,
                                                          metal=0.6 if name == "clip" else 0.0)], ch.col)
        c.remesh(o, voxel=0.004 * u, faces=200)
        parts.append(o)
    ch.parts["clipboard"] = join_objects("chef_clipboard", parts)


def uv_sphere(centre: Vector, semi, rings: int = 8, seg: int = 14):
    verts = [centre + V((0, 0, semi[2]))]
    for i in range(1, rings):
        th = math.pi * i / rings
        for j in range(seg):
            ph = 2 * math.pi * j / seg
            verts.append(centre + V((math.sin(th) * math.cos(ph) * semi[0], math.sin(th) * math.sin(ph) * semi[1],
                                     math.cos(th) * semi[2])))
    verts.append(centre - V((0, 0, semi[2])))
    faces = []
    for j in range(seg):
        faces.append((0, 1 + j, 1 + (j + 1) % seg))
    for i in range(rings - 2):
        for j in range(seg):
            a, b = 1 + i * seg + j, 1 + i * seg + (j + 1) % seg
            faces.append((a, a + seg, b + seg, b))
    last = len(verts) - 1
    for j in range(seg):
        faces.append((last, 1 + (rings - 2) * seg + (j + 1) % seg, 1 + (rings - 2) * seg + j))
    return verts, faces


def ring_tube(name: str, centre: Vector, major: float, minor: float, axis: Vector, mat, col, *, seg: int = 32,
              ring: int = 8, squash: float = 1.0) -> bpy.types.Object:
    f, side, up = c.frame(axis, V((0, 0, 1)) if abs(axis.z) < 0.9 else V((1, 0, 0)))
    verts = []
    for j in range(seg):
        a = 2 * math.pi * j / seg
        radial = side * math.cos(a) + up * math.sin(a)
        for k in range(ring):
            b = 2 * math.pi * k / ring
            verts.append(centre + radial * (major + minor * math.cos(b)) + f * (minor * squash * math.sin(b)))
    faces = c.grid_faces(seg, ring, closed_cols=True)
    faces += [(((seg - 1) * ring + k), ((seg - 1) * ring + (k + 1) % ring), (k + 1) % ring, k) for k in range(ring)]
    return c.mesh_from(name, verts, faces, [mat], None, col)


def polyline_tube(name: str, path: list[Vector], radius: float, mat, col) -> bpy.types.Object:
    ups = []
    for i in range(len(path)):
        t = (path[min(i + 1, len(path) - 1)] - path[max(i - 1, 0)]).normalized()
        ups.append(V((0, -1, 0)) if abs(t.y) < 0.9 else V((0, 0, 1)))
    verts, faces = c.sweep(path, ups, [radius] * len(path), [radius] * len(path), ring=8)
    return c.mesh_from(name, verts, faces, [mat], None, col)


def button(name: str, at: Vector, normal: Vector, size: float, mat, col) -> bpy.types.Object:
    f, side, up = c.frame(normal, V((0, 0, 1)))
    verts, faces = uv_sphere(V((0, 0, 0)), (size / 2, size / 2, size * 0.18), rings=6, seg=14)
    rot = Matrix((side, up, f)).transposed()
    verts = [at + rot @ v for v in verts]
    return c.mesh_from(name, verts, faces, [mat], None, col)


def hem_loop(ch: bc.Chef, bvh, z: float, radius: float, out: float, mat, name: str) -> bpy.types.Object:
    """A closed ring tube round the jacket at one height, following its outline (smoothed), `out` off the cloth."""
    u = ch.p.u
    n = 64
    radii = []
    for j in range(n):
        a = 2 * math.pi * j / n
        d = V((math.sin(a), -math.cos(a), 0))
        q, _n = c.hit(bvh, V((0, 0, z)) + d * (1.5 * u), -d)
        radii.append(V((q.x, q.y, 0)).length if q is not None else 0.5 * u)
    radii = np.array(radii)
    for _ in range(3):
        radii = (np.roll(radii, 1) + 2 * radii + np.roll(radii, -1)) / 4
    ring = 10
    verts = []
    for j in range(n):
        a = 2 * math.pi * j / n
        d = V((math.sin(a), -math.cos(a), 0))
        centre = V((0, 0, z)) + d * (radii[j] + out)
        for k in range(ring):
            b = 2 * math.pi * k / ring
            verts.append(centre + d * (radius * math.cos(b)) + V((0, 0, radius * 0.9 * math.sin(b))))
    faces = c.grid_faces(n, ring, closed_cols=True)
    faces += [((n - 1) * ring + k, (n - 1) * ring + (k + 1) % ring, (k + 1) % ring, k) for k in range(ring)]
    return c.mesh_from(name, verts, faces, [mat], None, ch.col)


def build_apron(ch: bc.Chef) -> None:
    """A short waist apron: tied at the waist (a tie round the body, a bow at the back), hanging from the widest point
    below the tie with a slight flare and a few soft folds that grow towards the hem."""
    p = ch.p
    u = p.u
    bvh = c.bvh_of([ch.parts["jacket"], ch.parts["trousers"]])
    top = p.waist[0] * u
    bottom = (p.crotch_z - 0.6 * (p.crotch_z - p.knee_z)) * u
    cols, rows = 33, 14
    thetas = np.linspace(-1.3, 1.3, cols)
    zs = np.linspace(top, bottom, rows)
    radii = np.zeros((rows, cols))
    reach = 1.25 * max(p.chest[1], p.waist[1], p.pelvis[1]) * u      # anything further out is an arm, not the body
    for j, th in enumerate(thetas):
        d = V((math.sin(th), -math.cos(th), 0))
        for k, z in enumerate(zs):
            q, _n = c.hit(bvh, V((0, 0.0, z)) + d * (1.5 * u), -d)
            rad = (V((q.x, q.y, 0))).length if q is not None else 0.0
            radii[k, j] = rad if rad < reach else 0.0
    radii = np.maximum.accumulate(radii, axis=0)            # hang straight down from the widest point above
    depth = np.linspace(0, 1, rows)[:, None]
    radii = radii + 0.024 * u + depth ** 1.5 * 0.05 * u          # clearance, so the jacket never pokes through
    radii = radii + depth ** 1.2 * 0.016 * u * np.cos(thetas[None, :] * 5.5)    # soft folds, deeper at the hem
    for _ in range(2):
        radii[:, 1:-1] = (radii[:, :-2] + 2 * radii[:, 1:-1] + radii[:, 2:]) / 4
    outer = np.zeros((rows, cols, 3))
    normals = np.zeros((rows, cols, 3))
    for k in range(rows):
        for j, th in enumerate(thetas):
            d = np.array((math.sin(th), -math.cos(th), 0.0))
            outer[k, j] = d * radii[k, j] + np.array((0, 0, zs[k]))
            normals[k, j] = d
    verts, faces = c.solid_sheet(outer, normals, 0.012 * u)
    sheet = (rows - 1) * (cols - 1)
    fm = []
    for i in range(len(faces)):
        row = (i % sheet) // (cols - 1) if i < 2 * sheet else -1
        fm.append(1 if (row >= rows - 3 and i < sheet) else 0)   # a white stripe near the hem, outside only
    apron = c.mesh_from("chef_apron", verts, faces, [c.mat("apron", bc.TOMATO, rough=0.7, spec=0.3),
                                                     c.mat("apron_band", bc.JACKET, rough=0.8, spec=0.3)], fm, ch.col)
    # the tie: a band round the waist over the apron's top edge, and a bow at the back
    path = []
    bvh2 = c.bvh_of([ch.parts["jacket"]])
    for j in range(41):
        a = 2 * math.pi * j / 40
        d = V((math.sin(a), -math.cos(a), 0))
        q, n = c.hit(bvh2, V((0, 0, top + 0.01 * u)), d)            # from inside the torso: never a sleeve
        path.append(q + d * (0.03 * u) if q is not None else V((0, 0, top)))
    red = c.mat("apron", bc.TOMATO, rough=0.7, spec=0.3)
    tie = [polyline_tube("apron_tie", path, 0.022 * u, red, ch.col)]
    back = path[20]
    tie.append(c.mesh_from("apron_knot", *uv_sphere(back + V((0, 0.02 * u, 0)), (0.04 * u, 0.03 * u, 0.035 * u)),
                           [red], None, ch.col))
    for sx in (-1, 1):
        loop = [back + V((0.02 * u * sx, 0.02 * u, 0.01 * u)), back + V((0.1 * u * sx, 0.04 * u, 0.05 * u)),
                back + V((0.12 * u * sx, 0.04 * u, -0.02 * u)), back + V((0.03 * u * sx, 0.025 * u, -0.01 * u))]
        tie.append(polyline_tube(f"apron_bow_{sx}", loop, 0.02 * u, red, ch.col))
        tail = [back + V((0.02 * u * sx, 0.03 * u, -0.02 * u)), back + V((0.06 * u * sx, 0.04 * u, -0.16 * u))]
        tie.append(polyline_tube(f"apron_tail_{sx}", tail, 0.018 * u, red, ch.col))
    ch.parts["apron"] = join_objects("chef_apron_all", [apron] + tie)


# ---------------------------------------------------------------- rig


def build_rig(ch: bc.Chef) -> bpy.types.Object:
    L = ch.landmarks
    u = ch.p.u
    arm_data = bpy.data.armatures.new("chef_rig")
    rig = bpy.data.objects.new("chef_rig", arm_data)
    ch.col.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    rig.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    eb = arm_data.edit_bones

    def bone(name, head, tail, parent=None, deform=True, connect=False):
        b = eb.new(name)
        b.head, b.tail = head, tail
        b.use_deform = deform
        if parent:
            b.parent = eb[parent]
            b.use_connect = connect
        return b

    bone("root", V((0, 0, 0)), V((0, 0.25 * u, 0)), deform=False)
    bone("hips", L["pelvis"], L["waist"], "root")
    bone("spine", L["waist"], L["chest"], "hips", connect=True)
    bone("chest", L["chest"], L["neck"], "spine", connect=True)
    bone("neck", L["neck"], L["head"], "chest", connect=True)
    bone("head", L["head"], L["crown"], "neck", connect=True)
    for sx, s in ((1, "L"), (-1, "R")):
        centre, fwd, _side, _up, r = bc.eye_frame(ch, sx)
        bone(f"eye.{s}", centre, centre + fwd * (r * 1.6), "head")
        bone(f"clavicle.{s}", L[f"clavicle.{s}"], L[f"shoulder.{s}"], "chest")
        bone(f"upper_arm.{s}", L[f"shoulder.{s}"], L[f"elbow.{s}"], f"clavicle.{s}", connect=True)
        bone(f"forearm.{s}", L[f"elbow.{s}"], L[f"wrist.{s}"], f"upper_arm.{s}", connect=True)
        wrist, fwd, side, up = hand_frame(ch, sx)
        Lh = ch.p.hand * u
        hb = bone(f"hand.{s}", wrist, wrist + fwd * (0.48 * Lh), f"forearm.{s}", connect=True)
        hb.align_roll(up)
        for name, chain in hand_points(ch, sx).items():
            parent_name = f"hand.{s}"
            for i in range(len(chain) - 1):
                b = bone(f"{name}_{i + 1:02d}.{s}", chain[i], chain[i + 1], parent_name, connect=i > 0)
                b.align_roll(up)
                parent_name = b.name
        bone(f"thigh.{s}", L[f"hip.{s}"], L[f"knee.{s}"], "hips")
        bone(f"shin.{s}", L[f"knee.{s}"], L[f"ankle.{s}"], f"thigh.{s}", connect=True)
        bone(f"foot.{s}", L[f"ankle.{s}"], L[f"ball.{s}"], f"shin.{s}", connect=True)
        bone(f"toe.{s}", L[f"ball.{s}"], L[f"toe.{s}"], f"foot.{s}", connect=True)
    bpy.ops.object.mode_set(mode="OBJECT")
    ch.parts["rig"] = rig
    return rig


def auto_weights(rig: bpy.types.Object, obj: bpy.types.Object) -> None:
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    obj.select_set(True)
    rig.select_set(True)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.parent_set(type="ARMATURE_AUTO")


def head_weights(ch: bc.Chef, rig: bpy.types.Object, obj: bpy.types.Object) -> None:
    """The head skin, written directly: bone heat finds no solution through the mouth's inside, and the head needs
    only three bones. The head bone holds everything from the jaw line up as one solid block; the neck is the one
    long gradient, head to neck to chest down to the collar. The face moves on shape keys."""
    q = ch.local(np.array([tuple(v.co) for v in obj.data.vertices]))
    y, z = q[:, 1], q[:, 2]
    s = z - 0.35 * y                                  # tilted: the chin and jaw line count as head, the throat not
    head = np.array([c.smoothstep(-0.02, 0.12, float(v)) for v in s])
    chest = np.array([c.smoothstep(-0.2, -0.42, float(v)) for v in z])
    chest = np.minimum(chest, 1 - head)
    neck = np.clip(1 - head - chest, 0, 1)
    groups = {n: obj.vertex_groups.new(name=n) for n in ("head", "neck", "chest")}
    for i in range(len(q)):
        for name, w in (("head", head[i]), ("neck", neck[i]), ("chest", chest[i])):
            if w > 1e-4:
                groups[name].add([i], float(w), "REPLACE")
    bind(rig, obj)


def pin_hem(ch: bc.Chef, obj: bpy.types.Object) -> None:
    """The jacket's lowest band belongs to the pelvis alone, so the thighs can never pull the hem apart; above it the
    automatic weights take over within a short band."""
    u = ch.p.u
    hem = (ch.p.crotch_z + 0.07) * u
    names = {g.index: g.name for g in obj.vertex_groups}
    hips = obj.vertex_groups.get("hips") or obj.vertex_groups.new(name="hips")
    for v in obj.data.vertices:
        t = c.smoothstep(hem + 0.22 * u, hem + 0.06 * u, v.co.z)
        if t <= 0:
            continue
        old = {names[g.group]: g.weight for g in v.groups}
        if old and max(old, key=old.get).startswith(ARM_BONES):
            continue                                  # a long sleeve's end hangs this low too: it stays on the arm
        for name, w in old.items():
            if name != "hips":
                obj.vertex_groups[name].add([v.index], w * (1 - t), "REPLACE")
        hips.add([v.index], t + (1 - t) * old.get("hips", 0.0), "REPLACE")


def apron_weights(ch: bc.Chef, rig: bpy.types.Object, obj: bpy.types.Object, bottom: float | None = None) -> None:
    """The apron in three vertical strips: the centre strip on the pelvis only; the side strips blend towards their
    thigh, with at most 0.35 thigh weight at the hem and none above the middle of the panel. The tie and the bow are
    on the pelvis."""
    p = ch.p
    u = p.u
    top = p.waist[0] * u
    bottom = bottom if bottom is not None else (p.crotch_z - 0.6 * (p.crotch_z - p.knee_z)) * u
    groups = {n: obj.vertex_groups.new(name=n) for n in ("hips", "thigh.L", "thigh.R")}
    for v in obj.data.vertices:
        f = min(max((top - v.co.z) / (top - bottom), 0.0), 1.0)          # 0 at the waist, 1 at the hem
        side = c.smoothstep(0.15 * u, 0.3 * u, abs(v.co.x))
        t = 0.35 * side * c.smoothstep(0.5, 1.0, f)
        groups["hips"].add([v.index], 1.0 - t, "REPLACE")
        if t > 1e-4:
            groups["thigh.L" if v.co.x > 0 else "thigh.R"].add([v.index], t, "REPLACE")
    bind(rig, obj)


def limit_influences(obj: bpy.types.Object, most: int = 4) -> int:
    """glTF carries four bone influences per vertex and Babylon.js uses four: keep each vertex's four strongest and
    normalise them, so Blender's renders deform exactly as the game will. Returns how many vertices lost some."""
    names = {g.index: g for g in obj.vertex_groups}
    trimmed = 0
    for v in obj.data.vertices:
        ws = sorted(((g.weight, g.group) for g in v.groups if g.weight > 0.0), reverse=True)
        if not ws:
            continue
        keep, drop = ws[:most], ws[most:]
        for _w, gi in drop:
            names[gi].remove([v.index])
        total = sum(w for w, _gi in keep) or 1.0
        for w, gi in keep:
            names[gi].add([v.index], w / total, "REPLACE")
        trimmed += 1 if drop else 0
    return trimmed


def rigid(rig: bpy.types.Object, obj: bpy.types.Object, bone: str) -> None:
    vg = obj.vertex_groups.new(name=bone)
    vg.add(list(range(len(obj.data.vertices))), 1.0, "REPLACE")
    bind(rig, obj)


def bind(rig: bpy.types.Object, obj: bpy.types.Object) -> None:
    obj.parent = rig
    mod = obj.modifiers.new("Armature", "ARMATURE")
    mod.object = rig


ARM_BONES = ("clavicle", "upper_arm", "forearm", "hand", "thumb", "index", "middle", "ring", "pinky")


def transfer_weights(rig: bpy.types.Object, srcs: list[bpy.types.Object], dst: bpy.types.Object, k: int = 6,
                     skip: tuple[str, ...] = ()) -> None:
    """Copy skin weights from weighted surfaces to a detail sitting on them (nearest vertices, inverse distance).
    Bones whose names start with anything in `skip` are left out and the rest renormalised: the apron must not
    follow a sleeve that happens to hang near it."""
    table = []                                   # (position, {group: weight})
    for src in srcs:
        names = {g.index: g.name for g in src.vertex_groups}
        for v in src.data.vertices:
            table.append((src.matrix_world @ v.co, {names[g.group]: g.weight for g in v.groups}))
    kd = KDTree(len(table))
    for i, (co, _w) in enumerate(table):
        kd.insert(co, i)
    kd.balance()
    groups = {}
    for v in dst.data.vertices:
        acc: dict[str, float] = {}
        total = 0.0
        for _co, i, d in kd.find_n(dst.matrix_world @ v.co, k):
            w = 1.0 / max(d, 1e-4)
            total += w
            for name, gw in table[i][1].items():
                if skip and name.startswith(skip):
                    continue
                acc[name] = acc.get(name, 0.0) + gw * w
        total = sum(acc.values()) or 1.0
        for name, w in acc.items():
            if w / total > 0.01:
                if name not in groups:
                    groups[name] = dst.vertex_groups.new(name=name)
                groups[name].add([v.index], w / total, "REPLACE")
    bind(rig, dst)


def side_weights(rig: bpy.types.Object, obj: bpy.types.Object) -> None:
    """Shoes: each shoe follows its foot (toe box partly the toe bone)."""
    groups = {n: obj.vertex_groups.new(name=n) for n in ("foot.L", "foot.R", "toe.L", "toe.R")}
    rig_bones = rig.data.bones
    for v in obj.data.vertices:
        s = "L" if v.co.x > 0 else "R"
        ball_y = rig_bones[f"toe.{s}"].head_local.y
        t = c.smoothstep(ball_y + 0.03, ball_y - 0.03, v.co.y)
        groups[f"foot.{s}"].add([v.index], 1 - t, "REPLACE")
        if t > 0:
            groups[f"toe.{s}"].add([v.index], t, "REPLACE")
    bind(rig, obj)


def weight_report(ch: bc.Chef) -> dict:
    """A good map is solid with a narrow band at the joint: for each deforming bone, how many
    vertices carry a weight between 0.1 and 0.9, and how far those lie from the nearest joint (either end of the
    bone), in head units. A large distance means a soft smear across the part instead of a band at the joint."""
    rig = ch.parts["rig"]
    u = ch.p.u
    out: dict = {}
    for part in ("head", "arms", "jacket", "trousers"):
        obj = ch.parts[part]
        names = {g.index: g.name for g in obj.vertex_groups}
        for v in obj.data.vertices:
            for g in v.groups:
                if 0.1 < g.weight < 0.9:
                    bone = rig.data.bones.get(names[g.group])
                    if bone is None:
                        continue
                    d = min((v.co - bone.head_local).length, (v.co - bone.tail_local).length) / u
                    row = out.setdefault(f"{part}:{bone.name}", [0, 0.0, 0.0])
                    row[0] += 1
                    row[1] += d
                    row[2] = max(row[2], d)
    return {k: {"blended": n, "mean distance from joint, heads": round(s / n, 2), "furthest, heads": round(m, 2)}
            for k, (n, s, m) in sorted(out.items())}


# ---------------------------------------------------------------- assembly


def build_body(ch: bc.Chef) -> None:
    ch.landmarks = landmarks(ch)
    build_arms(ch)
    build_jacket(ch)
    build_trousers_and_shoes(ch)
    build_details(ch)
    rig = build_rig(ch)
    for name in ("arms", "jacket", "trousers"):
        auto_weights(rig, ch.parts[name])
    head_weights(ch, rig, ch.parts["head"])
    for name in ("face", "hair", "hat", "glasses", "hairband", "monocle"):
        if name in ch.parts:
            rigid(rig, ch.parts[name], "head")
    rigid(rig, ch.parts["chef_eye_L"], "eye.L")
    rigid(rig, ch.parts["chef_eye_R"], "eye.R")
    side_weights(rig, ch.parts["shoes"])
    details = join_objects("chef_details", ch.parts.pop("details"))
    ch.parts["details"] = details
    pin_hem(ch, ch.parts["jacket"])
    transfer_weights(rig, [ch.parts["jacket"]], details)
    if ch.look.costume == "coat":
        apron_weights(ch, rig, ch.parts["apron"], bottom=(ch.p.knee_z + 0.06) * ch.p.u)
        rigid(rig, ch.parts["clipboard"], "hand.L")
    elif ch.look.costume == "velvet":
        rigid(rig, ch.parts["spoon"], "hand.R")
        chain_weights(ch, rig, ch.parts["monocle_chain"])
    elif ch.look.costume == "boiler":
        rigid(rig, ch.parts["probe"], "hand.R")
        rigid(rig, ch.parts["probe_reader"], "hips")
        lead_weights(ch, rig, ch.parts["probe_lead"])
    else:
        apron_weights(ch, rig, ch.parts["apron"])
    trimmed = {name: limit_influences(obj) for name, obj in ch.parts.items()
               if getattr(obj, "type", None) == "MESH" and obj.vertex_groups}
    print("INFLUENCES limited to 4:", {k: v for k, v in trimmed.items() if v})
