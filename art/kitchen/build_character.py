"""Fridge Wars prototype character: Rocco Fiamma, the Head Chef, built from scratch at about four heads tall.

Run headless from the repository root (Blender 4.5 LTS, not 5.x):
    "C:/Program Files/Blender Foundation/Blender 4.5/blender.exe" -b --factory-startup -P art/kitchen/build_character.py

Writes var/kitchen/characters/chef.blend and chef.glb (development only; nothing goes into the served assets until
he has been checked).

Order of work: the proportions are written as numbers first
(PROPORTIONS; `numbers()` prints the table), then the body as about a dozen separate spindles (the mannequin, rendered
with a head ruler before any clothes), then the head from two forms smoothed into one before any feature goes on,
then features, a real mouth (lip ring, cavity, both dental arches, a tongue), the face's shape keys
(face_rig.py), costume, rig and weights.

Style (the game's art direction): a large smooth cranium with the face set low, big
simple ears at mid-height, thick solid brows, thick upper lids whose dark edge covers the top third of a large iris,
a small nose with two nostril wings, a short simple mouth, hair as a cap with a dozen bent clumps, flat colours with a
little pink on nose, cheeks and ears. Blender works in metres with z up and the character facing -y (his left at +x);
the glTF export turns it to y up, facing +z.
"""

from __future__ import annotations

import argparse
import math
import sys
from dataclasses import dataclass, field
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cast  # noqa: E402
import charlib as c  # noqa: E402
import face_rig as fr  # noqa: E402

V = Vector
REPO = Path(__file__).resolve().parents[2]
OUT = REPO / "var" / "kitchen" / "characters"

# ---------------------------------------------------------------- palette (white and tomato red)

SKIN = "#EEBE9F"
SKIN_ROSE = "#E9A08C"
LIP = "#D8877C"
LID_LOWER = "#ECB49A"      # the lower lid takes the under-eye skin's slight rose
HAIR = "#3A2218"
BROW = HAIR                # the brows' colour; the hair's unless the look names one
JACKET = "#F3EFE7"
TOMATO = "#E2412E"
TOP = TOMATO               # the top under an open coat (the Nutritionist); the accent unless the look names one
TROUSERS = "#353843"
SHOE = "#24222A"
SOLE = "#4B4752"
HAT = "#FAF8F3"
IRIS = "#6A4127"
PUPIL = "#160F0C"
SCLERA = "#FBF8F1"
LASH = "#2A1912"
MOUTH = "#5C2228"          # the mouth's inside: flat dark red-brown, a little self-lit so it never goes grey
TEETH = "#FDF7EA"          # warm white, a little self-lit so it stays white inside the mouth
GUM = "#D56A74"
TONGUE = "#D8636C"


# ---------------------------------------------------------------- proportions, written as numbers first


@dataclass
class Proportions:
    key: str
    label: str
    height: float            # floor to crown (without the hat), metres
    heads: float             # height / head height
    # body landmarks in head units (u = height / heads), z from the floor
    shoulder_z: float        # top of the shoulder line
    shoulder_half: float     # x of the shoulder joint
    chest: tuple             # rib cage: (z, half width, half depth, half height)
    waist: tuple             # the abdomen: (z, half width, half depth, half height)
    pelvis: tuple
    crotch_z: float
    hip_half: float
    knee_z: float
    ankle_z: float
    thigh_r: float
    calf_r: float
    upper_arm: float
    forearm: float
    hand: float              # wrist to fingertip
    sleeve_r: float
    forearm_r: float
    wrist_r: float
    foot: float
    shoe_h: float
    arm_angle: float = 38.0  # modelling pose: upper arm angle from vertical, degrees
    neck_r: float = 0.24
    hat_height: float = 0.72  # band to top of the toque, before the profile's own band
    belly: float = 0.08      # the abdomen pushed forward at the navel: a small belly line from the side

    @property
    def u(self) -> float:
        return self.height / self.heads

    @property
    def chin_z(self) -> float:
        return self.height - self.u

    def numbers(self) -> dict[str, float]:
        """The proportion table, in heads and metres."""
        u = self.u
        torso = self.shoulder_z - self.crotch_z
        shoulders = 2 * (self.shoulder_half + self.sleeve_r * 1.15)
        return {
            "heads tall": self.heads,
            "crown height, m": self.height,
            "head (chin to crown), m": round(u, 3),
            "shoulder width, heads": round(shoulders, 2),
            "shoulder width, m": round(shoulders * u, 3),
            "chest width / waist width": round(self.chest[1] / self.waist[1], 2),
            "hand length, heads": self.hand,
            "hand length, m": round(self.hand * u, 3),
            "hand length / face (chin to brow)": round(self.hand / 0.68, 2),
            "foot length, heads": self.foot,
            "foot length, m": round(self.foot * u, 3),
            "leg / torso (crotch height / shoulder to crotch)": round(self.crotch_z / torso, 2),
            "arm length (shoulder to fingertip), heads": round(self.upper_arm + self.forearm + self.hand, 2),
            "navel (middle of the abdomen), heads / m": (self.waist[0], round(self.waist[0] * u, 3)),
            "bottom of the rib cage at the front, heads / m": (round(self.chest[0] - 0.6 * self.chest[3], 2),
                                                               round((self.chest[0] - 0.6 * self.chest[3]) * u, 3)),
            "worktop 0.925 m, heads": round(0.925 / u, 2),
        }


PROPORTIONS = {
    # One chef at about 4.0 heads, between the earlier options (A 4.75, B 3.3). The
    # landmarks below the chin are interpolated between them as shares of the body (t = 0.48 from B towards A); the
    # crown height stays at A's 1.74 m so the 0.925 m worktop meets him at the bottom of the rib cage. The head is
    # slightly exaggerated and the body compact but believable. This table is the base for
    # the whole cast: each character varies the shapes, and the head count by no more than a little.
    "chef": Proportions(
        key="chef", label="Rocco, 4.0 heads", height=1.74, heads=4.0,
        shoulder_z=2.82, shoulder_half=0.67, chest=(2.36, 0.75, 0.49, 0.53), waist=(1.84, 0.59, 0.45, 0.38),
        pelvis=(1.55, 0.59, 0.42, 0.3), crotch_z=1.37, hip_half=0.285, knee_z=0.73, ankle_z=0.15,
        thigh_r=0.275, calf_r=0.205, upper_arm=0.66, forearm=0.6, hand=0.66, sleeve_r=0.21, forearm_r=0.19,
        wrist_r=0.115, foot=0.76, shoe_h=0.245, arm_angle=39.0, neck_r=0.24, hat_height=0.72,
    ),
    # Dr Juniper Lake, the Nutritionist: on the same table, a little taller in heads (4.2) and slimmer. A smaller rib
    # cage over a small waist, no belly, longer legs (1.03 against his 0.94), smaller hands and feet, a slender
    # upright neck. Her worktop meets her at the lower ribs too. Her own build, not his:
    # shoulders 1.35 heads (his 1.82), upper arms and forearms about two thirds of his thickness in metres, the rib
    # cage narrower again and the waist taken in, so the coat reads as an hourglass-ish column against his block.
    "nutritionist": Proportions(
        key="nutritionist", label="Juniper, 4.2 heads", height=1.70, heads=4.2,
        shoulder_z=3.0, shoulder_half=0.5, chest=(2.52, 0.55, 0.4, 0.5), waist=(2.02, 0.42, 0.31, 0.36),
        pelvis=(1.72, 0.56, 0.4, 0.3), crotch_z=1.52, hip_half=0.27, knee_z=0.8, ankle_z=0.15,
        thigh_r=0.245, calf_r=0.185, upper_arm=0.7, forearm=0.62, hand=0.6, sleeve_r=0.15, forearm_r=0.138,
        wrist_r=0.09, foot=0.66, shoe_h=0.2, arm_angle=35.0, neck_r=0.2, hat_height=0.72, belly=0.0,
    ),
    # Montague Velour, the Food Critic (planned 2026-12-05 against the two above): the shortest (3.8 heads, 1.62 m),
    # an egg: a narrower rib cage (chest/waist 0.82) over a big round belly pushed forward, short thin legs (leg/torso
    # 0.83, thin calves), sloping shoulders of about 1.5 heads, soft arms about 0.9 of Rocco's held out over the belly.
    "critic": Proportions(
        key="critic", label="Montague, 3.8 heads", height=1.62, heads=3.8,
        shoulder_z=2.68, shoulder_half=0.54, chest=(2.22, 0.62, 0.5, 0.46), waist=(1.68, 0.76, 0.6, 0.44),
        pelvis=(1.38, 0.64, 0.48, 0.3), crotch_z=1.2, hip_half=0.27, knee_z=0.64, ankle_z=0.14,
        thigh_r=0.235, calf_r=0.16, upper_arm=0.6, forearm=0.55, hand=0.62, sleeve_r=0.19, forearm_r=0.165,
        wrist_r=0.105, foot=0.7, shoe_h=0.22, arm_angle=42.0, neck_r=0.23, hat_height=0.72, belly=0.2,
    ),
    # Inspector Ida Frost, the Pantry Inspector (planned 2026-12-05 against all three): the tallest (4.4 heads, 1.80
    # m), a straight column (chest/waist 1.12, no belly), level shoulders of about 1.45 heads, the longest legs
    # (leg/torso 1.15), a long slender neck, long thin arms (2 heads) about Juniper's thickness, chunky boots.
    "inspector": Proportions(
        key="inspector", label="Ida, 4.4 heads", height=1.80, heads=4.4,
        shoulder_z=3.12, shoulder_half=0.56, chest=(2.62, 0.56, 0.4, 0.52), waist=(2.08, 0.5, 0.34, 0.38),
        pelvis=(1.8, 0.52, 0.38, 0.3), crotch_z=1.67, hip_half=0.25, knee_z=0.9, ankle_z=0.17,
        thigh_r=0.225, calf_r=0.17, upper_arm=0.74, forearm=0.66, hand=0.6, sleeve_r=0.15, forearm_r=0.135,
        wrist_r=0.088, foot=0.72, shoe_h=0.3, arm_angle=34.0, neck_r=0.19, hat_height=0.72, belly=0.0,
    ),
}

# Triangle budget per part (polygons after the voxel rebuild; decimation gives about twice as many triangles).
BUDGET = {"head": 3200, "hair": 1500, "arms": 4500, "jacket": 3200, "trousers": 2000, "shoe": 600,
          "upper_teeth": 520, "lower_teeth": 440, "gum": 180, "tongue": 220}


@dataclass
class Chef:
    p: Proportions
    col: bpy.types.Collection
    mouth: str = "real"                              # "real" (cut, with teeth and tongue) or "decal" (for comparison)
    head_origin: Vector = field(default_factory=Vector)
    parts: dict = field(default_factory=dict)       # name -> object
    landmarks: dict = field(default_factory=dict)   # name -> Vector (joints for the rig)
    rig: fr.FaceRig | None = None
    head_rest: np.ndarray | None = None             # modelled skin positions (lips apart), world
    mouth_parts: dict = field(default_factory=dict)  # name -> (rest verts world, faces, material index)
    keys: dict = field(default_factory=dict)        # key name -> mix of single actions
    correctives: dict = field(default_factory=dict)  # key name -> (state, viseme)
    corrective_sizes: dict = field(default_factory=dict)
    symmetry: dict = field(default_factory=dict)
    jaw_w: np.ndarray | None = None                 # the jaw patch weight of every skin vertex
    polys: list | None = None                       # the skin's triangles, for a surface per key
    skin_srgb: list = field(default_factory=list)   # the skin's vertex colours (sRGB), for the lids
    look: cast.Look = field(default_factory=lambda: cast.CAST["chef"])
    states: dict = field(default_factory=dict)      # the ten states, scaled by the character's expressiveness

    def H(self, x: float, y: float, z: float) -> Vector:
        """Head-local point (head units, chin at z=0, crown at z=1, face towards -y) to world."""
        return self.head_origin + V((x, y, z)) * self.p.u

    def local(self, pts: np.ndarray) -> np.ndarray:
        return (np.asarray(pts) - np.array(self.head_origin)) / self.p.u

    def world(self, q: np.ndarray) -> np.ndarray:
        return np.array(self.head_origin) + np.asarray(q) * self.p.u


# ---------------------------------------------------------------- head: two forms, smoothed, then features


