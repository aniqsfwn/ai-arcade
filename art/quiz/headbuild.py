"""Builds the parts of a stylized head (head.py) as numpy arrays, colours them, closes the mouth and computes the
face blend shapes. Blender is used only to decimate the meshed volumes.

The face shapes follow the ARKit names (Left means the character's left, +x) so the engine can drive them the same
way for every character; the twelve expressions are weight sets over them
(EXPRESSIONS below, exported beside the model).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import bpy
import numpy as np

import blendkit as bk
import sdf
from head import HeadDesign, smooth

# The 52 ARKit names are the interface between a performance and a face. Every name below is a key on the mesh;
# eyeLookIn/Out are done by turning the eyeball nodes (eyeLookUp/Down also turn them; their keys make the lids follow).
ARKIT_52 = [
    "eyeBlinkLeft", "eyeLookDownLeft", "eyeLookInLeft", "eyeLookOutLeft", "eyeLookUpLeft", "eyeSquintLeft",
    "eyeWideLeft", "eyeBlinkRight", "eyeLookDownRight", "eyeLookInRight", "eyeLookOutRight", "eyeLookUpRight",
    "eyeSquintRight", "eyeWideRight", "jawForward", "jawLeft", "jawRight", "jawOpen", "mouthClose", "mouthFunnel",
    "mouthPucker", "mouthLeft", "mouthRight", "mouthSmileLeft", "mouthSmileRight", "mouthFrownLeft",
    "mouthFrownRight", "mouthDimpleLeft", "mouthDimpleRight", "mouthStretchLeft", "mouthStretchRight",
    "mouthRollLower", "mouthRollUpper", "mouthShrugLower", "mouthShrugUpper", "mouthPressLeft", "mouthPressRight",
    "mouthLowerDownLeft", "mouthLowerDownRight", "mouthUpperUpLeft", "mouthUpperUpRight", "browDownLeft",
    "browDownRight", "browInnerUp", "browOuterUpLeft", "browOuterUpRight", "cheekPuff", "cheekSquintLeft",
    "cheekSquintRight", "noseSneerLeft", "noseSneerRight", "tongueOut",
]
EYE_NODE_ONLY = {"eyeLookInLeft", "eyeLookOutLeft", "eyeLookInRight", "eyeLookOutRight"}
FACE_KEYS = [name for name in ARKIT_52 if name not in EYE_NODE_ONLY]

# The twelve facial states:
# each moves brows, lids, cheeks and mouth together, and the one-sided ones (confident = smug, confused = doubt,
# thinking) are asymmetric. Weights over FACE_KEYS; missing keys are 0. Values above 1 exaggerate.
EXPRESSIONS: dict[str, dict[str, float]] = {
    "neutral": {},
    "happy": {"mouthSmileLeft": 1.0, "mouthSmileRight": 1.0, "jawOpen": 0.2, "mouthUpperUpLeft": 0.5,
              "mouthUpperUpRight": 0.5, "cheekSquintLeft": 0.7, "cheekSquintRight": 0.7, "eyeSquintLeft": 0.4,
              "eyeSquintRight": 0.4, "browInnerUp": 0.25, "browOuterUpLeft": 0.35, "browOuterUpRight": 0.3},
    "sad": {"browInnerUp": 0.85, "browDownLeft": 0.35, "browDownRight": 0.35, "eyeBlinkLeft": 0.42,
            "eyeBlinkRight": 0.36, "eyeLookDownLeft": 0.4, "eyeLookDownRight": 0.4, "mouthFrownLeft": 1.0,
            "mouthFrownRight": 0.95, "mouthShrugLower": 0.5, "mouthPressLeft": 0.25, "mouthPressRight": 0.25,
            "mouthRollLower": 0.15},
    "confused": {"browOuterUpLeft": 1.0, "browDownRight": 1.0, "eyeSquintRight": 0.7, "eyeWideLeft": 0.5,
                 "cheekSquintRight": 0.5, "mouthLeft": 1.0, "mouthFrownRight": 0.5, "mouthUpperUpLeft": 0.4,
                 "mouthPressRight": 0.4, "noseSneerRight": 0.3},
    "curious": {"browOuterUpLeft": 1.0, "browInnerUp": 0.35, "browDownRight": 0.15, "eyeWideLeft": 0.8,
                "eyeWideRight": 0.7, "jawOpen": 0.12, "mouthPucker": 0.4, "mouthFunnel": 0.35,
                "mouthLowerDownLeft": 0.2, "mouthLowerDownRight": 0.2},
    "surprised": {"browInnerUp": 1.0, "browOuterUpLeft": 1.0, "browOuterUpRight": 1.0, "eyeWideLeft": 1.0,
                  "eyeWideRight": 1.0, "jawOpen": 0.65, "mouthFunnel": 0.3, "mouthLowerDownLeft": 0.45,
                  "mouthLowerDownRight": 0.45, "mouthUpperUpLeft": 0.35, "mouthUpperUpRight": 0.35},
    "excited": {"mouthSmileLeft": 1.0, "mouthSmileRight": 1.0, "jawOpen": 0.55, "mouthUpperUpLeft": 0.6,
                "mouthUpperUpRight": 0.6, "mouthLowerDownLeft": 0.3, "mouthLowerDownRight": 0.3, "browInnerUp": 0.6,
                "browOuterUpLeft": 0.8, "browOuterUpRight": 0.75, "eyeWideLeft": 0.6, "eyeWideRight": 0.6,
                "cheekSquintLeft": 0.55, "cheekSquintRight": 0.55},
    "frustrated": {"browDownLeft": 1.0, "browDownRight": 1.0, "eyeSquintLeft": 0.75, "eyeSquintRight": 0.7,
                   "cheekSquintLeft": 0.45, "cheekSquintRight": 0.4, "noseSneerLeft": 0.5, "noseSneerRight": 0.4,
                   "mouthFrownLeft": 0.6, "mouthFrownRight": 0.55, "mouthPressLeft": 0.85, "mouthPressRight": 0.85,
                   "mouthShrugLower": 0.35, "mouthRollLower": 0.15},
    "confident": {"browOuterUpLeft": 1.0, "browDownRight": 0.3, "eyeBlinkRight": 0.5, "eyeBlinkLeft": 0.15,
                  "cheekSquintLeft": 0.7, "mouthSmileLeft": 1.0, "mouthSmileRight": 0.05, "mouthLeft": 0.4,
                  "mouthDimpleLeft": 0.6, "mouthPressRight": 0.35},
    "nervous": {"browInnerUp": 1.0, "browDownLeft": 0.15, "browDownRight": 0.15, "eyeWideLeft": 0.55,
                "eyeWideRight": 0.5, "cheekSquintLeft": 0.3, "cheekSquintRight": 0.3, "mouthStretchLeft": 1.0,
                "mouthStretchRight": 1.0, "mouthLowerDownLeft": 1.0, "mouthLowerDownRight": 1.0,
                "mouthUpperUpLeft": 0.1, "mouthUpperUpRight": 0.1, "jawOpen": 0.14, "mouthFrownLeft": 0.3,
                "mouthFrownRight": 0.3},
    "laughing": {"mouthSmileLeft": 1.0, "mouthSmileRight": 1.0, "jawOpen": 0.8, "mouthUpperUpLeft": 0.8,
                 "mouthUpperUpRight": 0.8, "mouthLowerDownLeft": 0.35, "mouthLowerDownRight": 0.35,
                 "eyeSquintLeft": 0.9, "eyeSquintRight": 0.9, "eyeBlinkLeft": 0.35, "eyeBlinkRight": 0.35,
                 "cheekSquintLeft": 1.0, "cheekSquintRight": 1.0, "browInnerUp": 0.45, "browOuterUpLeft": 0.3,
                 "browOuterUpRight": 0.3},
    "thinking": {"browDownLeft": 0.6, "browDownRight": 0.45, "browInnerUp": 0.15, "eyeSquintLeft": 0.35,
                 "eyeSquintRight": 0.25, "eyeLookUpLeft": 0.6, "eyeLookUpRight": 0.6, "mouthLeft": 1.0,
                 "mouthPressLeft": 0.8, "mouthPressRight": 0.8, "mouthRollLower": 0.25, "mouthFrownLeft": 0.25,
                 "mouthFrownRight": 0.25, "mouthShrugLower": 0.3},
}

# Where the eyes look and how the head sits for each expression (degrees): look = [towards the character's left,
# up], tilt = head rolled towards the character's left, nod = head tipped back (+) or down (-).
EXPRESSION_POSE: dict[str, dict[str, list | float]] = {
    "sad": {"look": [0, -10], "nod": -6},
    "confused": {"look": [-8, 4], "tilt": 12},
    "curious": {"look": [10, 2], "tilt": -8},
    "frustrated": {"look": [0, -4], "nod": -4},
    "confident": {"look": [-6, 0], "nod": 4, "tilt": -4},
    "nervous": {"look": [12, 0]},
    "laughing": {"nod": 8},
    "thinking": {"look": [20, 14], "tilt": 5},
}

# Mouth shapes for speech, added ON TOP of the current expression (lessons 8.6). Each is a rule over the
# expression's weights: speak(expression, viseme) below. The closures matter most: on B, M and P the lips meet even
# when the expression holds the jaw open (mouthClose takes the jaw's own value).
VISEMES = {
    "PP": "lips closed (B, M, P)",
    "FF": "lower lip tucked under the upper teeth (F, V)",
    "EE": "wide (EE)",
    "OO": "narrow and round (OO, U)",
    "AA": "open (AH)",
}
def character_expressions(spec: dict) -> dict[str, dict[str, float]]:
    """The shared expressions with a character's own additions merged in (spec "expression_overrides": per
    expression, keys added or replaced), e.g. the host's neutral face carries a slight smile."""
    out = {name: dict(weights) for name, weights in EXPRESSIONS.items()}
    for name, extra in spec.get("expression_overrides", {}).items():
        out.setdefault(name, {}).update(extra)
    return out


