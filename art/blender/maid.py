"""Tailoring for the housemaid ("kind": "maid") and for an evening gown ("kind": "gown"), after MPFB has fitted the
clothes: turns MakeHuman's women's suit (a long-sleeved blouse and a knee-length pencil skirt) into the dress the case
text describes (the housemaid's "black dress with a white starched cap"; the singer's pearl-white gown). Each part
below is used when the spec's costume block has its key (a gown has no apron or cap, and has a necklace).

What it does, in this order (rest pose, metres, Blender axes: -Y is the front, Z is up):
1. Lengthens the skirt to mid-calf and hangs it as a cone from the hips to a wide hem, so it hangs as a full skirt
   with room for the knees, not a sheath.
2. Re-weights the skirt: the pelvis at the waist, moving towards each thigh down to the hem (thigh share at the hem
   from the spec), the two sides blended across the front and back centre. There is no cloth simulation: the hem
   follows the legs most of the way, and the flare keeps the knees inside it in the walk.
3. Dyes the dress black (the spec's tint) and paints a white collar and white cuffs into its texture by where each
   texel lies on the body.
4. Adds a white apron: the front panel painted on the skirt (a separate layer parted from the skirt in the walk), and a
   bib over the bodice and a waistband all round as cloth, each a grid cast onto the dress surface under it, lifted a
   few millimetres and skinned like that surface, with straight edges.
5. Adds a starched white cap on the crown of the head: a soft crown and a pleated frill with a lace edge, all on the
   head bone.
8. A necklace of pearls on the front of the bodice (`necklace`): beads laid on the cloth, skinned like it.
6. Draws the hair back under the cap: the hair style's long tail is taken off and the mass gathered in a bun low on
   the back of the head (the style itself is drawn back from a clear forehead and smooth over the ears).
7. Rounds the shoulders: the suit's padded jacket shoulders are brought in to lie close over her own (narrowed by a
   body target in the spec), so her outline is slight.

The spec's "costume" block (art/characters/<id>.json, "kind": "maid") holds the measurements. Nothing here reads case
data: the cap's lace is whole (the trace found on a body is a scrap torn from such a cap; the model does not show who
tore hers).
"""

from __future__ import annotations

import math
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree
from mathutils.interpolate import poly_3d_calc

from costume import _flatten_shape_keys, _pixels, _shell_polygons, _suit_image, _texel_map

COTTON = {"colour": (0.84, 0.83, 0.79), "roughness": 0.82, "metallic": 0.0}
FINGERS = ("thumb", "index", "middle", "ring", "pinky")
PEARL = {"colour": (0.93, 0.91, 0.86), "roughness": 0.22, "metallic": 0.0}