def head_base_blobs(ch: Chef) -> list[dict]:
    """Cranium and jaw (with chin, brow ridge and muzzle as part of those forms), eye sockets carved in."""
    H = ch.H
    u = ch.p.u
    lk = ch.look
    cx, cy, cz = lk.cranium
    jw, cn = lk.jaw_width, lk.chin
    b = [
        c.ell(H(0, 0.06, 0.585), (0.425 * cx * u, 0.44 * cy * u, 0.415 * cz * u), s=3.0),   # a large cranium
        c.ell(H(0, -0.03, 0.32), (0.33 * jw * u, 0.29 * u, 0.29 * u), s=3.0),            # jaw and cheeks, set low
        c.ell(H(0, -0.165, 0.125 + 0.03 * (1 - cn)), (0.165 * cn * u, 0.135 * cn * u, 0.11 * cn * u), s=3.0),  # chin
        c.ell(H(0, -0.25, 0.23), (0.17 * u, 0.1 * u, 0.105 * u), s=3.5),            # muzzle the mouth sits in
    ]
    ex, es = EYE["x"] / EYE_BASE["x"], EYE["r"] / EYE_BASE["r"]       # the look's eye spread and size
    for sx in (-1, 1):
        # cheekbone pads bring the skin up round the lower half of the eye, so the ball never stands out below it
        b.append(c.ell(H(0.165 * ex * sx, -0.27, 0.375), (0.11 * jw * u, 0.055 * u, 0.06 * u), s=3.0))
        # a shallow socket under the brow only
        b.append(c.ell(H(0.17 * ex * sx, -0.44, 0.52), (0.11 * es * u, 0.08 * u, 0.06 * u), s=3.0, neg=True))
    return b


def front_profile(ch: Chef, obj: bpy.types.Object) -> tuple[np.ndarray, np.ndarray]:
    """y of the skin on the mouth line for x across the mouth, in head units (before the mouth is cut)."""
    bvh = c.bvh_of([obj])
    m = fr.MOUTH
    xs = np.linspace(-0.26, 0.26, 53)
    ys = []
    for x in xs:
        z = m.z + m.curve * min(abs(x), m.w) ** 2
        p, _n = c.hit(bvh, ch.H(float(x), -2.0, z), (0, 1, 0))
        ys.append((p.y - ch.head_origin.y) / ch.p.u if p is not None else -0.3)
    return xs, np.array(ys)


def lip_blobs(ch: Chef, xs: np.ndarray, ys: np.ndarray) -> list[dict]:
    """A thin upper lip and one continuous soft lower-lip pad, each a chain of capsules following the curve of the
    muzzle and thinning towards the corners (no separate knobs)."""
    u = ch.p.u
    m = fr.MOUTH
    out = []
    full = ch.look.lower_lip
    for dz, dy, r0, span in ((0.013, 0.012, 0.011, 0.8), (-0.019 - 0.006 * (full - 1), 0.012 + 0.006 * (full - 1),
                                                           0.019 * full, 0.72)):
        pts = []
        for t in np.linspace(-1, 1, 9):
            x = float(t) * span * m.w
            y = float(np.interp(x, xs, ys))
            z = m.z + m.curve * x * x + dz
            pts.append((ch.H(x, y + dy, z), r0 * (1 - 0.55 * float(t) ** 2)))
        for (a, ra), (b, rb) in zip(pts[:-1], pts[1:], strict=True):
            out.append(c.cap(a, b, (ra + rb) / 2 * u, s=3.0))
    return out


def build_head(ch: Chef) -> bpy.types.Object:
    u = ch.p.u
    H = ch.H
    base = c.metaball_mesh("chef_head_base_mb", head_base_blobs(ch), resolution=0.012 * u)
    base_obj = c.new_object("head_base_tmp", base, [], ch.col)
    c.remesh(base_obj, voxel=0.008 * u, relax=20)                     # one clean rounded shape before features
    xs, ys = front_profile(ch, base_obj)
    parts = [base_obj.data.copy()]
    bpy.data.objects.remove(base_obj)
    # a small rounded nose with two nostril wings, and a short bridge stepping down from the brow
    k = ch.look.nose
    nw, nl = ch.look.nose_width, ch.look.nose_length
    lift = 0.06 * max(k - 1.0, 0.0)              # a nose larger than Rocco's sits higher, clear of the grin
    out = 0.05 * (nl - 1.0)                      # a longer nose stands further out, its tip a little lower
    parts.append(c.metaball_mesh("chef_nose_mb", [
        c.ell(H(0, -0.39 + 0.03 * (1 - k) - out, 0.355 + lift - 0.4 * out), (0.064 * k * nw * u, 0.066 * k * u,
                                                                              0.068 * k * u), s=3.5),
        c.ell(H(0, -0.355 + 0.02 * (1 - k) - 0.6 * out, 0.44 - 0.04 * (1 - k) + lift),
              (0.04 * k * nw * u, 0.045 * k * u, 0.075 * k * nl * u), s=3.5),
        c.ell(H(0.058 * k * nw, -0.35 - 0.3 * out, 0.33 + lift), (0.034 * k * nw * u, 0.03 * k * u, 0.028 * k * u),
              s=4.0),
        c.ell(H(-0.058 * k * nw, -0.35 - 0.3 * out, 0.33 + lift), (0.034 * k * nw * u, 0.03 * k * u, 0.028 * k * u),
              s=4.0)],
        resolution=0.007 * u))
    if ch.mouth == "real":                       # the decal is judged on the smooth muzzle it was made for
        parts.append(c.metaball_mesh("chef_lips_mb", lip_blobs(ch, xs, ys), resolution=0.006 * u))
    # big simple ears: discs with one scooped hollow, at mid-height behind the jaw
    for sx in (-1, 1):
        parts.append(c.metaball_mesh(f"chef_ear_{sx}_mb", [
            c.ell(H(0.39 * sx, 0.1, 0.45), (0.05 * u, 0.125 * ch.look.ears * u, 0.165 * ch.look.ears * u),
                  rot=(0, 0, -0.35 * sx), s=4.0),
            c.ell(H(0.435 * sx, 0.09, 0.45), (0.032 * u, 0.078 * ch.look.ears * u, 0.105 * ch.look.ears * u),
                  rot=(0, 0, -0.35 * sx), s=4.0, neg=True)], resolution=0.008 * u))
    # the neck: wider at the base, narrower at the top, leaning forward into the skull
    # the neck: almost as wide as the jaw, wider again at the collar, leaning forward into the skull
    nr = ch.p.neck_r * u
    k = ch.p.neck_r / 0.24                         # the fill under the jaw follows the neck's own width
    parts.append(c.metaball_mesh("chef_neck_mb", [
        c.cap(H(0, 0.15, -0.5), H(0, 0.12, -0.15), nr * 1.3, s=3.0),
        c.cap(H(0, 0.12, -0.15), H(0, 0.07, 0.3), nr * 1.12, s=3.0),
        c.ell(H(0, 0.06, 0.04), (0.3 * k * u, 0.2 * k * u, 0.12 * k * u), s=3.0),
        c.ell(H(0, -0.1, 0.03), (0.14 * k * u, 0.12 * k * u, 0.07 * k * u), s=3.0)], resolution=0.012 * u))
    me = c.join_meshes("chef_head", parts)
    obj = c.new_object("chef_head", me, [c.mat("skin", "#FFFFFF", rough=0.6, vertex_colour=True, spec=0.3)], ch.col)
    c.remesh(obj, voxel=0.006 * u, smooth=0.4, smooth_iter=2, faces=BUDGET["head"])
    smooth_cheeks(ch, obj)
    xs, ys = front_profile(ch, obj)
    ch.rig = fr.FaceRig(xs, ys)
    if ch.mouth == "real":
        cut_mouth(ch, obj)
        roll_lip_rim(ch, obj)
    symmetrize(obj)
    smooth_chin(ch, obj)
    drop_duplicate_faces(obj)
    ch.head_rest = np.array([tuple(v.co) for v in obj.data.vertices])
    paint_skin(ch, obj)
    ch.parts["head"] = obj
    return obj


def smooth_cheeks(ch: Chef, obj: bpy.types.Object, passes: int = 12) -> None:
    """The cheeks and the muzzle as one simple rounded mass: a volume-keeping (Taubin) smooth limited to that region,
    before the mouth is cut and the keys are made. The nose, the lips and the eyes are left alone; the blush is
    colour only."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.verts.ensure_lookup_table()
    q = ch.local(np.array([tuple(v.co) for v in bm.verts]))
    w = np.zeros(len(q))
    for sx in (-1, 1):
        for centre, radius in (((0.2 * sx, -0.27, 0.3), 0.14), ((0.12 * sx, -0.3, 0.2), 0.08),
                               ((0.17 * sx, -0.3, 0.37), 0.08)):
            w = np.maximum(w, np.exp(-(np.linalg.norm(q - np.array(centre), axis=1) / radius) ** 2))
    # the join of the chin and the neck fill, so chin and under-jaw are one surface
    w = np.maximum(w, np.exp(-(np.linalg.norm(q - np.array((0.0, -0.13, 0.03)), axis=1) / 0.09) ** 2))
    w *= fr.sstep(0.08, 0.12, np.linalg.norm(q - np.array((0, -0.39, 0.35)), axis=1))      # not the nose
    lips = (np.abs(q[:, 0]) < 0.14) & (np.abs(q[:, 2] - fr.MOUTH.z) < 0.04)
    w[lips] *= 0.2
    for sx in (-1, 1):                                                                   # not the eyes
        w *= fr.sstep(0.12, 0.17, np.linalg.norm(q - np.array((EYE["x"] * sx, -0.33, 0.45)), axis=1))
    w = np.clip(w * 1.2, 0, 1)
    nbrs = [[e.other_vert(v).index for e in v.link_edges] for v in bm.verts]
    co = np.array([tuple(v.co) for v in bm.verts])
    for _ in range(passes):
        for lam in (0.5, -0.53):
            avg = np.array([co[n].mean(axis=0) if n else co[i] for i, n in enumerate(nbrs)])
            co = co + (lam * w)[:, None] * (avg - co)
    for v, p in zip(bm.verts, co, strict=True):
        v.co = p
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()


def smooth_chin(ch: Chef, obj: bpy.types.Object, passes: int = 14) -> None:
    """The front of the chin, after mirroring: a narrow chin left a small vertical groove on the middle line (review
    6, the Nutritionist). A volume-keeping smooth there only, below the lower lip; then mirrored again, so the head
    stays exactly symmetrical."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.verts.ensure_lookup_table()
    q = ch.local(np.array([tuple(v.co) for v in bm.verts]))
    # a strip along the middle line, from under the lower lip down round the chin, at the front of the face
    w = (np.exp(-(q[:, 0] / 0.045) ** 2) * fr.sstep(0.178, 0.158, q[:, 2]) * fr.sstep(-0.04, 0.02, q[:, 2])
         * fr.sstep(-0.12, -0.18, q[:, 1]))
    nbrs = [[e.other_vert(v).index for e in v.link_edges] for v in bm.verts]
    co = np.array([tuple(v.co) for v in bm.verts])
    for _ in range(passes):
        for lam in (0.5, -0.53):
            avg = np.array([co[n].mean(axis=0) if n else co[i] for i, n in enumerate(nbrs)])
            co = co + (lam * w)[:, None] * (avg - co)
    for v, p_ in zip(bm.verts, co, strict=True):
        v.co = p_
    bm.to_mesh(obj.data)
    bm.free()
    symmetrize(obj)