_MOUTH = ("mouth", "jaw", "tongue")
SPEECH_JAW = 0.3  # speech opens the jaw to about a quarter of its range, whatever the expression holds
MOUTH_CLOSE_MAX = 0.6  # mouthClose is a corrective; above this it stretches the chin (the game never goes higher)


def speak(expression: dict, viseme: str, amount: float = 1.0) -> dict:
    """The weights for an expression with a speech mouth shape over it: brows, lids and cheeks stay; the mouth
    keys are changed by the viseme's rule; amount blends from the expression (0) to the full shape (1)."""
    w = dict(expression)
    jaw = w.get("jawOpen", 0.0)
    m = {k: v for k, v in w.items() if k.startswith(_MOUTH)}
    if viseme == "PP":
        for k in ("mouthUpperUpLeft", "mouthUpperUpRight", "mouthLowerDownLeft", "mouthLowerDownRight",
                  "mouthFunnel", "mouthPucker", "mouthStretchLeft", "mouthStretchRight"):
            m[k] = 0.0
        m["jawOpen"] = min(jaw, SPEECH_JAW)
        m["mouthClose"] = m["jawOpen"]
        m["mouthPressLeft"] = max(m.get("mouthPressLeft", 0.0), 0.3)
        m["mouthPressRight"] = max(m.get("mouthPressRight", 0.0), 0.3)
    elif viseme == "FF":
        for k in ("mouthLowerDownLeft", "mouthLowerDownRight", "mouthFunnel", "mouthPucker"):
            m[k] = 0.0
        m["jawOpen"] = 0.1
        m["mouthClose"] = 0.0
        m["mouthRollLower"] = 1.0
        m["mouthUpperUpLeft"] = max(m.get("mouthUpperUpLeft", 0.0), 0.25)
        m["mouthUpperUpRight"] = max(m.get("mouthUpperUpRight", 0.0), 0.25)
    elif viseme == "EE":  # the widest shape, both tooth bands showing
        m["jawOpen"] = min(max(jaw, 0.15), SPEECH_JAW)
        for k, v in (("mouthStretchLeft", 0.85), ("mouthStretchRight", 0.85), ("mouthUpperUpLeft", 0.5),
                     ("mouthUpperUpRight", 0.5), ("mouthLowerDownLeft", 0.45), ("mouthLowerDownRight", 0.45),
                     ("mouthSmileLeft", 0.2), ("mouthSmileRight", 0.2)):
            m[k] = max(m.get(k, 0.0), v)
        m["mouthPucker"] = 0.0
        m["mouthFunnel"] = 0.0
    elif viseme == "OO":
        for k in ("mouthSmileLeft", "mouthSmileRight", "mouthStretchLeft", "mouthStretchRight"):
            m[k] = m.get(k, 0.0) * 0.15
        m["jawOpen"] = max(min(jaw, 0.2), 0.12)
        m["mouthPucker"] = 1.0
        m["mouthFunnel"] = 1.0
    elif viseme == "AA":
        m["jawOpen"] = SPEECH_JAW
        m["mouthLowerDownLeft"] = max(m.get("mouthLowerDownLeft", 0.0), 0.3)
        m["mouthLowerDownRight"] = max(m.get("mouthLowerDownRight", 0.0), 0.3)
    else:
        raise KeyError(viseme)
    keys = set(m) | {k for k in w if k.startswith(_MOUTH)}
    for k in keys:
        a, b = w.get(k, 0.0), m.get(k, 0.0)
        w[k] = a + (b - a) * amount
    return {k: v for k, v in w.items() if abs(v) > 1e-6}


@dataclass
class Part:
    name: str
    co: np.ndarray            # neutral positions (head coordinates)
    faces: list
    rgb: np.ndarray           # per-vertex sRGB
    keys: dict = field(default_factory=dict)   # key name -> positions


def gauss(co, centre, sigma):
    return np.exp(-(((co - np.asarray(centre)) / np.asarray(sigma)) ** 2).sum(axis=1))


