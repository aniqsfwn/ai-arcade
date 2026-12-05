"""Tailoring for a character's clothes, after MPFB has fitted them: turns MakeHuman's lounge suit into the butler's
livery that the case text describes ("a black tailcoat with polished brass livery buttons").

What it does to the suit, in this order (all in the rest pose, metres, Blender axes: -Y is the front, Z is up):
1. Cuts the coat away at the front: level at the waist, then down over the hips towards the back.
2. Grows two tails from the back hem to the back of the knee, clear of the trousers, split by a vent, skinned from the
   pelvis towards each thigh so they swing with the walk.
3. Repaints the suit texture from a map of where every texel lies on the body: a white shirt and cuffs, a black tie, a
   charcoal waistcoat between the open coat fronts with its own small buttons, and the frayed spot where a button was
   torn off.
4. Adds brass livery buttons as real geometry (two rows of three on the fronts, two at the back waist), the same size
   and brass as the trace found on the body (web/app/game/evidence.ts), one of them missing with threads left behind.

The spec's "costume" block (art/characters/<id>.json) holds the measurements. Nothing here reads case data: the
missing button is part of the character's look, not of any one case.
"""

from __future__ import annotations

import math

import bmesh
import bpy
import numpy as np
from pathlib import Path
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.interpolate import poly_3d_calc

BRASS = {"colour": (0.88, 0.68, 0.34), "roughness": 0.32, "metallic": 0.8}  # as the trace prop in evidence.ts
THREAD = {"colour": (0.42, 0.37, 0.3), "roughness": 0.95, "metallic": 0.0}


def apply(spec: dict) -> None:
    cfg = spec.get("costume")
    if not cfg:
        return
    if cfg.get("kind") in ("maid", "gown"):  # the housemaid's dress, apron and cap; an evening gown (art/blender/maid.py)
        from maid import apply as maid

        maid(spec)
        return
    suit = next(o for o in bpy.data.objects if o.type == "MESH" and cfg["garment"] in o.name.lower())
    _flatten_shape_keys(suit)
    bm = bmesh.new()
    bm.from_mesh(suit.data)
    jacket, trousers = _shells(bm)
    cy = _centre_y(jacket)
    for bump in cfg.get("remove_bumps", []):
        _remove_bump(bm, jacket, cy, tuple(bump["at"]), bump["radius"])
    _cut_front(bm, jacket, cy, cfg["front"])
    jacket = _shells(bm)[0]
    tail_faces = _grow_tails(bm, jacket, trousers, cy, cfg["tails"], suit)
    bm.normal_update()
    bm.to_mesh(suit.data)
    suit.data.update()

    image = _suit_image(suit)
    original = bpy.data.images[image.name.removesuffix("_tinted")]
    jacket_polys = _shell_polygons(suit, top=True)
    pos = _texel_map(suit, jacket_polys, image.size[0])
    pixels = _pixels(image)
    regions = _classify(_pixels(original), pos)
    layout = _layout(cfg)
    layout["centre_y"] = cy
    buttons = _place_buttons(suit, cfg["buttons"], layout)
    masks = _paint(pixels, pos, regions, layout, buttons, cfg)
    image.pixels.foreach_set(pixels.ravel())
    image.save()
    _roughness(suit, image, regions, masks, cfg.get("roughness", {}))

    bm = bmesh.new()
    bm.from_mesh(suit.data)
    _add_buttons(bm, suit, buttons)
    bm.to_mesh(suit.data)
    suit.data.update()
    missing = [b["at"] for b in buttons if b["missing"]]
    print("COSTUME", suit.name, f"tail faces {tail_faces}", f"V bottom {layout['v_bottom']:.3f}",
          f"buttons {len(buttons) - len(missing)}, missing at {missing}")


# --- Geometry ---------------------------------------------------------------------------------------------------

def _flatten_shape_keys(obj) -> None:
    """Keeps the shape the keys currently give and drops the keys (the export trims a garment's keys anyway; new
    vertices would otherwise need a value in every key)."""
    if not obj.data.shape_keys:
        return
    mix = obj.shape_key_add(name="__mix", from_mix=True)
    co = [0.0] * (len(obj.data.vertices) * 3)
    mix.data.foreach_get("co", co)
    obj.shape_key_clear()
    obj.data.vertices.foreach_set("co", co)
    obj.data.update()


def _shells(bm) -> tuple[set, set]:
    """The suit's two connected pieces: (coat with shirt front and collar, trousers), by which one reaches the neck."""
    bm.verts.ensure_lookup_table()
    label = {}
    pieces = []
    for vert in bm.verts:
        if vert in label:
            continue
        piece, stack = set(), [vert]
        while stack:
            v = stack.pop()
            if v in label:
                continue
            label[v] = len(pieces)
            piece.add(v)
            stack.extend(e.other_vert(v) for e in v.link_edges if e.other_vert(v) not in label)
        pieces.append(piece)
    pieces.sort(key=lambda p: max(v.co.z for v in p), reverse=True)
    return pieces[0], pieces[1]