def roll_lip_rim(ch: Chef, obj: bpy.types.Object) -> None:
    """A soft rolled rim all round the mouth's opening: the edge where the lips turn into the mouth is bevelled into
    two rounded loops (the rim about 0.015 heads thick), shaded smooth so it rolls into the dark."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    edges = [e for e in bm.edges if len(e.link_faces) == 2
             and e.link_faces[0].material_index != e.link_faces[1].material_index]
    bmesh.ops.bevel(bm, geom=edges, offset=0.0075 * ch.p.u, offset_type="OFFSET", segments=2, profile=0.5,
                    affect="EDGES", clamp_overlap=True, material=0)
    bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 3])
    for e in bm.edges:
        e.smooth = True
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.polygons.foreach_set("use_smooth", [True] * len(obj.data.polygons))
    obj.data.update()


def cavity_rings(ch: Chef, bvh) -> list[list[Vector]]:
    """The mouth's inside as rings from in front of the lips to the throat: a lens through the lips (exactly the
    modelled opening), then a rounded pocket that widens behind the lips, kept at least a margin inside the skin."""
    m = fr.MOUTH
    rig = ch.rig
    u = ch.p.u
    y0 = float(rig.yf(0.0))
    seg = 48
    rings = []
    for d in (-0.06, 0.022):                                        # the lens through the lips
        ring = []
        for j in range(seg):
            a = 2 * math.pi * j / seg
            x = m.w * math.cos(a)
            z = float(rig.zl(x)) + (m.g0 / 2) * math.sin(a)
            ring.append(ch.H(x, float(rig.yf(x)) + d, z))
        rings.append(ring)
    for d, half_w, top, bottom, n in ((0.04, 0.132, 0.028, 0.026, 2.0), (0.065, 0.145, 0.05, 0.045, 2.2),
                                      (0.11, 0.158, 0.075, 0.064, 2.4), (0.17, 0.16, 0.082, 0.07, 2.4),
                                      (0.23, 0.145, 0.075, 0.062, 2.4), (0.28, 0.11, 0.058, 0.046, 2.2),
                                      (0.315, 0.06, 0.034, 0.026, 2.0)):
        centre = ch.H(0, y0 + d, m.z)
        ring = []
        for j in range(seg):
            a = 2 * math.pi * j / seg
            ca, sa = math.cos(a), math.sin(a)
            x = half_w * math.copysign(abs(ca) ** (2 / n), ca)
            z = (top if sa > 0 else bottom) * math.copysign(abs(sa) ** (2 / n), sa)
            p = ch.H(x, y0 + d, m.z + z)
            off = p - centre
            hit_p, _n = c.hit(bvh, centre, off.normalized())
            if hit_p is not None:
                room = (hit_p - centre).length - 0.03 * u
                if off.length > room:
                    p = centre + off.normalized() * max(room, 0.01 * u)
            ring.append(p)
        rings.append(ring)
    return rings


def cut_mouth(ch: Chef, obj: bpy.types.Object) -> None:
    """Cut the mouth: a boolean difference with the cavity (exact solver); its faces take the mouth material."""
    bvh = c.bvh_of([obj])
    rings = cavity_rings(ch, bvh)
    seg = len(rings[0])
    verts = [p for ring in rings for p in ring]
    faces = c.grid_faces(len(rings), seg, closed_cols=True)
    front = len(verts)
    verts.append(sum(rings[0], V()) / seg)
    back = len(verts)
    verts.append(sum(rings[-1], V()) / seg)
    last = (len(rings) - 1) * seg
    for j in range(seg):
        faces.append((front, (j + 1) % seg, j))
        faces.append((back, last + j, last + (j + 1) % seg))
    cutter = c.mesh_from("mouth_cutter", verts, faces, [c.mat("mouth", MOUTH, rough=0.7)], None, ch.col,
                         smooth=False)
    mod = obj.modifiers.new("mouth", "BOOLEAN")
    mod.operation = "DIFFERENCE"
    mod.solver = "EXACT"
    mod.object = cutter
    if hasattr(mod, "material_mode"):
        mod.material_mode = "TRANSFER"
    c.apply_modifiers(obj)
    bpy.data.objects.remove(cutter)


def symmetrize(obj: bpy.types.Object) -> None:
    """Keep the character's left half and mirror it: the head is exactly symmetrical."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    geom = bm.verts[:] + bm.edges[:] + bm.faces[:]
    bmesh.ops.bisect_plane(bm, geom=geom, dist=1e-7, plane_co=(0, 0, 0), plane_no=(1, 0, 0), clear_inner=True)
    for v in bm.verts:
        if abs(v.co.x) < 1e-5:
            v.co.x = 0.0
    bmesh.ops.mirror(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], axis="X", merge_dist=1e-5)
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.polygons.foreach_set("use_smooth", [True] * len(obj.data.polygons))
    obj.data.update()


def drop_duplicate_faces(obj: bpy.types.Object) -> int:
    """Delete any face that uses exactly the same vertices as another (the mirror step can leave a pair at the
    midline; glTF calls such a mesh invalid). The vertices stay, so nothing that counts them changes."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    seen, dupes = set(), []
    for f in bm.faces:
        key = frozenset(v.index for v in f.verts)
        if key in seen:
            dupes.append(f)
        seen.add(key)
    if dupes:
        bmesh.ops.delete(bm, geom=dupes, context="FACES_ONLY")
        bm.to_mesh(obj.data)
    bm.free()
    return len(dupes)


def mirror_partners(pts: np.ndarray, tol: float = 2e-5) -> tuple[np.ndarray, float]:
    """Index of each point's mirror image across x = 0, and the largest mismatch found."""
    kd = KDTree(len(pts))
    for i, p in enumerate(pts):
        kd.insert(p, i)
    kd.balance()
    out = np.zeros(len(pts), dtype=int)
    worst = 0.0
    for i, p in enumerate(pts):
        _co, j, d = kd.find((-p[0], p[1], p[2]))
        out[i] = j
        worst = max(worst, d)
    return out, worst


def paint_skin(ch: Chef, obj: bpy.types.Object) -> None:
    base_rgb = np.array(c.srgb_to_linear(SKIN)) ** (1 / 2.2)
    rose = np.array(c.srgb_to_linear(SKIN_ROSE)) ** (1 / 2.2)
    lip = np.array(c.srgb_to_linear(LIP)) ** (1 / 2.2)
    H = ch.H
    u = ch.p.u
    # a little pink: one soft blush per cheek, the tip of the nose, the ears
    spots = [(H(0.21 * sx, -0.31, 0.28), 0.17 * u, 0.32) for sx in (-1, 1)] + \
        [(H(0, -0.45, 0.35), 0.08 * u, 0.28)] + [(H(0.42 * sx, 0.1, 0.45), 0.13 * u, 0.3) for sx in (-1, 1)]
    q = ch.local(ch.head_rest)
    lip_w = ch.rig.lip_w(q, 0.022) * (ch.rig.lip_coords(q)[3] < 0.02)

    ch.skin_srgb = []

    def colour(pos, _n, i=[0]):  # noqa: B006  (a counter: vertices come in order)
        w = 0.0
        for centre, radius, strength in spots:
            d = (pos - centre).length / radius
            w = max(w, strength * max(0.0, 1 - d * d) ** 2)
        k = i[0]
        i[0] += 1
        out = base_rgb * (1 - w) + rose * w
        lw = ch.look.lip_tint * float(lip_w[k]) if k < len(lip_w) else 0.0
        rgb = tuple(out * (1 - lw) + lip * lw)
        ch.skin_srgb.append(rgb)
        return rgb

    c.paint_vertex_colours(obj, colour)


def paint_like_skin(ch: Chef, obj: bpy.types.Object) -> None:
    """The lids take the colour of the skin they come out of (the nearest skin point), so a closed lid is the
    face's own colour, not a pale patch."""
    kd = KDTree(len(ch.head_rest))
    for i, p in enumerate(ch.parts["head"].data.vertices):
        kd.insert(p.co, i)
    kd.balance()
    c.paint_vertex_colours(obj, lambda pos, _n: ch.skin_srgb[kd.find(pos)[1]])


# ---------------------------------------------------------------- the inside of the mouth: teeth, gums, tongue


def arch(t: float, half_w: float, depth: float) -> tuple[float, float, float, float]:
    """A point on a dental arch (t from -1 at his right to 1 at his left) and its tangent (dx, dy)."""
    a = t * math.pi / 2
    x = half_w * math.sin(a)
    y = depth * (1 - math.cos(a))
    tx, ty = half_w * math.cos(a), depth * math.sin(a)
    n = math.hypot(tx, ty)
    return x, y, tx / n, ty / n


# tall enough that a raised lip never shows the mouth's inside above the band (the top stays hidden at rest)
UPPER_BAND = {"half_w": 0.122, "depth": 0.12, "height": 0.062, "thick": 0.022}
LOWER_BAND = {"half_w": 0.112, "depth": 0.11, "height": 0.05, "thick": 0.02}


def upper_teeth_front_y(ch: Chef) -> float:
    return float(ch.rig.yf(0.0)) + 0.045


def tooth_band(ch: Chef, spec: dict, y_front: float, z_edge: float, up: int) -> tuple[np.ndarray, list, int]:
    """One smooth rounded bar along the dental arch: no gaps, no single teeth, no molars. `up` = 1 for the upper
    band (its biting edge at z_edge, the bar above it), -1 for the lower band."""
    pts, ups, hw, ht = [], [], [], []
    for t in np.linspace(-0.7, 0.7, 23):
        x, y, tx, ty = arch(float(t), spec["half_w"], spec["depth"])
        outward = V((ty, -tx, 0)).normalized()                     # the arch's outward normal, horizontal
        if outward.y > 0:
            outward = -outward
        end = 1 - 0.35 * float(t / 0.7) ** 6                         # rounded off at the ends, hidden in the cheeks
        h = spec["height"] * end
        pts.append(ch.H(x, y_front + y, z_edge + up * h / 2) - outward * (spec["thick"] / 2 * ch.p.u))
        ups.append(outward)
        hw.append(h / 2 * ch.p.u)
        ht.append(spec["thick"] / 2 * ch.p.u)
    verts, faces = c.sweep(pts, ups, hw, ht, ring=14)
    return np.array([tuple(v) for v in verts]), faces, 0


def build_mouth_parts(ch: Chef) -> None:
    """Inside the mouth, drawn in the show's graphic style: an upper and a lower tooth band,
    each one smooth white bar, and the tongue as one rounded pad lying behind the lower band. No gums. The upper
    band belongs to the skull; the lower band and the tongue turn with the jaw."""
    u = ch.p.u
    m = fr.MOUTH
    y0 = float(ch.rig.yf(0.0))
    up_front = y0 + 0.045
    ch.mouth_parts["upper_teeth"] = tooth_band(ch, UPPER_BAND, up_front, m.z - 0.012, 1)
    low_front = up_front + UPPER_BAND["thick"] + 0.001
    ch.mouth_parts["lower_teeth"] = tooth_band(ch, LOWER_BAND, low_front, m.z + 0.002, -1)
    me = c.metaball_mesh("tongue_mb", [c.ell(ch.H(0, y0 + 0.2, m.z - 0.04), (0.085 * u, 0.11 * u, 0.024 * u),
                                             s=2.6)], resolution=0.005 * u)
    obj = c.new_object("tongue", me, [], ch.col)
    c.remesh(obj, voxel=0.004 * u, faces=BUDGET["tongue"])
    ch.mouth_parts["tongue"] = take_mesh(obj, 2)


def take_mesh(obj: bpy.types.Object, mat_index: int) -> tuple[np.ndarray, list, int]:
    verts = np.array([tuple(v.co) for v in obj.data.vertices])
    faces = [tuple(p.vertices) for p in obj.data.polygons]
    bpy.data.objects.remove(obj)
    return verts, faces, mat_index


def upper_teeth_edge(ch: Chef):
    """For F and V: just in front of and below the upper incisors' edge, as a function of x (head units)."""
    m = fr.MOUTH
    y_front = upper_teeth_front_y(ch)

    def fn(xs: np.ndarray) -> np.ndarray:
        a = np.arcsin(np.clip(xs / 0.122, -1, 1))
        y = y_front + 0.12 * (1 - np.cos(a)) - 0.01
        z = m.z - 0.012 - 0.004
        return np.stack((xs, y, np.full_like(xs, z)), axis=1)
    return fn


# ---------------------------------------------------------------- face parts (one mesh, shape keys)

NA, NE = 19, 7          # eyelid sheet: columns across, rows down
LID_AMAX = 1.6          # half the sweep of an eyelid round the eyeball (radians): past both corners, under the skin
LASH_AMAX = 0.95        # the dark lash line stops short of the corners, where the lid goes under the skin
LOWER_AMAX = 1.15       # the lower lid's sweep: corner to corner of the eye's opening, no further
MS, MT = 25, 9          # mouth decal: columns, rows
BROW_N, BROW_RING = 14, 12
IRIS_A, PUPIL_A = 0.52, 0.2  # angular radii on the eyeball: the iris is about 60 percent of the visible eye