def inverted_faces(fn, co: np.ndarray, faces) -> np.ndarray:
    """Indices of faces whose normal points into the volume (folds left by decimation or edge splitting)."""
    tri = np.array([f[:3] for f in faces])
    a, b, c = co[tri[:, 0]], co[tri[:, 1]], co[tri[:, 2]]
    n = np.cross(b - a, c - a)
    g = sdf.gradient(fn, ((a + b + c) / 3).astype(np.float32)).astype(np.float64)
    return np.flatnonzero((n * g).sum(axis=1) < 0)


def relax(fn, co: np.ndarray, faces, step: float, fixed=None, rounds: int = 4, amount: float = 0.5) -> np.ndarray:
    """Even out the triangles along the surface: each vertex moves towards the average of its neighbours and is put
    back on the surface. Removes the faint terraces the voxel meshing leaves on broad, gently curved areas."""
    neighbours = [set() for _ in range(len(co))]
    for f in faces:
        for i, a in enumerate(f):
            neighbours[a].update(f[:i] + f[i + 1:])
    index = [np.fromiter(n, dtype=np.int64) for n in neighbours]
    co = co.copy()
    move = np.ones(len(co), dtype=bool) if fixed is None else ~fixed
    for _ in range(rounds):
        avg = np.array([co[n].mean(axis=0) if len(n) else co[i] for i, n in enumerate(index)])
        target = co + (avg - co) * amount
        co[move] = sdf.project(fn, target[move].astype(np.float32), 2, max_step=step).astype(np.float64)
    return co


def unfold(fn, co: np.ndarray, faces, step: float, fixed=None, rounds: int = 8) -> tuple[np.ndarray, int]:
    """Smooth out folds: the vertices of inverted faces (and their neighbours) move to the average of their
    neighbours and back onto the surface, until no face is inverted. Returns the coordinates and how many
    inverted faces remain."""
    neighbours = [set() for _ in range(len(co))]
    for f in faces:
        for i, a in enumerate(f):
            neighbours[a].update(f[:i] + f[i + 1:])
    co = co.copy()
    bad = inverted_faces(fn, co, faces)
    for _ in range(rounds):
        if len(bad) == 0:
            break
        verts = {v for i in bad for v in faces[i]}
        verts |= {n for v in list(verts) for n in neighbours[v]}
        if fixed is not None:
            verts = {v for v in verts if not fixed[v]}
        verts = np.array(sorted(verts))
        if len(verts) == 0:
            break
        avg = np.array([co[list(neighbours[v])].mean(axis=0) for v in verts])
        co[verts] = sdf.project(fn, avg.astype(np.float32), 2, max_step=step).astype(np.float64)
        bad = inverted_faces(fn, co, faces)
    return co, len(bad)


def mirror_exact(co: np.ndarray) -> np.ndarray:
    """Pair each vertex with its mirror image across x = 0 and average the pair, so the halves match exactly."""
    from mathutils.kdtree import KDTree

    tree = KDTree(len(co))
    for i, c in enumerate(co):
        tree.insert(c, i)
    tree.balance()
    out = co.copy()
    for i, c in enumerate(co):
        _, j, dist = tree.find((-c[0], c[1], c[2]))
        if dist < 2e-4:
            m = (co[i] + co[j] * np.array([-1.0, 1.0, 1.0])) / 2
            out[i] = m
    return out


def symmetry_error(co: np.ndarray) -> float:
    """Largest distance from a vertex's mirror image to the nearest vertex (0 for a symmetrical mesh)."""
    from mathutils.kdtree import KDTree

    tree = KDTree(len(co))
    for i, c in enumerate(co):
        tree.insert(c, i)
    tree.balance()
    return max(tree.find((-c[0], c[1], c[2]))[2] for c in co)


def mesh_volume(fn, lo, hi, step, tris, cut=None, max_edge: float | None = None,
                keep_out=None, relax_rounds: int = 0, symmetric: bool = False) -> tuple[np.ndarray, list]:
    """Mesh a volume, optionally cut it open with a plane (point, normal: the part below is removed), decimate it,
    put the vertices back on the surface, and split edges longer than max_edge (the decimator leaves long slivers
    on gently curved areas such as the neck, which shade as streaks)."""
    import bmesh
    from mathutils import Vector

    verts, quads = sdf.surface_nets(fn, lo, hi, step)
    obj = bk.make_mesh("tmp_volume", verts, quads)
    if cut is not None:
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], dist=1e-7,
                               plane_co=Vector(cut[0]), plane_no=Vector(cut[1]), clear_inner=True)
        bm.to_mesh(obj.data)
        bm.free()
    bk.decimate(obj, tris, symmetric=False)
    if symmetric:  # keep the +x half and mirror it: a perfectly symmetrical mesh, so left and right shapes mirror
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        bmesh.ops.symmetrize(bm, input=bm.verts[:] + bm.edges[:] + bm.faces[:], direction="X", dist=1e-5)
        bm.to_mesh(obj.data)
        bm.free()
    co = sdf.project(fn, bk.mesh_coords(obj).astype(np.float32), 2, max_step=step * 0.5).astype(np.float64)
    if symmetric:  # the projection is symmetric up to rounding; make the halves match exactly
        co = mirror_exact(co)
    if cut is not None:  # the cut ring stays exactly on its plane
        h = (co - np.asarray(cut[0])) @ np.asarray(cut[1])
        ring = np.abs(h) < 0.0006
        co[ring] -= np.outer(h[ring], np.asarray(cut[1]))
    bk.set_coords(obj, co)
    if max_edge:
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        for _ in range(3):
            long = [e for e in bm.edges if e.calc_length() > max_edge
                    and not (keep_out and any(keep_out(np.array(v.co)) for v in e.verts))]
            if not long:
                break
            fresh = bmesh.ops.subdivide_edges(bm, edges=long, cuts=1, use_grid_fill=False)["geom_inner"]
            new_verts = [v for v in fresh if isinstance(v, bmesh.types.BMVert)]
            bmesh.ops.triangulate(bm, faces=bm.faces[:])
            pts = np.array([v.co for v in new_verts], dtype=np.float32)
            if len(pts):
                moved = sdf.project(fn, pts, 2, max_step=step).astype(np.float64)
                for v, c in zip(new_verts, moved):
                    if cut is None or not v.is_boundary:
                        v.co = Vector(c)
        faces = [f for f in bm.faces if not (keep_out and any(keep_out(np.array(v.co)) for v in f.verts))]
        bmesh.ops.beautify_fill(bm, faces=faces, edges=list({e for f in faces for e in f.edges}))
        bm.to_mesh(obj.data)
        bm.free()
    co = bk.mesh_coords(obj)
    faces = [list(p.vertices) for p in obj.data.polygons]
    boundary = None
    if cut is not None:  # the open ring stays exactly where the cut put it
        boundary = np.abs((co - np.asarray(cut[0])) @ np.asarray(cut[1])) < 1e-4
    if relax_rounds:
        co = relax(fn, co, faces, step, fixed=boundary, rounds=relax_rounds)
    co, left = unfold(fn, co, faces, step, fixed=boundary)
    if symmetric:
        co = mirror_exact(co)
    print("MESH", len(co), "verts; inverted faces left after unfolding:", left)
    bpy.data.objects.remove(obj)
    return co, faces