def _centre_y(jacket: set) -> float:
    band = [v.co.y for v in jacket if 0.95 < v.co.z < 1.05]
    return (min(band) + max(band)) / 2


def _theta(co: Vector, cy: float) -> float:
    """Degrees round the body from the front centre (0) to the back centre (180), the same on both sides."""
    return math.degrees(math.atan2(abs(co.x), -(co.y - cy)))


def _cut_height(theta: float, front: dict) -> float:
    """Height of the coat's lower edge at `theta`: level at the waist across the front, then a curve down over the
    hip to below the hem, where the tails take over."""
    a, b = front["level_to"], front["down_to"]
    if theta <= a:
        return front["waist"]
    if theta >= b:
        return -1.0
    t = (theta - a) / (b - a)
    t = t * t * (3 - 2 * t)
    return front["waist"] + (front["hip"] - front["waist"]) * t


def _cut_front(bm, jacket: set, cy: float, front: dict) -> None:
    """Slices the coat exactly along the cut line (every edge it crosses is split there and the new points joined
    across each face, carrying UVs and skin weights), then removes the cloth below it."""
    def below(co) -> float:
        d = co.z - _cut_height(_theta(co, cy), front)
        return d if abs(d) > 1e-6 else 1e-6
    faces = {f for v in jacket for f in v.link_faces}
    made = set()
    for e in list({e for f in faces for e in f.edges}):
        a, b = e.verts
        da, db = below(a.co), below(b.co)
        if da * db < 0:
            _, v = bmesh.utils.edge_split(e, a, da / (da - db))
            made.add(v)
    for f in list({f for v in made for f in v.link_faces}):
        pair = [v for v in f.verts if v in made]
        joined = len(pair) == 2 and any(e.other_vert(pair[0]) is pair[1] for e in pair[0].link_edges)
        if len(pair) == 2 and not joined:
            bmesh.ops.connect_verts(bm, verts=pair)
    faces = {f for v in _shells(bm)[0] for f in v.link_faces}
    bmesh.ops.delete(bm, geom=[f for f in faces if below(f.calc_center_median()) < 0], context="FACES")


def _remove_bump(bm, jacket: set, cy: float, at: tuple, radius: float) -> None:
    """Takes away a button modelled into the old jacket's front and closes the hole with cloth: one face across the
    ring of cloth around it, mapped onto the texture the way the surrounding cloth is."""
    uv_layer = bm.loops.layers.uv.active
    cx, cz = at

    def dist(v):
        return math.hypot(v.co.x - cx, v.co.z - cz)
    near = [v for v in jacket if v.co.y < cy and dist(v) < radius]
    ring = [v for v in jacket if v.co.y < cy and radius <= dist(v) < radius * 2]
    affected = {f for v in near for f in v.link_faces}
    # The cloth around it maps body position to texture almost linearly over a few centimetres: fit that map.
    ring_uv = [(v, l[uv_layer].uv.copy()) for v in ring for l in v.link_loops if l.face not in affected][:400]
    if len(ring_uv) < 3:
        return
    A = np.array([[1, v.co.x, v.co.z] for v, _ in ring_uv])
    M, *_ = np.linalg.lstsq(A, np.array([[uv.x, uv.y] for _, uv in ring_uv]), rcond=None)
    near_set = set(near)
    # The hole's edge: the edges of the faces round the button that do not touch it (taken before the delete).
    hole = list({e for f in affected for e in f.edges if not any(v in near_set for v in e.verts)})
    for v in near:
        jacket.discard(v)
    bmesh.ops.delete(bm, geom=near, context="VERTS")
    hole = [e for e in hole if e.is_valid and e.is_boundary]
    filled = bmesh.ops.holes_fill(bm, edges=hole, sides=0)["faces"]
    if not filled:
        raise RuntimeError(f"the hole left by the button at {at} could not be closed")
    # The cloth's own map continues into other pieces of the texture (the tie's lies next to it), so the patch gets a
    # block of texture nothing else uses, at the cloth's scale; the repaint then colours it by where it is on the body.
    loops = [l for f in filled for l in f.loops]
    local = np.array([[l.vert.co.x, l.vert.co.z] for l in loops]) @ M[1:]
    local -= local.min(axis=0)
    corner = _free_block(bm, uv_layer, float(local.max()) + 0.004)
    around = Vector()
    for e in hole:
        if e.is_valid:
            for f in e.link_faces:
                if f not in filled:
                    around += f.normal
    for f in filled:
        f.smooth = True
        f.normal_update()
        if f.normal.dot(around) < 0:  # wound the other way from the cloth around it: it would face into the body
            f.normal_flip()
    for l, (u, w) in zip(loops, local):
        l[uv_layer].uv = (corner[0] + 0.002 + float(u), corner[1] + 0.002 + float(w))