EYE = {"x": 0.17, "z": 0.45, "r": 0.115, "depth": 0.7, "yaw": 0.17}
EYE_BASE = dict(EYE)    # Rocco's; apply_look sets EYE from it for each character's eye size and spread


@dataclass
class Expr:
    lid_up: float = 0.34           # upper lid edge elevation at the centre: covers the top 15 to 20 percent of the iris
    lid_up_tilt: float = 0.0       # positive: inner corner lower (cross, suspicious)
    lid_up_curve: float = -0.4     # the edge is an arc over the ball: highest above the pupil, lower at both corners
    lid_lo: float = -0.6           # lower lid edge: just under the iris
    lid_lo_tilt: float = 0.0
    lid_lo_curve: float = 0.16
    brow_in: float = 0.0           # head units, inner end up
    brow_out: float = 0.0
    brow_arch: float = 0.028
    brow_squeeze: float = 0.0      # inner ends move towards the nose
    mouth_w: float = 0.12          # the decal mouth (comparison only)
    mouth_y: float = 0.0
    mouth_curve: float = 0.025
    mouth_tilt: float = 0.0
    mouth_shift: float = 0.0
    mouth_open_up: float = 0.0
    mouth_open_lo: float = 0.0
    mouth_round: float = 1.0
    mouth_line: float = 0.016
    mouth_wave: float = 0.0
    teeth: float = 0.0
    tongue: float = 0.0
    side: dict = field(default_factory=dict)   # per-side overrides: {"L": {...}, "R": {...}}

    def get(self, name: str, side: str):
        return self.side.get(side, {}).get(name, getattr(self, name))


NEUTRAL = Expr()
LID_FIELDS = ("lid_up", "lid_up_tilt", "lid_up_curve", "lid_lo", "lid_lo_tilt", "lid_lo_curve", "brow_in", "brow_out",
              "brow_arch", "brow_squeeze")

# The earlier decal mouth, kept only to judge it beside the real mouth (shout, grin, grimace).
DECAL = {
    "surprised": {"mouth_w": 0.065, "mouth_curve": 0.0, "mouth_open_up": 0.035, "mouth_open_lo": 0.075,
                  "mouth_round": 0.5, "tongue": 0.3, "mouth_y": -0.01},
    "happy": {"mouth_w": 0.15, "mouth_curve": 0.06, "mouth_open_up": 0.01, "mouth_open_lo": 0.085, "teeth": 0.38,
              "tongue": 0.25, "mouth_y": 0.01},
    "frustrated": {"mouth_w": 0.13, "mouth_curve": -0.025, "mouth_open_up": 0.015, "mouth_open_lo": 0.03,
                   "mouth_round": 2.0, "mouth_wave": 0.012, "teeth": 0.92, "tongue": 0.0},
}


def expr_from(P: dict, decal: dict | None = None) -> Expr:
    """Lid and brow parameters for a mix of single actions (and, for the comparison, a decal mouth)."""
    vals = {s: {f: getattr(NEUTRAL, f) for f in LID_FIELDS} for s in ("L", "R")}
    for name, w in P.items():
        base, side = fr.split_side(name)
        d = fr.LIDBROW.get(base)
        if not d or not w:
            continue
        for s in ([side] if side else ["L", "R"]):
            for f, v in d.items():
                vals[s][f] += w * v
    return Expr(side=vals, **(decal or {}))


def eye_frame(ch: Chef, sx: int) -> tuple[Vector, Vector, Vector, Vector, float]:
    """Centre, forward, side (+x of the eye), up and radius of one eye, seated in its socket."""
    u = ch.p.u
    r = EYE["r"] * u
    bvh = _head_bvh(ch)
    p, _n = c.hit(bvh, ch.H(EYE["x"] * sx, -2.0, EYE["z"]), (0, 1, 0))
    yaw = EYE["yaw"] * sx
    fwd = V((math.sin(yaw), -math.cos(yaw), 0.0))
    up = V((0, 0, 1))
    side = up.cross(fwd).normalized()
    centre = p - fwd * (r * EYE["depth"])
    return centre, fwd, side, up, r


_BVH: dict = {}
_LOWER_REST: dict = {}


def _head_bvh(ch: Chef):
    """The head surface (closed lips), built once per head: the lids and brows ask for it for every key."""
    key = id(ch.parts["head"])
    if key not in _BVH:
        _BVH.clear()
        _BVH[key] = c.bvh_of([ch.parts["head"]])
    return _BVH[key]


def sph(fwd: Vector, side: Vector, up: Vector, az: float, el: float) -> Vector:
    return fwd * (math.cos(az) * math.cos(el)) + side * (math.sin(az) * math.cos(el)) + up * math.sin(el)


def eyeball(ch: Chef, sx: int) -> tuple[list, list, list]:
    """A sphere whose rings fall exactly on the pupil and iris edges: one flat iris colour, a pupil, one highlight."""
    centre, fwd, side, up, r = eye_frame(ch, sx)
    thetas = [0.0, 0.1, PUPIL_A, 0.35, IRIS_A, 0.62, 0.8, 1.05, 1.4, 1.9, 2.5, math.pi]
    seg = 24
    verts, faces, fm = [], [], []
    ref = up if abs(fwd.dot(up)) < 0.9 else side
    s1 = ref.cross(fwd).normalized()
    s2 = fwd.cross(s1).normalized()
    verts.append(centre + fwd * r)
    for th in thetas[1:-1]:
        for j in range(seg):
            ph = 2 * math.pi * j / seg
            d = fwd * math.cos(th) + (s1 * math.cos(ph) + s2 * math.sin(ph)) * math.sin(th)
            verts.append(centre + d * r)
    verts.append(centre - fwd * r)
    rings = len(thetas) - 2

    def zone(th_mid: float) -> int:
        return 0 if th_mid < PUPIL_A else (1 if th_mid < IRIS_A else 2)

    for j in range(seg):
        faces.append((0, 1 + j, 1 + (j + 1) % seg))
        fm.append(0)
    for i in range(rings - 1):
        th_mid = (thetas[i + 1] + thetas[i + 2]) / 2
        for j in range(seg):
            a, b = 1 + i * seg + j, 1 + i * seg + (j + 1) % seg
            faces.append((a, a + seg, b + seg, b))
            fm.append(zone(th_mid))
    last = len(verts) - 1
    for j in range(seg):
        faces.append((last, 1 + (rings - 1) * seg + (j + 1) % seg, 1 + (rings - 1) * seg + j))
        fm.append(2)
    # one highlight: a small disc just off the cornea, up and towards the key light (the viewer's left)
    hd = sph(fwd, side, up, -0.22, 0.24).normalized()
    hs1 = hd.cross(up).normalized()
    hs2 = hs1.cross(hd).normalized()
    base = len(verts)
    hc = centre + hd * (r * 1.012)
    verts.append(hc)
    for j in range(12):
        ph = 2 * math.pi * j / 12
        verts.append(hc + (hs1 * math.cos(ph) + hs2 * math.sin(ph)) * (r * 0.14))
    for j in range(12):
        faces.append((base, base + 1 + j, base + 1 + (j + 1) % 12))
        fm.append(3)
    return verts, faces, fm


def lid_geometry(ch: Chef, sx: int, e: Expr, upper: bool, bvh, rest: bool = False) -> tuple[np.ndarray, list]:
    """An eyelid wrapped round the ball: the upper lid is thick with a dark lash edge, the lower lid a thin skin edge
    that hugs the ball (no step in colour, no shelf that throws a shadow)."""
    centre, fwd, side, up, r = eye_frame(ch, sx)
    side_name = "L" if sx > 0 else "R"
    azs = np.linspace(-LID_AMAX, LID_AMAX, NA) if upper else np.linspace(-LOWER_AMAX, LOWER_AMAX, NA)
    inner = -np.sign(sx) * azs / LID_AMAX             # +1 at the corner nearest the nose
    if upper:
        # the look's more open rest line, faded out towards a full blink so a closed lid still meets the lower lid
        lid_up = e.get("lid_up", side_name)
        closed = NEUTRAL.lid_up + fr.LIDBROW["eyeBlink"]["lid_up"]
        lid_up += ch.look.lid_open * min(max((lid_up - closed) / (NEUTRAL.lid_up - closed), 0.0), 1.0)
        edge = lid_up + e.get("lid_up_tilt", side_name) * -inner \
            + e.get("lid_up_curve", side_name) * (azs / LID_AMAX) ** 2
        lash, radius, thick, step = 0.05, 1.08, 0.12, 1.0
    else:
        edge = e.get("lid_lo", side_name) + e.get("lid_lo_tilt", side_name) * inner \
            + e.get("lid_lo_curve", side_name) * (azs / LID_AMAX) ** 2 + ch.look.lower_lid
        lash, radius, thick, step = 0.05, 1.035, 0.035, -1.0
    # each column of the lid runs from its edge until it is under the skin, then a little further: long enough that
    # no eyeball shows past it, short enough that it never stands out of the face as a bag (bvh: this key's skin)
    # the search comes in from the root side (above the eye for the upper lid, below it for the lower) and stops where
    # the lid would first be outside the skin: the lid then covers everything from there to its edge, so a closed
    # eye shows no white in its corners
    far = np.zeros(NA)
    for j in range(NA):
        lo = float(edge[j]) + step * 0.12
        el = step * 1.45
        while (el - lo) * step > 0:
            q = centre + sph(fwd, side, up, float(azs[j]), el) * (r * radius)
            hit_co, normal, _i, _d = bvh.find_nearest(q)
            if hit_co is None or (q - hit_co).dot(normal) >= 0:
                break
            el -= step * 0.04
        far[j] = max(el + step * 0.1, lo) if step > 0 else min(el + step * 0.1, lo)
    for _ in range(3):                                          # one smooth root line, not a zigzag
        far[1:-1] = (far[:-2] + 2 * far[1:-1] + far[2:]) / 4
    if not upper and rest:
        return far, []
    if not upper:
        # the lower lid never reaches below its rest line: no flap can hang under the eye
        key = (id(ch.parts["head"]), sx)
        if key not in _LOWER_REST:
            _LOWER_REST[key] = lid_geometry(ch, sx, NEUTRAL, False, _head_bvh(ch), rest=True)[0]
        far = np.maximum(far, _LOWER_REST[key])
    rows = []                                   # from deep in the socket to the edge; the last band is the lash line
    for k in range(NE):
        if k < NE - 1:
            rows.append(far + ((edge + (lash if upper else -lash)) - far) * (k / (NE - 2)))
        else:
            rows.append(edge)
    outer = np.zeros((NE, NA, 3))
    normals = np.zeros((NE, NA, 3))
    for k in range(NE):
        for j in range(NA):
            d = sph(fwd, side, up, float(azs[j]), float(rows[k][j]))
            outer[k, j] = centre + d * (r * radius)
            normals[k, j] = d
    # the root line stays on the ball a margin under the skin (no snapping onto the skin: a root point pulled to the
    # nearest skin can land across the corner or on the nose and leave a sliver standing out of the face)
    verts, faces = c.solid_sheet(outer, normals, r * thick)
    return verts, faces


def brow_geometry(ch: Chef, sx: int, e: Expr, bvh) -> tuple[list, list]:
    u = ch.p.u
    side_name = "L" if sx > 0 else "R"
    x_in, x_out = 0.06 - e.get("brow_squeeze", side_name), 0.31
    z_base = 0.63 + ch.look.brow_lift
    b_in, b_out = e.get("brow_in", side_name), e.get("brow_out", side_name)
    arch_ = e.get("brow_arch", side_name) + ch.look.brow_arch
    path, ups, hw, ht = [], [], [], []
    for i in range(BROW_N):
        t = i / (BROW_N - 1)
        x = (x_in + (x_out - x_in) * t) * sx
        z = z_base + b_in * (1 - t) + b_out * t + arch_ * math.sin(math.pi * min(1.0, t * 1.15)) - 0.03 * t * t \
            + ch.look.brow_slant * (t - 0.4)
        p, n = c.hit(bvh, ch.H(x, -2.0, z), (0, 1, 0), offset=0.017 * u)
        path.append(p)
        ups.append(n)
        width = 0.052 * u * (1.0 - 0.38 * t) * ch.look.brow_thickness
        taper = 0.45 + 0.55 * math.sin(math.pi * min(1.0, 0.12 + t * 0.88)) ** 0.5
        hw.append(width * taper)
        ht.append(0.024 * u * taper * (0.5 + 0.5 * ch.look.brow_thickness))
    verts, faces = c.sweep(path, ups, hw, ht, ring=BROW_RING)
    return verts, faces


