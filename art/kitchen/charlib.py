"""Character modelling helpers for the Fridge Wars cast (Blender 4.5, run headless).

Organic forms come from metaballs: every body part is a set of ellipsoids and capsules whose fields blend, so a nose
grows out of a face and a neck out of a head with no seam. Each blob family is turned into a mesh, rebuilt on a
voxel grid (one watertight surface even where families overlap), then decimated to a game budget. Details that sit on
a surface (the mouth, eyelids, buttons, piping, an apron) are built by casting rays onto the finished surface, so
they follow its curvature at any proportion.

Nothing here is taken from a base mesh or a character generator: every vertex is computed by these functions.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector
from mathutils.bvhtree import BVHTree

V = Vector

# ---------------------------------------------------------------- materials


def srgb_to_linear(value: str) -> tuple[float, float, float]:
    value = value.lstrip("#")
    srgb = [int(value[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb)


_MATS: dict[str, bpy.types.Material] = {}


def mat(name: str, colour: str, *, rough: float = 0.6, metal: float = 0.0, emission: float = 0.0,
        vertex_colour: bool = False, spec: float = 0.5) -> bpy.types.Material:
    """A flat-colour Principled material. vertex_colour multiplies the colour by the mesh's "Col" attribute."""
    if name in _MATS:
        return _MATS[name]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    rgb = srgb_to_linear(colour)
    bsdf.inputs["Base Color"].default_value = (*rgb, 1.0)
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metal
    bsdf.inputs["Specular IOR Level"].default_value = spec
    if vertex_colour:
        attr = nt.nodes.new("ShaderNodeVertexColor")
        attr.layer_name = "Col"
        nt.links.new(attr.outputs["Color"], bsdf.inputs["Base Color"])
    if emission:
        bsdf.inputs["Emission Color"].default_value = (*rgb, 1.0)
        bsdf.inputs["Emission Strength"].default_value = emission
    m.diffuse_color = (*rgb, 1.0)
    _MATS[name] = m
    return m


def reset_mats() -> None:
    _MATS.clear()


# ---------------------------------------------------------------- metaballs

THRESHOLD = 0.6


def _surface_k(stiffness: float, threshold: float = THRESHOLD) -> float:
    """Blender's metaball field is s * (1 - d^2 / r^2)^3; an isolated element's surface lies at k * r."""
    return math.sqrt(1.0 - (threshold / stiffness) ** (1.0 / 3.0))


def ell(c, semi, rot=(0.0, 0.0, 0.0), s: float = 2.0, neg: bool = False) -> dict:
    """An ellipsoid blob whose isolated surface has the given semi-axes (metres)."""
    return {"kind": "ellipsoid", "c": V(c), "semi": tuple(semi), "rot": rot, "s": s, "neg": neg}


def cap(a, b, r: float, s: float = 2.0, neg: bool = False) -> dict:
    """A capsule blob from a to b whose isolated surface has radius r."""
    return {"kind": "capsule", "a": V(a), "b": V(b), "r": r, "s": s, "neg": neg}


def box(c, half, rot=(0.0, 0.0, 0.0), rounding: float = 0.01, s: float = 2.0, neg: bool = False) -> dict:
    """A rounded box blob: flat sides with half extents `half`, edges rounded by `rounding` (the surface reaches
    half + rounding). Hands and fingers start from these ("a box with defined sides, not a cylinder")."""
    return {"kind": "box", "c": V(c), "half": tuple(half), "rot": rot, "r": rounding, "s": s, "neg": neg}