class HeadBuilder:
    def __init__(self, design: HeadDesign, look: dict, step: float = 0.0009, skin_tris: int = 11000,
                 max_edge: float = 0.0085):
        self.max_edge = max_edge
        self.d = design
        self.look = look
        self.step = step
        self.skin_tris = skin_tris
        self.F = design.skin_field()
        self.uncarved = design.skin_field(carve=False)
        m = design.p["mouth"]
        self.W = m["width"]
        self.zl0 = design.mouth_line_z(np.zeros(1))[0]
        self.hinge = design.at([0.0, -0.006, 0.03])
        self.corners = {s: self.surface_from_front(s * self.W * 0.96, design.mouth_line_z(np.array([self.W * 0.96]))[0])
                        for s in (1, -1)}
        # the mesh is made with the mouth open, so the front of the mouth is taken on the upper lip
        self.mouth_front = self.surface_from_front(0.0, self.zl0 + design.p["mouth"]["open"] + 0.0015)
        self.mouth_front[2] = self.zl0

    def surface_from_front(self, x: float, z: float) -> np.ndarray:
        """The first skin point met by a ray travelling from the front (-y) towards the head at (x, z)."""
        ys = np.arange(-0.16, 0.0, 0.0001) + self.d.lift[1]
        pts = np.stack([np.full(len(ys), x), ys, np.full(len(ys), z)], axis=1).astype(np.float32)
        d = self.F(pts)
        i = int(np.argmax(d < 0))
        t = d[i - 1] / (d[i - 1] - d[i])
        return pts[i - 1].astype(np.float64) + t * (pts[i] - pts[i - 1])

    # ------------------------------------------------------------------ skin
    def skin(self, cut=None) -> Part:
        """cut: (point, normal) of the plane where the head's neck ends (head coordinates). The volume is closed
        by that plane for meshing, then the flat cap is removed, leaving an open ring to join to the body."""
        d = self.d
        lo = d.at([-0.118, -0.142, -0.17])
        hi = d.at([0.118, 0.135, 0.228])
        below_jaw = d.at(d.p["chin_box"]["c"])[2] - d.p["chin_box"]["half"][2] - 0.012

        def not_neck(p):  # long slivers only appear on the neck; splitting elsewhere leaves seams in the shading
            return p[2] > below_jaw
        co, faces = mesh_volume(self.F, lo, hi, self.step, self.skin_tris, cut=cut, max_edge=self.max_edge,
                                keep_out=not_neck, relax_rounds=3, symmetric=True)
        self.symmetry = {"skin_mm": round(symmetry_error(co) * 1000, 4)}
        if cut is not None:
            self.below_cut = int(((co - np.asarray(cut[0])) @ np.asarray(cut[1]) < -0.001).sum())
        self.open_co = co.copy()
        self.lower = self._lower_mask(co)
        closed = self.close_mouth(co)
        part = Part("skin", closed, faces, self.skin_colours(co))
        return part

    def _mouth_amount(self, co):
        """Half-height of the open slit at each vertex's (x, y), with an allowance for the rounded edges."""
        m = self.d.p["mouth"]
        q = self.d.mouth_warp(co) - self.d.lift
        W = m["width"] + 0.0012
        D = m["slit"]["depth"] + 0.0012
        H = m["open"] + 0.0006
        s = 1.0 - (q[:, 0] / W) ** 2 - ((q[:, 1] - m["slit"]["y"]) / D) ** 2
        return H * np.sqrt(np.clip(s, 0.0, None))

    def close_mouth(self, co):
        """Close the slit: the lips' inner surfaces meet at the mouth line. Next to the slit each vertex moves by the
        slit's own half-height there; further away (lips, chin, cheeks) by a smooth, wider version of it that fades
        out, so no edge of the slit's footprint shows as a crease on the face."""
        m = self.d.p["mouth"]
        zl = self.d.mouth_line_z(co[:, 0])
        exact = self._mouth_amount(co) * 1.04
        q = self.d.mouth_warp(co) - self.d.lift
        wide = 1.0 - (q[:, 0] / (m["width"] + 0.012)) ** 2 - ((q[:, 1] - m["slit"]["y"]) / (m["slit"]["depth"] + 0.014)) ** 2
        soft = (m["open"] + 0.0006) * 1.04 * smooth(wide / 0.6)
        rel = co[:, 2] - zl
        away = smooth((np.abs(rel) - exact - 0.0015) / 0.004)
        fall = 1.0 - smooth((np.abs(rel) - exact - 0.0015) / 0.014)
        amount = (1 - away) * exact + away * soft * fall
        out = co.copy()
        out[:, 2] -= np.sign(rel) * np.minimum(amount, np.abs(rel) + exact * 0.04)
        return out

    def _lower_mask(self, co):
        """Which skin vertices belong to the lower jaw: a sharp split at the mouth line where the slit separates the
        lips, a narrow soft split elsewhere along the mouth, widening beyond the corners into the cheeks, and less
        and less motion down the throat."""
        d = self.d
        zl = d.mouth_line_z(co[:, 0])
        rel = co[:, 2] - zl
        amount = self._mouth_amount(co)
        in_slit = (amount > 0) & (np.abs(rel) < amount + 0.003)
        width = 0.004 + 0.022 * smooth((np.abs(co[:, 0]) - self.W * 0.85) / 0.025)
        soft = smooth((0.3 * width - rel) / width)
        soft *= smooth((self.hinge[1] - 0.004 - co[:, 1]) / 0.045)
        w = np.where(in_slit, (rel < 0).astype(np.float64), soft)
        chin_bottom = d.at(d.p["chin_box"]["c"])[2] - d.p["chin_box"]["half"][2]
        throat = smooth((co[:, 2] - (chin_bottom - 0.016)) / 0.016)  # ends at the line under the chin
        behind_chin = smooth((co[:, 1] - (d.at(d.p["chin_box"]["c"])[1] + 0.01)) / 0.02)
        # and nothing below the jaw line (the under-jaw plane, from the chin back to the jaw angle): the sides of
        # the neck stay put, or they stretch into bright streaks when the jaw opens
        p0, n0 = d.p["cuts"]["planes"][6][0], d.p["cuts"]["planes"][6][1]  # "under the jaw"
        z_line = d.at(p0)[2] - n0[1] / n0[2] * (co[:, 1] - d.at(p0)[1]) - 0.004
        under = smooth((co[:, 2] - (z_line - 0.012)) / 0.022)  # a wide fade: a short one stretches into a streak
        w *= 1.0 - behind_chin * (1.0 - throat * under)
        return w

    def skin_colours(self, co_open) -> np.ndarray:
        d, look = self.d, self.look
        tone = np.array(look["skin"], dtype=np.float64)
        rgb = np.tile(tone, (len(co_open), 1))
        p = co_open.astype(np.float32)
        # cheeks: a soft warm blush
        for s in (1, -1):
            c = d.at([s * 0.045, -0.088, 0.022])
            g = gauss(co_open, c, (0.02, 0.03, 0.016))[:, None]
            rgb = rgb * (1 - 0.45 * g) + (tone * np.array(look.get("blush", [1.04, 0.84, 0.82]))) * 0.45 * g
        # nose tip slightly warmer
        g = gauss(co_open, d.at(d.p["nose"].get("tip", [0.0, -0.113, 0.025])), (0.012, 0.012, 0.01))[:, None]
        rgb = rgb * (1 - 0.3 * g) + tone * np.array([1.03, 0.88, 0.86]) * 0.3 * g
        # lips
        # lips: the area each lip covers seen from the front (an ellipse in x and z), on the front of the face
        q = d.mouth_warp(co_open) - d.lift
        m = d.p["mouth"]
        lipmask = np.zeros(len(co_open))
        for lip, grow in (("upper_lip", 1.25), ("lower_lip", 1.2)):
            c, r = m[lip]["c"], m[lip]["r"]
            e = (q[:, 0] / (r[0] * 0.98)) ** 2 + ((q[:, 2] - c[2]) / (r[2] * grow)) ** 2
            lipmask = np.maximum(lipmask, 1.0 - smooth((e - 0.75) / 0.4))
        lipmask *= 1.0 - smooth((q[:, 1] - (m["slit"]["y"] - m["slit"]["depth"] * 0.4)) / 0.004)
        lip_rgb = np.array(look.get("lips", tone * np.array([0.98, 0.7, 0.68])))
        rgb = rgb * (1 - lipmask[:, None]) + lip_rgb * lipmask[:, None]
        # carved surfaces (mouth, eye sockets, nostrils): how deep each vertex lies inside the uncarved head
        depth = -self.uncarved(p)
        m = d.p["mouth"]
        inside = smooth((depth - 0.0007) / 0.0025)
        near_mouth = (np.abs(co_open[:, 2] - self.zl0) < 0.03) & (np.abs(co_open[:, 0]) < 0.04)
        dark = np.where(near_mouth[:, None], np.array([0.33, 0.1, 0.12]), tone)
        rgb = rgb * (1 - inside[:, None]) + dark * inside[:, None]
        tongue = self.F.component("tongue", p)
        t = ((np.abs(tongue) < 0.0012) & (co_open[:, 2] > d.at(m["tongue"]["c"])[2] - 0.001)).astype(float)
        rgb = rgb * (1 - t[:, None]) + np.array([0.84, 0.43, 0.46]) * t[:, None]
        # ears a little pink all over, the bowl darker
        for s in (1, -1):
            ear_c = d.at([s * d.p["ear"]["c"][0], d.p["ear"]["c"][1], d.p["ear"]["c"][2]])
            g = gauss(co_open, ear_c, (0.014, 0.024, 0.032))[:, None]
            rgb = rgb * (1 - 0.35 * g) + tone * np.array([1.02, 0.82, 0.8]) * 0.35 * g
        # inner ears a little pinker and darker
        for s in (1, -1):
            g = gauss(co_open, d.at([s * (d.p["ear"]["c"][0] + 0.004), d.p["ear"]["c"][1], d.p["ear"]["c"][2]]),
                      (0.008, 0.012, 0.018))[:, None]
            rgb = rgb * (1 - 0.35 * g) + tone * np.array([0.92, 0.75, 0.74]) * 0.35 * g
        return np.clip(rgb, 0, 1)

    def skin_keys(self, part: Part) -> None:
        d = self.d
        co = part.co
        zl = d.mouth_line_z(co[:, 0])
        upper = (self.open_co[:, 2] >= d.mouth_line_z(self.open_co[:, 0])).astype(np.float64)
        lower = 1.0 - upper
        mc = self.mouth_front
        keys = {}

        def add(name, delta):
            keys[name] = co + delta

        # jaw: rotation about the hinge, weighted
        add("jawOpen", self.rotate_jaw(co, self.lower, 21.0) - co)
        for s, side in ((1, "Left"), (-1, "Right")):
            c = self.corners[s]
            g = gauss(co, c, (0.017, 0.018, 0.012))[:, None]
            cheek = gauss(co, d.at([s * 0.04, -0.086, 0.016]), (0.018, 0.02, 0.014))[:, None]
            add(f"mouthSmile{side}", g * np.array([s * 0.0045, 0.0055, 0.0118]) +
                cheek * np.array([s * 0.001, -0.002, 0.004]))
            add(f"mouthFrown{side}", gauss(co, c, (0.015, 0.016, 0.012))[:, None] * np.array([s * 0.001, 0.0008, -0.0075]))
            add(f"mouthStretch{side}", gauss(co, c, (0.012, 0.014, 0.010))[:, None] * np.array([s * 0.0045, 0.0015, -0.0016]))
            add(f"cheekSquint{side}", gauss(co, d.at([s * 0.038, -0.085, 0.03]), (0.016, 0.02, 0.012))[:, None]
                * np.array([0.0, -0.0008, 0.0028]))
            add(f"noseSneer{side}", gauss(co, d.at([s * 0.01, -0.1, 0.024]), (0.008, 0.01, 0.008))[:, None]
                * np.array([0.0, -0.0004, 0.0024]))
        # pucker: the whole mouth, slit walls included, draws in towards the middle and comes forward (a broad
        # falloff, so the corners move as much as the lips between them and the lower lip is not pinched)
        # the same amount over the whole height of the lips (a plateau), fading only beyond them: a falloff that
        # varies across the lips pinches the lower lip into a V
        # The squeeze is uniform across the mouth's width too: a squeeze strongest at the middle turns a round
        # opening into a point. So the mouth scales towards the middle as a whole and keeps its shape.
        plateau = (1.0 - smooth((np.abs(co[:, 2] - zl) - 0.012) / 0.014))             * (1.0 - smooth((np.abs(co[:, 0]) - self.W) / 0.022))
        g = gauss(co, mc, (1.0, 0.03, 1.0)) * plateau
        pucker = np.stack([-co[:, 0] * 0.6 * g, -0.006 * g, -(co[:, 2] - zl) * 0.1 * g], axis=1)
        add("mouthPucker", pucker)
        # funnel: the lip edges roll apart into a round opening. Only the edges move (a narrow falloff away from
        # the mouth line), along a circular profile across the mouth, so the chin is not pulled into a V
        round_x = np.sqrt(np.clip(1.0 - (co[:, 0] / self.W) ** 2, 0.0, 1.0))
        edge = np.exp(-(((co[:, 2] - zl) / 0.008) ** 2)) * gauss(co, mc, (1.0, 0.03, 1.0))
        funnel = np.stack([-co[:, 0] * 0.05 * g, -0.004 * g, (upper * 0.0105 - lower * 0.0105) * round_x * edge], axis=1)
        add("mouthFunnel", funnel)
        zero = np.zeros(len(co))
        sides = {s: smooth((s * co[:, 0] + 0.006) / 0.012) for s in (1, -1)}  # Left + Right = 1 everywhere
        gu = gauss(co, mc + np.array([0, 0.003, 0.005]), (0.02, 0.02, 0.011)) * upper
        gl = gauss(co, mc + np.array([0, 0.003, -0.006]), (0.018, 0.02, 0.011)) * lower
        for s, side in ((1, "Left"), (-1, "Right")):
            add(f"mouthUpperUp{side}", np.stack([zero, -0.0008 * gu, 0.0042 * gu], axis=1) * sides[s][:, None])
            add(f"mouthLowerDown{side}", np.stack([zero, -0.0006 * gl, -0.003 * gl], axis=1) * sides[s][:, None])
        # the lips themselves: everything within about a centimetre of the mouth line, at the front of the mouth
        W = self.W
        rel = co[:, 2] - zl
        lat = 1.0 - smooth((np.abs(co[:, 0]) - W) / 0.018)
        front = 1.0 - smooth((co[:, 1] - (mc[1] + 0.012)) / 0.012)
        up_band = upper * (1.0 - smooth((rel - 0.008) / 0.008)) * lat * front
        lo_band = lower * (1.0 - smooth((-rel - 0.008) / 0.008)) * lat * front
        # mouthClose: only meant to be added to jawOpen. It brings the lips together while the jaw stays down: the
        # lower lip climbs back 62 % of its own drop and the upper lip comes down to meet it. Alone it looks wrong
        # (a long upper lip pushed out); that is how it should be.
        jaw = self.rotate_jaw(co, self.lower, 21.0) - co
        reach = np.where(rel < 0, 0.016, 0.006)  # below the mouth the lower lip's skin stretches down to the chin
        loops = (1.0 - smooth((np.abs(rel) - 0.006) / reach)) * (1.0 - smooth((np.abs(co[:, 0]) - W - 0.004) / 0.02)) * front
        # the slit's own walls close completely at any depth, or the corners stay open as dark slits
        amount = self._mouth_amount(co)
        in_slit = (amount > 0) & (np.abs(rel) < amount + 0.003)
        loops = np.maximum(loops, in_slit.astype(np.float64))
        close = -jaw * loops[:, None]  # added to jawOpen, the lips are back where they were, the jaw stays down
        close[:, 1] -= up_band * 0.0015
        add("mouthClose", close)
        # rolls: the lip turns about a line 5 mm beneath its surface (so it rolls instead of shearing)
        line_y = np.full(len(co), mc[1] + 0.005) + self.d.p["mouth"]["curve_y"] * co[:, 0] ** 2
        pivot_lo = np.stack([zero, line_y, zl - 0.005], axis=1)
        pivot_up = np.stack([zero, line_y, zl + 0.005], axis=1)
        add("mouthRollLower", self._roll(co, lo_band, pivot_lo, -38.0) + lo_band[:, None] * np.array([0.0, 0.0, 0.0015]))
        add("mouthRollUpper", self._roll(co, up_band, pivot_up, 32.0))
        chin = gauss(co, d.at([0.0, -0.095, -0.035]), (0.02, 0.02, 0.014))
        add("mouthShrugLower", lo_band[:, None] * np.array([0.0, -0.0008, 0.0026])
            + chin[:, None] * np.array([0.0, -0.001, 0.0018]))
        add("mouthShrugUpper", up_band[:, None] * np.array([0.0, -0.0012, 0.002]))
        for s, side in ((1, "Left"), (-1, "Right")):
            press = np.stack([zero, 0.0012 * (up_band + lo_band), -0.0012 * up_band + 0.0012 * lo_band], axis=1)
            add(f"mouthPress{side}", press * sides[s][:, None])
            add(f"mouthDimple{side}", gauss(co, self.corners[s], (0.01, 0.012, 0.009))[:, None]
                * np.array([s * 0.0015, 0.0035, 0.0]))
        add("jawForward", self.lower[:, None] * np.array([0.0, -0.004, 0.0]))
        add("jawLeft", self.lower[:, None] * np.array([0.005, 0.0, 0.0]))
        add("jawRight", self.lower[:, None] * np.array([-0.005, 0.0, 0.0]))
        # tongueOut: the tongue slides forward over the lower teeth and out between the lips (used with jawOpen)
        tg = d.p["mouth"]["tongue"]
        tc, tr = d.at(tg["c"]), tg["r"]
        on_tongue = (np.abs(self.F.component("tongue", self.open_co.astype(np.float32))) < 0.002).astype(np.float64)
        t = np.clip(((tc[1] + tr[1]) - co[:, 1]) / (2 * tr[1]), 0.0, 1.0) * on_tongue
        add("tongueOut", np.stack([zero, -(0.006 * np.sign(t) + 0.03 * t ** 2), 0.007 * t - 0.002 * t ** 2], axis=1))
        gm = gauss(co, mc + np.array([0, 0.01, 0]), (0.026, 0.03, 0.02))
        add("mouthLeft", np.stack([0.005 * gm, 0.0015 * gm * np.sign(co[:, 0]), np.zeros(len(co))], axis=1))
        add("mouthRight", np.stack([-0.005 * gm, -0.0015 * gm * np.sign(co[:, 0]), np.zeros(len(co))], axis=1))
        puff = np.zeros_like(co)
        for s in (1, -1):
            c = d.at([s * 0.045, -0.07, -0.002])
            g = gauss(co, c, (0.02, 0.022, 0.02))[:, None]
            dirn = co - d.at([0.0, -0.03, 0.0])
            dirn /= np.linalg.norm(dirn, axis=1, keepdims=True)
            puff += g * dirn * 0.0055
        add("cheekPuff", puff)
        part.keys.update(keys)

    @staticmethod
    def _roll(co, weight, pivot, degrees):
        """Displacement turning each vertex about a left-right line through pivot by degrees times its weight."""
        a = np.radians(degrees) * weight
        v = co - pivot
        c, s = np.cos(a), np.sin(a)
        out = np.zeros_like(co)
        out[:, 1] = v[:, 1] * c - v[:, 2] * s - v[:, 1]
        out[:, 2] = v[:, 1] * s + v[:, 2] * c - v[:, 2]
        return out

    def rotate_jaw(self, co, weight, degrees):
        a = np.radians(degrees) * weight
        v = co - self.hinge
        c, s = np.cos(a), np.sin(a)
        out = co.copy()
        out[:, 1] = self.hinge[1] + v[:, 1] * c - v[:, 2] * s
        out[:, 2] = self.hinge[2] + v[:, 1] * s + v[:, 2] * c
        return out

    # ------------------------------------------------------------------ hair
    def hair(self, hair: dict) -> Part:
        """The sculpted hair as its own part, with painted shading in its vertex colours: a light band where the
        surface faces up and forward, a sheen along each lock, and darker valleys between locks."""
        F, info = self.d.hair_field(hair, self.uncarved)
        c, r = info["shell_c"], info["shell_r"]
        co, faces = mesh_volume(F, c - r - 0.02, c + r + 0.02, hair.get("step", 0.0011), hair.get("tris", 9000))
        n = sdf.gradient(F, co.astype(np.float32)).astype(np.float64)
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
        base, light = np.array(hair["colour"]), np.array(hair["highlight"])
        dark = base * 0.5
        facing = 0.75 * n[:, 2] - 0.35 * n[:, 1]
        rgb = base + (light - base) * (np.clip(facing, 0, 1) ** 1.5 * 0.45)[:, None]             + (dark - base) * (np.clip(-facing, 0, 1) * 0.7)[:, None]
        segments = info["segments"]
        if segments:
            gap = np.full(len(co), np.inf)
            outward = np.zeros_like(co)
            for a, b, ra, rb, *_ in segments:
                ab = b - a
                t = np.clip(((co - a) @ ab) / max(ab @ ab, 1e-12), 0, 1)
                closest = a + t[:, None] * ab
                rel = co - closest
                dist = np.linalg.norm(rel, axis=1)
                g = dist - (ra + (rb - ra) * t)
                better = g < gap
                gap[better] = g[better]
                outward[better] = rel[better] / np.maximum(dist[better, None], 1e-9)
            # darker only in the valleys between locks, not over the open cap far from any lock
            crevice = smooth((gap - 0.0004) / 0.004) * (1 - smooth((gap - hair.get("valley", 0.007)) / 0.006))
            sheen = np.clip(0.75 * outward[:, 2] - 0.4 * outward[:, 1] - 0.1, 0, 1) ** 2.2
            rgb = rgb * (1 - hair.get("crevice", 0.3) * crevice[:, None])
            rgb = rgb + (light - rgb) * (hair.get("sheen", 0.3) * sheen * (1 - crevice))[:, None]
        root = hair.get("root")
        if root:  # a gentle root-to-tip gradient: deeper and warmer at the crown, the plain colour towards the ends
            top = co[:, 2].max()
            w = smooth((co[:, 2] - (top - root.get("length", 0.08))) / root.get("length", 0.08))
            rgb = rgb * (1 - root.get("mix", 0.5) * w[:, None]) + rgb * np.array(root["tint"]) * (root.get("mix", 0.5) * w[:, None])
        return Part("hair", co, faces, np.clip(rgb, 0, 1))

    def freckles(self, skin: Part) -> Part | None:
        """Small painted freckles across the cheeks and nose as tiny discs on the skin; each follows the skin
        vertex it sits on in every face shape."""
        cfg = self.look.get("freckles")
        if not cfg:
            return None
        rng = np.random.default_rng(cfg.get("seed", 5))
        d = self.d
        spots = []
        one_side = [(rng.uniform(0.008, 0.05), rng.uniform(0.016, 0.036)) for _ in range(cfg.get("per_side", 9))]
        for s in (1, -1):  # one side placed, the other mirrored
            for x, z in one_side:
                spots.append(self.surface_from_front(s * x, d.at([0, 0, z - 0.006 * x / 0.05])[2]))
        verts, faces = [], []
        tree_co = skin.co
        anchors = []
        for p0 in spots:
            nrm = sdf.gradient(self.F, p0[None].astype(np.float32))[0].astype(np.float64)
            nrm /= np.linalg.norm(nrm)
            t1 = np.cross(nrm, [0, 0, 1.0])
            t1 /= np.linalg.norm(t1)
            t2 = np.cross(nrm, t1)
            radius = rng.uniform(*cfg.get("radius", [0.0006, 0.0011]))
            base = len(verts)
            centre = p0 + nrm * 0.00015
            verts.append(centre)
            for k in range(7):
                a = 2 * math.pi * k / 7
                verts.append(centre + radius * (math.cos(a) * t1 + 0.8 * math.sin(a) * t2))
            for k in range(7):
                faces.append([base, base + 1 + k, base + 1 + (k + 1) % 7])
            nearest = int(np.argmin(np.linalg.norm(tree_co - p0, axis=1)))
            anchors.extend([nearest] * 8)
        verts = np.array(verts)
        nrm = np.cross(verts[faces[0][1]] - verts[faces[0][0]], verts[faces[0][2]] - verts[faces[0][0]])
        outward = sdf.gradient(self.F, verts[:1].astype(np.float32))[0]
        if np.dot(nrm, outward) < 0:
            faces = [list(reversed(f)) for f in faces]
        tone = np.array(self.look["skin"], dtype=np.float64)
        rgb = np.tile(np.clip(tone * np.array(cfg.get("tint", [0.8, 0.66, 0.6])), 0, 1), (len(verts), 1))
        part = Part("freckles", verts, faces, rgb)
        anchors = np.array(anchors)
        for name, key in skin.keys.items():
            part.keys[name] = verts + (key[anchors] - skin.co[anchors])
        return part

    # ------------------------------------------------------------------ headset
    def headset(self, cfg: dict) -> Part:
        """A headset microphone (the host's): an earpiece over one ear and a thin boom along the cheek to a small
        mic in front of the mouth corner. Points are in head design units; it rides on the head bone."""
        d = self.d
        pts = [d.at(p) for p in cfg["boom"]]
        ear, er = d.at(cfg["ear_c"]), np.array(cfg.get("ear_r", [0.006, 0.013, 0.015]))
        F = sdf.Field()
        F.add("union", lambda q: sdf.ellipsoid(q, ear, er), None, None, 0.0, "earpiece")
        rb, rt = cfg.get("boom_r", 0.0016), cfg.get("tip_r", 0.0045)
        for a, b in zip(pts, pts[1:]):
            F.add("union", lambda q, a=a, b=b: sdf.capsule(q, a, b, rb), np.minimum(a, b) - rb - 0.004,
                  np.maximum(a, b) + rb + 0.004, 0.002, "boom")
        tip = pts[-1]
        F.add("union", lambda q: sdf.sphere(q, tip, rt), tip - rt - 0.004, tip + rt + 0.004, 0.002, "mic")
        lo = np.minimum.reduce([ear - er, *pts]) - 0.012
        hi = np.maximum.reduce([ear + er, *pts]) + 0.012
        co, faces = mesh_volume(F, lo, hi, cfg.get("step", 0.0006), cfg.get("tris", 900))
        rgb = np.tile(np.array(cfg.get("colour", [0.1, 0.1, 0.12])), (len(co), 1))
        rgb[np.linalg.norm(co - tip, axis=1) < rt + 0.001] = cfg.get("accent", [0.85, 0.68, 0.25])
        return Part("headset", co, faces, rgb)

    # ------------------------------------------------------------------ props
    def props(self, items: list[dict]) -> Part:
        """Small rigid things worn on the head (glasses, a pencil in the hair, a brooch), built from rings, capsules
        and spheres in head design units and meshed together; each vertex takes the colour of the piece nearest it.
        items: {"ring": {"c", "normal", "R"}, "r", "colour"} | {"capsule": [a, b], "r", "colour"} |
        {"sphere": c, "r", "colour"}. The part rides on the head bone and has no face shapes."""
        d = self.d
        F = sdf.Field()
        pieces = []
        lo, hi = np.full(3, np.inf), np.full(3, -np.inf)
        for item in items:
            r = float(item["r"])
            if "ring" in item:
                c, n, R = d.at(item["ring"]["c"]), np.asarray(item["ring"]["normal"], dtype=np.float64), item["ring"]["R"]
                n = n / np.linalg.norm(n)

                def fn(q, c=c, n=n, R=R, r=r):
                    rel = q - c.astype(q.dtype)
                    h = rel @ n.astype(q.dtype)
                    radial = np.linalg.norm(rel - h[:, None] * n.astype(q.dtype), axis=1)
                    return np.sqrt((radial - R) ** 2 + h ** 2) - r
                box = (c - R - r - 0.004, c + R + r + 0.004)
            elif "capsule" in item:
                a, b = d.at(item["capsule"][0]), d.at(item["capsule"][1])
                if item.get("clear"):  # keep the ends this far outside the skin (spectacle arms over the head)
                    a, b = (self._clear_of_skin(x, item["clear"]) for x in (a, b))
                fn = lambda q, a=a, b=b, r=r: sdf.capsule(q, a, b, r)  # noqa: E731
                box = (np.minimum(a, b) - r - 0.004, np.maximum(a, b) + r + 0.004)
            else:
                c = d.at(item["sphere"])
                fn = lambda q, c=c, r=r: sdf.sphere(q, c, r)  # noqa: E731
                box = (c - r - 0.004, c + r + 0.004)
            F.add("union", fn, box[0], box[1], item.get("k", 0.0008), "prop")
            pieces.append((fn, np.array(item["colour"], dtype=np.float64)))
            lo, hi = np.minimum(lo, box[0]), np.maximum(hi, box[1])
        co, faces = mesh_volume(F, lo - 0.006, hi + 0.006, 0.0005, 2400)
        dist = np.stack([fn(co.astype(np.float32)) for fn, _ in pieces], axis=1)
        rgb = np.array([pieces[i][1] for i in dist.argmin(axis=1)])
        return Part("props", co, faces, rgb)

    def _clear_of_skin(self, p: np.ndarray, clear: float) -> np.ndarray:
        if float(self.F(p[None].astype(np.float32))[0]) >= clear:
            return p
        on = sdf.project(self.F, p[None].astype(np.float32), 8).astype(np.float64)[0]
        n = sdf.gradient(self.F, on[None].astype(np.float32))[0].astype(np.float64)
        return on + n / np.linalg.norm(n) * clear

    # ------------------------------------------------------------------ teeth
    def teeth(self, which: str) -> Part:
        fn = self.d.teeth_field(which)
        _, _, lo, hi, *_ = fn.ops[0]
        co, faces = mesh_volume(fn, lo - 0.001, hi + 0.001, 0.00035, 600, symmetric=True)
        rgb = np.tile(np.array(self.look.get("teeth", [0.97, 0.95, 0.9])), (len(co), 1))
        part = Part(f"teeth_{which}", co, faces, rgb)
        if which == "lower":  # the lower teeth go with the jaw
            part.keys["jawOpen"] = self.rotate_jaw(co, np.ones(len(co)), 21.0)
            part.keys["jawForward"] = co + np.array([0.0, -0.004, 0.0])
            part.keys["jawLeft"] = co + np.array([0.005, 0.0, 0.0])
            part.keys["jawRight"] = co + np.array([-0.005, 0.0, 0.0])
        # in a pucker or funnel both tooth bands draw back and apart (up behind the upper lip, down behind the
        # lower), so the round opening between the lips shows the dark mouth
        part.keys["mouthPucker"] = co + np.array([0.0, 0.002, 0.0])
        part.keys["mouthFunnel"] = co + np.array([0.0, 0.006, 0.0095 if which == "upper" else -0.009])
        return part

    # ------------------------------------------------------------------ lids
    LID_SHIFTS = {  # key -> (upper shift, lower shift) in degrees
        "eyeBlink": ("closed", "closed"),
        "eyeWide": (9.0, -4.0),
        "eyeSquint": (-5.0, 11.0),
        "eyeLookUp": (12.0, 6.0),    # the eyeball node turns; the lids follow it
        "eyeLookDown": (-13.0, -6.0),  # about 0.8 of the eye's 16 degrees, like looking up (12 of 16)
    }

    def lids(self) -> list[Part]:
        parts = []
        lids = self.d.p["lids"]
        tone = np.array(self.look["skin"], dtype=np.float64)
        # the lower lid now sits on the filled orbit and catches the same light as the cheek: skin tone, a shade warm
        lid_rgb = {"upper": tone * np.array([0.97, 0.93, 0.92]), "lower": tone * np.array([0.99, 0.97, 0.96])}
        liner = np.array(self.look.get("liner", [0.16, 0.09, 0.08]))
        for s, side in ((1, "Left"), (-1, "Right")):
            for which in ("upper", "lower"):
                co, faces, band = self.d.lid(s, which, wing=self.look.get("lash_wing") if which == "upper" else None)
                rgb = np.tile(lid_rgb[which], (len(co), 1))
                if which == "upper":
                    rgb[band] = liner
                part = Part(f"lid_{which}_{side}", co, faces, rgb)
                for key, shifts in self.LID_SHIFTS.items():
                    shift = shifts[0 if which == "upper" else 1]
                    if shift == "closed":
                        shift = lids[which]["closed"] - lids[which]["edge"]
                    part.keys[f"{key}{side}"] = self.d.lid(s, which, shift)[0]
                parts.append(part)
        return parts

    # ------------------------------------------------------------------ brows
    BROW_MOVES = {
        "browInnerUp": [[0.0012, 0.0155], [0.0, 0.0095], [0.0, 0.0015], [0.0, -0.0025]],
        "browDown": [[-0.004, -0.0085], [-0.0022, -0.0075], [0.0, -0.0055], [0.0, -0.0035]],
        "browOuterUp": [[0.0, 0.0], [0.0, 0.0035], [0.0, 0.011], [0.0012, 0.0145]],
    }

    def brows(self) -> list[Part]:
        parts = []
        colour = np.array(self.look.get("brows", [0.3, 0.17, 0.09]))
        for s, side in ((1, "Left"), (-1, "Right")):
            co, faces = self.d.brow(s, self.F)
            part = Part(f"brow_{side}", co, faces, np.tile(colour, (len(co), 1)))
            part.keys["browInnerUp"] = self.d.brow(s, self.F, self.BROW_MOVES["browInnerUp"])[0]
            part.keys[f"browDown{side}"] = self.d.brow(s, self.F, self.BROW_MOVES["browDown"])[0]
            part.keys[f"browOuterUp{side}"] = self.d.brow(s, self.F, self.BROW_MOVES["browOuterUp"])[0]
            parts.append(part)
        return parts


def assemble(parts: list[Part]) -> tuple[np.ndarray, list, np.ndarray, dict, dict]:
    """Concatenate parts: returns (co, faces, rgb, keys {name: co}, ranges {part: (start, end)})."""
    co, faces, rgb, ranges = [], [], [], {}
    offset = 0
    for part in parts:
        co.append(part.co)
        rgb.append(part.rgb)
        faces.extend([[i + offset for i in f] for f in part.faces])
        ranges[part.name] = (offset, offset + len(part.co))
        offset += len(part.co)
    co = np.concatenate(co)
    rgb = np.concatenate(rgb)
    keys = {}
    for name in FACE_KEYS:
        k = co.copy()
        used = False
        for part in parts:
            if name in part.keys:
                a, b = ranges[part.name]
                k[a:b] = part.keys[name]
                used = True
        if used:
            keys[name] = k
    return co, faces, rgb, keys, ranges
