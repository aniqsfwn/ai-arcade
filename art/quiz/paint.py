"""Procedural texture painting for the Quiz Showdown cast (runs inside Blender; numpy only).

- painted_skin: turns the CC0 MakeHuman skin photo into a painted cartoon skin. The photo is shrunk and blurred
  until pores and stubble are gone; what survives is the broad colour variation (lips, cheeks, ears, eye sockets).
  That variation is measured against the photo's median skin colour and re-applied to the character's own tone,
  with the warm (red) part boosted so lips and cheeks read clearly at game distance.
- cartoon_eye: a clean eye texture in the MakeHuman eye UV layout (two eyeball discs), with a larger iris, a dark
  limbal ring, a soft lid shadow and a big pupil.
"""

from __future__ import annotations

from pathlib import Path

import bpy
import numpy as np

EYE_CENTRES = ((725, 305), (295, 725))  # pixel centres of the two irises in the 1024 MakeHuman eye texture (x, y down)


def srgb_to_linear(c: np.ndarray) -> np.ndarray:
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def load(path: Path) -> np.ndarray:
    image = bpy.data.images.load(str(path), check_existing=True)
    w, h = image.size
    px = np.empty(w * h * 4, dtype=np.float32)
    image.pixels.foreach_get(px)
    return px.reshape(h, w, 4)  # row 0 is the bottom of the picture (Blender's order)


