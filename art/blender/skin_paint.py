"""Paints into a character's skin texture what alpha-tested cards draw badly at conversation distance.

1. The eyebrows: the brow cards (thin strips with a cut-out texture) broke up into black scratches in the browser, so
   their texture is transferred onto the skin under them and the cards are dropped.
2. A soft shadow of hair on the scalp under the hair cards, so the hairline fades into something instead of ending
   in a hard ragged cut across the forehead.
3. A calmer eye-socket area: the skin texture is orange round the eyes, which firelight turned into patches.

Each skin texel is placed on the body (rest pose) by rasterising the head's triangles in texture space; a card's
colour and coverage at that texel are read from the card's own texture at its nearest point. The skin texture is
first raised to `size` (2048) so the painted brows have finer edges than the 1024 source. Settings: `skin_paint` in
the character spec. Run from build_character.py once the shapes are final and before the clips are made.
"""

from __future__ import annotations

from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.geometry import barycentric_transform


def paint(spec: dict, basemesh, out_dir: Path) -> None:
    cfg = spec.get("skin_paint")
    if not cfg:
        return
    image = _colour_image(basemesh)
    size = int(cfg.get("size", image.size[0]))
    work = image.copy()
    work.scale(size, size)
    px = np.empty(size * size * 4, dtype=np.float32)
    work.pixels.foreach_get(px)
    px = px.reshape(size, size, 4)
    bpy.data.images.remove(work)

    cards = {kind: [o for o in bpy.data.objects if o.type == "MESH" and any(k in o.name.lower() for k in keys)]
             for kind, keys in (("brows", ("eyebrow",)), ("hair", cfg.get("hair", ["short", "hair"])),
                                ("eyes", ("low-poly", "high-poly")))}
    lowest = min(_bounds(o)[0][2] for kind in cards.values() for o in kind) - 0.04
    pos = _texel_positions(basemesh, size, lowest)
    valid = ~np.isnan(pos[..., 0])
    texel = _texel_size(pos, valid)
    rgb = px[..., :3]
    report = {"size": size, "texels on the head": int(valid.sum()), "texel mm": round(texel * 1000, 2)}

    if cfg.get("socket_desaturate") and cards["eyes"]:
        weight = np.zeros((size, size), dtype=np.float32)
        for centre in _eye_centres(cards["eyes"]):
            d = np.linalg.norm(np.nan_to_num(pos, nan=9.0) - centre, axis=-1)
            inner, outer = cfg.get("socket_radius", [0.02, 0.038])
            weight = np.maximum(weight, np.clip((outer - d) / (outer - inner), 0, 1))
        luma = rgb @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
        amount = (weight * float(cfg["socket_desaturate"]))[..., None]
        rgb[:] = rgb + (luma[..., None] - rgb) * amount
        report["socket texels"] = int((weight > 0).sum())

    if cfg.get("hair_shadow"):
        hair = cfg["hair_shadow"]
        cover = np.zeros((size, size), dtype=np.float32)
        for obj in cards["hair"]:
            alpha, _, near = _card_sample(obj, pos, valid, reach=hair.get("reach", 0.012))
            cover = np.maximum(cover, alpha * near)
        cover = _blur(cover, valid, hair.get("blur", 0.004) / texel)
        colour = np.array(hair["colour"], dtype=np.float32)
        amount = (np.clip(cover * hair.get("strength", 0.8), 0, 1))[..., None]
        rgb[:] = rgb + (colour - rgb) * amount
        report["hair shadow texels"] = int((cover > 0.05).sum())

    if cfg.get("brows") and cards["brows"]:
        brows = cfg["brows"]
        cover = np.zeros((size, size), dtype=np.float32)
        tone = np.zeros((size, size), dtype=np.float32)
        for obj in cards["brows"]:
            # The brow texture is thin strands (a mean alpha of 0.07 over the brow), finer than a skin texel: paint
            # their density (the alpha blurred over a few texels and normalised), with a little of the strands on top.
            alpha, colour, near = _card_sample(obj, pos, valid, reach=brows.get("reach", 0.008),
                                               density=brows.get("density_blur", 5.0),
                                               core_range=tuple(brows.get("core", [0.18, 0.6])))
            a = np.clip(alpha * brows.get("gain", 1.0), 0, 1) * near
            take = a > cover
            cover = np.where(take, a, cover)
            tone = np.where(take, colour @ np.array([0.299, 0.587, 0.114], dtype=np.float32), tone)
        cover = _blur(cover, valid, brows.get("blur", 0.0006) / texel)
        # The card texture's own light and dark strands give the painted hairs some grain.
        grain = 0.8 + 0.4 * np.clip(tone / max(float(tone[cover > 0.2].mean()) if (cover > 0.2).any() else 1.0, 1e-3), 0, 1.5)
        # Darker and denser towards the nose (the inner third of each brow), as brows grow.
        inner = np.clip((brows.get("inner", [0.05, 0.02])[0] - np.abs(np.nan_to_num(pos[..., 0], nan=1.0)))
                        / (brows.get("inner", [0.05, 0.02])[0] - brows.get("inner", [0.05, 0.02])[1]), 0, 1)
        colour = np.array(brows["colour"], dtype=np.float32)[None, None, :] * grain[..., None] * (1 - 0.3 * inner)[..., None]
        amount = np.clip(cover * brows.get("strength", 0.85) * (1 + 0.25 * inner), 0, 1)[..., None]
        rgb[:] = rgb + (np.clip(colour, 0, 1) - rgb) * amount
        report["brow texels"] = int((cover > 0.1).sum())
        for obj in cards["brows"]:  # painted now; the cards are not shipped
            bpy.data.objects.remove(obj, do_unlink=True)

    if cfg.get("lashes"):
        lashes = cfg["lashes"]
        cards_l = [o for o in bpy.data.objects if o.type == "MESH" and "eyelash" in o.name.lower()]
        cover = np.zeros((size, size), dtype=np.float32)
        for obj in cards_l:
            # Only the roots lie on the lid; what is painted is the dense line where the lashes grow from.
            alpha, _, near = _card_sample(obj, pos, valid, reach=lashes.get("reach", 0.004),
                                          density=lashes.get("density_blur", 2.0), core_range=(0.05, 0.4))
            cover = np.maximum(cover, np.clip(alpha * lashes.get("gain", 1.5), 0, 1) * near)
        # Only along the lid margin: the upper lashes curve up towards the brow bone, and their tips lie close enough
        # to that skin to paint streaks there.
        margin = np.full((size, size), 9.0, dtype=np.float32)
        upper = np.zeros((size, size), dtype=bool)
        for centre in _eye_centres(cards["eyes"]):
            d = np.linalg.norm(np.nan_to_num(pos, nan=9.0) - centre, axis=-1)
            upper |= (d < margin) & (np.nan_to_num(pos[..., 2], nan=-9.0) > centre[2] - 0.001)
            margin = np.minimum(margin, d)
        # The upper lash line only: painted lower lashes read as eyeliner.
        cover = cover * (margin < lashes.get("eye_distance", 0.017)) * upper
        cover = _blur(cover, valid, lashes.get("blur", 0.0004) / texel)
        colour = np.array(lashes["colour"], dtype=np.float32)
        amount = np.clip(cover * lashes.get("strength", 0.8), 0, 1)[..., None]
        rgb[:] = rgb + (colour - rgb) * amount
        report["lash texels"] = int((cover > 0.1).sum())
        for obj in cards_l:
            bpy.data.objects.remove(obj, do_unlink=True)

    if cfg.get("hair_fade") and cards["hair"]:
        for obj in cards["hair"]:
            report["hair faded vertices"] = _fade_hairline(obj, cfg["hair_fade"])

    if cfg.get("stockings"):
        # Black stockings: the legs below the given height (the dress hides everything above it), fading in over 1 cm.
        legs = cfg["stockings"]
        low = _texel_positions(basemesh, size, -1.0, highest=legs["top"])
        ok = ~np.isnan(low[..., 0])
        amount = np.zeros((size, size), dtype=np.float32)
        amount[ok] = np.clip((legs["top"] - low[ok][:, 2]) / 0.01, 0, 1)
        colour = np.array(legs["colour"], dtype=np.float32)
        luma = rgb @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
        knit = colour[None, None, :] * (0.85 + 0.3 * np.clip(luma / max(float(luma.mean()), 1e-4), 0, 2))[..., None]
        rgb[:] = rgb + (knit - rgb) * amount[..., None]
        report["stocking texels"] = int((amount > 0.5).sum())

    px[..., :3] = np.clip(rgb, 0, 1)
    painted = bpy.data.images.new(f"{Path(image.name).stem}_painted", size, size, alpha=True)
    painted.pixels.foreach_set(px.ravel())
    out_dir.mkdir(parents=True, exist_ok=True)
    painted.filepath_raw = str(out_dir / f"{painted.name}.png")
    painted.file_format = "PNG"
    painted.save()
    for slot in basemesh.material_slots:
        for node in slot.material.node_tree.nodes if slot.material and slot.material.use_nodes else []:
            if node.type == "TEX_IMAGE" and node.image == image:
                node.image = painted
    print("SKIN PAINT", report)