def mouth_geometry(ch: Chef, e: Expr, bvh) -> tuple[list, list, list]:
    """The earlier decal mouth: a sheet on the skin with zones for teeth, the mouth's dark and the tongue."""
    u = ch.p.u
    s = np.linspace(-1, 1, MS)
    xs = np.sin(s * math.pi / 2) * e.mouth_w + e.mouth_shift
    env = np.clip(1 - s * s, 0, 1)
    mid = e.mouth_y + e.mouth_curve * s * s + e.mouth_tilt * s + e.mouth_wave * np.sin(3 * math.pi * s) * env
    upper = mid + e.mouth_line * 0.5 * np.sqrt(env) + e.mouth_open_up * env ** (e.mouth_round * 0.5)
    lower = mid - e.mouth_line * 0.5 * np.sqrt(env) - e.mouth_open_lo * env ** (e.mouth_round * 0.5)
    t_teeth = e.teeth
    t_tongue = 1 - e.tongue
    row_t = list(np.linspace(0, t_teeth, 3)) + list(np.linspace(t_teeth, t_tongue, 5)[1:]) + \
        list(np.linspace(t_tongue, 1, 3)[1:])
    z0 = fr.MOUTH.z
    verts = []
    for k in range(MT):
        for j in range(MS):
            y = upper[j] + (lower[j] - upper[j]) * row_t[k]
            p, _n = c.hit(bvh, ch.H(float(xs[j]), -2.0, z0 + float(y)), (0, 1, 0), offset=0.0022 * u)
            verts.append(p)
    faces = c.grid_faces(MT, MS)
    fm = []
    for k in range(MT - 1):
        for j in range(MS - 1):
            sm = abs((s[j] + s[j + 1]) / 2)
            fm.append(0 if k < 2 else (2 if (k >= 6 and sm < 0.62) else 1))
    return verts, faces, fm


# material slots of the face mesh
FACE_MATS = ("teeth", "mouth", "tongue", "lid", "lash", "brow", "gum", "lid_lower")


def face_arrays(ch: Chef, P: dict, decal: dict | None = None) -> tuple[np.ndarray, list, list]:
    """All face parts for one mix of single actions: lids, brows, then (real mouth) the teeth, gums and tongue or
    (decal) the mouth sheet. Fixed order, fixed topology."""
    verts: list = []
    faces: list = []
    fm: list = []
    e = expr_from(P, decal)
    bvh = skin_bvh(ch, P)

    def add(vs, fs, m):
        base = len(verts)
        verts.extend(tuple(v) for v in vs)
        faces.extend(tuple(base + i for i in f) for f in fs)
        fm.extend(m if isinstance(m, list) else [m] * len(fs))

    cheek_mix = {k: w for k, w in P.items() if fr.split_side(k)[0] in fr.CHEEK_LIFT}
    lash_parts = []
    for sx in (1, -1):
        for upper in (True, False):
            # the lids are laid out on the basis skin; the lower lid then moves with the cheek's own field, so its
            # welded root stays on the skin as the cheek rises
            vs, fs = lid_geometry(ch, sx, e, upper, _head_bvh(ch))
            if not upper and cheek_mix:
                vs = lift_with_cheek(ch, sx, np.asarray(vs), cheek_mix)
            sheet_faces = (NE - 1) * (NA - 1)
            m = []
            for i, _f in enumerate(fs):
                if i < sheet_faces:
                    row, col = divmod(i, NA - 1)
                    az_mid = -LID_AMAX + (col + 0.5) * (2 * LID_AMAX / (NA - 1))
                    m.append(4 if (upper and row == NE - 2 and abs(az_mid) < LASH_AMAX) else (3 if upper else 7))
                else:
                    m.append(3 if upper else 7)
            add(vs, fs, m)
            if upper and ch.look.lash_flick:
                lash_vs, lash_fs = lash_flick_geometry(ch, sx, np.asarray(vs))
                lash_parts.append((lash_vs, lash_fs))
        vs, fs = brow_geometry(ch, sx, e, bvh)
        add(vs, fs, 5)
    for lash_vs, lash_fs in lash_parts:            # after both lids and brows: the lower lids' indices stay put
        add(lash_vs, lash_fs, 4)
    if ch.mouth == "real":
        for name in ("upper_teeth", "lower_teeth", "tongue"):
            rest, fs, mi = ch.mouth_parts[name]
            if name.startswith("upper"):
                pos = ch.world(ch.rig.upper_band(ch.local(rest), P))
            else:
                pos = ch.world(ch.rig.lower_parts(ch.local(rest), P, tongue=name == "tongue"))
            add(pos, fs, {0: 0, 1: 6, 2: 2}[mi])
    else:
        vs, fs, m = mouth_geometry(ch, e, bvh)
        add(vs, fs, [{0: 0, 1: 1, 2: 2}[i] for i in m])
    return np.array(verts), faces, fm


LASH_COLS = 6           # lid columns the lash flick follows, from a third of the way out to the outer end


def lash_flick_geometry(ch: Chef, sx: int, lid: np.ndarray) -> tuple[list, list]:
    """One dark tapered lash on the outer third of an upper lid: it sits on the lid's edge, thickens outwards and
    ends in a point a little past the outer corner, lifted. Built from this key's lid, so it blinks with it."""
    centre = np.array(eye_frame(ch, sx)[0])
    u = ch.p.u
    k = ch.look.lash_flick
    azs = np.linspace(-LID_AMAX, LID_AMAX, NA)
    outer_az = [j for j in range(NA) if 0.3 <= azs[j] * sx <= LASH_AMAX]     # from a third out to the corner
    cols = sorted(outer_az, key=lambda j: azs[j] * sx)[:LASH_COLS]
    edge = [lid[(NE - 1) * NA + j] for j in cols]
    above = [lid[(NE - 2) * NA + j] for j in cols]
    path, ups, hw, ht = [], [], [], []
    for i, (p_, a_) in enumerate(zip(edge, above, strict=True)):
        radial = (p_ - centre) / np.linalg.norm(p_ - centre)
        rise = (a_ - p_) / max(np.linalg.norm(a_ - p_), 1e-9)
        t = i / (len(cols) - 1)
        width = (0.004 + 0.012 * t ** 1.5) * u * k
        path.append(V(p_ + rise * (0.7 * width) + radial * (0.004 * u)))
        ups.append(V(radial))
        hw.append(width)
        ht.append(0.0035 * u * k)
    # the point: out past the corner and up, tapering to nothing
    last, prev = np.array(path[-1]), np.array(path[-2])
    out_dir = (last - prev) / np.linalg.norm(last - prev)
    lift = np.array((0.0, 0.0, 1.0))
    for step, (reach, rise_, w) in enumerate(((0.022, 0.008, 0.012), (0.04, 0.02, 0.006), (0.052, 0.032, 0.0015))):
        q = last + out_dir * (reach * u * k) + lift * (rise_ * u * k)
        path.append(V(q))
        ups.append(ups[-1])
        hw.append(w * u * k)
        ht.append(0.003 * u * k * (1 - 0.3 * step))
    return c.sweep(path, ups, hw, ht, ring=6)


def lift_with_cheek(ch: Chef, sx: int, vs: np.ndarray, mix: dict) -> np.ndarray:
    """The lower lid is part of the cheek: it moves with exactly the cheek's own field, so the two rise as one
    sheet; its edge rows then slide back onto the eyeball instead of standing off it."""
    q = ch.local(vs)
    still = np.zeros(len(q))
    moved = vs + (ch.rig.skin(q, mix, still) - ch.rig.skin(q, {}, still)) * ch.p.u
    centre = np.array(eye_frame(ch, sx)[0])
    radius = np.linalg.norm(vs - centre, axis=1)
    out = moved - centre
    slid = centre + out / np.linalg.norm(out, axis=1)[:, None] * radius[:, None]
    row = (np.arange(len(vs)) % (NE * NA)) // NA
    w = np.where(np.arange(len(vs)) < 2 * NE * NA, (row / (NE - 1)) ** 2, 1.0)[:, None]
    return moved * (1 - w) + slid * w


def skin_bvh(ch: Chef, P: dict):
    """The skin's surface for mix P: the lids end under it and the brows sit on it, so a cheek that rises takes
    the lower lid's edge with it instead of leaving a ledge."""
    if ch.polys is None:
        ch.polys = [tuple(p.vertices) for p in ch.parts["head"].data.polygons]
    pos = skin_positions(ch, P)
    return BVHTree.FromPolygons([tuple(v) for v in pos], ch.polys)


def skin_positions(ch: Chef, P: dict) -> np.ndarray:
    q = ch.local(ch.head_rest)
    if ch.mouth == "real":
        return ch.world(ch.rig.skin(q, P, ch.jaw_w))
    # the decal head has no lips to close and no jaw: only the cheeks and the nose move
    p = q.copy()
    for name, w in P.items():
        if fr.split_side(name)[0] in ("cheekSquint", "noseSneer"):
            p = p + w * ch.rig.single(name, q)
    return ch.world(p)


def key_mixes(states: dict) -> dict[str, dict]:
    keys: dict[str, dict] = {}
    for n in fr.SINGLES:
        keys[n] = {n: 1.0}
    keys.update(states)
    keys.update(fr.VISEMES)
    return keys


def build_face(ch: Chef) -> None:
    eye_mats = [c.mat("pupil", PUPIL, rough=0.25), c.mat("iris", IRIS, rough=0.3), c.mat("sclera", SCLERA, rough=0.3),
                c.mat("eye_glint", "#FFFFFF", rough=0.2, emission=2.0)]
    for sx, name in ((1, "chef_eye_L"), (-1, "chef_eye_R")):
        vs, fs, fm = eyeball(ch, sx)
        ch.parts[name] = c.mesh_from(name, vs, fs, eye_mats, fm, ch.col)
    if ch.mouth == "real":
        build_mouth_parts(ch)
        ch.jaw_w = ch.rig.jaw_w(ch.local(ch.head_rest))
        # the basis has closed lips
        head = ch.parts["head"]
        basis = skin_positions(ch, {})
        head.data.vertices.foreach_set("co", basis.astype(np.float32).ravel())
        head.data.update()
        _BVH.clear()
    mats = {"teeth": c.mat("teeth", TEETH, rough=0.4, emission=0.35, spec=0.3),
            "mouth": c.mat("mouth", MOUTH, rough=1.0, emission=0.3, spec=0.0),
            "tongue": c.mat("tongue", TONGUE, rough=0.7, emission=0.15, spec=0.2),
            "lid": c.mat("lid", "#FFFFFF", rough=0.6, spec=0.3, vertex_colour=True),
            "lash": c.mat("lash", LASH, rough=0.6), "brow": c.mat("brow", BROW, rough=0.65),
            "gum": c.mat("gum", GUM, rough=0.45), "lid_lower": c.mat("lid_lower", "#FFFFFF", rough=0.6, spec=0.3, vertex_colour=True)}
    base, faces, fm = face_arrays(ch, {}, None)
    obj = c.mesh_from("chef_face", base, faces, [mats[n] for n in FACE_MATS], fm, ch.col)
    paint_like_skin(ch, obj)
    if ch.mouth == "decal":
        orient_decal(obj)
        keys = {s: face_arrays(ch, fr.STATES[s], DECAL[s])[0] for s in DECAL}
        c.add_shape_keys(obj, keys)
        c.add_shape_keys(ch.parts["head"], {s: skin_positions(ch, fr.STATES[s]) for s in DECAL})
        ch.keys = {s: fr.STATES[s] for s in DECAL}
        ch.parts["face"] = obj
        return
    ch.keys = key_mixes(ch.states)
    face_keys = {name: face_arrays(ch, P)[0] for name, P in ch.keys.items()}
    skin_keys = {name: skin_positions(ch, P) for name, P in ch.keys.items()}
    corr_face, corr_skin = correctives(ch, face_keys, skin_keys, base)
    face_keys.update(corr_face)
    skin_keys.update(corr_skin)
    c.add_shape_keys(obj, face_keys)
    c.add_shape_keys(ch.parts["head"], skin_keys)
    ch.parts["face"] = obj
    report_symmetry(ch)


