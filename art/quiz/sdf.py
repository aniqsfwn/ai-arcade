"""Signed distance fields and a surface-nets mesher (numpy only, no Blender needed).

The Quiz Showdown heads and hair are sculpted as smooth blends of simple volumes (ellipsoids, capsules, boxes),
the way a sculptor blocks out a stylized head, then turned into a mesh here and decimated in Blender. Distances are
in metres; negative is inside.
"""

from __future__ import annotations

import numpy as np


def length(v: np.ndarray) -> np.ndarray:
    return np.sqrt((v * v).sum(axis=-1))


def ellipsoid(p: np.ndarray, centre, radii) -> np.ndarray:
    """Close approximation of the distance to an ellipsoid (exact on the surface, smooth everywhere)."""
    r = np.asarray(radii, dtype=p.dtype)
    q = (p - np.asarray(centre, dtype=p.dtype)) / r
    k0 = length(q)
    k1 = length(q / r)
    return k0 * (k0 - 1.0) / np.maximum(k1, 1e-9)


def sphere(p: np.ndarray, centre, radius: float) -> np.ndarray:
    return length(p - np.asarray(centre, dtype=p.dtype)) - radius


def capsule(p: np.ndarray, a, b, radius) -> np.ndarray:
    """Round cone between a and b; radius is one value or (radius at a, radius at b)."""
    a = np.asarray(a, dtype=p.dtype)
    b = np.asarray(b, dtype=p.dtype)
    ra, rb = (radius, radius) if np.isscalar(radius) else radius
    pa, ba = p - a, b - a
    h = np.clip((pa @ ba) / float(ba @ ba), 0.0, 1.0)
    return length(pa - h[:, None] * ba) - (ra + (rb - ra) * h)


def round_box(p: np.ndarray, half, rounding: float) -> np.ndarray:
    q = np.abs(p) - (np.asarray(half, dtype=p.dtype) - rounding)
    outside = length(np.maximum(q, 0.0))
    inside = np.minimum(q.max(axis=1), 0.0)
    return outside + inside - rounding


def plane(p: np.ndarray, point, normal) -> np.ndarray:
    """Signed distance to a plane; positive on the side the normal points to (outside)."""
    n = np.asarray(normal, dtype=np.float64)
    n = (n / np.linalg.norm(n)).astype(p.dtype)
    return (p - np.asarray(point, dtype=p.dtype)) @ n


def polytope(p: np.ndarray, planes, k: float) -> np.ndarray:
    """A convex block cut by planes [(point, normal), ...], its edges rounded by k: the planar stage of a head."""
    d = plane(p, *planes[0])
    for point, normal in planes[1:]:
        d = smax(d, plane(p, point, normal), k)
    return d


def smin(a: np.ndarray, b: np.ndarray, k: float) -> np.ndarray:
    """Smooth union (polynomial): the blend reaches k metres into both shapes."""
    if k <= 0:
        return np.minimum(a, b)
    h = np.clip(0.5 + 0.5 * (b - a) / k, 0.0, 1.0)
    return b + (a - b) * h - k * h * (1.0 - h)


def smax(a: np.ndarray, b: np.ndarray, k: float) -> np.ndarray:
    return -smin(-a, -b, k)


def rotation(yaw: float = 0.0, pitch: float = 0.0, roll: float = 0.0) -> np.ndarray:
    """Rotation matrix (degrees): yaw about z, then pitch about x, then roll about y. Columns are the local axes."""
    y, p, r = np.radians([yaw, pitch, roll])
    rz = np.array([[np.cos(y), -np.sin(y), 0], [np.sin(y), np.cos(y), 0], [0, 0, 1]])
    rx = np.array([[1, 0, 0], [0, np.cos(p), -np.sin(p)], [0, np.sin(p), np.cos(p)]])
    ry = np.array([[np.cos(r), 0, np.sin(r)], [0, 1, 0], [-np.sin(r), 0, np.cos(r)]])
    return rz @ rx @ ry