def _free_block(bm, uv_layer, size: float) -> tuple[float, float]:
    """Lower-left corner (UV) of a square of texture, `size` wide, that no face of the garment uses."""
    n = 256
    used = np.zeros((n, n), dtype=bool)
    for f in bm.faces:
        us = [l[uv_layer].uv for l in f.loops]
        u0, u1 = int(min(u.x for u in us) * n) - 1, int(max(u.x for u in us) * n) + 1
        v0, v1 = int(min(u.y for u in us) * n) - 1, int(max(u.y for u in us) * n) + 1
        used[max(v0, 0):min(v1, n - 1) + 1, max(u0, 0):min(u1, n - 1) + 1] = True
    k = int(math.ceil(size * n)) + 2
    total = np.pad(used.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    for i in range(n - k):
        for j in range(n - k):
            if total[i + k, j + k] - total[i, j + k] - total[i + k, j] + total[i, j] == 0:
                return (j + 1) / n, (i + 1) / n
    raise RuntimeError("no free block of texture for the patch")


def _grow_tails(bm, jacket: set, trousers: set, cy: float, tails: dict, suit) -> int:
    """Two tails hanging from the back hem. Returns the number of faces made."""
    deform = bm.verts.layers.deform.verify()
    uv_layer = bm.loops.layers.uv.active
    groups = {g.name: g.index for g in suit.vertex_groups}
    hem = {v for v in jacket if v.is_boundary and _theta(v.co, cy) > tails["from_theta"] and v.co.z < tails["hem_below"]}
    legs, _ = _bvh(trousers)
    coat, coat_faces = _bvh(jacket)
    bottom = tails["bottom"]
    made = 0
    for side in (1, -1):
        top = _hem_chain([v for v in hem if v.co.x * side > 0])
        if len(top) < 3:
            raise RuntimeError("tailcoat: the back hem was not found")
        width = max(abs(v.co.x) for v in top)
        rows = tails["rows"]
        # Down the tail the skin weights move from the hem's towards the pelvis and this side's thigh.
        target = {groups["pelvis"]: 1 - tails["thigh_share"],
                  groups[f"thigh_{'l' if side > 0 else 'r'}"]: tails["thigh_share"]}
        grid = [top]
        for r in range(1, rows + 1):
            t = r / rows
            gap = tails["vent"][0] + (tails["vent"][1] - tails["vent"][0]) * t
            outer = width * (1 + (tails["taper"] - 1) * t)
            clear = tails["clearance"][0] + (tails["clearance"][1] - tails["clearance"][0]) * t
            row = []
            for v in top:
                x = side * (gap + (abs(v.co.x) / width) * (outer - gap))
                z = v.co.z + (bottom - v.co.z) * t
                hit = legs.ray_cast(Vector((x, 1.0, z)), Vector((0, -1, 0)))
                y = v.co.y - tails["fall_in"] * t
                if hit[0] is not None:
                    y = max(y, hit[0].y + clear)
                nv = bm.verts.new((x, y, z))
                nv[deform].clear()
                weights = {}
                for gi, w in v[deform].items():
                    weights[gi] = weights.get(gi, 0.0) + (1 - t) * w
                for gi, w in target.items():
                    weights[gi] = weights.get(gi, 0.0) + t * w
                total = sum(weights.values()) or 1.0
                for gi, w in weights.items():
                    if w > 1e-4:
                        nv[deform][gi] = w / total
                row.append(nv)
            grid.append(row)
        # Smooth each new row's depth a little so the cloth has no ridges from the leg's shape.
        for row in grid[1:]:
            ys = [v.co.y for v in row]
            for i in range(1, len(row) - 1):
                row[i].co.y = max(ys[i], (ys[i - 1] + 2 * ys[i] + ys[i + 1]) / 4)
        # Fabric texture for the new cloth: the coat's own back panel a hand's width above the hem.
        column_uv = []
        for v in top:
            hit = coat.ray_cast(Vector((v.co.x, 1.0, v.co.z + 0.06)), Vector((0, -1, 0)))
            column_uv.append(_uv_at(coat_faces[hit[2]], uv_layer, hit[0]) if hit[0] is not None
                             else _vertex_uv(v, uv_layer))
        top_uv = [_vertex_uv(v, uv_layer) for v in top]
        new = []
        for r in range(rows):
            for i in range(len(top) - 1):
                quad = [grid[r][i], grid[r][i + 1], grid[r + 1][i + 1], grid[r + 1][i]]
                try:
                    face = bm.faces.new(quad if side > 0 else list(reversed(quad)))
                except ValueError:
                    continue
                face.smooth = True
                face.material_index = 0
                uvs = [top_uv[i] if r == 0 else column_uv[i], top_uv[i + 1] if r == 0 else column_uv[i + 1],
                       column_uv[i + 1], column_uv[i]]
                if side < 0:
                    uvs.reverse()
                for loop, uv in zip(face.loops, uvs):
                    loop[uv_layer].uv = uv
                new.append(face)
                made += 1
        # Outward is backwards (+Y) for the tails: make every new face agree.
        for f in new:
            f.normal_update()
        if new and sum(f.normal.y for f in new) < 0:
            bmesh.ops.reverse_faces(bm, faces=new)
    return made


def _hem_chain(verts: list) -> list:
    """The hem's vertices on one side in order along its edge, from the back vent out to the side."""
    pool = set(verts)
    start = max(pool, key=lambda v: abs(v.co.x))  # the outermost, where the hip curve meets the hem
    chain = [start]
    pool.discard(start)
    while True:
        here = chain[-1]
        nxt = [e.other_vert(here) for e in here.link_edges if e.is_boundary and e.other_vert(here) in pool]
        if not nxt:
            break
        chain.append(nxt[0])
        pool.discard(nxt[0])
    return list(reversed(chain))


def _bvh(verts: set) -> tuple[BVHTree, list]:
    """A ray-cast tree over the faces of one suit piece, and those faces in the tree's polygon order."""
    faces = list({f for v in verts for f in v.link_faces})
    index = {}
    coords = []
    polys = []
    for f in faces:
        poly = []
        for v in f.verts:
            if v not in index:
                index[v] = len(coords)
                coords.append(v.co.copy())
            poly.append(index[v])
        polys.append(poly)
    return BVHTree.FromPolygons(coords, polys), faces


def _vertex_uv(v, uv_layer) -> Vector:
    return v.link_loops[0][uv_layer].uv.copy() if v.link_loops else Vector((0, 0))


def _uv_at(face, uv_layer, location: Vector) -> Vector:
    """The texture coordinate at a point on a face."""
    weights = poly_3d_calc([l.vert.co for l in face.loops], location)
    uv = Vector((0, 0))
    for w, l in zip(weights, face.loops):
        uv += w * l[uv_layer].uv
    return uv


# --- Texture ----------------------------------------------------------------------------------------------------

def _suit_image(suit) -> bpy.types.Image:
    material = suit.material_slots[0].material
    return next(n.image for n in material.node_tree.nodes if n.type == "TEX_IMAGE" and n.image)


def _pixels(image) -> np.ndarray:
    px = np.empty(image.size[0] * image.size[1] * 4, dtype=np.float32)
    image.pixels.foreach_get(px)
    return px.reshape(image.size[1], image.size[0], 4)


def _shell_polygons(suit, top: bool) -> list[int]:
    """Polygon indices of the coat piece (top=True) or the trousers."""
    me = suit.data
    parent = list(range(len(me.vertices)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for e in me.edges:
        a, b = find(e.vertices[0]), find(e.vertices[1])
        if a != b:
            parent[a] = b
    tops = {}
    for v in me.vertices:
        r = find(v.index)
        tops[r] = max(tops.get(r, -1e9), v.co.z)
    coat_root = max(tops, key=tops.get)
    return [p.index for p in me.polygons if (find(p.vertices[0]) == coat_root) == top]


def _texel_map(suit, polygons: list[int], size: int) -> np.ndarray:
    """Where every texel of the coat piece lies on the body (rest pose); NaN where no face of it uses the texel."""
    me = suit.data
    me.calc_loop_triangles()
    keep = np.zeros(len(me.polygons), dtype=bool)
    keep[polygons] = True
    uv = np.empty(len(me.loops) * 2, dtype=np.float32)
    me.uv_layers.active.data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2) * size - 0.5
    co = np.empty(len(me.vertices) * 3, dtype=np.float32)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    pos = np.full((size, size, 3), np.nan, dtype=np.float32)
    for tri in me.loop_triangles:
        if not keep[tri.polygon_index]:
            continue
        p = uv[list(tri.loops)]
        x0, y0 = np.floor(p.min(axis=0)).astype(int)
        x1, y1 = np.ceil(p.max(axis=0)).astype(int)
        x0, y0 = max(x0, 0), max(y0, 0)
        x1, y1 = min(x1, size - 1), min(y1, size - 1)
        if x1 < x0 or y1 < y0:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1 + 1), np.arange(y0, y1 + 1))
        (ax, ay), (bx, by), (cx, cy) = p
        det = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
        if abs(det) < 1e-9:
            continue
        w0 = ((by - cy) * (gx - cx) + (cx - bx) * (gy - cy)) / det
        w1 = ((cy - ay) * (gx - cx) + (ax - cx) * (gy - cy)) / det
        w2 = 1 - w0 - w1
        inside = (w0 >= -0.02) & (w1 >= -0.02) & (w2 >= -0.02)
        if not inside.any():
            continue
        v = list(tri.vertices)
        w = np.stack([w0[inside], w1[inside], w2[inside]], axis=1)
        pos[gy[inside], gx[inside]] = w @ co[v]
    return pos