def orient_decal(obj: bpy.types.Object) -> None:
    """The decal mouth is an open sheet (the last faces built): make sure it faces out of the face."""
    n_mouth = (MT - 1) * (MS - 1)
    me = obj.data
    polys = me.polygons[len(me.polygons) - n_mouth:]
    if sum((q.normal for q in polys), V()).dot(V((0, -1, 0))) < 0:
        bm = bmesh.new()
        bm.from_mesh(me)
        bm.faces.ensure_lookup_table()
        bmesh.ops.reverse_faces(bm, faces=bm.faces[len(bm.faces) - n_mouth:])
        bm.to_mesh(me)
        bm.free()
        c.smooth_shade(me)


def correctives(ch: Chef, face_keys: dict, skin_keys: dict, face_basis: np.ndarray) -> tuple[dict, dict]:
    """For each talk shape on top of each speech state: what it must look like, minus the plain sum of the two keys.
    Kept only where the sum is visibly wrong (more than 0.004 heads anywhere)."""
    rig = ch.rig
    q = ch.local(ch.head_rest)
    skin_basis = skin_positions(ch, {})
    teeth_edge = upper_teeth_edge(ch)
    corr_face, corr_skin = {}, {}
    for state in fr.SPEECH_STATES:
        for vis in fr.VISEMES:
            P = rig.target_mix(ch.states[state], vis)
            skin_t = rig.skin(q, P, ch.jaw_w)
            if vis == "viseme_BMP":
                skin_t = skin_t + rig.seal(q, P)
            elif vis == "viseme_FV":
                skin_t = skin_t + rig.tuck(q, P, teeth_edge)
            skin_t = ch.world(skin_t)
            face_t = face_arrays(ch, P)[0]
            d_skin = skin_t - (skin_keys[state] + skin_keys[vis] - skin_basis)
            d_face = face_t - (face_keys[state] + face_keys[vis] - face_basis)
            size = max(np.abs(d_skin).max(), np.abs(d_face).max()) / ch.p.u
            name = f"corr_{state}_{vis.split('_')[1]}"
            ch.corrective_sizes[name] = round(float(size), 4)
            if size > 0.004:
                corr_skin[name] = skin_basis + d_skin
                corr_face[name] = face_basis + d_face
                ch.correctives[name] = (state, vis)
    print("CORRECTIVES", ch.corrective_sizes)
    return corr_face, corr_skin


def report_symmetry(ch: Chef) -> None:
    """The head is mirrored, and every right-hand key is the left-hand key mirrored: check both."""
    rest = ch.head_rest
    partners, worst = mirror_partners(rest)
    keys = ch.parts["head"].data.shape_keys.key_blocks
    basis = np.array([tuple(v.co) for v in keys["Basis"].data])
    mism = 0.0
    for name in fr.SINGLES:
        base, side = fr.split_side(name)
        if side != "L":
            continue
        left = np.array([tuple(v.co) for v in keys[name].data]) - basis
        right = np.array([tuple(v.co) for v in keys[base + "Right"].data]) - basis
        mism = max(mism, float(np.abs(right - left[partners] * fr.MIRROR).max()))
    ch.symmetry = {"vertex mirror mismatch, m": worst, "left/right key mismatch, m": mism}
    print("SYMMETRY", ch.symmetry)


# ---------------------------------------------------------------- hair and hat


def build_hair(ch: Chef) -> None:
    """A cap that follows the skull, then a few large clumps placed for a curly mop, smoothed into one mass with
    clear breaks. The ears stay free."""
    u = ch.p.u
    H = ch.H
    blobs = [c.ell(H(0, 0.14, 0.62), (0.44 * u, 0.4 * u, 0.33 * u), s=2.5)]          # the cap
    for sx in (-1, 1):
        blobs.append(c.ell(H(0.395 * sx, -0.05, 0.64), (0.042 * u, 0.06 * u, 0.075 * u), s=3.0))   # sideburn
    # a dozen bent cones: each a thick root on the cap curling out and down to a thin tip, alternating direction
    # back and sides only (0 = straight back, 90 = over the ear); the low row stays behind the ears
    rows = ((0.8, (-112, -82, -50, 50, 82, 112), 0.12), (0.62, (-62, -30, 0, 30, 62), 0.13))
    k = 0
    for z, angles, rad in rows:
        for deg in angles:
            a = math.radians(deg)                        # 0 degrees = straight back (+y)
            radial = V((math.sin(a), math.cos(a), 0))
            root = H(0, 0.12, z) + radial * (0.36 * u)
            twist = V((0, 0, 1)).cross(radial) * (0.06 * u * (1 if k % 2 else -1))
            mid = root + radial * (0.09 * u) + V((0, 0, -0.07 * u)) + twist
            tip = mid + radial * (0.03 * u) + V((0, 0, -0.08 * u)) + twist * 1.4
            blobs.append(c.cap(root, mid, rad * u, s=2.6))
            blobs.append(c.cap(mid, tip, rad * 0.55 * u, s=2.6))
            k += 1
    me = c.metaball_mesh("chef_hair_mb", blobs, resolution=0.012 * u)
    obj = c.new_object("chef_hair", me, [c.mat("hair", HAIR, rough=0.55, spec=0.4)], ch.col)
    c.remesh(obj, voxel=0.007 * u, relax=6, faces=BUDGET["hair"])
    ch.parts["hair"] = obj


def build_hair_bun(ch: Chef) -> None:
    """Hair pulled back from the face into a high round bun on the crown, wrapped by a few bent clumps, with one
    side-swept fringe over the forehead (kept above the brows) and the ears free. A band in the accent colour holds
    the bun (its own object)."""
    u = ch.p.u
    H = ch.H
    blobs = [c.ell(H(0, 0.15, 0.66), (0.447 * u, 0.425 * u, 0.36 * u), s=2.5)]        # the cap, swept back
    bun_c = H(0, 0.2, 1.04)
    blobs.append(c.ell(bun_c, (0.2 * u, 0.19 * u, 0.165 * u), s=2.6))              # the bun on the crown
    for k in range(5):                                                               # clumps wrapping the bun
        a = 2 * math.pi * k / 5 + 0.3
        d = V((math.cos(a), math.sin(a), 0.0))
        start = bun_c + d * (0.17 * u) + V((0, 0, -0.08 * u))
        mid = bun_c + c.rot_about(d, V((0, 0, 1)), 0.9) * (0.2 * u) + V((0, 0, 0.02 * u))
        tip = bun_c + c.rot_about(d, V((0, 0, 1)), 1.7) * (0.12 * u) + V((0, 0, 0.12 * u))
        blobs.append(c.cap(start, mid, 0.07 * u, s=2.6))
        blobs.append(c.cap(mid, tip, 0.045 * u, s=2.6))
    for k, (x0, z0, x1, z1, r) in enumerate(((-0.08, 0.95, 0.12, 0.84, 0.07), (0.02, 0.93, 0.24, 0.79, 0.06),
                                             (0.12, 0.9, 0.33, 0.72, 0.05))):      # the fringe, swept to her left
        a = H(x0, -0.2 - 0.02 * k, z0)
        b_ = H(x1, -0.31, z1)
        m = (a + b_) / 2 + V((0, -0.05 * u, 0.03 * u))
        blobs.append(c.cap(a, m, r * u, s=2.6))
        blobs.append(c.cap(m, b_, r * 0.6 * u, s=2.6))
    me = c.metaball_mesh("chef_hair_mb", blobs, resolution=0.012 * u)
    obj = c.new_object("chef_hair", me, [c.mat("hair", HAIR, rough=0.5, spec=0.4)], ch.col)
    c.remesh(obj, voxel=0.007 * u, relax=6, faces=BUDGET["hair"])
    ch.parts["hair"] = obj
    # the band at the bun's base, in the accent colour
    ring = []
    for j in range(24):
        a = 2 * math.pi * j / 24
        ring.append(c.cap(bun_c + V((math.cos(a) * 0.15 * u, math.sin(a) * 0.14 * u, -0.11 * u)),
                          bun_c + V((math.cos(a + 0.27) * 0.15 * u, math.sin(a + 0.27) * 0.14 * u, -0.11 * u)),
                          0.035 * u, s=2.6))
    me = c.metaball_mesh("chef_hairband_mb", ring, resolution=0.008 * u)
    band = c.new_object("chef_hairband", me, [c.mat("hairband", TOMATO, rough=0.6, spec=0.3)], ch.col)
    c.remesh(band, voxel=0.006 * u, faces=300)
    ch.parts["hairband"] = band


def build_hair_quiff(ch: Chef) -> None:
    """Short slicked sides and back, combed back from a tall swept quiff: a wave that rises from the hairline over the
    forehead, crests a little forward of it and rolls back over the crown. Silver; the ears stay free."""
    u = ch.p.u
    H = ch.H
    cx = ch.look.cranium[0]
    blobs = [c.ell(H(0, 0.16, 0.665), (0.445 * cx * u, 0.43 * u, 0.365 * u), s=2.5)]   # the cap, over the crown
    for sx in (-1, 1):
        blobs.append(c.ell(H(0.385 * cx * sx, -0.06, 0.6), (0.035 * u, 0.055 * u, 0.09 * u), s=3.0))   # sideburn
    for sx in (-1, 1):                                   # the temples: the side hair comes forward to the hairline
        blobs.append(c.ell(H(0.29 * cx * sx, -0.13, 0.79), (0.1 * u, 0.15 * u, 0.12 * u), s=2.5))
    blobs.append(c.ell(H(0, -0.13, 0.88), (0.33 * cx * u, 0.19 * u, 0.13 * u), s=2.5))      # the hairline band
    blobs.append(c.ell(H(0, -0.14, 0.99), (0.2 * cx * u, 0.2 * u, 0.12 * u), rot=(0.45, 0, 0), s=2.0))  # the wave
    for x in (-0.22, -0.11, 0.0, 0.11, 0.22):            # a fan of combed strands: root, crest, roll, over the crown
        crest = 1.1 - 2.0 * x * x                        # highest in the middle: a rounded front, wide at the base
        a = H(x * 1.25 * cx, -0.27 + 0.6 * x * x, 0.84 - 0.8 * x * x)
        b_ = H(x * 0.85 * cx, -0.34 + 1.2 * x * x, crest - 0.02)
        d = H(x * 0.6 * cx, -0.1, crest + 0.05)
        e = H(x * 0.5 * cx, 0.2, 1.0)
        r = 0.07 - 0.25 * x * x
        blobs += [c.cap(a, b_, r * u, s=2.2), c.cap(b_, d, r * 0.95 * u, s=2.2), c.cap(d, e, r * 0.7 * u, s=2.2)]
    me = c.metaball_mesh("chef_hair_mb", blobs, resolution=0.012 * u)
    obj = c.new_object("chef_hair", me, [c.mat("hair", HAIR, rough=0.45, spec=0.45)], ch.col)
    c.remesh(obj, voxel=0.007 * u, relax=6, faces=BUDGET["hair"])
    ch.parts["hair"] = obj


BOB = {"front": math.radians(48), "top": 0.98, "cut_front": 0.2, "cut_back": 0.33, "thick": 0.085, "gap": 0.012,
       "fringe": 0.75, "taper": 0.12}   # head units and radians: front edge azimuth, top row, cut height at the front edge and at
#                           the back, thickness, clearance off the head, the fringe's cut line, and how much the
#                           sides come in below their widest point (per head unit of fall)


def _axis_radius(ch: Chef, bvh, a: float, z: float, y0: float) -> tuple[float, Vector | None]:
    """Distance (head units) from the head's vertical axis to the surface hit from outside at azimuth a (0 = the
    face, pi = the back) and height z, with the surface normal there."""
    d = V((math.sin(a), -math.cos(a), 0.0))
    origin = ch.H(0, y0, z) + d * (1.5 * ch.p.u)
    q, n = c.hit(bvh, origin, -d)
    if q is None:
        return 0.2, None
    rel = (q - ch.H(0, y0, z)) / ch.p.u
    return V((rel.x, rel.y, 0)).length, n