class Field:
    """A distance field built from a list of operations, each limited to its own bounding box so that small features
    (an ear, a nostril) cost nothing far away from them. Operations: union, subtract, intersect (smooth, with k)."""

    def __init__(self):
        self.ops: list[tuple] = []

    def add(self, kind: str, fn, lo, hi, k: float = 0.0, name: str | None = None) -> "Field":
        """lo/hi None: the shape is evaluated everywhere (use for the first, large shape, so that the field has a
        gradient far from the surface too)."""
        lo = np.full(3, -np.inf) if lo is None else np.asarray(lo, dtype=np.float64) - k
        hi = np.full(3, np.inf) if hi is None else np.asarray(hi, dtype=np.float64) + k
        self.ops.append((kind, fn, lo, hi, k, name))
        return self

    def __call__(self, p: np.ndarray) -> np.ndarray:
        d = np.full(len(p), 1.0, dtype=p.dtype)
        for kind, fn, lo, hi, k, _ in self.ops:
            mask = np.all((p >= lo) & (p <= hi), axis=1)
            if kind == "intersect":  # outside the box the intersecting shape counts as "far outside"
                out = np.full(len(p), 1.0, dtype=p.dtype)
                if mask.any():
                    out[mask] = smax(d[mask], fn(p[mask]), k)
                d = out
                continue
            if not mask.any():
                continue
            other = fn(p[mask])
            if kind == "union":
                d[mask] = smin(d[mask], other, k)
            elif kind == "subtract":
                d[mask] = smax(d[mask], -other, k)
            else:
                raise ValueError(kind)
        return d

    def component(self, name: str, p: np.ndarray) -> np.ndarray:
        """Raw distance to one named shape (for colouring regions)."""
        for _, fn, *_rest, n in self.ops:
            if n == name:
                return fn(p)
        raise KeyError(name)


def gradient(fn, p: np.ndarray, h: float = 2e-4) -> np.ndarray:
    g = np.empty_like(p)
    for axis in range(3):
        e = np.zeros(3, dtype=p.dtype)
        e[axis] = h
        g[:, axis] = (fn(p + e) - fn(p - e)) / (2 * h)
    return g


def project(fn, p: np.ndarray, iterations: int = 3, max_step: float | None = None) -> np.ndarray:
    """Newton steps onto the zero surface. Blended fields are not exact distances (the gradient can be weak where
    shapes meet), so each step can be capped at max_step metres to stop a vertex jumping to another sheet."""
    p = p.copy()
    for _ in range(iterations):
        d = fn(p)
        g = gradient(fn, p)
        step = (d / np.maximum((g * g).sum(axis=1), 1e-12))[:, None] * g
        if max_step is not None:
            size = np.linalg.norm(step, axis=1, keepdims=True)
            step *= np.minimum(1.0, max_step / np.maximum(size, 1e-12))
        p -= step
    return p


_CORNERS = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0], [0, 0, 1], [1, 0, 1], [0, 1, 1], [1, 1, 1]])
_EDGES = [(0, 1), (2, 3), (4, 5), (6, 7), (0, 2), (1, 3), (4, 6), (5, 7), (0, 4), (1, 5), (2, 6), (3, 7)]