def apply(spec: dict) -> None:
    cfg = spec["costume"]
    suit = next(o for o in bpy.data.objects if o.type == "MESH" and cfg["garment"] in o.name.lower())
    rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    _flatten_shape_keys(suit)
    bones = {b.name: rig.matrix_world @ b.head_local for b in rig.data.bones}
    knee = (bones["calf_l"].z + bones["calf_r"].z) / 2
    ankle = (bones["foot_l"].z + bones["foot_r"].z) / 2
    hem = knee - cfg["hem"] * (knee - ankle)

    bm = bmesh.new()
    bm.from_mesh(suit.data)
    deform = bm.verts.layers.deform.verify()
    groups = {g.name: g.index for g in suit.vertex_groups}
    for name in ("pelvis", "thigh_l", "thigh_r", "head"):
        if name not in groups:
            groups[name] = suit.vertex_groups.new(name=name).index
    blouse, skirt = _pieces(bm)
    waist = max(v.co.z for v in skirt)
    old_hem = min(v.co.z for v in skirt)
    cy = float(np.mean([v.co.y for v in skirt]))

    # 1. Longer, and hung as a cone from the hips to a wide hem (an elliptical one, wider side to side): a skirt that
    # follows the thighs only part of the way needs room for the knee in front of it (the pencil skirt hugged the legs,
    # and the forward knee came through it in a long stride). Nothing comes in closer than it was.
    for v in skirt:
        t = (waist - v.co.z) / max(waist - old_hem, 1e-6)
        v.co.z = waist - t * (waist - hem)
    hips = [v for v in skirt if v.co.z > waist - cfg["cone"]["from"]]
    rx0 = max(abs(v.co.x) for v in hips)
    ry0 = max(abs(v.co.y - cy) for v in hips)
    hem_rx, hem_ry = cfg["cone"]["hem"]
    back = cfg["cone"].get("back", 0.0)  # a gown is fuller behind: the hem's centre moves back by this much
    for v in skirt:
        t = max(0.0, min(1.0, (waist - cfg["cone"]["from"] - v.co.z) / max(waist - cfg["cone"]["from"] - hem, 1e-6)))
        rx, ry = rx0 + (hem_rx - rx0) * t, ry0 + (hem_ry - ry0) * t
        centre = cy + back * t
        d = Vector((v.co.x, v.co.y - centre, 0))
        if d.length < 1e-6:
            continue
        phi = math.atan2(d.y, d.x)
        cone = rx * ry / math.hypot(ry * math.cos(phi), rx * math.sin(phi))
        if cone > d.length:
            d = d.normalized() * cone
            v.co = Vector((d.x, centre + d.y, v.co.z))
    # A Victorian dress is closed to the neck: the blouse's open V is drawn shut (its two edges brought to the centre
    # line), leaving the round neck opening above it, where the white collar is painted.
    top = max(v.co.z for v in blouse)
    closed = 0
    for v in blouse:
        if v.is_boundary and v.co.y < cy and abs(v.co.x) < cfg.get("v_half_width", 0.09) and v.co.z < top - cfg.get("neck_round", 0.035):
            v.co.x *= 0.08
            closed += 1
    # The pencil skirt's vent at the back is drawn shut too (a maid's skirt has none), and its two edges are welded into
    # one seam: drawn together but left apart, each edge followed its own thigh and the vent opened again in the walk.
    vent = [v for v in skirt if v.is_boundary and v.co.y > cy and abs(v.co.x) < 0.07 and v.co.z < waist - 0.05]
    for v in vent:
        v.co.x = 0.0
        closed += 1
    welded = len(bm.verts)
    bmesh.ops.remove_doubles(bm, verts=vent, dist=cfg.get("vent_weld", 0.004))
    welded -= len(bm.verts)
    bm.verts.ensure_lookup_table()
    blouse, skirt = _pieces(bm)
    # 7. The shoulders: no padding. And a fitted bodice: the jacket's flared hem, which stood out at the hips beside
    # the apron, is brought in under the skirt and the waistband.
    rounded = _round_shoulders(suit, blouse, cfg.get("shoulders"), bones) if cfg.get("shoulders") else ""
    if cfg.get("bodice"):
        band_z = waist + cfg["bodice"].get("lift", cfg.get("apron", {}).get("band_lift", 0.0))
        rounded += " " + _fit_bodice(suit, blouse, band_z, cfg["bodice"], deform, cy)
    # 2. Pelvis to thighs down the skirt: the thigh's share rises over the top `ramp` of the skirt's length and holds,
    # so from mid-thigh down the cloth goes with the leg in front of it (the knees pushed through a skirt that only
    # followed the pelvis halfway down).
    share = cfg["thigh_share"]
    blend = cfg.get("side_blend", 0.06)
    ramp = cfg.get("ramp", 0.35)
    for v in skirt:
        t = min(1.0, (waist - v.co.z) / max((waist - hem) * ramp, 1e-6))
        s = share * (t * t * (3 - 2 * t))
        left = min(1.0, max(0.0, 0.5 + v.co.x / (2 * blend)))
        v[deform].clear()
        for gi, w in ((groups["pelvis"], 1 - s), (groups["thigh_l"], s * left), (groups["thigh_r"], s * (1 - left))):
            if w > 1e-4:
                v[deform][gi] = w
    bm.normal_update()
    bm.to_mesh(suit.data)
    suit.data.update()

    # 3. Black dress, white collar and cuffs, and the apron's front panel painted on the skirt. A gown is one colour
    # all over (`repaint`): the suit's pinstripes taken out, a little of the weave kept.
    if "repaint" in cfg:
        _repaint(suit, cfg["repaint"])
    if "trim" in cfg:
        _paint_trim(suit, cfg)
    if "apron" in cfg:
        _paint_panel(suit, cfg, waist, hem, cy)

    # 4 and 5. Apron and cap, added to the dress mesh (they share its skin and are drawn with it).
    bm = bmesh.new()
    bm.from_mesh(suit.data)
    deform = bm.verts.layers.deform.verify()
    uv_layer = bm.loops.layers.uv.active
    blouse, skirt = _pieces(bm)
    made, bib, cap = 0, 0, 0
    if "apron" in cfg:
        apron_slot = _slot(suit, _material(f"{spec['id']}_apron", COTTON))
        made, bib = _apron(bm, blouse, skirt, waist, hem, cy, cfg["apron"], apron_slot, uv_layer, deform)
    on = (cfg.get("cap") or cfg.get("hair") or {}).get("on")
    hair = next((o for o in bpy.data.objects if o.type == "MESH" and on and on in o.name.lower()), None)
    gathered = _gather_hair(hair, cfg["hair"]) if cfg.get("hair") and hair else ""
    if "cap" in cfg:
        cap_slot = _slot(suit, _material(f"{spec['id']}_cap", COTTON))
        lace_slot = _slot(suit, _lace_material(f"{spec['id']}_lace", spec))
        cap = _cap(bm, hair, cfg["cap"], cap_slot, lace_slot, deform, groups["head"], uv_layer)
    if "necklace" in cfg:
        pearl_slot = _slot(suit, _material(f"{spec['id']}_pearls", PEARL))
        gathered += " " + _necklace(bm, blouse, cfg["necklace"], pearl_slot, deform, uv_layer)
    bm.normal_update()
    bm.to_mesh(suit.data)
    suit.data.update()
    print("MAID", suit.name, f"waist {waist:.3f}", f"hem {old_hem:.3f} -> {hem:.3f}", f"closed {closed} edge points",
          f"vent welded ({welded} points merged)",
          f"apron faces {made}, bib {bib} m",
          f"cap faces {cap}", gathered, rounded)