def build_hair_bob(ch: Chef) -> None:
    """A sharp bob: the sides and back fall straight from the widest point of the head (over the ears) and are cut
    straight across a little above the jaw line, lower at the front edge than at the back; a blunt fringe across the
    forehead. Laid over the head as solid sheets rather than blobs, so its cut edges stay sharp. The hard hat covers
    the crown."""
    u = ch.p.u
    b = BOB
    y0 = 0.06
    bvh = c.bvh_of([ch.parts["head"]])
    na, nz = 33, 17
    azs = np.linspace(b["front"], 2 * math.pi - b["front"], na)
    rows_s = np.linspace(0.0, 1.0, nz)
    zs = np.zeros((nz, na))
    need = np.zeros((nz, na))                    # the least outer radius that clears the head
    for j, a in enumerate(azs):
        back = (1 - math.cos(a)) / 2             # 0 at the face, 1 at the back
        t = c.smoothstep(0.0, 1.0, (back - (1 - math.cos(b["front"])) / 2) / (1 - (1 - math.cos(b["front"])) / 2))
        cut = b["cut_front"] + (b["cut_back"] - b["cut_front"]) * t
        for i, s_ in enumerate(rows_s):
            z = b["top"] + (cut - b["top"]) * float(s_)
            zs[i, j] = z
            r, _n = _axis_radius(ch, bvh, float(a), z, y0)
            need[i, j] = r + b["gap"] + b["thick"]
    def fall(r: np.ndarray) -> np.ndarray:       # below the widest point the hair hangs almost straight
        for i in range(1, nz):
            dz = zs[i - 1] - zs[i]
            r[i] = np.maximum(r[i], r[i - 1] - b["taper"] * dz)
        return r

    for i in range(nz):                          # no sudden bulge round the ears: at most 0.1 per radian round
        row = need[i].copy()
        for j in range(na):
            need[i, j] = float(np.max(row - 0.1 * np.abs(azs - azs[j])))
    radius = fall(need.copy())
    for _ in range(10):                          # smooth round and down, always clear of the head
        sm = radius.copy()
        sm[1:-1] = (radius[:-2] + 2 * radius[1:-1] + radius[2:]) / 4
        sm[:, 1:-1] = (sm[:, :-2] + 2 * sm[:, 1:-1] + sm[:, 2:]) / 4
        radius = fall(np.maximum(sm, need))
    outer = np.zeros((nz, na, 3))
    normals = np.zeros((nz, na, 3))
    for i in range(nz):
        for j, a in enumerate(azs):
            d = V((math.sin(a), -math.cos(a), 0.0))
            outer[i, j] = ch.H(d.x * radius[i, j], y0 + d.y * radius[i, j], zs[i, j])
            w = c.smoothstep(0.78, 1.0, float(zs[i, j]))      # the top rows curve over towards the crown
            normals[i, j] = (d * (1 - w) + V((0, 0, 1)) * w).normalized()
    verts, faces = c.solid_sheet(outer, normals, b["thick"] * u)
    pieces = [c.mesh_from("bob_tmp", verts, faces, [], None, ch.col)]
    # the fringe: across the forehead from under the hat to a straight cut above the brows, over the curtains' edges
    fa = np.linspace(-(b["front"] + 0.2), b["front"] + 0.2, 19)
    fz = np.linspace(b["top"], b["fringe"], 7)
    outer = np.zeros((len(fz), len(fa), 3))
    normals = np.zeros((len(fz), len(fa), 3))
    for i, z in enumerate(fz):
        for j, a in enumerate(fa):
            r, n = _axis_radius(ch, bvh, float(a), float(z), y0)
            d = V((math.sin(a), -math.cos(a), 0.0))
            r += b["gap"] + 0.045
            outer[i, j] = ch.H(d.x * r, y0 + d.y * r, float(z))
            normals[i, j] = n if n is not None else d
    verts, faces = c.solid_sheet(outer, normals, 0.045 * u)
    pieces.append(c.mesh_from("fringe_tmp", verts, faces, [], None, ch.col))
    for obj in pieces:
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        bm.to_mesh(obj.data)
        bm.free()
    import build_character_body as body  # noqa: PLC0415
    obj = body.join_objects("chef_hair", pieces)
    body.drop_loose(obj)
    obj.data.validate()
    obj.data.materials.clear()
    obj.data.materials.append(c.mat("hair", HAIR, rough=0.5, spec=0.4))
    c.smooth_shade(obj.data)
    ch.parts["hair"] = obj


def build_hard_hat(ch: Chef) -> None:
    """A hard hat in hi-vis yellow: a dome a little boxier than the skull with a raised rib from front to back, a
    peak over the face and a narrow brim round the sides and back that turns down a little. Worn level, the band
    above the fringe; fitted round the head and hair like the toque."""
    u = ch.p.u
    band_z, depth, n_exp = 0.88, 0.33, 3.0
    y0 = 0.06
    centre = ch.H(0, y0, band_z)
    bvh = c.bvh_of([ch.parts["head"], ch.parts["hair"]])
    seg = 48
    need = []
    for j in range(seg):
        a = 2 * math.pi * j / seg
        best = 0.3
        for h in (0.0, 0.05, 0.1, 0.15, 0.2, 0.25):
            r, _n = _axis_radius(ch, bvh, a, band_z + h, y0)
            f = (1 - (h / depth) ** n_exp) ** (1 / n_exp)
            best = max(best, r / f)
        need.append(best + 0.02)
    radii = np.array(need)
    for _ in range(4):
        radii = (np.roll(radii, 1) + radii * 2 + np.roll(radii, -1)) / 4
    radii = np.maximum(radii, np.array(need))
    verts = []
    prof_len = None
    for j in range(seg):
        a = 2 * math.pi * j / seg
        d = V((math.sin(a), -math.cos(a), 0.0))
        R = float(radii[j])
        front = max(0.0, math.cos(a))
        W = 0.06 + 0.16 * front ** 2.5 + 0.025 * max(0.0, -math.cos(a))
        droop = 0.02 + 0.015 * front
        prof = [(R - 0.006, -0.03), (R + 0.5 * W, -0.022 - 0.4 * droop), (R + W, -0.012 - droop),
                (R + W + 0.012, -droop), (R + W, 0.012 - droop), (R + 0.5 * W, 0.02 - 0.4 * droop), (R + 0.012, 0.03)]
        Rd = R + 0.012
        for k in range(1, 15):
            e = (math.pi / 2) * k / 15
            ce, se = math.cos(e), math.sin(e)
            rr = Rd * ce ** (2 / n_exp)
            hh = 0.03 + depth * se ** (2 / n_exp)
            prof.append((rr, hh))
        prof_len = len(prof)
        for rr, hh in prof:
            verts.append(centre + d * (rr * u) + V((0, 0, hh * u)))
    # rows are the profile points, columns the azimuths: reorder to row-major
    grid = np.array([tuple(v) for v in verts]).reshape(seg, prof_len, 3).transpose(1, 0, 2).reshape(-1, 3)
    verts = [V(tuple(q)) for q in grid]
    faces = c.grid_faces(prof_len, seg, closed_cols=True)
    top = len(verts)
    verts.append(centre + V((0, 0, (0.03 + depth + 0.03) * u)))
    for j in range(seg):
        faces.append((top, (prof_len - 1) * seg + (j + 1) % seg, (prof_len - 1) * seg + j))
    hat_mat = c.mat("hat", HAT, rough=0.45, spec=0.5)
    obj = c.mesh_from("chef_hat_dome", verts, faces, [hat_mat], None, ch.col)
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.to_mesh(obj.data)
    bm.free()
    # the rib: a raised ridge along the dome's middle from over the peak to the back, half sunk into it
    rib = []
    for side_a, sign in ((0.0, 1), (math.pi, -1)):
        j = int(round(side_a / (2 * math.pi) * seg)) % seg
        R = float(radii[j]) + 0.012 - 0.012      # sunk, so it stands only a little proud of the dome
        for k in range(1, 16):
            e = (math.pi / 2) * k / 16
            rr = R * math.cos(e) ** (2 / n_exp)
            hh = 0.03 + depth * math.sin(e) ** (2 / n_exp)
            rib.append(centre + V((0, -sign * rr * u, hh * u)))
    rib = rib[:15] + list(reversed(rib[15:]))
    blobs = [c.cap(q1, q2, 0.026 * u, s=2.4) for q1, q2 in zip(rib[:-1], rib[1:])]
    me = c.metaball_mesh("hat_rib_mb", blobs, resolution=0.008 * u)
    rib_obj = c.new_object("chef_hat_rib", me, [hat_mat], ch.col)
    c.remesh(rib_obj, voxel=0.007 * u, faces=600)
    import build_character_body as body  # noqa: PLC0415
    obj = body.join_objects("chef_hat", [obj, rib_obj])
    body.drop_loose(obj)
    obj.data.validate()                          # one duplicate edge where the dome's last ring meets the cap
    c.smooth_shade(obj.data)
    ch.parts["hat"] = obj


def monocle_ring(ch: Chef) -> tuple[Vector, Vector, Vector, Vector, float]:
    """Centre, forward, side, up and radius of the monocle's ring in front of his right eye (sx = -1)."""
    centre, fwd, side, up, r = eye_frame(ch, -1)
    # forward of the lids and a little out from the nose, so his large nose never cuts the ring's inner side
    return centre + fwd * (r * 1.45) + up * (r * 0.08) - side * (r * 0.12), fwd, side, up, r * 1.2


def monocle_anchor(ch: Chef) -> Vector:
    """Where the chain leaves the ring: low on its outer side."""
    c0, _fwd, side, up, rr = monocle_ring(ch)
    a = math.radians(235)
    return c0 + (side * math.cos(a) + up * math.sin(a)) * rr


def build_monocle(ch: Chef) -> None:
    """A gold monocle: one ring a little larger than the eye's opening in front of his right eye, its top just
    under the brow, and a small eye for the chain. Rigid to the head; it casts no shadow. The chain to the lapel is
    built with the costume (it needs the jacket)."""
    u = ch.p.u
    c0, fwd, side, up, rr = monocle_ring(ch)
    t = 0.0085 * u
    seg, ring = 44, 8
    vs = []
    for j in range(seg):
        a_ = 2 * math.pi * j / seg
        radial = side * math.cos(a_) + up * math.sin(a_)
        mid = c0 + radial * rr
        for k in range(ring):
            b_ = 2 * math.pi * k / ring
            vs.append(mid + radial * (t * math.cos(b_)) + fwd * (t * 1.4 * math.sin(b_)))
    fs = c.grid_faces(seg, ring, closed_cols=True)
    fs += [((seg - 1) * ring + k, (seg - 1) * ring + (k + 1) % ring, (k + 1) % ring, k) for k in range(ring)]
    obj = c.mesh_from("chef_monocle", [tuple(v) for v in vs], fs,
                      [c.mat("monocle", ch.look.monocle, rough=0.3, metal=0.8, spec=0.5)], None, ch.col)
    c.smooth_shade(obj.data)
    obj.visible_shadow = False
    ch.parts["monocle"] = obj