# --- Helpers ----------------------------------------------------------------------------------------------------

def _fade_hairline(obj, cfg: dict) -> int:
    """The hair cards' texture is opaque up to their edge, so the front of the hair ended in a hard ragged cut across
    the forehead. A vertex alpha (COLOR_0, read by the game as vertex alpha) fades the front of the hair over its
    last `fade` metres above the lowest hair at that point across the forehead; the painted scalp shadow is under it."""
    me = obj.data
    mw = obj.matrix_world
    co = np.array([tuple(mw @ v.co) for v in me.vertices], dtype=np.float64)
    centre_y = (co[:, 1].min() + co[:, 1].max()) / 2
    front = co[:, 1] < centre_y - cfg.get("front", 0.03)  # he faces -Y
    band = cfg.get("band", 0.015)
    columns = np.round(co[:, 0] / band).astype(int)
    alpha = np.ones(len(co), dtype=np.float32)
    for c in np.unique(columns[front]):
        at = front & (np.abs(columns - c) <= 1)
        lowest = co[at, 2].min()
        here = front & (columns == c)
        t = np.clip((co[here, 2] - lowest) / cfg.get("fade", 0.012), 0, 1)
        alpha[here] = np.minimum(alpha[here], t * t * (3 - 2 * t))
    attribute = me.color_attributes.get("hair_fade") or me.color_attributes.new("hair_fade", "FLOAT_COLOR", "POINT")
    colours = np.ones((len(co), 4), dtype=np.float32)
    colours[:, 3] = alpha
    attribute.data.foreach_set("color", colours.ravel())
    me.color_attributes.active_color = attribute
    me.color_attributes.render_color_index = me.color_attributes.find("hair_fade")
    return int((alpha < 0.99).sum())