# --- The dress ---------------------------------------------------------------------------------------------------

def _pieces(bm) -> tuple[set, set]:
    """The suit's blouse (the piece reaching highest) and skirt (the piece reaching lowest)."""
    bm.verts.ensure_lookup_table()
    label, pieces = {}, []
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
    blouse = max(pieces, key=lambda p: max(v.co.z for v in p))
    skirt = min(pieces, key=lambda p: min(v.co.z for v in p))
    return blouse, skirt


def _paint_trim(suit, cfg: dict) -> None:
    """White collar and cuffs on the black dress: texels of the blouse near the neckline and the wrists."""
    image = _suit_image(suit)
    size = image.size[0]
    pos = _texel_map(suit, _shell_polygons(suit, top=True), size)
    px = _pixels(image)
    valid = ~np.isnan(pos[..., 0])
    me = suit.data
    co = np.array([v.co for v in me.vertices], dtype=np.float32)
    top = co[:, 2].max()
    trim = cfg["trim"]
    collar = valid & (np.nan_to_num(pos[..., 2], nan=-9) > top - trim["collar"])
    cuffs = np.zeros_like(valid)
    for side in (1, -1):
        arm = co[(co[:, 0] * side) > 0.25]
        if len(arm) == 0:
            continue
        wrist = arm[np.argmax(np.abs(arm[:, 0]))]
        d = np.linalg.norm(np.nan_to_num(pos, nan=9.0) - wrist, axis=-1)
        cuffs |= valid & (d < trim["cuff"])
    white = collar | cuffs
    luma = px[..., :3] @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    weave = 0.9 + 0.1 * (luma / max(float(luma[valid].mean()), 1e-4))
    colour = np.array(COTTON["colour"], dtype=np.float32)
    px[white, :3] = np.clip(colour[None, :] * weave[white][:, None], 0, 1)
    image.pixels.foreach_set(px.ravel())
    image.save()
    print("MAID TRIM", f"collar texels {int(collar.sum())}", f"cuff texels {int(cuffs.sum())}")


def _repaint(suit, cfg: dict) -> None:
    """One plain colour over the whole garment: every texel the colour, times a faint trace (`weave`) of the old
    texture's brightness, so the cloth is not flat but its pattern (the suit's pinstripes) is gone."""
    image = _suit_image(suit)
    px = _pixels(image)
    luma = px[..., :3] @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    weave = 1 - cfg.get("weave", 0.04) + cfg.get("weave", 0.04) * (luma / max(float(luma.mean()), 1e-4))
    px[..., :3] = np.clip(np.array(cfg["colour"], dtype=np.float32)[None, None, :] * weave[..., None], 0, 1)
    image.pixels.foreach_set(px.ravel())
    image.save()
    print("REPAINT", suit.name, f"colour {cfg['colour']}")


def _paint_panel(suit, cfg: dict, waist: float, hem: float, cy: float) -> None:
    """The apron's front panel, painted white on the skirt itself: as a separate layer of cloth over the skirt it parted
    from it in the walk (its skin weights are only blended from the skirt's, so in a long stride the skirt came through
    it). Painted, it moves exactly with the skirt; its straight edges come from where each texel lies on the body."""
    a = cfg["apron"]
    image = _suit_image(suit)
    size = image.size[0]
    pos = _texel_map(suit, _shell_polygons(suit, top=False), size)
    valid = ~np.isnan(pos[..., 0])
    x, y, z = (np.nan_to_num(pos[..., i], nan=-9.0) for i in range(3))
    half = a["width"] / 2 + a["spread"] * (waist - z)
    panel = valid & (y < cy) & (np.abs(x) < half) & (z < waist - 0.003) & (z > hem + a["above_hem"])
    px = _pixels(image)
    luma = px[..., :3] @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    weave = 0.92 + 0.08 * (luma / max(float(luma[valid].mean()), 1e-4))
    px[panel, :3] = np.clip(np.array(COTTON["colour"], dtype=np.float32)[None, :] * weave[panel][:, None], 0, 1)
    image.pixels.foreach_set(px.ravel())
    image.save()
    print("MAID PANEL", f"texels {int(panel.sum())}")


