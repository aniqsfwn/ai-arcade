"""The hand-built stylized head of the Quiz Showdown cast (numpy only; Blender assembly is in build_character.py).

The head is sculpted as a smooth blend of simple volumes (see sdf.py): cranium, face mass, cheeks, chin, brow ridge,
a small button nose, a muzzle with two lips, ears with a bowl, and a neck. The mouth is cut as a lens-shaped slit
that leads into a mouth cavity with a tongue, so it can open; the mesh is made with the mouth slightly open and then
closed by a deformation, which keeps the lips cleanly separable for the blend shapes. The eye sockets are spherical
holes; the eyeballs, the eyelids, the brows and the teeth are separate parametric parts:

- eyeball: a sphere whose rings are placed exactly at the pupil, iris and limbal-ring edges, so flat per-face
  colours give crisp cartoon eyes without a texture;
- eyelids: thin skin shells just outside the eyeball, with a rounded lid edge, that turn about the eye's own axis to
  blink, open wide or squint (the way stylized animation rigs build lids);
- brows: thick sculpted strokes swept along a curve on the forehead, which move by re-projecting the curve.

Coordinates are metres relative to the head joint (the `head` bone's head): +x is the character's left, +y the
back of the head, +z up. The character faces -y, like MPFB.
"""

from __future__ import annotations

import copy
import math

import numpy as np

import sdf

DEFAULT_HEAD: dict = {
    "lift": 0.0,  # the whole head moves up by this much relative to the joint
    "cranium": {"c": [0.0, 0.007, 0.103], "r": [0.091, 0.102, 0.1]},
    # The face starts as a skull plus a jaw mass; planes are then cut into it, the way a sculptor blocks a head:
    # each cut is [point on the plane, outward normal, mirrored?, centre of the area it acts in, half size].
    # "k" softens the cuts in the finished head; "blocky_k" is the hard-edged stage that is rendered first.
    "face": {"c": [0.0, -0.03, 0.03], "r": [0.076, 0.068, 0.058], "k": 0.034},
    "jaw": {"c": [0.0, -0.032, -0.004], "r": [0.061, 0.062, 0.047], "k": 0.032},
    "cuts": {
        "k": 0.03, "blocky_k": 0.0015,
        "planes": [
            [[0.0, -0.094, 0.11], [0.0, -1.0, 0.3], False, [0.0, -0.1, 0.11], [0.062, 0.03, 0.045], 0.003],    # forehead
            [[0.066, -0.07, 0.095], [1.0, -0.85, 0.2], True, [0.07, -0.06, 0.1], [0.03, 0.04, 0.04], 0.002],     # temple
            [[0.035, -0.096, 0.02], [0.3, -1.0, 0.32], True, [0.035, -0.095, 0.02], [0.034, 0.025, 0.03], 0.002],  # cheek front
            [[0.068, -0.04, 0.015], [1.0, -0.45, 0.05], True, [0.07, -0.04, 0.015], [0.02, 0.05, 0.035], 0.002],  # cheek side
            [[0.042, -0.0895, -0.005], [0.6, -1.0, -0.55], True, [0.042, -0.0855, -0.012], [0.025, 0.02, 0.022], 0.002],  # beside the mouth
            [[0.055, -0.03, -0.03], [1.0, -0.3, -0.6], True, [0.055, -0.04, -0.035], [0.03, 0.06, 0.03], 0.005],  # jaw side
            [[0.0, -0.05, -0.05], [0.0, 0.3, -1.0], False, [0.0, -0.04, -0.065], [0.07, 0.06, 0.02], 0.008],      # under the jaw
            [[0.0, -0.097, -0.04], [0.0, -1.0, -0.15], False, [0.0, -0.1, -0.04], [0.025, 0.015, 0.02], 0.007],   # chin front
        ],
    },
    "brow_ridge": {"c": [0.03, -0.0855, 0.086], "r": [0.029, 0.0075, 0.011], "k": 0.024, "outer": 0.2},
    "cheek_pads": {"c": [0.042, -0.087, 0.022], "r": 0.016, "k": 0.02},
    "chin_box": {"c": [0.0, -0.087, -0.036], "half": [0.018, 0.011, 0.01], "round": 0.006, "k": 0.012,
                 "rounded": True, "rounded_k": 0.022},
    "orbit_fill": {"shell": 0.0016, "edge": -34.0, "back": -0.3, "k": 0.01},
    "barrel": {"c": [0.0, -0.0655, -0.01], "r": [0.03, 0.036], "z": [-0.03, 0.01], "k": 0.012},
    "eye": {"c": [0.0345, -0.071, 0.062], "R": 0.0185, "yaw": 5.0, "tilt": 4.0, "socket": 0.0029, "socket_below": 0.0008,
            "k": 0.0025},
    "nose": {
        "wedge": {"planes": [
            [[0.0, -0.1125, 0.028], [0.0, -0.75, 0.66], False],     # front (bridge to tip)
            [[0.0115, -0.1055, 0.024], [0.85, -0.4, 0.3], True],     # sides, narrowing up the bridge
            [[0.0, -0.1105, 0.018], [0.0, -0.35, -0.94], False],    # underside
            [[0.0, 0.0, 0.053], [0.0, 0.0, 1.0], False],           # top of the bridge
            [[0.0, -0.084, 0.0], [0.0, 1.0, 0.0], False],          # back, inside the face
        ], "k": 0.007, "join_k": 0.014},
        "wing": {"c": [0.0098, -0.1045, 0.021], "r": 0.0062, "k": 0.004},
        "nostril": {"c": [0.0062, -0.111, 0.0172], "r": [0.003, 0.0034, 0.002], "k": 0.0015},
    },
    "mouth": {"z": -0.008, "width": 0.025, "curve_y": 9.0, "smile": 2.0, "open": 0.0034,
              "slit": {"y": -0.0955, "depth": 0.016, "k": 0.0016},
              "upper_lip": {"c": [0.0, -0.1, -0.0035], "r": [0.022, 0.0062, 0.0052], "k": 0.004},
              "lower_lip": {"c": [0.0, -0.0995, -0.0128], "r": [0.0185, 0.0066, 0.006], "k": 0.004},
              "cavity": {"c": [0.0, -0.075, -0.008], "r": [0.026, 0.024, 0.017], "k": 0.004},
              "tongue": {"c": [0.0, -0.072, -0.0205], "r": [0.015, 0.019, 0.006], "k": 0.003}},
    "ear": {"c": [0.09, 0.016, 0.05], "r": [0.0095, 0.016, 0.021], "yaw": 12.0, "pitch": -10.0,
            "concha": {"c": [0.0048, 0.002, -0.001], "r": [0.005, 0.0105, 0.0145], "k": 0.004}, "k": 0.006},
    "neck": {"a": [0.0, 0.004, -0.12], "b": [0.0, -0.002, 0.03], "r": [0.05, 0.053], "k": 0.02},
    "teeth": {
        "upper": {"y": -0.09, "arch": 14.0, "z": [-0.0102, 0.007], "half_width": 0.0235, "thick": 0.0026,
                  "gap": 0.0, "gap_height": 0.0, "notches": False},
        # the lower teeth are placed where they sit once the mouth is closed (the skin is meshed slightly open)
        "lower": {"y": -0.087, "arch": 24.0, "z": [-0.0151, -0.0105], "half_width": 0.013, "thick": 0.0024,
                  "gap": 0.0, "gap_height": 0.0},
    },
    "lids": {
        "upper": {"edge": 30.0, "back": 120.0, "r": [0.0006, 0.0026], "closed": -14.0},
        "lower": {"edge": -31.0, "back": -125.0, "r": [0.0003, 0.0012], "closed": -20.0},
        "corner": 7.0,
    },
    "iris": {"pupil": 15.0, "iris": 34.0, "ring": 3.0},
    "brow": {
        # control points relative to the eye centre: (outward x, z); the depth is found on the forehead
        "points": [[-0.018, 0.0215], [-0.004, 0.027], [0.01, 0.028], [0.022, 0.0225]],
        "width": 0.0105, "thick": 0.0035, "lift": 0.2, "taper": 0.45, "square": 0.55,
    },
}