def build_glasses(ch: Chef) -> None:
    """Round glasses: a thin ring in front of each eye (clear of the lids, the top rim just under the brow), a bridge
    over the nose and arms back into the hair over the ears. Swept tubes, not metaballs: rims this thin would break
    into beads. Rigid to the head; they cast no shadow (thin rims throw ring shadows on the cheeks)."""
    u = ch.p.u
    t = 0.0057 * u                                    # two thirds of the earlier rims
    verts: list = []
    faces: list = []

    def add(vs, fs):
        base = len(verts)
        verts.extend(vs)
        faces.extend(tuple(base + i for i in f) for f in fs)

    inner, outer = {}, {}
    seg, ring = 40, 8
    for sx in (1, -1):
        centre, fwd, side, up, r = eye_frame(ch, sx)
        c0 = centre + fwd * (r * 1.25) + up * (r * 0.22)      # raised: the top rim sits just under the brow
        rr = r * 1.0                                         # smaller than before
        vs = []
        for j in range(seg):
            a_ = 2 * math.pi * j / seg
            radial = side * math.cos(a_) + up * math.sin(a_)
            mid = c0 + radial * rr
            for k in range(ring):
                b_ = 2 * math.pi * k / ring
                vs.append(mid + radial * (t * math.cos(b_)) + fwd * (t * math.sin(b_)))
        fs = c.grid_faces(seg, ring, closed_cols=True)
        fs += [((seg - 1) * ring + k, (seg - 1) * ring + (k + 1) % ring, (k + 1) % ring, k) for k in range(ring)]
        add(vs, fs)
        rim = [c0 + (side * math.cos(2 * math.pi * j / seg) + up * math.sin(2 * math.pi * j / seg)) * rr
               for j in range(seg)]
        inner[sx] = min(rim, key=lambda q: abs(q.x))
        outer[sx] = max(rim, key=lambda q: abs(q.x))
    z_up = V((0, 0, 1))
    bridge_mid = ch.H(0, -0.41, 0.5)
    for path in ([inner[1], (inner[1] + bridge_mid) / 2 + V((0, 0, 0.006 * u)), bridge_mid,
                  (bridge_mid + inner[-1]) / 2 + V((0, 0, 0.006 * u)), inner[-1]],):
        add(*c.sweep(path, [z_up] * len(path), [t * 0.95] * len(path), [t * 0.95] * len(path), ring=8))
    for sx in (1, -1):                       # the arms run just outside the head to the top of the ear
        bend = ch.H(0.425 * sx, -0.12, 0.51)
        path = [outer[sx], outer[sx].lerp(bend, 0.5), bend, ch.H(0.44 * sx, 0.08, 0.53)]
        add(*c.sweep(path, [z_up] * len(path), [t * 0.95] * len(path), [t * 0.95] * len(path), ring=8))
    obj = c.mesh_from("chef_glasses", [tuple(v) for v in verts], faces,
                      [c.mat("glasses", ch.look.glasses, rough=0.35, spec=0.5)], None, ch.col)
    c.smooth_shade(obj.data)
    obj.visible_shadow = False
    ch.parts["glasses"] = obj


def build_hat(ch: Chef) -> None:
    """A pleated toque about one head tall: a band fitted to the head and hair, pleated walls, a puffed top."""
    u = ch.p.u
    tilt = math.radians(8)
    band_z = 0.79
    centre = ch.H(0, 0.06, band_z)
    axis = V((0, math.sin(tilt), math.cos(tilt)))              # tipped back
    fx = V((1, 0, 0))
    fy = V((0, -math.cos(tilt), math.sin(tilt)))               # towards the face, square to the tipped axis
    bvh = c.bvh_of([ch.parts["head"], ch.parts["hair"]])
    seg = 72
    radii = []
    for j in range(seg):
        a = 2 * math.pi * j / seg
        d = fx * math.sin(a) + fy * math.cos(a)
        best = 0.3 * u
        for h in (0.0, 0.05, 0.1, 0.16):
            o = centre + axis * (h * u) + d * (1.2 * u)
            p, _n = c.hit(bvh, o, -d)
            if p is not None:
                best = max(best, (p - (centre + axis * (h * u))).length)
        radii.append(best + 0.018 * u)
    radii = np.array(radii)
    for _ in range(4):
        radii = (np.roll(radii, 1) + radii * 2 + np.roll(radii, -1)) / 4
    k = ch.p.hat_height / 0.98                                  # the profile below is drawn for a height of 0.98
    prof = [(-0.01, 0.97, 0.0), (0.0, 1.0, 0.0), (0.03, 1.01, 0.0), (0.06, 1.012, 0.0), (0.1, 1.012, 0.0),
            (0.13, 1.0, 0.0), (0.15, 1.02, 0.012)]
    for t in np.linspace(0, 1, 9)[1:]:
        prof.append((0.15 + 0.5 * t, 1.02 + 0.14 * t ** 1.3, 0.012 + 0.028 * t))
    for t in np.linspace(0, 1, 6)[1:]:
        ang = t * math.pi / 2
        prof.append((0.65 + 0.12 * math.sin(min(ang * 1.4, math.pi / 2)), 1.16 + 0.14 * math.sin(ang), 0.04))
    for t in np.linspace(0, 1, 8)[1:]:
        ang = t * math.pi / 2
        prof.append((0.78 + 0.2 * math.sin(ang), 1.3 * math.cos(ang) + 0.0001, 0.04 * math.cos(ang)))
    prof = [(h if h <= 0.15 else 0.15 + (h - 0.15) * k * 1.0, sc, amp) for h, sc, amp in prof]
    pleats = 12
    verts = []
    for h, sc, amp in prof:
        for j in range(seg):
            a = 2 * math.pi * j / seg
            d = fx * math.sin(a) + fy * math.cos(a)
            wave = abs(math.cos(pleats * a / 2)) ** 0.6 * 2 - 1
            rr = radii[j] * sc * (1 + amp * wave)
            verts.append(centre + axis * (h * u) + d * rr)
    rows = len(prof)
    faces = c.grid_faces(rows, seg, closed_cols=True)
    top = len(verts)
    verts.append(centre + axis * (prof[-1][0] * u + 0.005 * u))
    for j in range(seg):
        faces.append((top, (rows - 1) * seg + (j + 1) % seg, (rows - 1) * seg + j))
    fm = []
    for i in range(len(faces)):
        row = i // seg if i < (rows - 1) * seg else rows
        fm.append(1 if row in (2, 3) else 0)
    obj = c.mesh_from("chef_hat", verts, faces, [c.mat("hat", HAT, rough=0.8, spec=0.3),
                                                 c.mat("tomato", TOMATO, rough=0.45)], fm, ch.col)
    ch.parts["hat"] = obj


# ---------------------------------------------------------------- the face's test action


def face_test_action(ch: Chef) -> list[tuple[int, str, dict]]:
    """An action that plays every shape in turn, one frame each, on both keyed meshes (kept with a fake user).
    Returns (frame, label, key values) for the contact sheet. Correctives play with their state and talk shape."""
    frames: list[tuple[int, str, dict]] = [(1, "Basis (neutral)", {})]
    f = 2
    for name in ch.keys:
        frames.append((f, name, {name: 1.0}))
        f += 1
    for name, (state, vis) in ch.correctives.items():
        frames.append((f, f"{state} + {vis.split('_')[1]} + corrective", {state: 1.0, vis: 1.0, name: 1.0}))
        f += 1
    for obj in (ch.parts["head"], ch.parts["face"]):
        key = obj.data.shape_keys
        key.animation_data_create()
        act = bpy.data.actions.new(f"face_test_{obj.name}")
        act.use_fake_user = True
        key.animation_data.action = act
        names = [kb.name for kb in key.key_blocks[1:]]
        for frame, _label, values in frames:
            for n in names:
                kb = key.key_blocks[n]
                kb.value = values.get(n, 0.0)
                kb.keyframe_insert("value", frame=frame)
        for fc in act.fcurves:
            for kp in fc.keyframe_points:
                kp.interpolation = "CONSTANT"
    bpy.context.scene.frame_start = 1
    bpy.context.scene.frame_end = frames[-1][0]
    return frames


# ---------------------------------------------------------------- assembly


def apply_look(look: cast.Look) -> None:
    """One character is built per run: its colours become this module's palette (read by both builder modules)."""
    global SKIN, SKIN_ROSE, LIP, HAIR, BROW, IRIS, JACKET, TOMATO, TOP, TROUSERS, SHOE, SOLE, HAT  # noqa: PLW0603
    SKIN, SKIN_ROSE, LIP, HAIR, IRIS = look.skin, look.skin_rose, look.lip, look.hair, look.iris
    BROW = look.brow or look.hair
    o = look.outfit
    JACKET, TOMATO, TROUSERS, SHOE, SOLE, HAT = o["jacket"], o["accent"], o["trousers"], o["shoe"], o["sole"], \
        o["hat"]
    TOP = o.get("top", o["accent"])
    EYE.update(x=EYE_BASE["x"] * look.eye_spread, r=EYE_BASE["r"] * look.eye_size,
               depth=EYE_BASE["depth"] + look.eye_depth)


def build(key: str = "chef", only: str = "all", mouth: str = "real") -> Chef:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    c.reset_mats()
    _BVH.clear()
    _LOWER_REST.clear()
    p = PROPORTIONS[key]
    look = cast.CAST[key]
    apply_look(look)
    col = bpy.data.collections.new(f"chef_{key}")
    bpy.context.scene.collection.children.link(col)
    ch = Chef(p=p, col=col, mouth=mouth, look=look)
    ch.states = {s: {k: w * look.expressiveness for k, w in P.items()} for s, P in fr.STATES.items()}
    ch.head_origin = V((0.0, -0.06 * p.u, p.chin_z))
    build_head(ch)
    build_face(ch)
    if look.hair_style == "bun":
        build_hair_bun(ch)
    elif look.hair_style == "quiff":
        build_hair_quiff(ch)
    elif look.hair_style == "bob":
        build_hair_bob(ch)
    else:
        build_hair(ch)
    if look.headwear == "toque":
        build_hat(ch)
    elif look.headwear == "hardhat":
        build_hard_hat(ch)
    if look.glasses:
        build_glasses(ch)
    if look.monocle:
        build_monocle(ch)
    if only == "head":
        return ch
    import build_character_body as body  # noqa: PLC0415  (the body is in its own module to keep files readable)
    # run as a script, this file is __main__ and the body module holds its own import of it: give that one the
    # character's palette too
    body.bc.apply_look(look)
    if only == "mannequin":
        body.build_mannequin(ch)
        return ch
    body.build_body(ch)
    return ch


def name_table(ch: Chef) -> dict:
    """The 52 ARKit names against what the exported head really has."""
    keyed = {kb.name for kb in ch.parts["head"].data.shape_keys.key_blocks}
    table = {}
    for n in fr.ARKIT:
        if n in keyed:
            table[n] = "shape key"
        elif n in fr.BY_BONES:
            table[n] = "eye bone (eye.L / eye.R)"
        else:
            table[n] = "MISSING"
    return table


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", choices=sorted(PROPORTIONS), default="chef")
    ap.add_argument("--only", default="all")
    ap.add_argument("--no-export", action="store_true")
    args = ap.parse_args(argv)
    ch = build(args.variant, args.only)
    OUT.mkdir(parents=True, exist_ok=True)
    suffix = "" if args.only == "all" else "_" + args.only
    frames = face_test_action(ch)
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT / f"{args.variant}{suffix}.blend"))
    tris = {}
    for name, obj in ch.parts.items():
        if getattr(obj, "type", None) == "MESH":
            tris[name] = sum(len(poly.vertices) - 2 for poly in obj.data.polygons)
    import json  # noqa: PLC0415
    print("NUMBERS", json.dumps(ch.p.numbers()))
    print("BUILT", args.variant, "triangles", tris, "total", sum(tris.values()))
    print("KEYS", len(ch.parts["head"].data.shape_keys.key_blocks) - 1, "test action frames", len(frames))
    table = name_table(ch)
    print("NAMES", sum(v == "shape key" for v in table.values()), "keys,",
          sum(v.startswith("eye bone") for v in table.values()), "by bones,",
          [k for k, v in table.items() if v == "MISSING"], "missing")
    (OUT / f"{args.variant}_face.json").write_text(json.dumps({
        "names": table, "states": ch.states, "visemes": fr.VISEMES, "gaze": fr.GAZE,
        "correctives": {k: list(v) for k, v in ch.correctives.items()},
        "corrective_sizes_heads": ch.corrective_sizes, "symmetry": ch.symmetry}, indent=1), encoding="utf-8")
    if args.only == "all":
        import build_character_body as body  # noqa: PLC0415
        report = body.weight_report(ch)
        (OUT / f"weights_{args.variant}.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
        wide = {k: v for k, v in report.items() if v["mean distance from joint, heads"] > 0.6}
        print("WEIGHTS", args.variant, len(report), "blended groups;", len(wide), "spread wide:", sorted(wide)[:12])
    if args.only == "all" and not args.no_export:
        export(ch, OUT / f"{args.variant}.glb")


def export(ch: Chef, path: Path) -> None:
    """glTF with the skin and the face shape keys (morph targets); armature modifiers are not applied."""
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    for obj in ch.parts.values():
        obj.select_set(True)
    bpy.context.view_layer.objects.active = ch.parts["rig"]
    bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", use_selection=True, export_apply=False,
                              export_yup=True, export_skins=True, export_morph=True, export_morph_normal=False,
                              export_animations=False, export_materials="EXPORT", export_vertex_color="MATERIAL",
                              export_all_vertex_colors=False)
    print("EXPORTED", path, path.stat().st_size)


if __name__ == "__main__":
    main()