# --- The apron ---------------------------------------------------------------------------------------------------

def _surface(faces: list):
    """A ray-cast tree over `faces`, with the faces in its polygon order."""
    index, verts, polys = {}, [], []
    for f in faces:
        poly = []
        for v in f.verts:
            if v not in index:
                index[v] = len(verts)
                verts.append(v.co.copy())
            poly.append(index[v])
        polys.append(poly)
    return BVHTree.FromPolygons(verts, polys), faces


def _grid(bm, tree, faces, points: list, offset: float, slot: int, deform, uv_layer, closed: bool = False) -> int:
    """Cloth laid on a surface: `points` is rows of (ray origin, direction) pairs; each ray's hit on the surface,
    lifted `offset` along its normal, becomes a vertex skinned like the surface under it (its face's weights, blended
    by where the hit falls on the face). Rows become a grid of quads; `closed` joins each row's ends (a band)."""
    grid = []
    for row in points:
        out = []
        for origin, direction in row:
            loc, normal, i, _ = tree.ray_cast(origin, direction)
            if loc is None:
                out.append(None)
                continue
            face = faces[i]
            if normal.dot(direction) > 0:
                normal = -normal
            v = bm.verts.new(loc + normal * offset)
            v[deform].clear()
            share = poly_3d_calc([u.co for u in face.verts], loc)
            weights = {}
            for u, w in zip(face.verts, share):
                for gi, gw in u[deform].items():
                    weights[gi] = weights.get(gi, 0.0) + w * gw
            total = sum(weights.values()) or 1.0
            for gi, w in weights.items():
                if w > 1e-4:
                    v[deform][gi] = w / total
            out.append(v)
        grid.append(out)
    made = 0
    rows, cols = len(grid), len(grid[0])
    for r in range(rows - 1):
        for c in range(cols if closed else cols - 1):
            c1 = (c + 1) % cols
            quad = [grid[r][c], grid[r][c1], grid[r + 1][c1], grid[r + 1][c]]
            if any(q is None for q in quad):
                continue
            try:
                face = bm.faces.new(quad)
            except ValueError:
                continue
            face.material_index = slot
            face.smooth = True
            for loop, (u, w) in zip(face.loops, [(c, r), (c + 1, r), (c + 1, r + 1), (c, r + 1)]):
                loop[uv_layer].uv = (u / cols, w / rows)
            face.normal_update()
            made += 1
    return made


def _apron(bm, blouse: set, skirt: set, waist: float, hem: float, cy: float, cfg: dict, slot: int, uv_layer, deform) -> int:
    """The apron above the painted skirt panel (_paint_panel), each part laid on the dress surface under it:
    - its top, as wide as the panel, from just under the skirt's top up to the natural waist (`band_lift` above it);
    - the waistband all round at the natural waist;
    - the bib from the waistband up the chest (`bib` above the skirt's top), narrower."""
    skirt_faces = [f for f in bm.faces if all(v in skirt for v in f.verts)]
    blouse_faces = [f for f in bm.faces if all(v in blouse for v in f.verts)]
    front = Vector((0, 1, 0))
    made = 0
    # Laid on whichever is outermost, skirt or blouse (in front the blouse hangs over the skirt's top); the sleeves
    # are left out (in the rest pose the hands hang beside the waist, and the band's rays came in onto them).
    torso = cfg.get("torso_half", 0.2)
    torso_faces = [f for f in blouse_faces if all(abs(v.co.x) < torso for v in f.verts)]
    tree_w, faces_w = _surface(skirt_faces + torso_faces)
    band_z = waist + cfg.get("band_lift", 0.0)
    # The blouse's hem hangs over the skirt's top in front: the apron's top starts below it, over the painted panel.
    hem_front = min((v.co.z for v in blouse if v.co.y < cy and abs(v.co.x) < cfg["width"] / 2), default=waist)
    top = waist + cfg["bib"]

    def sheet(z0: float, z1: float, half0: float, half1: float, rows: int, cols: int) -> list:
        points = []
        for r in range(rows + 1):
            z = z0 + (z1 - z0) * r / rows
            b = half0 + (half1 - half0) * r / rows
            points.append([(Vector((-b + 2 * b * c / cols, -1.0, z)), front) for c in range(cols + 1)])
        return points

    if band_z > waist:
        made += _grid(bm, tree_w, faces_w, sheet(min(waist, hem_front) - 0.012, band_z, cfg["width"] / 2,
                                                 cfg["width"] / 2 - 0.01, 5, 10),
                      cfg["offset"] + 0.002, slot, deform, uv_layer)
    # (an odd number of columns: no ray runs down the centre line, where the closed V leaves a slit to slip through)
    made += _grid(bm, tree_w, faces_w, sheet(band_z - 0.005, top, cfg["bib_width"] / 2, cfg["bib_width"] / 2 - 0.01, 10, 7),
                  cfg["offset"] + 0.002, slot, deform, uv_layer)
    # The waistband: all round at the natural waist, cast in towards the body's axis.
    points = []
    for z in (band_z + cfg["band"] / 2, band_z - cfg["band"] / 2):
        row = []
        for k in range(40):
            a = 2 * math.pi * k / 40
            out = Vector((math.sin(a), -math.cos(a), 0))
            row.append((Vector((0, cy, z)) + out * 0.6, -out))
        points.append(row)
    made += _grid(bm, tree_w, faces_w, points, cfg["offset"] + 0.005, slot, deform, uv_layer, closed=True)
    return made, round(top - band_z, 3)