def _classify(original: np.ndarray, pos: np.ndarray) -> dict:
    """Shirt, tie and coat cloth, from the original (untinted) texture: the shirt and cuffs are pale, everything else is
    coat. The tie is navy with pale stripes that run out to its edges, so it is taken as the full width the navy
    covers at each height on the body (in 3D), not by colour alone."""
    rgb = original[..., :3]
    luma = rgb @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    covered = ~np.isnan(pos[..., 0])
    navy = (rgb[..., 2] - rgb[..., 0] > 0.06) & (rgb[..., 2] > 0.15) & covered
    pale = np.clip((luma - 0.3) / 0.25, 0, 1)
    x = np.nan_to_num(pos[..., 0], nan=9.0)
    band = np.round(np.nan_to_num(pos[..., 2], nan=-9.0) / 0.004).astype(np.int32)
    lo = np.full(band.shape, 9.0, dtype=np.float32)
    hi = np.full(band.shape, -9.0, dtype=np.float32)
    spans = {}
    for b in np.unique(band[navy]):
        xs = x[navy & (band == b)]
        if xs.size >= 4:
            spans[int(b)] = (float(xs.min()), float(xs.max()))
    for b in spans:  # each height takes the widest span of itself and its neighbours, a little wider still
        near = [spans[k] for k in (b - 1, b, b + 1) if k in spans]
        rows = band == b
        lo[rows], hi[rows] = min(n[0] for n in near) - 0.003, max(n[1] for n in near) + 0.003
    painted = covered & (navy | (pale > 0.2)) & (x >= lo) & (x <= hi) & (np.abs(x) < 0.05)
    tie = _clean_tie(painted, pos)
    # Texels the old navy tie covered outside the clean shape become shirt (they were dark specks at the knot).
    shirt = np.maximum(pale, painted.astype(np.float32)) * (1 - tie) * covered
    return {"luma": luma, "tie": tie > 0.5, "tie_alpha": tie, "shirt": shirt, "covered": covered}