def save(pixels: np.ndarray, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    h, w = pixels.shape[:2]
    image = bpy.data.images.new(path.stem, w, h, alpha=True)
    image.pixels.foreach_set(np.clip(pixels, 0, 1).astype(np.float32).ravel())
    image.filepath_raw = str(path)
    image.file_format = "PNG"
    image.save()
    return path


def shrink(pixels: np.ndarray, size: int) -> np.ndarray:
    h, w = pixels.shape[:2]
    f = h // size
    return pixels[: size * f, : size * f].reshape(size, f, size, f, -1).mean(axis=(1, 3))


def blur(pixels: np.ndarray, radius: int, passes: int = 3) -> np.ndarray:
    """Repeated box blur (close to a Gaussian), edge-clamped."""
    out = pixels.astype(np.float64)
    for _ in range(passes):
        for axis in (0, 1):
            pad = [(0, 0)] * out.ndim
            pad[axis] = (radius + 1, radius)
            padded = np.pad(out, pad, mode="edge")
            c = np.cumsum(padded, axis=axis)
            hi = np.take(c, range(2 * radius + 1, c.shape[axis]), axis=axis)
            lo = np.take(c, range(0, c.shape[axis] - 2 * radius - 1), axis=axis)
            out = (hi - lo) / (2 * radius + 1)
    return out


def painted_skin(photo: Path, tone_srgb, out: Path, size: int = 1024, warmth: float = 1.6) -> Path:
    src = shrink(load(photo), size)[..., :3]
    soft = blur(src, radius=size // 128)
    median = np.median(soft.reshape(-1, 3), axis=0)
    ratio = soft / np.maximum(median, 1e-3)
    luma = ratio.mean(axis=2, keepdims=True)
    chroma = ratio / np.maximum(luma, 1e-3)               # colour shift only (lips, blush)
    chroma = 1.0 + (chroma - 1.0) * warmth
    luma = 1.0 + (np.clip(luma, 0.6, 1.25) - 1.0) * 0.6   # keep only a gentle light-dark variation
    painted = np.array(tone_srgb)[None, None, :] * luma * chroma
    rgba = np.concatenate([np.clip(painted, 0, 1), np.ones((size, size, 1))], axis=2)
    return save(rgba, out)


def cartoon_eye(iris_srgb, out: Path, size: int = 1024) -> Path:
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float64)
    yy = size - 1 - yy  # row i is picture line size-1-i: Blender's bottom-up order, with y measured downwards
    rgb = np.ones((size, size, 3)) * np.array([0.93, 0.92, 0.90])
    iris = np.array(iris_srgb)
    for cx, cy in EYE_CENTRES:
        dx, dy = xx - cx, yy - cy
        r = np.hypot(dx, dy)
        # sclera: warm white, slightly darker towards the disc edge (reads as roundness)
        edge = np.clip((r - 170) / 150, 0, 1)
        rgb -= (edge ** 2)[..., None] * np.array([0.10, 0.11, 0.10])
        iris_r, pupil_r = 150.0, 64.0
        inside = r < iris_r
        t = np.clip(r / iris_r, 0, 1)
        # iris: lighter lower half and centre, darker rim, fine radial fibres
        angle = np.arctan2(dy, dx)
        fibres = 1.0 + 0.06 * np.sin(angle * 38) + 0.04 * np.sin(angle * 61 + 1.3)
        lift = 1.0 + 0.35 * np.clip(dy / iris_r, -1, 1) * (t > 0.35)
        shade = (0.55 + 0.75 * (1 - t) ** 0.6) * fibres * lift
        colour = np.clip(iris[None, None, :] * shade[..., None], 0, 1)
        ring = np.clip((t - 0.86) / 0.14, 0, 1)[..., None]
        colour = colour * (1 - ring) + np.array([0.06, 0.05, 0.05]) * ring
        pupil = np.clip((pupil_r + 2 - r) / 4, 0, 1)[..., None]
        colour = colour * (1 - pupil) + np.array([0.02, 0.02, 0.025]) * pupil
        aa = np.clip((iris_r + 1.5 - r) / 3, 0, 1)[..., None]
        rgb = np.where(inside[..., None] | (aa > 0), rgb * (1 - aa) + colour * aa, rgb)
    rgba = np.concatenate([np.clip(rgb, 0, 1), np.ones((size, size, 1))], axis=2)
    return save(rgba, out)


def uv_mask(polygons, size: int, grow: int = 0) -> np.ndarray:
    """The texture pixels (rows bottom-up, as load gives them) covered by the given UV polygons, grown outwards by
    `grow` pixels so that filtering at the island's edge does not pick up the neighbouring colour."""
    mask = np.zeros((size, size), dtype=bool)
    for poly in polygons:
        p = np.asarray(poly, dtype=np.float64) * (size - 1)
        for k in range(1, len(p) - 1):  # the polygon as a fan of triangles
            a, b, c = p[0], p[k], p[k + 1]
            x0, y0 = np.maximum(np.floor(np.minimum(np.minimum(a, b), c)).astype(int), 0)
            x1, y1 = np.minimum(np.ceil(np.maximum(np.maximum(a, b), c)).astype(int), size - 1)
            xs, ys = np.meshgrid(np.arange(x0, x1 + 1), np.arange(y0, y1 + 1))
            q = np.stack([xs.ravel() + 0.5, ys.ravel() + 0.5], axis=1)
            d = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
            if abs(d) < 1e-12:
                continue
            l1 = ((b[1] - c[1]) * (q[:, 0] - c[0]) + (c[0] - b[0]) * (q[:, 1] - c[1])) / d
            l2 = ((c[1] - a[1]) * (q[:, 0] - c[0]) + (a[0] - c[0]) * (q[:, 1] - c[1])) / d
            inside = (l1 >= -0.02) & (l2 >= -0.02) & (1 - l1 - l2 >= -0.02)
            mask[ys.ravel()[inside], xs.ravel()[inside]] = True
    if grow:
        mask = blur(mask.astype(np.float64), grow, 1) > 1e-3
    return mask


def detail(photo: Path, out: Path, size: int = 1024, contrast: float = 0.55, patches=(), regions=()) -> Path:
    """Greyscale fabric detail (seams, folds, stitching) around 0.9, to be multiplied by a flat part colour.
    patches: [[x, y, half_w, half_h, dx, dy], ...] in the source picture's pixels (x right, y down): each box is
    replaced by plain fabric copied from (x + dx, y + dy), which removes printed logos and labels.
    regions: [{"mask": (size, size) bool, "rgb": sRGB, "tie": sRGB or None}, ...]: inside each mask the texture
    itself carries the colour (its faces are painted white), so colour edges are as clean as the texture, not
    stepped along the triangles. "tie" also paints the necktie drawn in the source picture (its blue-striped
    pixels, stripes closed up into one plain blade with its knot) in that colour."""
    src = load(photo)
    h0 = src.shape[0]
    if src.shape[0] > size:
        src = shrink(src, size)
    scale = src.shape[0] / h0
    luma = (src[..., :3] @ np.array([0.299, 0.587, 0.114]))
    h = luma.shape[0]
    for x, y, hw, hh, dx, dy in patches:
        x, y, hw, hh, dx, dy = (int(round(v * scale)) for v in (x, y, hw, hh, dx, dy))
        rows = slice(h - 1 - (y + hh), h - 1 - (y - hh))
        src_rows = slice(h - 1 - (y + dy + hh), h - 1 - (y + dy - hh))
        luma[rows, x - hw:x + hw] = luma[src_rows, x + dx - hw:x + dx + hw]
    soft = blur(luma, radius=1, passes=1)
    level = 0.9 + (soft - np.median(soft)) * contrast
    rgba = np.stack([level, level, level, src[..., 3]], axis=2)
    for region in regions:
        mask = region["mask"]
        rgba[mask, :3] = (np.clip(level[mask] + 0.06, 0, 1))[:, None] * np.array(region["rgb"])
        if region.get("tie") is not None:
            r, g, b = src[..., 0], src[..., 1], src[..., 2]
            blue = (b > r + 18 / 255) & (b > g + 12 / 255)
            closed = blur(blur(blue.astype(np.float64), 5, 1) > 0.01, 5, 1) > 0.99
            tie = closed & mask
            plain = blur(level, 3, 2)  # the stripes' light and dark smoothed away; the folds stay
            rgba[tie, :3] = (np.clip(plain[tie] + 0.08, 0, 1))[:, None] * np.array(region["tie"])
    return save(np.clip(rgba, 0, 1), out)