# --- The shoulders -----------------------------------------------------------------------------------------------

def _body_tree(suit) -> BVHTree:
    """Her whole skin as a ray-cast tree, in the suit's space. MPFB masks off the body under each garment (and its
    helper geometry) with mask modifiers; measured against that, the torso under the dress was missing. The masks are
    turned off for the measurement and only the body's own faces kept (its "body" group: no helpers, no joints)."""
    body = max((o for o in bpy.data.objects if o.type == "MESH"), key=lambda o: len(o.data.vertices))
    masks = [m for m in body.modifiers if m.type == "MASK" and m.show_viewport]
    for m in masks:
        m.show_viewport = False
    try:
        ev = body.evaluated_get(bpy.context.evaluated_depsgraph_get())
        me = ev.to_mesh()
        group = body.vertex_groups.get("body")
        if group is not None:
            own = {v.index for v in body.data.vertices if any(g.group == group.index and g.weight > 0.5 for g in v.groups)}
        else:  # no "body" group: everything but the helper geometry and the joint markers
            extra = {g.index for g in body.vertex_groups if g.name.lower().startswith(("helper", "joint"))}
            own = {v.index for v in body.data.vertices if not any(g.group in extra and g.weight > 0.5 for g in v.groups)}
        polys = [tuple(p.vertices) for p in me.polygons if all(i in own for i in p.vertices)]
        print("BODY TREE", f"{len(polys)} of {len(me.polygons)} faces", "by 'body' group" if group else "without helpers")
        to_suit = suit.matrix_world.inverted() @ body.matrix_world
        tree = BVHTree.FromPolygons([to_suit @ v.co for v in me.vertices], polys)
        ev.to_mesh_clear()
    finally:
        for m in masks:
            m.show_viewport = True
    return tree


def _round_shoulders(suit, blouse: set, cfg: dict, bones: dict) -> str:
    """The women's suit is a jacket with padded shoulders. Every blouse point over the shoulders that stands further
    off her body than `gap` is brought in to `gap` (along the body's normal at the nearest point), fully over the top
    of the shoulder and fading out `fade` below the shoulder joint, so the sleeve heads round over her own shoulders."""
    tree = _body_tree(suit)
    joint = (bones["upperarm_l"].z + bones["upperarm_r"].z) / 2
    low = joint - cfg["fade"]

    def width() -> float:
        return 2 * max(abs(v.co.x) for v in blouse if v.co.z > joint + 0.01)

    before = width()
    moved = 0
    for v in blouse:
        if v.co.z <= low or abs(v.co.x) < cfg.get("from_x", 0.07):
            continue
        loc, normal, _, _ = tree.find_nearest(v.co)
        if loc is None:
            continue
        off = (v.co - loc).dot(normal)
        if off <= cfg["gap"]:
            continue
        t = min(1.0, (v.co.z - low) / cfg["fade"])
        w = t * t * (3 - 2 * t)
        v.co = v.co + (loc + normal * cfg["gap"] - v.co) * w
        moved += 1
    return f"SHOULDERS width {before:.3f} -> {width():.3f} m, {moved} points brought in"


def _bring_in(suit, verts, gap: float, weight, cy: float) -> int:
    """Each of `verts` standing further off her body than `gap` moves in towards `gap`, by `weight(v)` from 0 (stays)
    to 1 (all the way). "Off her body" is measured in towards her vertical axis (x = 0, y = `cy`), level: the nearest
    skin would do as well on the torso, but beside the hips the nearest skin is the hanging forearm of the rest pose."""
    tree = _body_tree(suit)
    moved = 0
    for v in verts:
        w = weight(v)
        if w <= 0:
            continue
        inward = Vector((-v.co.x, cy - v.co.y, 0))
        if inward.length < 1e-4:
            continue
        inward.normalize()
        loc, _, _, dist = tree.ray_cast(v.co, inward)
        # A point already inside the skin would find the far side first: such a point is left alone.
        if loc is None or dist <= gap or dist > 0.12:
            continue
        v.co = v.co + inward * (dist - gap) * w
        moved += 1
    return moved