def _clean_tie(mask: np.ndarray, pos: np.ndarray, band: float = 0.002, edge: float = 0.0012) -> np.ndarray:
    """The tie as a clean shape: its centre and half-width at each height, measured from the old navy tie, smoothed
    over neighbouring heights, and drawn with a soft edge. The texture's own outline was ragged and left a stray
    speck at the collar, which read as a fuzzy spiky lump at conversation distance."""
    x = np.nan_to_num(pos[..., 0], nan=0.0)
    z = np.nan_to_num(pos[..., 2], nan=-9.0)
    rows = np.round(z / band).astype(np.int32)
    spans = {}
    for b in np.unique(rows[mask]):
        xs = x[mask & (rows == b)]
        if xs.size >= 3:
            spans[int(b)] = (float(np.percentile(xs, 5)), float(np.percentile(xs, 95)))
    if not spans:
        return np.zeros(mask.shape, dtype=np.float32)
    keys = sorted(spans)
    runs, run = [], [keys[0]]
    for k in keys[1:]:  # the longest stretch of heights with at most a 2-band gap; stray bands above it drop out
        if k - run[-1] <= 3:
            run.append(k)
        else:
            runs.append(run)
            run = [k]
    runs.append(run)
    run = max(runs, key=len)
    zc = np.array(run, dtype=np.float32) * band
    centre = np.array([(spans[k][0] + spans[k][1]) / 2 for k in run], dtype=np.float32)
    half = np.array([(spans[k][1] - spans[k][0]) / 2 for k in run], dtype=np.float32)

    def smooth(a: np.ndarray, median: int = 7, mean: int = 5) -> np.ndarray:
        pad = np.pad(a, median // 2, mode="edge")
        a = np.array([np.median(pad[i:i + median]) for i in range(len(a))], dtype=np.float32)
        pad = np.pad(a, mean // 2, mode="edge")
        return np.convolve(pad, np.ones(mean) / mean, mode="valid").astype(np.float32)

    centre, half = smooth(centre), smooth(half)
    inside = (z >= zc[0] - band / 2) & (z <= zc[-1] + band / 2) & ~np.isnan(pos[..., 0])
    c = np.interp(z, zc, centre)
    w = np.interp(z, zc, half)
    alpha = np.clip((w - np.abs(x - c)) / edge + 0.5, 0, 1)
    return np.where(inside, alpha, 0).astype(np.float32)


def _layout(cfg: dict) -> dict:
    """Measurements of the front: where the lapels close (the shirt and tie run on under the closed fronts, so this is
    measured from the rendered model and given in the spec), and the open fronts below it."""
    w = cfg["waistcoat"]
    v_bottom = w["v_bottom"]
    return {"v_bottom": v_bottom, "waist": cfg["front"]["waist"], "neck_x0": v_bottom + w["neck_above_v"],
            "neck_slope": w["neck_slope"], "open_top": w["open_top"], "open_bottom": w["open_bottom"]}


def _open_half(z, layout: dict):
    """Half the gap between the open coat fronts at height z (the waistcoat shows in between)."""
    top, bottom = layout["v_bottom"], layout["waist"]
    t = np.clip((top - z) / max(top - bottom, 1e-3), 0, 1)
    return layout["open_top"] + (layout["open_bottom"] - layout["open_top"]) * t ** 0.8


def _paint(px: np.ndarray, pos: np.ndarray, regions: dict, layout: dict, buttons: list, cfg: dict):
    x, y, z = pos[..., 0], pos[..., 1], pos[..., 2]
    covered = regions["covered"]
    luma = regions["luma"]
    front = covered & (np.nan_to_num(y, nan=9.0) < layout["centre_y"])  # by position: pressed-flat faces have odd normals
    rgb = px[..., :3]

    shirt = regions["shirt"][..., None]
    white = np.array(cfg["shirt"], dtype=np.float32)
    rgb[:] = rgb * (1 - shirt) + np.clip(luma[..., None] / 0.82, 0, 1.05) * white * shirt

    tie = regions["tie_alpha"][..., None]
    black = np.array(cfg["tie"], dtype=np.float32)
    rgb[:] = rgb * (1 - tie) + black * (0.75 + 0.6 * luma[..., None]) * tie

    # Waistcoat: inside the open fronts below the V, and over the lower part of the shirt V (its own neckline).
    xa = np.abs(np.nan_to_num(x, nan=9))
    zz = np.nan_to_num(z, nan=-9)
    in_v = regions["tie"] | (regions["shirt"] > 0.05)
    neckline = layout["neck_x0"] + layout["neck_slope"] * xa
    half = _open_half(zz, layout)
    vest = front & (zz > layout["waist"] - 0.05) & (
        (in_v & (zz < neckline)) | (~in_v & (zz < layout["v_bottom"] + 0.005) & (xa < half)))
    w = cfg["waistcoat"]
    stripe = (np.mod(np.nan_to_num(x, nan=0) + 1.0, w["stripe_pitch"]) < w["stripe_pitch"] * 0.14)
    cloth = np.array(w["colour"], dtype=np.float32) * np.where(stripe, w.get("stripe_gain", 1.35), 1.0)[..., None]
    fold = np.where(in_v, 1.0, np.clip(luma / 0.17, 0.75, 1.25))[..., None]
    rgb[:] = np.where(vest[..., None], cloth * fold, rgb)

    # The coat's front edge over the waistcoat: a pressed edge catching light, a soft shadow on the waistcoat.
    edge_d = xa - half
    coat_edge = front & ~in_v & (zz < layout["v_bottom"]) & (zz > layout["waist"]) & (edge_d >= 0) & (edge_d < 0.004)
    shade = front & vest & ~in_v & (edge_d > -0.006) & (edge_d < 0)
    rgb[:] = np.where(coat_edge[..., None], rgb * 1.5 + 0.01, rgb)
    rgb[:] = np.where(shade[..., None], rgb * (0.55 + 0.45 * np.clip(-edge_d / 0.006, 0, 1))[..., None], rgb)
    # Lapels: the coat beside the shirt V, from the top of the open fronts to the collar, a band as wide as a lapel
    # from the V's edge at each height (measured on the painted shirt and tie). Faced in a smoother cloth: a little
    # darker here, and less rough in the roughness map (see _roughness).
    v_edge = np.full(zz.shape, np.nan, dtype=np.float32)
    rows = np.round(zz / 0.004).astype(np.int32)
    for b in np.unique(rows[front & in_v]):
        at = rows == b
        v_edge[at] = xa[front & in_v & at].max()
    lapel_d = xa - v_edge
    lapel = front & ~in_v & (zz > layout["v_bottom"] - 0.01) & (np.nan_to_num(lapel_d, nan=-1) >= 0) & \
        (np.nan_to_num(lapel_d, nan=9) < cfg.get("lapel_width", 0.055))
    rgb[:] = np.where(lapel[..., None], rgb * 0.88, rgb)
    facing = lapel  # satin on the lapel facings only; the open fronts' edges are wool like the rest
    # Neckline edge of the waistcoat against the shirt.
    neck_edge = front & in_v & (zz < neckline) & (zz > neckline - 0.003)
    rgb[:] = np.where(neck_edge[..., None], rgb * 0.6, rgb)

    # Small waistcoat buttons down the centre, painted (they are tiny and flat).
    z_button = layout["waist"] + 0.03
    top_button = layout["neck_x0"] - 0.025
    brass = np.array(BRASS["colour"], dtype=np.float32) * 0.7
    while z_button < top_button:
        d = np.sqrt(xa ** 2 + (zz - z_button) ** 2)
        dot = vest & (d < w["button_radius"])
        glint = np.clip(1.3 - d / w["button_radius"], 0.6, 1.3)[..., None]
        rgb[:] = np.where(dot[..., None], brass * glint, rgb)
        z_button += w["button_pitch"]

    # Where the torn-off livery button was: a small frayed patch of paler fibres.
    for b in buttons:
        if not b["missing"]:
            continue
        cx, cz = b["at"][0], b["at"][2]
        d = np.sqrt((np.nan_to_num(x, nan=9) - cx) ** 2 + (zz - cz) ** 2)
        rng = np.random.default_rng(7)
        noise = rng.random(d.shape, dtype=np.float32)
        ring = front & (d < 0.007) & (noise < np.clip(1.1 - d / 0.007, 0, 1))
        rgb[:] = np.where(ring[..., None], np.array([0.13, 0.12, 0.11], dtype=np.float32) * (0.7 + 0.6 * noise[..., None]), rgb)
    px[..., :3] = np.clip(rgb, 0, 1)
    return {"vest": vest, "facing": facing}


def _roughness(suit, image, regions: dict, masks: dict, cfg: dict) -> None:
    """A roughness map for the suit (glTF metallic-roughness, roughness in green): wool everywhere, a smoother
    waistcoat, satin lapels and front edges, a silk tie, a pressed shirt. From the conversation camera the coat read
    as one plain black suit; the different sheen separates the facings, the waistcoat and the tie from the coat."""
    size = image.size[0]
    r = np.full((size, size), cfg.get("cloth", 0.88), dtype=np.float32)
    r = np.where(regions["shirt"] > 0.5, cfg.get("shirt", 0.7), r)
    r = np.where(masks["vest"], cfg.get("waistcoat", 0.62), r)
    r = np.where(masks["facing"], cfg.get("facing", 0.58), r)
    r = r * (1 - regions["tie_alpha"]) + cfg.get("tie", 0.45) * regions["tie_alpha"]
    px = np.zeros((size, size, 4), dtype=np.float32)
    px[..., 1] = r
    px[..., 3] = 1
    rough = bpy.data.images.new(f"{suit.name.split('.')[-1]}_roughness", size, size, alpha=False)
    rough.pixels.foreach_set(px.ravel())
    rough.filepath_raw = str(Path(image.filepath_raw).with_name(f"{rough.name}.png"))
    rough.file_format = "PNG"
    rough.save()
    rough.colorspace_settings.name = "Non-Color"
    material = next(s.material for s in suit.material_slots if s.material and s.material.use_nodes and any(
        n.type == "TEX_IMAGE" and n.image == image for n in s.material.node_tree.nodes))
    nodes, links = material.node_tree.nodes, material.node_tree.links
    bsdf = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = rough
    split = nodes.new("ShaderNodeSeparateColor")
    links.new(tex.outputs["Color"], split.inputs["Color"])
    links.new(split.outputs["Green"], bsdf.inputs["Roughness"])
    print("COSTUME roughness", {k: int(v.sum()) for k, v in masks.items()})


# --- Buttons ----------------------------------------------------------------------------------------------------

def _place_buttons(suit, cfg: dict, layout: dict) -> list[dict]:
    """Positions and facing of each livery button on the coat (ray cast onto the cloth)."""
    me = suit.data
    coat = set(_shell_polygons(suit, top=True))
    coords = [v.co.copy() for v in me.vertices]
    polys = [list(p.vertices) for p in me.polygons]
    tree = BVHTree.FromPolygons(coords, polys)
    out = []
    for k, (row, column) in enumerate((r, c) for r in range(len(cfg["front_rows"])) for c in (1, -1)):
        z = layout["waist"] + cfg["front_rows"][row]
        x = column * (_open_half(z, layout) + cfg["inset"])
        out.append(_on_cloth(tree, me, coat, Vector((x, -1.0, z)), Vector((0, 1, 0)),
                             missing=[row, column] == cfg["missing"]))
    for x in cfg["back_x"]:
        out.append(_on_cloth(tree, me, coat, Vector((x, 1.0, cfg["back_z"])), Vector((0, -1, 0)), missing=False))
    return out


def _on_cloth(tree, me, coat: set, origin: Vector, direction: Vector, missing: bool) -> dict:
    location, normal, index, _ = tree.ray_cast(origin, direction)
    if location is None or index not in coat:
        raise RuntimeError(f"button at {tuple(origin)} does not land on the coat")
    if normal.dot(direction) > 0:
        normal = -normal
    poly = me.polygons[index]
    weights: dict[int, float] = {}
    for vi in poly.vertices:
        for g in me.vertices[vi].groups:
            weights[g.group] = weights.get(g.group, 0.0) + g.weight / len(poly.vertices)
    return {"at": tuple(round(c, 4) for c in location), "location": location, "normal": normal.normalized(),
            "weights": weights, "missing": missing}


def _material(name: str, spec: dict) -> bpy.types.Material:
    material = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    material.use_nodes = True
    bsdf = material.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*spec["colour"], 1)
    bsdf.inputs["Roughness"].default_value = spec["roughness"]
    bsdf.inputs["Metallic"].default_value = spec["metallic"]
    return material


def _slot(suit, material) -> int:
    for i, slot in enumerate(suit.material_slots):
        if slot.material == material:
            return i
    suit.data.materials.append(material)
    return len(suit.data.materials) - 1


# Half-profile of a livery button (radius, height), from the edge of the face to the top of the crest, metres.
PROFILE = [(0.0094, 0.0), (0.0095, 0.0012), (0.0086, 0.0022), (0.0060, 0.0026), (0.0052, 0.0029), (0.0050, 0.0034),
           (0.0, 0.0035)]


def _add_buttons(bm, suit, buttons: list) -> None:
    brass = _slot(suit, _material(f"{suit.name.split('.')[0].lower()}_brass", BRASS))
    thread = _slot(suit, _material(f"{suit.name.split('.')[0].lower()}_thread", THREAD))
    deform = bm.verts.layers.deform.verify()
    for b in buttons:
        n = b["normal"]
        side = n.cross(Vector((0, 0, 1)))
        if side.length < 1e-3:
            side = n.cross(Vector((1, 0, 0)))
        side.normalize()
        up = side.cross(n).normalized()
        base = b["location"] + n * 0.0006
        made = []
        if b["missing"]:
            rng = np.random.default_rng(11)
            for k in range(4):
                angle = k * 1.7 + rng.random()
                foot = base + (side * math.cos(angle) + up * math.sin(angle)) * 0.0018
                lean = (side * math.cos(angle + 0.8) + up * math.sin(angle + 0.8)) * (0.35 + 0.3 * rng.random())
                path = [foot + (n * (0.0016 * s) + lean * 0.0016 * s * s) for s in range(4)]
                made += _tube(bm, path, 0.00045, thread)
        else:
            made += _lathe(bm, base, n, side, up, brass)
        for v in made:
            for gi, w in b["weights"].items():
                v[deform][gi] = w


def _lathe(bm, base: Vector, n: Vector, side: Vector, up: Vector, material: int, segments: int = 20) -> list:
    rings = []
    for r, h in PROFILE:
        ring = []
        for s in range(segments if r > 0 else 1):
            a = 2 * math.pi * s / segments
            ring.append(bm.verts.new(base + n * h + (side * math.cos(a) + up * math.sin(a)) * r))
        rings.append(ring)
    made = [v for ring in rings for v in ring]
    for i in range(len(rings) - 1):
        a, b = rings[i], rings[i + 1]
        for s in range(segments):
            if len(b) == 1:
                quad = [a[s], a[(s + 1) % segments], b[0]]
            else:
                quad = [a[s], a[(s + 1) % segments], b[(s + 1) % segments], b[s]]
            f = bm.faces.new(quad)
            f.material_index = material
            f.smooth = True
    return made


def _tube(bm, path: list, radius: float, material: int) -> list:
    rings = []
    for i, p in enumerate(path):
        d = (path[min(i + 1, len(path) - 1)] - path[max(i - 1, 0)]).normalized()
        a = d.orthogonal().normalized()
        b = d.cross(a).normalized()
        rings.append([bm.verts.new(p + (a * math.cos(k * math.pi / 2) + b * math.sin(k * math.pi / 2)) * radius)
                      for k in range(4)])
    for i in range(len(rings) - 1):
        for k in range(4):
            f = bm.faces.new([rings[i][k], rings[i][(k + 1) % 4], rings[i + 1][(k + 1) % 4], rings[i + 1][k]])
            f.material_index = material
    return [v for ring in rings for v in ring]