def metaball_mesh(name: str, blobs: Sequence[dict], resolution: float) -> bpy.types.Mesh:
    """Polygonise one family of blobs and return the mesh (the metaball object is removed again)."""
    mb = bpy.data.metaballs.new(name)
    mb.resolution = resolution
    mb.render_resolution = resolution
    mb.threshold = THRESHOLD
    obj = bpy.data.objects.new(name, mb)
    bpy.context.scene.collection.objects.link(obj)
    for blob in blobs:
        k = _surface_k(blob["s"])
        if blob["kind"] == "box":
            el = mb.elements.new(type="CUBE")
            el.co = blob["c"]
            el.radius = blob["r"] / k
            el.size_x, el.size_y, el.size_z = (max(h, 1e-4) for h in blob["half"])
            el.rotation = Euler(blob["rot"]).to_quaternion()
        elif blob["kind"] == "ellipsoid":
            semi = blob["semi"]
            big = max(semi)
            el = mb.elements.new(type="ELLIPSOID")
            el.co = blob["c"]
            el.radius = big / k
            el.size_x, el.size_y, el.size_z = (x / big for x in semi)
            el.rotation = Euler(blob["rot"]).to_quaternion()
        else:
            a, b = blob["a"], blob["b"]
            d = b - a
            el = mb.elements.new(type="CAPSULE")
            el.co = (a + b) / 2
            el.radius = blob["r"] / k
            el.size_x = max(d.length / 2, 1e-4)
            el.rotation = V((1, 0, 0)).rotation_difference(d.normalized() if d.length > 1e-6 else V((1, 0, 0)))
        el.stiffness = blob["s"]
        el.use_negative = blob["neg"]
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(obj.evaluated_get(dg))
    bpy.data.objects.remove(obj)
    bpy.data.metaballs.remove(mb)
    me.name = name
    return me


# ---------------------------------------------------------------- mesh plumbing


def new_object(name: str, me: bpy.types.Mesh, mats: Sequence[bpy.types.Material] = (), col=None
               ) -> bpy.types.Object:
    obj = bpy.data.objects.new(name, me)
    (col or bpy.context.scene.collection).objects.link(obj)
    for m in mats:
        me.materials.append(m)
    return obj


def apply_modifiers(obj: bpy.types.Object) -> None:
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(obj.evaluated_get(dg))
    old = obj.data
    obj.modifiers.clear()
    obj.data = me
    me.name = obj.name
    if old.users == 0:
        bpy.data.meshes.remove(old)


def smooth_shade(me: bpy.types.Mesh) -> None:
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    me.update()


def join_meshes(name: str, meshes: Sequence[bpy.types.Mesh]) -> bpy.types.Mesh:
    bm = bmesh.new()
    for me in meshes:
        bm.from_mesh(me)
    out = bpy.data.meshes.new(name)
    bm.to_mesh(out)
    bm.free()
    for me in meshes:
        if me.users == 0:
            bpy.data.meshes.remove(me)
    return out


def remesh(obj: bpy.types.Object, voxel: float, *, smooth: float = 0.0, smooth_iter: int = 0,
           faces: int | None = None, symmetric: bool = True, relax: int = 0) -> None:
    """Voxel remesh (one watertight surface), optional smoothing, then decimate to about `faces` polygons.
    `relax` runs a volume-preserving Laplacian smooth that irons out blob seams without shrinking the form."""
    mod = obj.modifiers.new("remesh", "REMESH")
    mod.mode = "VOXEL"
    mod.voxel_size = voxel
    mod.adaptivity = 0.0
    if relax:
        lap = obj.modifiers.new("relax", "LAPLACIANSMOOTH")
        lap.iterations = relax
        lap.lambda_factor = 0.8
        lap.use_volume_preserve = True
        lap.use_normalized = True
    if smooth_iter:
        sm = obj.modifiers.new("smooth", "SMOOTH")
        sm.factor = smooth
        sm.iterations = smooth_iter
    apply_modifiers(obj)
    if faces and len(obj.data.polygons) > faces:
        dec = obj.modifiers.new("decimate", "DECIMATE")
        dec.decimate_type = "COLLAPSE"
        dec.ratio = faces / len(obj.data.polygons)
        dec.use_symmetry = symmetric
        dec.symmetry_axis = "X"
        apply_modifiers(obj)
    bm = bmesh.new()                       # decimation can leave a flipped sliver: make windings consistent
    bm.from_mesh(obj.data)
    bmesh.ops.dissolve_degenerate(bm, dist=1e-6, edges=bm.edges)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(obj.data)
    bm.free()
    if faces:
        repair_folds(obj)
    smooth_shade(obj.data)


def folded_faces(bm: bmesh.types.BMesh, limit: float = -0.2) -> list:
    """Faces that point against a neighbour: a decimation fold, which renders as a dark speck."""
    bm.normal_update()
    out = []
    for f in bm.faces:
        for e in f.edges:
            if any(g is not f and f.normal.dot(g.normal) < limit for g in e.link_faces):
                out.append(f)
                break
    return out