def _fit_bodice(suit, blouse: set, band_z: float, cfg: dict, deform, cy: float) -> str:
    """Below the natural waist the women's suit jacket flares over the hips; a dress bodice ends at the waist. Torso
    points below `band_z` come in to `gap` off the body (so they lie under the skirt and the waistband), fading out over
    `fade` above it. The sleeves are left alone: in the rest pose the forearms hang beside the hips, and pulled in they
    were stretched onto them."""
    arm = {g.index for g in suit.vertex_groups if g.name.split("_")[0] in ("upperarm", "lowerarm", "hand", "clavicle")
           or g.name.split("_")[0] in FINGERS}

    def weight(v) -> float:
        if abs(v.co.x) > cfg.get("torso_half", 0.2) or sum(w for gi, w in v[deform].items() if gi in arm) > 0.2:
            return 0.0
        t = min(1.0, max(0.0, (band_z + cfg["fade"] - v.co.z) / cfg["fade"]))
        return t * t * (3 - 2 * t)
    moved = _bring_in(suit, blouse, cfg["gap"], weight, cy)
    return f"BODICE {moved} points brought in below {band_z:.3f} m"


# --- The necklace ------------------------------------------------------------------------------------------------

def _necklace(bm, blouse: set, cfg: dict, slot: int, deform, uv_layer) -> str:
    """A long rope of pearls hanging on the front of the bodice: from either side of the neck (`spread` out from the
    centre, just under the collar) down to `drop` below it in a U. Each bead is a small ball laid on the cloth (a ray
    from the front, the bead's radius plus `offset` off it), skinned like the cloth under it."""
    blouse_faces = [f for f in bm.faces if all(v in blouse for v in f.verts)]
    tree, faces = _surface(blouse_faces)
    top = max(v.co.z for v in blouse) - cfg.get("below_collar", 0.035)
    n, r = cfg["pearls"], cfg["radius"]
    made = 0
    for k in range(n):
        s = -1 + 2 * k / (n - 1)
        x = cfg["spread"] * s * (1.25 - 0.25 * s * s)
        z = top - cfg["drop"] * (1 - s * s)
        loc, normal, i, _ = tree.ray_cast(Vector((x, -1.0, z)), Vector((0, 1, 0)))
        if loc is None:
            continue
        if normal.y > 0:
            normal = -normal
        face = faces[i]
        share = poly_3d_calc([u.co for u in face.verts], loc)
        weights = {}
        for u, w in zip(face.verts, share):
            for gi, gw in u[deform].items():
                weights[gi] = weights.get(gi, 0.0) + w * gw
        total = sum(weights.values()) or 1.0
        centre = loc + normal * (r + cfg["offset"])
        ring = []
        for a in range(1, 4):  # a small ball: 3 rings of 6, and the two poles
            theta = math.pi * a / 4
            ring.append([centre + Vector((r * math.sin(theta) * math.cos(b), r * math.sin(theta) * math.sin(b) * 0.9, r * math.cos(theta)))
                         .freeze() for b in [2 * math.pi * j / 6 for j in range(6)]])
        poles = [centre + Vector((0, 0, r)), centre - Vector((0, 0, r))]
        verts = []
        for co in [poles[0], *[c for row in ring for c in row], poles[1]]:
            v = bm.verts.new(co)
            v[deform].clear()
            for gi, w in weights.items():
                if w > 1e-4:
                    v[deform][gi] = w / total
            verts.append(v)
        top_v, rows, bottom_v = verts[0], [verts[1 + 6 * a: 7 + 6 * a] for a in range(3)], verts[-1]
        for j in range(6):
            j1 = (j + 1) % 6
            made += _face(bm, [top_v, rows[0][j], rows[0][j1]], slot, uv_layer, [(0.5, 0.5)] * 3, outward=rows[0][j].co - centre)
            for a in range(2):
                made += _face(bm, [rows[a][j], rows[a + 1][j], rows[a + 1][j1], rows[a][j1]], slot, uv_layer, [(0.5, 0.5)] * 4,
                              outward=rows[a][j].co - centre)
            made += _face(bm, [rows[2][j], bottom_v, rows[2][j1]], slot, uv_layer, [(0.5, 0.5)] * 3, outward=rows[2][j].co - centre)
    return f"NECKLACE {n} pearls, {made} faces"


# --- The hair ----------------------------------------------------------------------------------------------------