def merge(base: dict, extra: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in (extra or {}).items():
        out[key] = merge(out[key], value) if isinstance(value, dict) and isinstance(out.get(key), dict) else value
    return out


def _v(x) -> np.ndarray:
    return np.asarray(x, dtype=np.float64)


def _box(c, r, k=0.0):
    c, r = _v(c), np.max(np.atleast_1d(r))
    return c - r - k, c + r + k


def _mirror(c, side):
    c = _v(c).copy()
    c[0] *= side
    return c


def smooth(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


class HeadDesign:
    def __init__(self, params: dict | None = None):
        self.p = merge(DEFAULT_HEAD, params or {})
        self.lift = np.array([0.0, 0.0, self.p.get("lift", 0.0)])

    # ------------------------------------------------------------------ frames and helpers
    def at(self, c) -> np.ndarray:
        """A design position (relative to the joint) after the head's lift."""
        return _v(c) + self.lift

    def mouth_warp(self, p: np.ndarray) -> np.ndarray:
        """Coordinates in which the mouth line is straight: the real one curves back and up towards the corners."""
        m = self.p["mouth"]
        x2 = p[:, 0] * p[:, 0]
        q = p.copy()
        q[:, 1] -= m["curve_y"] * x2
        q[:, 2] -= m["smile"] * x2
        return q

    def mouth_line_z(self, x: np.ndarray) -> np.ndarray:
        m = self.p["mouth"]
        return m["z"] + self.lift[2] + m["smile"] * x * x

    def eye_frame(self, side: int):
        e = self.p["eye"]
        centre = self.at(_mirror(e["c"], side))
        yaw, tilt = math.radians(e["yaw"]), math.radians(e["tilt"])
        f = np.array([side * math.sin(yaw), -math.cos(yaw), 0.0])
        x0 = np.array([side * math.cos(yaw), math.sin(yaw), 0.0])
        u0 = np.array([0.0, 0.0, 1.0])
        x = math.cos(tilt) * x0 + math.sin(tilt) * u0
        u = -math.sin(tilt) * x0 + math.cos(tilt) * u0
        return centre, f, x, u

    # ------------------------------------------------------------------ the skin volume
    def skin_field(self, carve: bool = True, blocky: bool = False) -> sdf.Field:
        """The skin volume; carve=False leaves out the nostrils, eye sockets and mouth (to colour carved areas);
        blocky=True is the planar stage: hard-edged planes, no lips, no carving."""
        P = self.p
        F = sdf.Field()

        def ell(c, r):
            c, r = self.at(c), _v(r)
            return lambda q: sdf.ellipsoid(q, c, r)

        def add_ell(kind, part, side=None, name=None):
            c = part["c"] if side is None else _mirror(part["c"], side)
            r = part["r"]
            if np.isscalar(r):
                cc = self.at(c)
                fn = lambda q, cc=cc, rr=r: sdf.sphere(q, cc, rr)  # noqa: E731
            else:
                fn = ell(c, r)
            lo, hi = _box(self.at(c), r)
            F.add(kind, fn, lo, hi, part.get("k", 0.0), name)

        cr = P["cranium"]
        F.add("union", ell(cr["c"], cr["r"]), None, None, 0.0, "cranium")
        add_ell("union", P["face"], name="face")
        add_ell("union", P["jaw"], name="jaw")
        C = P["cuts"]
        kc = C["blocky_k"] if blocky else C["k"]
        for point, normal, mirrored, box_c, box_half, *rest in C["planes"]:
            soften = 0.0 if blocky else (rest[0] if rest else 0.0)  # the finished head is cut less deep
            for side in ((1, -1) if mirrored else (1,)):
                pp, nn = self.at(_mirror(point, side)), _mirror(normal, side)
                pp = pp + nn / np.linalg.norm(nn) * soften
                bc, bh = self.at(_mirror(box_c, side)), _v(box_half)

                edge = 0.002 if blocky else 0.03  # the border of the cut's area fades out in the finished head

                def cut(q, pp=pp, nn=nn, bc=bc, bh=bh, edge=edge):  # the slab outside the plane, inside its area
                    return sdf.smax(-sdf.plane(q, pp, nn), sdf.round_box(q - bc, bh, edge), edge)
                F.add("subtract", cut, bc - bh, bc + bh, kc, "cut")
        br = P["brow_ridge"]
        for s in (1, -1):
            # the brow shelf, lower and shallower over its outer third, so it does not stand out at the temple
            bc, brr, outer = self.at(_mirror(br["c"], s)), _v(br["r"]), br.get("outer", 0.5)

            def ridge(q, bc=bc, brr=brr, s=s, outer=outer):
                t = smooth((s * (q[:, 0] - bc[0]) - 0.2 * brr[0]) / (0.6 * brr[0]))
                k = (1.0 - (1.0 - outer) * t)[:, None]
                warped = bc + (q - bc) / np.concatenate([np.ones_like(k), k, k], axis=1)
                return sdf.ellipsoid(warped.astype(q.dtype), bc, brr) * k[:, 0]
            F.add("union", ridge, bc - brr - 0.004, bc + brr + 0.004, br.get("k", 0.0), f"brow_ridge{s}")
        if not blocky and P.get("cheek_pads"):  # young, round cheeks over the planes (not in the blocky stage)
            for s in (1, -1):
                add_ell("union", P["cheek_pads"], s, name=f"cheek{s}")
        of = P.get("orbit_fill")
        if not blocky and of:
            # The lower lid's skin: a thin shell around the eyeball below the lower lid's edge plane (the plane
            # through the eye's horizontal axis at "edge" degrees below forward), blended into the cheek, so the
            # surface runs in one slope from the lid edge to the cheek instead of dropping into a cup round the
            # eyeball. The socket carve below leaves only the outer part of the shell: the lid's thickness.
            e = P["eye"]
            for s in (1, -1):
                c, f, x, u = self.eye_frame(s)
                Rs = e["R"] + of["shell"]
                ea = math.radians(of.get("edge", -38.0))
                n_open = -math.sin(ea) * f + math.cos(ea) * u  # points from the lid region into the eye opening

                def lid_skin(q, c=c, f=f, Rs=Rs, n_open=n_open, back=of.get("back", -0.3) * e["R"]):
                    rel = q - c.astype(q.dtype)
                    d = sdf.smax(sdf.length(rel) - Rs, rel @ n_open.astype(q.dtype), 0.004)
                    return sdf.smax(d, back - rel @ f.astype(q.dtype), 0.004)
                F.add("union", lid_skin, c - Rs - 0.01, c + Rs + 0.01, of["k"], f"orbit{s}")
        cb = P["chin_box"]
        cbc, cbh = self.at(cb["c"]), _v(cb["half"])
        if blocky or not cb.get("rounded"):
            F.add("union", lambda q: sdf.round_box(q - cbc, cbh, cb["round"] * (0.5 if blocky else 1.6)),
                  cbc - cbh, cbc + cbh, cb["k"] * (0.4 if blocky else 1.0), "chin")
        else:  # the finished chin is the box's rounded form, blended into the jaw in one curve
            F.add("union", lambda q: sdf.ellipsoid(q, cbc, cbh * 1.12), cbc - cbh * 1.2, cbc + cbh * 1.2,
                  cb.get("rounded_k", 0.02), "chin")
        br = P["barrel"]
        bc, (brx, bry), (bz0, bz1) = self.at(br["c"]), br["r"], br["z"]

        def barrel(q, bc=bc):  # the rounded barrel of the muzzle, axis upright
            flat = np.stack([q[:, 0] - bc[0], q[:, 1] - bc[1], np.zeros(len(q), dtype=q.dtype)], axis=1)
            side = sdf.ellipsoid(flat, np.zeros(3), (brx, bry, 1.0))
            caps = np.abs(q[:, 2] - (bc[2] + (bz0 + bz1) / 2 - br["c"][2])) - (bz1 - bz0) / 2
            return sdf.smax(side, caps, 0.008)
        F.add("union", barrel, bc - np.array([brx, bry, 0.05]), bc + np.array([brx, bry, 0.05]),
              br["k"] * (0.4 if blocky else 1.0), "muzzle")
        n = P["nose"]
        wedge = self._planes(n["wedge"]["planes"])
        kw = 0.0015 if blocky else n["wedge"]["k"]
        F.add("union", lambda q: sdf.polytope(q, wedge, kw), self.at([-0.03, -0.13, 0.0]), self.at([0.03, -0.08, 0.075]),
              n["wedge"]["join_k"] * (0.4 if blocky else 1.0), "nose")
        if not blocky:
            for s in (1, -1):
                add_ell("union", n["wing"], s, name=f"wing{s}")
        m = P["mouth"]
        for lip in (() if blocky else ("upper_lip", "lower_lip")):
            c, r = self.at(m[lip]["c"]), _v(m[lip]["r"])
            F.add("union", lambda q, c=c, r=r: sdf.ellipsoid(self.mouth_warp(q), c, r),
                  c - r - 0.006, c + r + 0.006, m[lip]["k"], lip)
        for s in (1, -1):
            if P.get("ears", True):  # a character whose hair covers the ears can leave them out
                F.add("union", self._ear(s), *_box(self.at(_mirror(P["ear"]["c"], s)), 0.03), P["ear"]["k"], f"ear{s}")
        nk = P["neck"]
        na, nb = self.at(nk["a"]), self.at(nk["b"])
        F.add("union", self._neck(na, nb, nk["r"], nk.get("taper", 1.0)), np.minimum(na, nb) - 0.08, np.maximum(na, nb) + 0.08,
              nk["k"], "neck")
        if not carve or blocky:
            return F
        # carved: nostrils, eye sockets, the mouth slit and cavity
        for s in (1, -1):
            add_ell("subtract", n["nostril"], s, name=f"nostril{s}")
        e = P["eye"]
        for s in (1, -1):
            centre = self.eye_frame(s)[0]
            radius = e["R"] + e["socket"]
            tight = e["R"] + e.get("socket_below", e["socket"])

            def socket(q, c=centre, r=radius, t=tight):  # room for the upper lid above, a tight fit below
                upper = sdf.smax(sdf.sphere(q, c, r), (c[2] - 0.002) - q[:, 2], 0.003)
                return sdf.smin(sdf.sphere(q, c, t), upper, 0.003)
            F.add("subtract", socket, centre - radius, centre + radius, e["k"], f"socket{s}")
        slit_c = self.at([0.0, m["slit"]["y"], m["z"]])
        slit_r = _v([m["width"], m["slit"]["depth"], m["open"]])
        F.add("subtract", lambda q: sdf.ellipsoid(self.mouth_warp(q), slit_c, slit_r),
              slit_c - slit_r - 0.008, slit_c + slit_r + 0.008, m["slit"]["k"], "slit")
        add_ell("subtract", m["cavity"], name="cavity")
        add_ell("union", m["tongue"], name="tongue")
        return F

    def _planes(self, spec) -> list:
        """Planes [(point, normal)] from [point, normal, mirrored?], mirrored ones added for both sides."""
        out = []
        for point, normal, mirrored in spec:
            for side in ((1, -1) if mirrored else (1,)):
                out.append((self.at(_mirror(point, side)), _mirror(normal, side)))
        return out

    def _ear(self, side):
        ear = self.p["ear"]
        c = self.at(_mirror(ear["c"], side))
        R = sdf.rotation(yaw=-side * ear["yaw"], pitch=ear["pitch"])
        concha = ear["concha"]
        cc = _v(concha["c"]) * np.array([side, 1, 1])

        def fn(q):
            local = (q - c) @ R
            d = sdf.ellipsoid(local, np.zeros(3), ear["r"])
            bowl = sdf.ellipsoid(local, cc, concha["r"])
            return sdf.smax(d, -bowl, concha["k"])
        return fn

    @staticmethod
    def _neck(a, b, radii, taper=1.0):
        """An elliptic tube (radii in x and y at a) along a to b, narrowing towards b by taper, rounded ends."""
        rx, ry = radii
        scale = np.array([1.0, rx / ry, 1.0])

        def fn(q):
            return sdf.capsule(q * scale, a * scale, b * scale, (rx, rx * taper))
        return fn

    # ------------------------------------------------------------------ hair
    def hairline_z(self, p: np.ndarray, line) -> np.ndarray:
        """Height of the hairline above each point's direction around the head (piecewise linear in the angle
        from the front: line = [[degrees, z], ...])."""
        c = self.at(self.p["cranium"]["c"])
        angle = np.degrees(np.arctan2(np.abs(p[:, 0] - c[0]), -(p[:, 1] - c[1])))
        deg, z = np.array(line, dtype=np.float64).T
        return np.interp(angle, deg, z) + self.lift[2]

    def hair_field(self, hair: dict, skin: sdf.Field) -> tuple[sdf.Field, dict]:
        """Sculpted hair: a thin base hugging the skin above the hairline, covered by locks. Each lock is a tapered
        tube that starts on the scalp, follows the head down towards the hairline, lifts away near its end and
        hooks back (a curl); the locks are blended smoothly into one sculpted mass. Plus optional tufts (a
        cowlick). Returns the field and the lock segments (for the painted shading)."""
        line = hair["hairline"]
        cc = self.at(self.p["cranium"]["c"])
        t0, t1 = hair.get("thickness", [0.002, 0.008])
        ramp = hair.get("ramp", 0.04)
        F = sdf.Field()

        def base(q):
            above = smooth((q[:, 2] - self.hairline_z(q, line)) / ramp)
            return sdf.smax(skin(q) - (t0 + (t1 - t0) * above), (self.hairline_z(q, line) - q[:, 2]) * 0.7,
                            hair.get("edge_k", 0.003))
        F.add("union", base, None, None, 0.0, "base")
        L = hair.get("locks", {"rows": []})
        t1_cap = t1
        rng = np.random.default_rng(hair.get("seed", 3))
        segments = []
        rz = self.p["cranium"]["r"][2] + t1

        def overhang(theta_deg):
            deg, val = np.array(L["overhang"], dtype=np.float64).T
            return float(np.interp(abs(theta_deg), deg, val))

        def surface(theta, phi, lift):
            d = np.array([math.sin(phi) * math.sin(theta), -math.sin(phi) * math.cos(theta), math.cos(phi)])
            start = (cc + d * 0.16).astype(np.float32)[None]
            on = sdf.project(skin, start, 10, max_step=0.01)[0].astype(np.float64)
            nrm = sdf.gradient(skin, on[None].astype(np.float32))[0].astype(np.float64)
            nrm /= np.linalg.norm(nrm)
            return on + nrm * lift

        for phi0_deg, count, offset_deg in L["rows"]:
            for k in range(int(count)):
                theta_deg = offset_deg + 360.0 * k / count + rng.uniform(-1, 1) * L.get("jitter", 4.0)
                theta_deg = (theta_deg + 180.0) % 360.0 - 180.0
                theta = math.radians(theta_deg)
                probe = surface(theta, math.radians(60), 0.0)
                z_line = float(self.hairline_z(probe[None], line)[0])
                phi_line = math.degrees(math.acos(np.clip((z_line - cc[2]) / rz, -1, 1)))
                phi1 = min(phi_line + overhang(theta_deg), phi0_deg + L.get("length", 400.0))
                if phi1 - phi0_deg < 10.0:
                    continue
                r0 = L["radius"] * (1 + rng.uniform(-1, 1) * 0.1)
                n = L.get("points", 7)
                pts, rads = [], []
                curl_back = math.radians(L.get("curl_back", 14.0))
                swirl = math.radians(L.get("swirl", 6.0)) * (1 if theta_deg >= 0 else -1)
                bend = L.get("bend", 0.65)  # the part of the lock that lies on the head; the rest hooks out and back
                for sv in np.linspace(0, 1, n):
                    main = min(sv, bend) / bend
                    curl = max(0.0, sv - bend) / (1 - bend)
                    phi = math.radians(phi0_deg + (phi1 - phi0_deg) * (main + 0.25 * curl)) - curl_back * curl ** 2
                    lift = r0 * 0.35 + L.get("curl_lift", 0.014) * curl ** 1.3
                    pts.append(surface(theta + swirl * sv, phi, lift))
                    rads.append(r0 * (1 - L.get("taper", 0.72) * sv ** 1.2))
                for i in range(n - 1):
                    segments.append((pts[i], pts[i + 1], rads[i], rads[i + 1]))
        lobes = hair.get("lobes")
        if lobes:  # a soft curly mop: large rounded lobes over the scalp, blended into one sculpted mass
            n = lobes.get("count", 40)
            k = np.arange(n) + 0.5
            phi = np.arccos(1 - k / n)                       # upper hemisphere
            theta = np.pi * (1 + 5 ** 0.5) * k
            dirs = [(t, p_) for t, p_ in zip(theta, phi)]
            extra = lobes.get("lower_rows", [])           # rings below the equator (sides and back)
            for phi_deg, count, offset_deg in extra:
                for j in range(int(count)):
                    dirs.append((math.radians(offset_deg + 360.0 * j / count), math.radians(phi_deg)))
            for theta_l, phi_l in dirs:
                radius = lobes["radius"] * (1 + rng.uniform(-1, 1) * lobes.get("jitter", 0.12))
                on = surface(theta_l, phi_l, 0.0)
                if on[2] < float(self.hairline_z(on[None], line)[0]) + lobes.get("above_line", 0.012):
                    continue
                nrm = on - surface(theta_l, phi_l, -0.001)
                nrm /= np.linalg.norm(nrm)
                centre = on + nrm * (radius - lobes.get("sink", 0.012))
                segments.append((centre, centre, radius, radius))
            for ex in lobes.get("extra", []):  # hand-placed lobes, e.g. a curl standing up at the crown
                th, ph = math.radians(ex["theta"]), math.radians(ex["phi"])
                on = surface(th, ph, 0.0)
                nrm = on - surface(th, ph, -0.001)
                nrm /= np.linalg.norm(nrm)
                centre = on + nrm * (ex["radius"] - lobes.get("sink", 0.012) + ex.get("lift", 0.0))
                segments.append((centre, centre, ex["radius"], ex["radius"]))
            fr = lobes.get("fringe")
            if fr:
                for a_deg in np.arange(-fr["span"], fr["span"] + 1e-6, fr["step"]):
                    ar = math.radians(a_deg + fr.get("shift", 0.0))
                    probe = surface(ar, math.radians(70), 0.0)
                    z_line = float(self.hairline_z(probe[None], line)[0]) + fr.get("drop", 0.0)
                    phi_f = math.degrees(math.acos(np.clip((z_line - cc[2]) / rz, -1, 1)))
                    on = surface(ar, math.radians(phi_f), 0.0)
                    nrm = on - surface(ar, math.radians(phi_f), -0.001)
                    nrm /= np.linalg.norm(nrm)
                    radius = fr["radius"] * (1 + rng.uniform(-1, 1) * 0.1)
                    centre = on + nrm * (radius - fr.get("sink", 0.008))
                    segments.append((centre, centre, radius, radius))
        for clump in hair.get("clumps", []):  # large bent cones over the cap, each ending in a hooked tip
            (th0, ph0), (th1, ph1) = clump["root"], clump["tip"]
            r0 = clump.get("radius", 0.02)
            n = clump.get("points", 9)
            lift0 = clump.get("rise", 0.0)
            pts, rads = [], []
            for sv in np.linspace(0, 1, n):
                bend = clump.get("bend", 0.6)  # the part lying on the cap; the rest lifts away and flicks
                main = min(sv, bend) / bend
                curl = max(0.0, sv - bend) / (1 - bend)
                th = math.radians(th0 + (th1 - th0) * (main + 0.2 * curl))
                ph = math.radians(ph0 + (ph1 - ph0) * (main + 0.2 * curl) - clump.get("curl", 35.0) * curl ** 2)
                lift = t1_cap + r0 * 0.3 + lift0 * sv + clump.get("lift", 0.012) * curl ** 1.2
                pts.append(surface(th, ph, lift))
                rads.append(r0 * (1 - sv) ** clump.get("taper", 1.3) + 0.0006)
            flat = clump.get("flat", hair.get("flat", 1.0))
            for i in range(n - 1):
                mid = (pts[i] + pts[i + 1]) / 2
                nrm = (mid - cc) / np.linalg.norm(mid - cc)
                segments.append((pts[i], pts[i + 1], rads[i], rads[i + 1], nrm, flat))
        grooves = []
        pt = hair.get("petals")
        if pt:  # large flat locks flowing from one crown point, each widening, then tapering to a soft point
            tilt = math.radians(pt.get("pole_tilt", 15.0))
            pole = np.array([0.0, math.sin(tilt), math.cos(tilt)])  # leans back: the crown
            front = np.array([0.0, -math.cos(tilt), math.sin(tilt)])
            side = np.array([1.0, 0.0, 0.0])

            def direction(theta_deg, phi_deg):
                th, ph = math.radians(theta_deg), math.radians(phi_deg)
                return math.cos(ph) * pole + math.sin(ph) * (math.cos(th) * front + math.sin(th) * side)

            def on_skin(dvec, lift):
                start = (cc + dvec * 0.16).astype(np.float32)[None]
                on = sdf.project(skin, start, 10, max_step=0.01)[0].astype(np.float64)
                nrm = sdf.gradient(skin, on[None].astype(np.float32))[0].astype(np.float64)
                nrm /= np.linalg.norm(nrm)
                return on + nrm * lift, nrm

            def below_line(theta_deg, ph):
                p, _ = on_skin(direction(theta_deg, ph), 0.0)
                return p[2] < float(self.hairline_z(p[None], line)[0])

            def phi_hairline(theta_deg):  # 5-degree steps, then 1-degree steps back from the first one below
                for ph in np.arange(20.0, 175.0, 5.0):
                    if below_line(theta_deg, ph):
                        for fine in np.arange(ph - 4.0, ph + 0.5, 1.0):
                            if below_line(theta_deg, fine):
                                return float(fine)
                return 160.0

            peak, root, taper = pt.get("peak", 0.45), pt.get("root", 0.5), pt.get("taper", 1.1)
            bend = pt.get("bend", 0.8)  # past this the lock lifts off the head a little and flicks back
            n = pt.get("points", 11)
            for item in pt["items"]:
                th0 = item["theta"]
                th1 = th0 + item.get("sweep", pt.get("sweep", 0.0))
                ph0 = item.get("root_phi", pt.get("root_phi", 5.0))
                ph1 = phi_hairline(th1) + item.get("over", pt.get("over", 4.0))
                r0 = item.get("radius", pt["radius"])
                curl_deg = item.get("curl", pt.get("curl", 8.0))
                pts, rads, nrms = [], [], []
                for sv in np.linspace(0, 1, n):
                    curl = max(0.0, sv - bend) / (1 - bend)
                    th = th0 + (th1 - th0) * (3 * sv * sv - 2 * sv ** 3)  # the sweep happens mostly mid-length
                    ph = ph0 + (ph1 - ph0) * sv - curl_deg * curl ** 2
                    if sv < peak:
                        w = root + (1 - root) * math.sin(0.5 * math.pi * sv / peak)
                    else:
                        w = ((1 - sv) / (1 - peak)) ** item.get("taper", taper)
                    lift = (t1_cap * item.get("sink", pt.get("sink", 0.55)) + pt.get("curl_lift", 0.005) * curl ** 1.3
                            + item.get("rise", 0.0) * sv)  # rise: a tuft that stands up off the head
                    p, nrm = on_skin(direction(th, ph), lift)
                    pts.append(p)
                    rads.append(r0 * w + item.get("tip", pt.get("tip", 0.0015)))
                    nrms.append(nrm)
                flat = item.get("flat", pt.get("flat", 2.2))
                for i in range(n - 1):
                    nrm = nrms[i] + nrms[i + 1]
                    # flat along the lock, round near its end: a flat thin tip is thinner than the mesh can hold
                    # and ends blunt, a round one tapers to a visible soft point
                    sv_mid = (i + 0.5) / (n - 1)
                    f_i = 1.0 + (flat - 1.0) * (1.0 - smooth((sv_mid - 0.7) / 0.3))
                    segments.append((pts[i], pts[i + 1], rads[i], rads[i + 1], nrm / np.linalg.norm(nrm), f_i))
            # grooves: shallow channels carved along the flow from the crown, so the dome shows lock shape
            for gr in pt.get("grooves", []):
                g0 = gr["theta"]
                g1 = g0 + gr.get("sweep", pt.get("sweep", 0.0))
                ph_end = phi_hairline(g1) - gr.get("short", 12.0)
                pts_g = []
                for sv in np.linspace(0, 1, 9):
                    th = g0 + (g1 - g0) * (3 * sv * sv - 2 * sv ** 3)
                    ph = gr.get("root_phi", 14.0) + (ph_end - gr.get("root_phi", 14.0)) * sv
                    pts_g.append(on_skin(direction(th, ph), t1_cap + gr.get("lift", 0.007))[0])
                rg = gr.get("radius", 0.0035)
                for i in range(len(pts_g) - 1):
                    a_, b_ = pts_g[i], pts_g[i + 1]
                    ra = rg * min(1.0, 4 * i / 8 + 0.3) * min(1.0, 4 * (8 - i - 1) / 8 + 0.3)
                    grooves.append((a_, b_, ra))
        for tuft in hair.get("tufts", []):
            pts = [self.at(p) for p in tuft["points"]]
            for i in range(len(pts) - 1):
                segments.append((pts[i], pts[i + 1], tuft["radii"][i], tuft["radii"][i + 1]))
        blend = hair.get("blend", (hair.get("lobes") or L).get("k", 0.006))
        for a, b, ra, rb, *extra in segments:
            nrm, flat = extra if extra else (None, 1.0)
            if np.allclose(a, b):
                fn = lambda q, a=a, ra=ra: sdf.sphere(q, a, ra)  # noqa: E731
            elif flat > 1.0:  # a flat lock: squashed across the head's surface (thin along its normal)
                def fn(q, a=a, b=b, ra=ra, rb=rb, n=nrm.astype(np.float32), f=flat):
                    squash = (f - 1.0) * ((q - a.astype(q.dtype)) @ n)[:, None] * n
                    bb = b + (f - 1.0) * ((b - a) @ n) * n
                    return sdf.capsule(q + squash, a, bb, (ra, rb)) / np.sqrt(f)
            else:
                fn = lambda q, a=a, b=b, ra=ra, rb=rb: sdf.capsule(q, a, b, (ra, rb))  # noqa: E731
            F.add("union", fn, np.minimum(a, b) - max(ra, rb), np.maximum(a, b) + max(ra, rb), blend, "lock")
        for a, b, rg in grooves:
            F.add("subtract", lambda q, a=a, b=b, rg=rg: sdf.capsule(q, a, b, rg), np.minimum(a, b) - rg - 0.004,
                  np.maximum(a, b) + rg + 0.004, hair.get("groove_k", 0.003), "groove")
        hem = hair.get("hem")
        if hem:  # a bob's clean bottom edge: everything below the hem line (by angle round the head) is cut away,
            # the cut rounded under by k, instead of the scalloped ends of the locks
            tilt = hem.get("tilt", 0.35)  # the cut surface leans inwards, so the edge curves under

            def hem_cut(q, line=hem["line"], tilt=tilt):
                rel = q - cc.astype(q.dtype)
                radial = np.sqrt(rel[:, 0] ** 2 + rel[:, 1] ** 2)
                return (self.hairline_z(q, line) - q[:, 2]) - tilt * (radial - hem.get("radius", 0.1))
            F.add("intersect", hem_cut, None, None, hem.get("k", 0.006), "hem")
        r = _v(self.p["cranium"]["r"]) + t1 + 0.03
        return F, {"segments": segments, "shell_c": cc, "shell_r": r}

    # ------------------------------------------------------------------ teeth
    def teeth_field(self, which: str) -> sdf.Field:
        t = self.p["teeth"][which]
        y0, arch, (zb, zt), hw, thick = t["y"] + self.lift[1], t["arch"], t["z"], t["half_width"], t["thick"]
        zb, zt = zb + self.lift[2], zt + self.lift[2]

        def fn(q):
            local = np.stack([q[:, 0], q[:, 1] - (y0 + arch * q[:, 0] ** 2), q[:, 2] - (zb + zt) / 2], axis=1)
            d = sdf.round_box(local, (hw, thick / 2, (zt - zb) / 2), min(0.0009, thick / 2 - 1e-4))
            if t["gap"] > 0:
                gap = sdf.round_box(np.stack([q[:, 0], local[:, 1], q[:, 2] - zb], axis=1),
                                    (t["gap"] / 2, thick, t["gap_height"]), 0.0002)
                d = sdf.smax(d, -gap, 0.0004)
            # small notches between teeth along the biting edge (off for a continuous band)
            edge = zb if which == "upper" else zt
            for x in ((0.0048, 0.0093, 0.0135) if t.get("notches", True) else ()):
                for s in (1, -1):
                    if x < hw - 0.001:
                        notch = sdf.sphere(np.stack([q[:, 0], local[:, 1], q[:, 2]], axis=1),
                                           (s * x, 0.0, edge), 0.0007)
                        d = sdf.smax(d, -notch, 0.0003)
            return d
        lo = np.array([-hw - 0.002, y0 - 0.004, zb - 0.002])
        hi = np.array([hw + 0.002, y0 + arch * hw * hw + 0.004, zt + 0.002])
        return sdf.Field().add("union", fn, lo, hi, 0.0, f"teeth_{which}")

    # ------------------------------------------------------------------ eyeballs
    def eyeball(self, side: int, iris_rgb, sclera_rgb=(0.96, 0.95, 0.93), segments: int = 32):
        """Sphere with its pole on the gaze axis; returns (vertices, faces, per-face colours) in head coordinates,
        plus the eye centre. Rings sit exactly on the colour edges, so the flat colours stay crisp."""
        centre, f, x, u = self.eye_frame(side)
        R = self.p["eye"]["R"]
        ir = self.p["iris"]
        pupil, iris, ring = ir["pupil"], ir["iris"], ir["ring"]
        alphas = sorted(set([0.0, pupil * 0.5, pupil, (pupil + iris - ring) / 2, iris - ring, iris, iris + 6, 52, 70,
                             90, 110, 135, 160, 180]))
        betas = np.linspace(0, 2 * np.pi, segments, endpoint=False)
        verts = []
        for a in alphas:
            ar = math.radians(a)
            if a in (0.0, 180.0):
                verts.append([centre + R * math.cos(ar) * f])
                continue
            ring_pts = [centre + R * (math.cos(ar) * f + math.sin(ar) * (math.cos(b) * x + math.sin(b) * u))
                        for b in betas]
            verts.append(ring_pts)
        index, flat = [], []
        for row in verts:
            index.append(list(range(len(flat), len(flat) + len(row))))
            flat.extend(row)
        faces, colours = [], []
        iris_rgb, sclera_rgb = np.array(iris_rgb), np.array(sclera_rgb)
        for i in range(len(alphas) - 1):
            a_mid = (alphas[i] + alphas[i + 1]) / 2
            for j in range(segments):
                jn = (j + 1) % segments
                b_mid = (betas[j] + math.pi / segments)
                if len(index[i]) == 1:
                    face = [index[i][0], index[i + 1][j], index[i + 1][jn]]
                elif len(index[i + 1]) == 1:
                    face = [index[i][j], index[i + 1][0], index[i][jn]]
                else:
                    face = [index[i][j], index[i + 1][j], index[i + 1][jn], index[i][jn]]
                faces.append(face)
                up = math.sin(b_mid)  # +1 at the top of the eye
                if a_mid < pupil:
                    c = np.array([0.03, 0.025, 0.035])
                elif a_mid < iris - ring:
                    inner = (a_mid - pupil) / max(1e-6, iris - ring - pupil)
                    c = iris_rgb * (1.18 - 0.25 * inner) * (0.82 if up > 0.35 else 1.0 + 0.12 * max(0.0, -up))
                elif a_mid < iris:
                    c = iris_rgb * 0.38
                else:
                    c = sclera_rgb * (1.0 - 0.06 * smooth((a_mid - 40) / 50))
                colours.append(np.clip(c, 0, 1))
        verts_np = np.array(flat)
        # the eye was built with outward normals when its rings run counter-clockwise; check and fix
        n = np.cross(verts_np[faces[len(faces) // 2][1]] - verts_np[faces[len(faces) // 2][0]],
                     verts_np[faces[len(faces) // 2][2]] - verts_np[faces[len(faces) // 2][0]])
        if np.dot(n, verts_np[faces[len(faces) // 2][0]] - centre) < 0:
            faces = [list(reversed(fc)) for fc in faces]
        return verts_np, faces, colours, centre

    def highlights(self, side: int):
        """Two painted catch-lights (small discs just above the cornea, upper left and lower right as seen from the
        front), in head coordinates."""
        centre, f, x, u = self.eye_frame(side)
        R = self.p["eye"]["R"]
        out_v, out_f = [], []
        for (dx, dz, radius, flat) in ((-0.3, 0.2, 0.0028, 0.85),):
            d = f + dx * np.array([1.0, 0, 0]) + dz * np.array([0, 0, 1.0])
            d /= np.linalg.norm(d)
            p0 = centre + (R + 0.00018) * d
            t1 = np.cross(d, [0, 0, 1.0])
            t1 /= np.linalg.norm(t1)
            t2 = np.cross(t1, d)
            base = len(out_v)
            out_v.append(p0)
            n = 12
            for k in range(n):
                a = 2 * math.pi * k / n
                q = p0 + radius * (math.cos(a) * t1 + flat * math.sin(a) * t2)
                q = centre + (q - centre) / np.linalg.norm(q - centre) * (R + 0.00018)
                out_v.append(q)
            for k in range(n):
                out_f.append([base, base + 1 + (k + 1) % n, base + 1 + k])
        verts = np.array(out_v)
        fc = out_f[0]
        nrm = np.cross(verts[fc[1]] - verts[fc[0]], verts[fc[2]] - verts[fc[0]])
        if np.dot(nrm, verts[fc[0]] - centre) < 0:
            out_f = [list(reversed(fc)) for fc in out_f]
        return verts, out_f

    # ------------------------------------------------------------------ eyelids
    def lid(self, side: int, which: str, shift: float = 0.0, wing: dict | None = None):
        """One eyelid as a folded skin sheet (outer surface, rounded edge, inner surface) on spheres around the eye
        centre. shift turns the lid edge by that many degrees about the eye's axis (positive = up). Returns
        (vertices, faces, band) where band marks vertices on the lid edge (for the lash line). wing = {"from": f,
        "deg": d}: over the outer part of the lid (past fraction f of its length from the nose) the lash line
        widens up the lid by up to d degrees at the outer corner, one dark tapered lash shape."""
        L = self.p["lids"][which]
        centre, f, x, u = self.eye_frame(side)
        R = self.p["eye"]["R"]
        r_in, r_out = R + L["r"][0], R + L["r"][1]
        r_mid, h = (r_in + r_out) / 2, (r_out - r_in) / 2
        edge = math.radians(L["edge"] + shift)
        back = math.radians(L["back"] + shift)
        sgn = 1.0 if which == "upper" else -1.0
        span = abs(back - edge)
        rows = []  # (radius, psi)
        for t in np.linspace(1.0, 0.0, 8) ** 1.6:
            rows.append((r_out, edge + sgn * span * t))
        for th in np.linspace(0, math.pi, 6)[1:-1]:
            rows.append((r_mid + h * math.cos(th), edge - sgn * (h / r_mid) * math.sin(th)))
        for t in np.linspace(0.0, 1.0, 4)[:]:
            rows.append((r_in, edge + sgn * span * 0.55 * t ** 1.4))
        corner = math.radians(self.p["lids"]["corner"])
        phis = np.linspace(corner, math.pi - corner, 22)
        verts = []
        for (r, psi) in rows:
            for phi in phis:
                d = math.cos(phi) * x + math.sin(phi) * (math.cos(psi) * f + math.sin(psi) * u)
                verts.append(centre + r * d)
        verts = np.array(verts)
        n_phi = len(phis)
        faces = []
        for i in range(len(rows) - 1):
            for j in range(n_phi - 1):
                faces.append([i * n_phi + j, i * n_phi + j + 1, (i + 1) * n_phi + j + 1, (i + 1) * n_phi + j])
        # orient: the outer surface (row 0) must face away from the eye centre
        fc = faces[len(faces) // 4]
        nrm = np.cross(verts[fc[1]] - verts[fc[0]], verts[fc[3]] - verts[fc[0]])
        if np.dot(nrm, verts[fc[0]] - centre) < 0:
            faces = [list(reversed(fc)) for fc in faces]
        band = np.zeros(len(verts), dtype=bool)
        for i, (r, psi) in enumerate(rows):
            near_edge = abs(psi - edge) < math.radians(5.5) and (r < r_out - 1e-6 or sgn * (psi - edge) < math.radians(5.5))
            if near_edge:
                band[i * n_phi:(i + 1) * n_phi] = True
        if wing:
            outer = 1.0 - (phis - corner) / (math.pi - 2 * corner)  # 1 at the outer corner, 0 at the nose
            w = smooth((outer - wing.get("from", 0.62)) / (1.0 - wing.get("from", 0.62)))
            reach = np.radians(5.5 + wing.get("deg", 14.0) * w)
            for i, (r, psi) in enumerate(rows):
                if r >= r_out - 1e-6 and sgn * (psi - edge) >= 0:
                    band[i * n_phi:(i + 1) * n_phi] |= sgn * (psi - edge) < reach
        return verts, faces, band

    # ------------------------------------------------------------------ brows
    def brow(self, side: int, field: sdf.Field, moves=None, rings: int = 26, around: int = 10):
        """A thick brow swept along a curve on the forehead. moves: per control point (dx_out, dz) in metres, for
        the brow blend shapes. Returns (vertices, faces); the topology is the same for any moves."""
        B = self.p["brow"]
        centre = self.eye_frame(side)[0]
        pts = np.array(B["points"], dtype=np.float64)
        if moves is not None:
            pts = pts + np.asarray(moves, dtype=np.float64)
        ts = np.linspace(0, 1, rings)
        # Catmull-Rom through the control points (ends repeated)
        ctrl = np.vstack([pts[0], pts, pts[-1]])
        seg = len(pts) - 1
        curve = []
        for t in ts:
            s = min(seg - 1e-9, t * seg)
            i = int(s)
            u = s - i
            p0, p1, p2, p3 = ctrl[i], ctrl[i + 1], ctrl[i + 2], ctrl[i + 3]
            curve.append(0.5 * ((2 * p1) + (-p0 + p2) * u + (2 * p0 - 5 * p1 + 4 * p2 - p3) * u * u
                                + (-p0 + 3 * p1 - 3 * p2 + p3) * u ** 3))
        curve = np.array(curve)
        starts = np.stack([centre[0] + side * curve[:, 0], np.full(rings, centre[1] - 0.03),
                           centre[2] + curve[:, 1]], axis=1).astype(np.float32)
        on_skin = sdf.project(field, starts, 6).astype(np.float64)
        normals = sdf.gradient(field, on_skin.astype(np.float32)).astype(np.float64)
        normals /= np.linalg.norm(normals, axis=1, keepdims=True)
        tangents = np.gradient(on_skin, axis=0)
        tangents /= np.linalg.norm(tangents, axis=1, keepdims=True)
        width = B["width"] * np.where(ts < 0.08, np.sqrt(smooth(ts / 0.08) * 0.85 + 0.15), 1.0)
        taper = 1.0 - B.get("taper", 0.32)
        width *= np.where(ts > 0.35, 1.0 - taper * smooth((ts - 0.35) / 0.65), 1.0)
        thick = B["thick"] * np.where(ts < 0.08, np.sqrt(smooth(ts / 0.08) * 0.8 + 0.2), 1.0)
        thick *= np.where(ts > 0.4, 1.0 - 0.8 * taper * smooth((ts - 0.4) / 0.6), 1.0)
        verts = []
        for k in range(rings):
            n, t = normals[k], tangents[k]
            b = np.cross(n, t)
            b /= np.linalg.norm(b)
            if b[2] < 0:
                b = -b
            c = on_skin[k] + n * thick[k] * B["lift"]
            sq = B.get("square", 1.0)  # below 1 the cross-section becomes a rounded block
            for a in np.linspace(0, 2 * np.pi, around, endpoint=False):
                ca, sa = math.cos(a), math.sin(a)
                ca, sa = math.copysign(abs(ca) ** sq, ca), math.copysign(abs(sa) ** sq, sa)
                verts.append(c + 0.5 * width[k] * ca * b + 0.5 * thick[k] * sa * n)
        start_cap = on_skin[0] + normals[0] * thick[0] * B["lift"] - tangents[0] * width[0] * 0.35
        end_cap = on_skin[-1] + normals[-1] * thick[-1] * B["lift"] + tangents[-1] * 0.0015
        verts.append(start_cap)
        verts.append(end_cap)
        verts = np.array(verts)
        faces = []
        for k in range(rings - 1):
            for j in range(around):
                jn = (j + 1) % around
                faces.append([k * around + j, k * around + jn, (k + 1) * around + jn, (k + 1) * around + j])
        s_idx, e_idx = len(verts) - 2, len(verts) - 1
        for j in range(around):
            jn = (j + 1) % around
            faces.append([s_idx, jn, j])
            faces.append([e_idx, (rings - 1) * around + j, (rings - 1) * around + jn])
        # orientation: a side face of ring 0..1 must point away from the brow's axis
        fc = faces[around // 4]
        nrm = np.cross(verts[fc[1]] - verts[fc[0]], verts[fc[3]] - verts[fc[0]])
        axis_pt = on_skin[0] + normals[0] * thick[0] * B["lift"]
        if np.dot(nrm, verts[fc[0]] - axis_pt) < 0:
            faces = [list(reversed(fc)) for fc in faces]
        return verts, faces