def surface_nets(fn, lo, hi, step: float, slab: int = 16) -> tuple[np.ndarray, np.ndarray]:
    """Mesh the zero surface of fn inside the box [lo, hi]. Returns (vertices, quads), quads wound so their normals
    point out of the volume. The grid is centred on x = 0 so that a symmetric field gives a symmetric mesh."""
    lo, hi = np.asarray(lo, dtype=np.float64), np.asarray(hi, dtype=np.float64)
    nx = 2 * int(np.ceil(max(abs(lo[0]), abs(hi[0])) / step)) + 1
    xs = (np.arange(nx) - (nx - 1) / 2) * step
    ys = np.arange(lo[1], hi[1] + step, step)
    zs = np.arange(lo[2], hi[2] + step, step)
    ny, nz = len(ys), len(zs)
    field = np.empty((nx, ny, nz), dtype=np.float32)
    gy, gz = np.meshgrid(ys, zs, indexing="ij")
    for i0 in range(0, nx, slab):
        i1 = min(nx, i0 + slab)
        gx = np.broadcast_to(xs[i0:i1, None, None], (i1 - i0, ny, nz))
        pts = np.stack([gx, np.broadcast_to(gy, gx.shape), np.broadcast_to(gz, gx.shape)], axis=-1)
        field[i0:i1] = fn(pts.reshape(-1, 3).astype(np.float32)).reshape(i1 - i0, ny, nz)
    inside = field < 0
    any_in = np.zeros((nx - 1, ny - 1, nz - 1), dtype=bool)
    all_in = np.ones_like(any_in)
    for dx, dy, dz in _CORNERS:
        c = inside[dx:nx - 1 + dx, dy:ny - 1 + dy, dz:nz - 1 + dz]
        any_in |= c
        all_in &= c
    active = np.flatnonzero(any_in & ~all_in)
    ci, cj, ck = np.unravel_index(active, any_in.shape)
    values = np.stack([field[ci + dx, cj + dy, ck + dz] for dx, dy, dz in _CORNERS], axis=1)
    acc = np.zeros((len(active), 3))
    count = np.zeros(len(active))
    for a, b in _EDGES:
        fa, fb = values[:, a].astype(np.float64), values[:, b].astype(np.float64)
        crossing = (fa < 0) != (fb < 0)
        t = np.where(crossing, fa / np.where(crossing, fa - fb, 1.0), 0.0)
        pos = _CORNERS[a] + t[:, None] * (_CORNERS[b] - _CORNERS[a])
        acc[crossing] += pos[crossing]
        count[crossing] += 1
    local = acc / count[:, None] + np.stack([ci, cj, ck], axis=1)
    verts = np.stack([xs[0] + local[:, 0] * step, ys[0] + local[:, 1] * step, zs[0] + local[:, 2] * step], axis=1)

    shape = any_in.shape

    def cell(i, j, k):
        return np.searchsorted(active, np.ravel_multi_index((i, j, k), shape))

    quads = []
    # x edges: cells around the edge in the (y, z) plane, counter-clockwise seen from +x
    e = inside[:-1, 1:-1, 1:-1] != inside[1:, 1:-1, 1:-1]
    i, j, k = np.nonzero(e)
    j, k = j + 1, k + 1
    q = np.stack([cell(i, j - 1, k - 1), cell(i, j, k - 1), cell(i, j, k), cell(i, j - 1, k)], axis=1)
    quads.append(np.where(inside[i, j, k][:, None], q, q[:, ::-1]))
    # y edges: (z, x) plane
    e = inside[1:-1, :-1, 1:-1] != inside[1:-1, 1:, 1:-1]
    i, j, k = np.nonzero(e)
    i, k = i + 1, k + 1
    q = np.stack([cell(i - 1, j, k - 1), cell(i - 1, j, k), cell(i, j, k), cell(i, j, k - 1)], axis=1)
    quads.append(np.where(inside[i, j, k][:, None], q, q[:, ::-1]))
    # z edges: (x, y) plane
    e = inside[1:-1, 1:-1, :-1] != inside[1:-1, 1:-1, 1:]
    i, j, k = np.nonzero(e)
    i, j = i + 1, j + 1
    q = np.stack([cell(i - 1, j - 1, k), cell(i, j - 1, k), cell(i, j, k), cell(i - 1, j, k)], axis=1)
    quads.append(np.where(inside[i, j, k][:, None], q, q[:, ::-1]))
    return verts, np.concatenate(quads)