def _gather_hair(hair, cfg: dict) -> str:
    """The style's tail is every piece of the hair that does not reach the forehead (the scalp piece does): taken off.
    The bun is a low dome of hair on the back of the head, `z` below the hair's top, standing out `radius[1]` and sunk
    `embed` into the hair there; mapped into a fully opaque patch of the hair's own texture (`uv`), on the head bone."""
    bm = bmesh.new()
    bm.from_mesh(hair.data)
    deform = bm.verts.layers.deform.verify()
    keys = list(bm.verts.layers.shape.values())  # the face shapes the hair keeps: the bun holds still in every one
    uv_layer = bm.loops.layers.uv.active
    if "head" not in hair.vertex_groups:
        hair.vertex_groups.new(name="head")
    head = hair.vertex_groups["head"].index
    bm.verts.ensure_lookup_table()
    label, pieces = {}, []
    for vert in bm.verts:
        if vert in label:
            continue
        piece, stack = [], [vert]
        while stack:
            v = stack.pop()
            if v in label:
                continue
            label[v] = len(pieces)
            piece.append(v)
            stack.extend(e.other_vert(v) for e in v.link_edges if e.other_vert(v) not in label)
        pieces.append(piece)
    keep = [p for p in pieces if min(v.co.y for v in p) < 0]
    drop = [v for p in pieces if not any(p is k for k in keep) for v in p]
    bmesh.ops.delete(bm, geom=drop, context="VERTS")
    scalp = [v for p in keep for v in p]
    slot = next((f.material_index for f in bm.faces), 0)
    top = max(v.co.z for v in scalp)
    bun = cfg["bun"]
    z = top + bun["z"]
    near = [v.co.y for v in scalp if abs(v.co.x) < 0.03 and abs(v.co.z - z) < 0.015]
    back = max(near) if near else max(v.co.y for v in scalp)
    rx, ry, rz = bun["radius"]
    centre = Vector((0.0, back + ry - bun["embed"], z))
    u0, v0, u1, v1 = bun["uv"]
    rings, segments = 8, 20
    reach = math.radians(bun.get("reach", 115))  # from the back pole forwards; the rest is inside the hair
    grid = []
    for r in range(rings + 1):
        theta = reach * r / rings
        row = []
        for k in range(segments):
            phi = 2 * math.pi * k / segments
            coil = 1 + bun.get("coil", 0.05) * math.sin(3 * phi + 6 * theta)  # wound, not smooth
            p = Vector((rx * math.sin(theta) * math.cos(phi) * coil, ry * math.cos(theta),
                        rz * math.sin(theta) * math.sin(phi) * coil))
            v = _vert(bm, centre + p, deform, head)
            for key in keys:
                v[key] = v.co.copy()
            row.append(v)
        grid.append(row)
    made = 0
    for r in range(rings):
        for k in range(segments):
            k1 = (k + 1) % segments
            quad = [grid[r][k], grid[r][k1], grid[r + 1][k1], grid[r + 1][k]]
            uvs = [(u0 + (u1 - u0) * kk / segments, v0 + (v1 - v0) * rr / rings)
                   for kk, rr in ((k, r), (k + 1, r), (k + 1, r + 1), (k, r + 1))]
            mid = sum((q.co for q in quad), Vector()) / 4
            made += _face(bm, quad, slot, uv_layer, uvs, outward=mid - centre)
    bm.normal_update()
    bm.to_mesh(hair.data)
    hair.data.update()
    return f"HAIR tail pieces dropped {len(pieces) - len(keep)} ({len(drop)} points), bun faces {made} at z {z:.3f}"


# --- The cap -----------------------------------------------------------------------------------------------------

def _cap(bm, hair, cfg: dict, cap_slot: int, lace_slot: int, deform, head: int, uv_layer) -> int:
    """A soft crown on the top of the head, tilted back, and a pleated frill standing round its front edge."""
    co = np.array([hair.matrix_world @ v.co for v in hair.data.vertices])
    top = co[:, 2].max()
    crown = co[co[:, 2] > top - 0.03]
    radius = cfg["radius"]
    span = math.radians(cfg["dome"])
    sphere = radius / math.sin(span)  # the dome's own sphere: its rim at `radius`
    apex = sphere * (1 - math.cos(span))
    # The rim sits round the crown, the dome's top `lift` above the hair; tilted back (the front edge raised).
    centre = Vector((0.0, float(crown[:, 1].mean()) + cfg["back"], top + cfg["lift"] - apex))
    tilt = Matrix.Rotation(-math.radians(cfg["tilt"]), 4, "X")

    def place(p: Vector) -> Vector:
        return centre + (tilt @ p)

    made = 0
    rings, segments = 5, 32
    grid = []
    for r in range(rings + 1):
        theta = span * r / rings
        row = []
        for s in range(segments):
            phi = 2 * math.pi * s / segments
            p = Vector((sphere * math.sin(theta) * math.cos(phi), sphere * math.sin(theta) * math.sin(phi),
                        sphere * (math.cos(theta) - math.cos(span))))
            row.append(_vert(bm, place(p), deform, head))
        grid.append(row)
    for r in range(rings):
        for s in range(segments):
            quad = [grid[r][s], grid[r][(s + 1) % segments], grid[r + 1][(s + 1) % segments], grid[r + 1][s]]
            made += _face(bm, quad, cap_slot, uv_layer, [(0.5, 0.5)] * 4, outward=Vector((0, 0, 1)))
    # The frill: round the rim, standing up and out, pleated (every other column pushed out a little).
    rim = grid[-1]
    pleats, rise = cfg["pleat"], cfg["frill"]
    outer = []
    for s, v in enumerate(rim):
        out = (v.co - centre)
        out.z = 0
        out = out.normalized() if out.length > 1e-6 else Vector((1, 0, 0))
        up = tilt @ Vector((0, 0, 1))
        push = pleats if s % 2 else -pleats * 0.3
        outer.append(_vert(bm, v.co + up * rise + out * (rise * 0.45 + push), deform, head))
    for s in range(segments):
        a, b = rim[s], rim[(s + 1) % segments]
        c, d = outer[(s + 1) % segments], outer[s]
        u0, u1 = s / segments * cfg["lace_repeat"], (s + 1) / segments * cfg["lace_repeat"]
        made += _face(bm, [a, b, c, d], lace_slot, uv_layer, [(u0, 0.0), (u1, 0.0), (u1, 1.0), (u0, 1.0)], two_sided=True)
    return made