def repair_folds(obj: bpy.types.Object, rounds: int = 6) -> int:
    """Collapse the shortest edge of every folded face, then relax the surface a little. Returns folds left."""
    left = 0
    for _ in range(rounds):
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        bad = folded_faces(bm)
        left = len(bad)
        if not bad:
            bm.free()
            break
        edges = list({min(f.edges, key=lambda e: e.calc_length()) for f in bad if f.is_valid})
        bmesh.ops.collapse(bm, edges=edges, uvs=False)
        bmesh.ops.dissolve_degenerate(bm, dist=1e-6, edges=bm.edges)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(obj.data)
        bm.free()
        sm = obj.modifiers.new("relax", "SMOOTH")
        sm.factor = 0.35
        sm.iterations = 1
        apply_modifiers(obj)
    return left


def bisect_keep_above(obj: bpy.types.Object, z: float, *, fill: bool = False, keep_below: bool = False) -> None:
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    geom = bm.verts[:] + bm.edges[:] + bm.faces[:]
    res = bmesh.ops.bisect_plane(bm, geom=geom, plane_co=(0, 0, z), plane_no=(0, 0, 1),
                                 clear_inner=not keep_below, clear_outer=keep_below)
    if fill:
        cut = [e for e in res["geom_cut"] if isinstance(e, bmesh.types.BMEdge)]
        bmesh.ops.holes_fill(bm, edges=cut, sides=0)
    bm.to_mesh(obj.data)
    bm.free()
    smooth_shade(obj.data)


def bvh_of(objs: Sequence[bpy.types.Object]) -> BVHTree:
    """A BVH over the world-space surfaces of objects (used to place things on skin and cloth)."""
    verts: list = []
    polys: list = []
    dg = bpy.context.evaluated_depsgraph_get()
    for obj in objs:
        ev = obj.evaluated_get(dg)
        me = ev.to_mesh()
        mw = obj.matrix_world
        base = len(verts)
        verts.extend(mw @ v.co for v in me.vertices)
        polys.extend([base + i for i in p.vertices] for p in me.polygons)
        ev.to_mesh_clear()
    return BVHTree.FromPolygons(verts, polys)


def hit(bvh: BVHTree, origin, direction, offset: float = 0.0, far: float = 5.0):
    """Cast a ray; return (point lifted along the surface normal by offset, normal) or (None, None)."""
    loc, nor, _i, _d = bvh.ray_cast(V(origin), V(direction).normalized(), far)
    if loc is None:
        return None, None
    nor = nor.normalized()
    if nor.dot(V(direction)) > 0:
        nor = -nor
    return loc + nor * offset, nor


def grid_faces(rows: int, cols: int, start: int = 0, closed_cols: bool = False) -> list[tuple[int, ...]]:
    """Quads over a rows x cols vertex grid laid out row-major."""
    faces = []
    last = cols if closed_cols else cols - 1
    for r in range(rows - 1):
        for c in range(last):
            c2 = (c + 1) % cols
            faces.append((start + r * cols + c, start + r * cols + c2, start + (r + 1) * cols + c2,
                           start + (r + 1) * cols + c))
    return faces


def mesh_from(name: str, verts, faces, mats: Sequence[bpy.types.Material] = (), face_mats=None, col=None,
              smooth: bool = True, recalc: bool = True, outward=None) -> bpy.types.Object:
    """recalc: make windings consistent and outward (closed meshes); outward: for an open sheet, the side its
    normals must face."""
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(v) for v in verts], [], [tuple(f) for f in faces])
    me.validate(clean_customdata=False)
    obj = new_object(name, me, mats, col)
    if face_mats is not None:
        me.polygons.foreach_set("material_index", list(face_mats))
    if recalc:
        bm = bmesh.new()
        bm.from_mesh(me)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(me)
        bm.free()
    if outward is not None:
        n = sum((p.normal for p in me.polygons), Vector())
        if n.dot(Vector(outward)) < 0:
            me.flip_normals()
    if smooth:
        smooth_shade(me)
    me.update()
    return obj