def _colour_image(obj) -> bpy.types.Image:
    for slot in obj.material_slots:
        material = slot.material
        if not material or not material.use_nodes:
            continue
        bsdf = next((n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        link = next(iter(bsdf.inputs["Base Color"].links), None) if bsdf else None
        if link and link.from_node.type == "TEX_IMAGE":
            return link.from_node.image
    raise RuntimeError(f"{obj.name}: no colour texture to paint into")


def _mesh_arrays(obj):
    """World-space vertices, loop triangles (vertex indices) and their UVs, from the evaluated mesh (rest pose)."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(depsgraph)
    me = evaluated.to_mesh()
    me.calc_loop_triangles()
    verts = np.empty(len(me.vertices) * 3, dtype=np.float64)
    me.vertices.foreach_get("co", verts)
    verts = verts.reshape(-1, 3)
    mw = np.array(evaluated.matrix_world, dtype=np.float64)
    verts = verts @ mw[:3, :3].T + mw[:3, 3]
    tris = np.empty(len(me.loop_triangles) * 3, dtype=np.int32)
    me.loop_triangles.foreach_get("vertices", tris)
    loops = np.empty(len(me.loop_triangles) * 3, dtype=np.int32)
    me.loop_triangles.foreach_get("loops", loops)
    uv = np.empty(len(me.loops) * 2, dtype=np.float32)
    me.uv_layers.active.data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2)[loops].reshape(-1, 3, 2)
    evaluated.to_mesh_clear()
    return verts, tris.reshape(-1, 3), uv


def _bounds(obj):
    verts = _mesh_arrays(obj)[0]
    return verts.min(axis=0), verts.max(axis=0)


def _texel_positions(obj, size: int, lowest: float, highest: float = 99.0) -> np.ndarray:
    """Where each texel of the skin lies on the body, for the triangles between `lowest` and `highest` (the head and
    neck, or the legs); NaN elsewhere."""
    verts, tris, uvs = _mesh_arrays(obj)
    pos = np.full((size, size, 3), np.nan, dtype=np.float32)
    for tri, uv in zip(tris, uvs):
        co = verts[tri]
        if co[:, 2].min() < lowest or co[:, 2].max() > highest:
            continue
        p = uv * size - 0.5
        x0, y0 = np.maximum(np.floor(p.min(axis=0)).astype(int), 0)
        x1, y1 = np.minimum(np.ceil(p.max(axis=0)).astype(int), size - 1)
        if x1 < x0 or y1 < y0:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1 + 1), np.arange(y0, y1 + 1))
        (ax, ay), (bx, by), (cx, cy) = p
        det = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
        if abs(det) < 1e-12:
            continue
        w0 = ((by - cy) * (gx - cx) + (cx - bx) * (gy - cy)) / det
        w1 = ((cy - ay) * (gx - cx) + (ax - cx) * (gy - cy)) / det
        w2 = 1 - w0 - w1
        inside = (w0 >= -0.02) & (w1 >= -0.02) & (w2 >= -0.02)
        if inside.any():
            w = np.stack([w0[inside], w1[inside], w2[inside]], axis=1)
            pos[gy[inside], gx[inside]] = w @ co
    return pos


def _texel_size(pos: np.ndarray, valid: np.ndarray) -> float:
    step = np.linalg.norm(pos[:, 1:] - pos[:, :-1], axis=-1)
    ok = valid[:, 1:] & valid[:, :-1]
    return float(np.median(step[ok])) if ok.any() else 0.001


def _card_sample(obj, pos: np.ndarray, valid: np.ndarray, reach: float, density: float = 0.0,
                 core_range: tuple = (0.18, 0.6)):
    """For each skin texel near the card: the card texture's alpha and colour at the card's nearest point, and a
    weight that fades from 1 at half `reach` to 0 at `reach` (cards hover a few millimetres above the skin). With
    `density` (texture pixels), the alpha is first turned into a smooth strand density: blurred by that much and
    scaled so the dense part of the card reads 1, mixed one part in four with the strands themselves."""
    verts, tris, uvs = _mesh_arrays(obj)
    tree = BVHTree.FromPolygons([Vector(v) for v in verts], [tuple(t) for t in tris])
    texture = _texture_pixels(obj)
    if density > 0:
        texture = texture.copy()
        strands = texture[..., 3].copy()
        smooth = _blur(strands, np.ones(strands.shape, dtype=bool), density)
        top = float(np.percentile(smooth[smooth > 0.01], 95)) if (smooth > 0.01).any() else 1.0
        level = np.clip(smooth / max(top, 1e-3), 0, 1)
        low, high = core_range
        core = np.clip((level - low) / (high - low), 0, 1)
        core = core * core * (3 - 2 * core)  # smoothstep: the thin fringe of stray strands (a grey haze) drops out
        texture[..., 3] = np.clip(0.85 * core + 0.15 * strands * core, 0, 1)  # strands only inside the brow
    h, w = texture.shape[:2]
    lo, hi = verts.min(axis=0) - reach, verts.max(axis=0) + reach
    size = pos.shape[0]
    alpha = np.zeros((size, size), dtype=np.float32)
    colour = np.zeros((size, size, 3), dtype=np.float32)
    near = np.zeros((size, size), dtype=np.float32)
    inside = valid & np.all((np.nan_to_num(pos, nan=-99) >= lo) & (np.nan_to_num(pos, nan=99) <= hi), axis=-1)
    for y, x in zip(*np.nonzero(inside)):
        p = Vector(pos[y, x])
        loc, _, index, distance = tree.find_nearest(p, reach)
        if loc is None:
            continue
        a, b, c = (Vector(verts[i]) for i in tris[index])
        ua, ub, uc = (Vector((u[0], u[1], 0.0)) for u in uvs[index])
        uv = barycentric_transform(loc, a, b, c, ua, ub, uc)
        sample = _bilinear(texture, uv.x * w - 0.5, uv.y * h - 0.5)
        alpha[y, x] = sample[3]
        colour[y, x] = sample[:3]
        near[y, x] = float(np.clip((reach - distance) / (reach * 0.5), 0, 1))
    return alpha, colour, near


def _texture_pixels(obj) -> np.ndarray:
    image = _colour_image(obj)
    px = np.empty(image.size[0] * image.size[1] * 4, dtype=np.float32)
    image.pixels.foreach_get(px)
    return px.reshape(image.size[1], image.size[0], 4)


def _bilinear(texture: np.ndarray, x: float, y: float) -> np.ndarray:
    h, w = texture.shape[:2]
    x, y = x % w, y % h
    x0, y0 = int(np.floor(x)), int(np.floor(y))
    fx, fy = x - x0, y - y0
    x1, y1 = (x0 + 1) % w, (y0 + 1) % h
    top = texture[y0, x0] * (1 - fx) + texture[y0, x1] * fx
    bottom = texture[y1, x0] * (1 - fx) + texture[y1, x1] * fx
    return top * (1 - fy) + bottom * fy


def _blur(values: np.ndarray, valid: np.ndarray, sigma: float) -> np.ndarray:
    """A Gaussian blur over the texels that lie on the body only (empty texels neither give nor take)."""
    if sigma < 0.3:
        return values
    radius = int(np.ceil(3 * sigma))
    kernel = np.exp(-0.5 * (np.arange(-radius, radius + 1) / sigma) ** 2)
    kernel /= kernel.sum()
    mask = valid.astype(np.float32)

    def run(a: np.ndarray) -> np.ndarray:
        for axis in (0, 1):
            a = np.apply_along_axis(lambda row: np.convolve(row, kernel, mode="same"), axis, a)
        return a

    out = run(values * mask) / np.maximum(run(mask), 1e-6)
    return np.where(valid, out, 0).astype(np.float32)


def _eye_centres(eyes: list) -> list[np.ndarray]:
    verts = np.vstack([_mesh_arrays(o)[0] for o in eyes])
    return [verts[verts[:, 0] > 0].mean(axis=0), verts[verts[:, 0] < 0].mean(axis=0)]