def _vert(bm, co: Vector, deform, group: int):
    v = bm.verts.new(co)
    v[deform].clear()
    v[deform][group] = 1.0
    return v


def _face(bm, verts: list, slot: int, uv_layer, uvs: list, outward: Vector | None = None, two_sided: bool = False) -> int:
    try:
        face = bm.faces.new(verts)
    except ValueError:
        return 0
    face.material_index = slot
    face.smooth = True
    for loop, uv in zip(face.loops, uvs):
        loop[uv_layer].uv = uv
    if outward is not None:
        face.normal_update()
        if face.normal.dot(outward) < 0:
            face.normal_flip()
    made = 1
    if two_sided:  # the frill is seen from both sides: a second face, turned the other way
        try:
            back = bm.faces.new(list(reversed(verts)))
            back.material_index = slot
            back.smooth = True
            for loop, uv in zip(back.loops, list(reversed(uvs))):
                loop[uv_layer].uv = uv
            made += 1
        except ValueError:
            pass
    return made


# --- Materials ---------------------------------------------------------------------------------------------------

def _material(name: str, spec: dict) -> bpy.types.Material:
    material = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    material.use_nodes = True
    bsdf = material.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*spec["colour"], 1)
    bsdf.inputs["Roughness"].default_value = spec["roughness"]
    bsdf.inputs["Metallic"].default_value = spec["metallic"]
    return material


def _lace_material(name: str, spec: dict) -> bpy.types.Material:
    """White lace for the cap's frill: scalloped along its edge and pierced with small holes (an alpha cut-out)."""
    w, h = 256, 64
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    v = y / (h - 1)  # 0 at the rim of the crown, 1 at the frill's outer edge
    scallop = 0.86 + 0.12 * np.abs(np.sin(np.pi * x / 32))
    cloth = v < scallop
    holes = ((x % 16 - 8) ** 2 + ((y % 16) - 8) ** 2) < 9
    holes &= (v > 0.35) & (v < scallop - 0.08)
    alpha = (cloth & ~holes).astype(np.float32)
    px = np.zeros((h, w, 4), dtype=np.float32)
    px[..., :3] = np.array(COTTON["colour"], dtype=np.float32) * (0.95 + 0.05 * np.sin(x * 0.7)[..., None])
    px[..., 3] = alpha
    image = bpy.data.images.new(name, w, h, alpha=True)
    image.pixels.foreach_set(px.ravel())
    out = Path(__file__).resolve().parents[2] / "var" / "art" / spec["id"] / "textures"
    out.mkdir(parents=True, exist_ok=True)
    image.filepath_raw = str(out / f"{name}.png")
    image.file_format = "PNG"
    image.save()
    material = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    material.use_nodes = True
    nodes, links = material.node_tree.nodes, material.node_tree.links
    bsdf = nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = COTTON["roughness"]
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = image
    links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    cut = nodes.new("ShaderNodeMath")
    cut.operation = "ROUND"  # the glTF exporter writes alphaMode MASK, cutoff 0.5 (as the hair cards)
    links.new(tex.outputs["Alpha"], cut.inputs[0])
    links.new(cut.outputs[0], bsdf.inputs["Alpha"])
    return material


def _slot(obj, material) -> int:
    for i, slot in enumerate(obj.material_slots):
        if slot.material == material:
            return i
    obj.data.materials.append(material)
    return len(obj.data.materials) - 1