def add_shape_keys(obj: bpy.types.Object, keys: dict[str, np.ndarray]) -> None:
    """Basis is the mesh as built; every other key is a full vertex array with the same topology."""
    if obj.data.shape_keys is None:
        obj.shape_key_add(name="Basis", from_mix=False)
    for name, co in keys.items():
        sk = obj.shape_key_add(name=name, from_mix=False)
        sk.data.foreach_set("co", np.asarray(co, dtype=np.float32).ravel())
    obj.data.update()


def sweep(path: Sequence[Vector], ups: Sequence[Vector], half_w: Sequence[float], half_t: Sequence[float],
          ring: int = 12) -> tuple[list[Vector], list[tuple[int, ...]]]:
    """A closed tube along a path with an elliptic section: half_w across (in the plane of the surface, along
    `up` x tangent), half_t along `up` (out of the surface). Ends are closed with fans. Fixed topology for any
    path of the same length, so different shapes can become shape keys."""
    n = len(path)
    verts: list[Vector] = []
    for i in range(n):
        t = (path[min(i + 1, n - 1)] - path[max(i - 1, 0)]).normalized()
        up = (ups[i] - t * ups[i].dot(t)).normalized()
        side = up.cross(t).normalized()
        for j in range(ring):
            a = 2 * math.pi * j / ring
            verts.append(path[i] + side * (half_w[i] * math.cos(a)) + up * (half_t[i] * math.sin(a)))
    faces = grid_faces(n, ring, closed_cols=True)
    a_cap = len(verts)
    verts.append(path[0] - (path[1] - path[0]).normalized() * half_w[0] * 0.3)
    b_cap = len(verts)
    verts.append(path[-1] + (path[-1] - path[-2]).normalized() * half_w[-1] * 0.3)
    for j in range(ring):
        j2 = (j + 1) % ring
        faces.append((a_cap, j2, j))
        faces.append((b_cap, (n - 1) * ring + j, (n - 1) * ring + j2))
    return verts, faces


def solid_sheet(outer: np.ndarray, normals: np.ndarray, thick: float) -> tuple[np.ndarray, list[tuple[int, ...]]]:
    """A rows x cols sheet of points made solid: an inner copy pushed in by `thick`, the borders joined."""
    rows, cols, _ = outer.shape
    inner = outer - normals * thick
    verts = np.concatenate([outer.reshape(-1, 3), inner.reshape(-1, 3)])
    n = rows * cols
    faces = grid_faces(rows, cols)
    faces += [tuple(reversed([i + n for i in f])) for f in grid_faces(rows, cols)]

    def idx(r: int, c: int) -> int:
        return r * cols + c

    border = [idx(0, c) for c in range(cols)] + [idx(r, cols - 1) for r in range(1, rows)] + \
        [idx(rows - 1, c) for c in range(cols - 2, -1, -1)] + [idx(r, 0) for r in range(rows - 2, 0, -1)]
    for i in range(len(border)):
        a, b = border[i], border[(i + 1) % len(border)]
        faces.append((b, a, a + n, b + n))
    return verts, faces


# ---------------------------------------------------------------- frames and small maths


def frame(fwd: Vector, up_hint: Vector) -> tuple[Vector, Vector, Vector]:
    """Orthonormal (fwd, side, up) with up as close to up_hint as possible."""
    f = fwd.normalized()
    up = (up_hint - f * up_hint.dot(f)).normalized()
    side = up.cross(f).normalized()
    return f, side, up


def lerp(a, b, t):
    return a + (b - a) * t


def smoothstep(e0: float, e1: float, x: float) -> float:
    t = min(1.0, max(0.0, (x - e0) / (e1 - e0)))
    return t * t * (3 - 2 * t)


def rot_about(v: Vector, axis: Vector, angle: float) -> Vector:
    return Matrix.Rotation(angle, 3, axis.normalized()) @ v


def paint_vertex_colours(obj: bpy.types.Object, fn: Callable[[Vector, Vector], tuple[float, float, float]]) -> None:
    """Per-vertex sRGB colour from (position, normal) into a "Col" point attribute."""
    me = obj.data
    attr = me.color_attributes.new("Col", "FLOAT_COLOR", "POINT")
    cols = []
    for v in me.vertices:
        r, g, b = fn(obj.matrix_world @ v.co, v.normal)
        lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (r, g, b)]
        cols.extend((*lin, 1.0))
    attr.data.foreach_set("color", cols)
    me.color_attributes.active_color = attr
