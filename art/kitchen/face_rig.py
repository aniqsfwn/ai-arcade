"""Face rig of the Fridge Wars chef: a real mouth driven by single-action shape keys.

The face moves by shape keys, never by bones (8.1); bones turn only the head, the neck and the eyeballs. Every key is
made from small single actions with the ARKit names (8.1, 8.4): the 52 names are the interface, 44 of them are keys
here and the 8 eyeLook names are the eye bones. Each one-sided action is written once for the character's left and
the right one is its mirror image (8.4): the field is evaluated at the mirrored points and the result mirrored back,
which on the mirrored head is exactly the left key copied across.

Everything is a displacement field over head-local points in head units (chin at z = 0, crown at z = 1, the face
towards -y, the character's left at +x), evaluated at the modelled (rest) positions:

    position = turn_jaw(rest + closure + fields that ride on the jaw) + fields applied after the turn

- `closure` brings the modelled lips (built a little apart, so the mouth could be cut) together: the basis is closed.
- The jaw turns about a hinge in front of the ear (8.3). The lower jaw and chin move as one patch (8.5): the split runs
  along the lips and the mouth's inside, then up the cheek to the hinge, and fades down the neck in a long gradient.
- The states (ten of them), the talk shapes and the correctives are mixes of the single
  actions, stored as keys of their own. A corrective is the difference between what a talk shape must look like on
  top of a state (closed lips for B, M and P whatever the state; the lower lip under the upper teeth for F and V; a
  narrow mouth for OO) and the plain sum of the two keys. In the engine it is driven by the product of the two weights.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

MIRROR = np.array((-1.0, 1.0, 1.0))


@dataclass(frozen=True)
class Mouth:
    z: float = 0.212          # mouth line at the centre
    w: float = 0.125          # half width: centre to corner
    g0: float = 0.034         # opening of the modelled lips at the centre (closed in the basis)
    curve: float = 1.1        # the line rises a little towards the corners
    hinge_y: float = 0.0      # jaw hinge, in front of the ear lobe (8.3)
    hinge_z: float = 0.36
    jaw_angle: float = 0.42   # radians at jawOpen = 1: both rows of teeth and the tongue show, the lips a tall oval


MOUTH = Mouth()
BAND_TUCK = 0.045        # how far the upper tooth band tucks up behind the lip in a small opening (head units)

ARKIT = (
    "eyeBlinkLeft", "eyeLookDownLeft", "eyeLookInLeft", "eyeLookOutLeft", "eyeLookUpLeft", "eyeSquintLeft",
    "eyeWideLeft", "eyeBlinkRight", "eyeLookDownRight", "eyeLookInRight", "eyeLookOutRight", "eyeLookUpRight",
    "eyeSquintRight", "eyeWideRight", "jawForward", "jawLeft", "jawRight", "jawOpen", "mouthClose", "mouthFunnel",
    "mouthPucker", "mouthLeft", "mouthRight", "mouthSmileLeft", "mouthSmileRight", "mouthFrownLeft",
    "mouthFrownRight", "mouthDimpleLeft", "mouthDimpleRight", "mouthStretchLeft", "mouthStretchRight",
    "mouthRollLower", "mouthRollUpper", "mouthShrugLower", "mouthShrugUpper", "mouthPressLeft", "mouthPressRight",
    "mouthLowerDownLeft", "mouthLowerDownRight", "mouthUpperUpLeft", "mouthUpperUpRight", "browDownLeft",
    "browDownRight", "browInnerUp", "browOuterUpLeft", "browOuterUpRight", "cheekPuff", "cheekSquintLeft",
    "cheekSquintRight", "noseSneerLeft", "noseSneerRight", "tongueOut",
)
BY_BONES = tuple(n for n in ARKIT if n.startswith("eyeLook"))      # the eyes turn on their bones
SINGLES = tuple(n for n in ARKIT if n not in BY_BONES)

# The ten states: brows, lids, cheeks and
# mouth move together, most of them are asymmetric, and he is the most expressive character, so they are pushed.
STATES: dict[str, dict[str, float]] = {
    # grin: cheeks pushed up so the lower lids rise, open, upper teeth showing
    # a symmetric wide crescent: corners up and back, the upper teeth showing, the lower lip over the lower teeth;
    # happy arcs for eyes, the cheeks lifting the lower lids over the bottom quarter of the iris
    "happy": {"jawOpen": 0.12, "mouthSmileLeft": 1.0, "mouthSmileRight": 1.0, "mouthUpperUpLeft": 0.7,
              "mouthUpperUpRight": 0.7, "mouthShrugLower": 0.25, "cheekSquintLeft": 0.9, "cheekSquintRight": 0.9,
              "browInnerUp": 0.2, "browOuterUpLeft": 0.3, "browOuterUpRight": 0.3},
    # one brow up, the other level; eyes open; a small round "oh", pulled a little to one side
    "curious": {"browOuterUpLeft": 0.85, "browInnerUp": 0.35, "browDownRight": 0.1, "eyeWideLeft": 0.5,
                "eyeWideRight": 0.3, "jawOpen": 0.12, "mouthFunnel": 0.45, "mouthPucker": 0.2, "mouthLeft": 0.2},
    # smug: ONE brow up, upper lids half lowered, a closed smile pulled to one side
    "confident": {"browOuterUpLeft": 0.95, "browInnerUp": 0.1, "browDownRight": 0.2, "eyeBlinkLeft": 0.3,
                  "eyeBlinkRight": 0.3, "mouthSmileLeft": 0.95, "mouthSmileRight": 0.1, "mouthLeft": 0.5,
                  "mouthDimpleLeft": 0.4, "mouthPressLeft": 0.3, "mouthPressRight": 0.3, "cheekSquintLeft": 0.5},
    # doubt: one brow down, one eye narrowed, the mouth pulled to one side (no teeth in a small opening)
    "suspicious": {"browDownRight": 0.9, "browOuterUpLeft": 0.55, "eyeSquintRight": 0.6, "eyeBlinkRight": 0.12,
                   "eyeSquintLeft": 0.1, "mouthRight": 0.55, "mouthUpperUpRight": 0.2, "mouthFrownLeft": 0.35,
                   "mouthPressLeft": 0.4, "noseSneerRight": 0.4, "cheekSquintRight": 0.3},
    # sad: inner brow ends UP and outer ends down, upper lids sloping down outward, a small mouth, corners down
    "disappointed": {"browInnerUp": 1.0, "eyeBlinkLeft": 0.3, "eyeBlinkRight": 0.32, "mouthFrownLeft": 1.0,
                     "mouthFrownRight": 0.95, "mouthShrugLower": 0.5, "mouthPucker": 0.2, "mouthPressLeft": 0.25,
                     "mouthPressRight": 0.25},
    # shout or surprise: both brows high, eyes wide, a tall open mouth with teeth and tongue showing
    "surprised": {"browInnerUp": 0.85, "browOuterUpLeft": 0.95, "browOuterUpRight": 0.9, "eyeWideLeft": 1.0,
                  "eyeWideRight": 1.0, "jawOpen": 0.62, "mouthFunnel": 0.45, "mouthPucker": 0.15,
                  "mouthUpperUpLeft": 0.25, "mouthUpperUpRight": 0.25},
    # a joyful shout: wide open with both rows of teeth and the tongue, brows high, eyes wide, cheeks up
    "excited": {"jawOpen": 0.66, "mouthSmileLeft": 0.75, "mouthSmileRight": 0.7, "mouthUpperUpLeft": 0.55,
                "mouthUpperUpRight": 0.55, "mouthLowerDownLeft": 0.45, "mouthLowerDownRight": 0.45,
                "eyeWideLeft": 0.7, "eyeWideRight": 0.75, "browInnerUp": 0.55, "browOuterUpLeft": 0.85,
                "browOuterUpRight": 0.8, "cheekSquintLeft": 0.35, "cheekSquintRight": 0.35},
    # grimace with anger: brows down and together, a squint, both rows of teeth clenched and shown, lips squared
    "frustrated": {"browDownLeft": 1.0, "browDownRight": 0.95, "eyeSquintLeft": 0.8, "eyeSquintRight": 0.75,
                   "mouthStretchLeft": 0.85, "mouthStretchRight": 0.8, "mouthUpperUpLeft": 0.85,
                   "mouthUpperUpRight": 0.8, "mouthLowerDownLeft": 0.6, "mouthLowerDownRight": 0.55,
                   "jawOpen": 0.03, "noseSneerLeft": 0.6, "noseSneerRight": 0.55, "cheekSquintLeft": 0.3,
                   "cheekSquintRight": 0.3},
    # one brow up and one down, a pursed mouth pushed to one side (the eyes look up and away on their bones)
    "thinking": {"browOuterUpLeft": 0.7, "browInnerUp": 0.2, "browDownRight": 0.4, "eyeSquintRight": 0.35,
                 "mouthRight": 0.5, "mouthPucker": 0.35, "mouthPressRight": 0.45, "mouthShrugLower": 0.35},
}
# Where the eyes look in each state (yaw to his left, pitch up), radians, for the review pictures and the engine.
GAZE = {"thinking": (0.32, 0.3), "suspicious": (-0.3, -0.02), "curious": (0.15, 0.08), "confident": (-0.1, 0.0),
        "disappointed": (0.05, -0.18)}

# Speech (8.6): five shapes that must be right. Each adds to the current state.
VISEMES: dict[str, dict[str, float]] = {
    "viseme_BMP": {"mouthPressLeft": 0.6, "mouthPressRight": 0.6, "mouthRollLower": 0.15, "mouthRollUpper": 0.1},
    "viseme_EE": {"mouthStretchLeft": 0.6, "mouthStretchRight": 0.6, "mouthSmileLeft": 0.25,
                  "mouthSmileRight": 0.25, "jawOpen": 0.12, "mouthUpperUpLeft": 0.25, "mouthUpperUpRight": 0.25,
                  "mouthLowerDownLeft": 0.2, "mouthLowerDownRight": 0.2},
    "viseme_OO": {"mouthPucker": 1.0, "mouthFunnel": 0.55, "jawOpen": 0.12},
    "viseme_FV": {"mouthRollLower": 1.0, "jawOpen": 0.04, "mouthUpperUpLeft": 0.55, "mouthUpperUpRight": 0.55},
    "viseme_AH": {"jawOpen": 0.6, "mouthLowerDownLeft": 0.25, "mouthLowerDownRight": 0.25,
                  "mouthUpperUpLeft": 0.1, "mouthUpperUpRight": 0.1},
}
SPEECH_STATES = ("happy", "frustrated")       # each talk shape is tested on top of these (8.6)

# Lids and brows are rebuilt for every key from these parameter changes (build_character.Expr), per side.
LIDBROW: dict[str, dict[str, float]] = {
    "eyeBlink": {"lid_up": -0.94, "lid_up_curve": 0.34, "lid_lo": 0.1, "lid_lo_curve": -0.1},
    "eyeWide": {"lid_up": 0.34, "lid_up_curve": -0.1},
    "eyeSquint": {"lid_up": -0.1},
    "browDown": {"brow_in": -0.07, "brow_out": -0.012, "brow_squeeze": 0.032, "brow_arch": -0.014, "lid_up": -0.07,
                 "lid_up_tilt": 0.13},
    "browOuterUp": {"brow_out": 0.09, "brow_in": 0.025, "brow_arch": 0.014, "lid_up": 0.05},
    "browInnerUp": {"brow_in": 0.085, "brow_out": -0.016, "brow_arch": -0.014, "lid_up": 0.02, "lid_up_tilt": -0.13},
    "noseSneer": {"brow_in": -0.015, "lid_lo": 0.08},
}
# The lower lid rises with these through the cheek's own field (build_character.lift_with_cheek), never by itself.
CHEEK_LIFT = ("cheekSquint", "eyeSquint", "mouthSmile")


def split_side(name: str) -> tuple[str, str | None]:
    if name.endswith("Left"):
        return name[:-4], "L"
    if name.endswith("Right"):
        return name[:-5], "R"
    return name, None


def sstep(e0, e1, x):
    """Smoothstep from e0 to e1 (e0 > e1 gives a falling edge); works on arrays."""
    t = np.clip((np.asarray(x, dtype=float) - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


class FaceRig:
    """The displacement fields of one head. `front_x`, `front_y`: the front of the lips, sampled before the mouth was
    cut (y of the skin on the mouth line for each x)."""

    def __init__(self, front_x: np.ndarray, front_y: np.ndarray):
        self.fx = np.asarray(front_x, dtype=float)
        self.fy = np.asarray(front_y, dtype=float)
        self.m = MOUTH

    # ------------------------------------------------------------ the mouth's own coordinates

    def yf(self, x):
        return np.interp(x, self.fx, self.fy)

    def zl(self, x):
        xc = np.clip(x, -self.m.w, self.m.w)
        return self.m.z + self.m.curve * xc * xc

    def gap(self, x):
        return self.m.g0 * np.sqrt(np.clip(1.0 - (np.asarray(x) / self.m.w) ** 2, 0.0, 1.0))

    def lip_coords(self, q):
        x, y, z = q[:, 0], q[:, 1], q[:, 2]
        xc = np.clip(x, -self.m.w, self.m.w)
        dy = y - self.yf(xc)
        dz = z - self.zl(xc)
        dx = np.maximum(np.abs(x) - self.m.w, 0.0)
        rho = np.sqrt(dx * dx + dy * dy + dz * dz)
        return xc, rho, dz > 0, dy

    def lip_w(self, q, width: float, which: str = "both", reach: float = 0.045):
        """1 on the lip edge (outer lip and the inside of the lip), falling to 0 at `width` from it and at `reach`
        beyond the corners."""
        xc, rho, upper, _dy = self.lip_coords(q)
        g = self.gap(xc)
        w = 1.0 - sstep(g / 2 + 0.003, g / 2 + width, rho)
        w = w * sstep(self.m.w + reach, self.m.w - 0.03, np.abs(q[:, 0]))
        if which == "u":
            w = w * upper
        elif which == "l":
            w = w * ~upper
        return w

    def corner_taper(self, x):
        """1 across the mouth, falling to 0 over the last 15 percent of the half width along a quarter circle: every
        opening ends in a rounded corner, never a vertical wall or a point."""
        k = np.clip((np.abs(x) - 0.85 * self.m.w) / (0.15 * self.m.w), 0.0, 1.0)
        return np.sqrt(1.0 - k * k)

    def side_w(self, q, centre: float = 0.0, soft: float = 0.05):
        """The character's left half: 1 on the left, 0.5 on the centre line, 0 on the right."""
        return sstep(centre - soft, centre + soft, q[:, 0])

    def corner_w(self, q, sigma: float = 0.075):
        k = np.array((self.m.w, float(self.yf(self.m.w)), float(self.zl(self.m.w))))
        d = np.linalg.norm(q - k, axis=1)
        deep = q[:, 1] - self.yf(np.clip(q[:, 0], -self.m.w, self.m.w))
        return np.exp(-(d / sigma) ** 2) * sstep(0.08, 0.02, deep)

    @staticmethod
    def blob_w(q, centre, sigma: float):
        d = np.linalg.norm(q - np.asarray(centre), axis=1)
        return np.exp(-(d / sigma) ** 2) * sstep(-0.04, -0.14, q[:, 1])

    def mouth_region_w(self, q):
        _xc, rho, _u, _dy = self.lip_coords(q)
        return 1.0 - sstep(0.03, 0.14, rho)

    def jaw_w(self, q):
        """The lower jaw and chin as one patch: below the lips and the mouth's inside, below a line from the corner
        up the cheek to the hinge; fading behind the hinge and in a long gradient down the neck."""
        m = self.m
        x, y, z = q[:, 0], q[:, 1], q[:, 2]
        t = np.clip((np.abs(x) - m.w) / (0.36 - m.w), 0.0, 1.0)
        z_split = self.zl(x) + t ** 1.3 * (m.hinge_z - m.z)
        band = 0.014 + 0.09 * t
        below = sstep(z_split + band / 2, z_split - band / 2, z)
        z_jaw_line = 0.03 + np.maximum(y + 0.2, 0.0) * 0.85
        neck = sstep(z_jaw_line - 0.14, z_jaw_line + 0.01, z)
        back = sstep(m.hinge_y + 0.07, m.hinge_y - 0.03, y)
        return below * neck * back

    def turn_jaw(self, p, angle):
        """Turn points about the hinge (an axis along x) by `angle` (per point), the chin going down and back."""
        m = self.m
        y = p[:, 1] - m.hinge_y
        z = p[:, 2] - m.hinge_z
        ca, sa = np.cos(angle), np.sin(angle)
        out = p.copy()
        out[:, 1] = m.hinge_y + y * ca - z * sa
        out[:, 2] = m.hinge_z + y * sa + z * ca
        return out

    # ------------------------------------------------------------ the fields

    def closure(self, q):
        """Bring the modelled lips together: upper lip down and lower lip up by half the opening."""
        xc, _rho, upper, _dy = self.lip_coords(q)
        g = self.gap(xc)
        w = self.lip_w(q, 0.05)
        d = np.zeros_like(q)
        d[:, 2] = np.where(upper, -1.0, 1.0) * (g / 2) * w
        return d

    def field_left(self, base: str, q):
        """Fields that ride on the jaw, for the character's left (sx = +1)."""
        n = len(q)
        v = np.zeros((n, 3))

        def add(w, vec):
            v[:] += np.asarray(w)[:, None] * np.asarray(vec)[None, :]

        side = self.side_w(q)
        if base == "mouthSmile":
            add(self.corner_w(q), (0.03, 0.03, 0.058))
            add(self.blob_w(q, (0.21, -0.29, 0.31), 0.1), (0.006, -0.014, 0.034))
        elif base == "mouthFrown":
            add(self.corner_w(q), (0.01, 0.0, -0.052))
            add(self.lip_w(q, 0.06, "l") * self.side_w(q, 0.07), (0.0, -0.006, -0.012))
        elif base == "mouthStretch":
            add(self.corner_w(q), (0.048, 0.022, -0.022))
        elif base == "mouthDimple":
            add(self.corner_w(q), (0.012, 0.034, 0.006))
        elif base == "mouthUpperUp":
            add(self.lip_w(q, 0.075, "u") * side * self.corner_taper(q[:, 0]), (0.0, -0.004, 0.046))
        elif base == "mouthLowerDown":
            add(self.lip_w(q, 0.075, "l") * side * self.corner_taper(q[:, 0]), (0.0, -0.004, -0.046))
        elif base == "mouthPress":
            _xc, _rho, upper, _dy = self.lip_coords(q)
            w = self.lip_w(q, 0.035) * side
            v[:, 1] += 0.008 * w
            v[:, 2] += np.where(upper, -0.005, 0.005) * w
        elif base == "mouth":                      # mouthLeft: the whole mouth towards his left
            add(self.mouth_region_w(q) * sstep(0.14, 0.04, self.lip_coords(q)[3]), (0.05, 0.004, 0.0))
        elif base == "cheekSquint":
            add(self.blob_w(q, (0.17, -0.41, 0.37), 0.07), (0.0, -0.03, 0.05))
        elif base == "eyeSquint":                  # the skin under the eye rises with the lower lid
            add(self.blob_w(q, (0.17, -0.37, 0.355), 0.055), (0.0, -0.024, 0.04))
        elif base == "noseSneer":
            add(self.blob_w(q, (0.06, -0.35, 0.33), 0.045), (0.004, -0.004, 0.026))
            add(self.lip_w(q, 0.08, "u") * self.side_w(q, 0.04, 0.04), (0.0, 0.0, 0.01))
        return v

    def field_sym(self, name: str, q):
        n = len(q)
        v = np.zeros((n, 3))
        x = q[:, 0]
        if name == "mouthPucker":
            w = self.lip_w(q, 0.08) + self.corner_w(q) + self.corner_w(q * MIRROR)
            w = np.clip(w, 0, 1)
            v[:, 0] = -0.42 * np.clip(x, -0.2, 0.2) * w
            v[:, 1] = -0.045 * w
        elif name == "mouthFunnel":
            w = np.clip(self.lip_w(q, 0.07) + self.corner_w(q) + self.corner_w(q * MIRROR), 0, 1)
            v[:, 0] = -0.25 * np.clip(x, -0.2, 0.2) * w
            v[:, 1] = -0.03 * w
            open_ = 0.032 * np.clip(1 - (x / self.m.w) ** 2, 0, 1)
            v[:, 2] += open_ * self.lip_w(q, 0.05, "u") - open_ * self.lip_w(q, 0.05, "l")
        elif name == "mouthRollLower":
            w = self.lip_w(q, 0.045, "l")
            v += w[:, None] * np.array((0.0, 0.036, -0.006))
        elif name == "mouthRollUpper":
            w = self.lip_w(q, 0.045, "u")
            v += w[:, None] * np.array((0.0, 0.03, -0.012))
        elif name == "mouthShrugLower":
            v += self.lip_w(q, 0.12, "l")[:, None] * np.array((0.0, -0.018, 0.022))
        elif name == "mouthShrugUpper":
            v += self.lip_w(q, 0.08, "u")[:, None] * np.array((0.0, -0.012, 0.018))
        elif name == "cheekPuff":
            for sx in (1.0, -1.0):
                v += self.blob_w(q * np.array((sx, 1, 1)), (0.22, -0.25, 0.25), 0.1)[:, None] * \
                    np.array((0.035 * sx, -0.01, 0.0))
        return v

    def single(self, name: str, q):
        """The jaw-riding field of one single action, at points q."""
        base, side = split_side(name)
        if side == "L":
            return self.field_left(base, q)
        if side == "R":
            return self.field_left(base, q * MIRROR) * MIRROR
        return self.field_sym(name, q)

    # ------------------------------------------------------------ positions for a mix of single actions

    def jaw_amount(self, P: dict) -> float:
        return P.get("jawOpen", 0.0) + 0.3 * P.get("tongueOut", 0.0)

    def skin(self, q, P: dict, jaw_w=None):
        """Head-local positions of skin points q (modelled positions) for the mix P."""
        if jaw_w is None:
            jaw_w = self.jaw_w(q)
        p = q + self.closure(q)
        for name, w in P.items():
            if w == 0.0 or name in ("jawOpen", "mouthClose", "jawLeft", "jawRight", "jawForward", "tongueOut"):
                continue
            base, _side = split_side(name)
            if base.startswith(("eyeBlink", "eyeWide", "eyeLook", "brow")):
                continue
            p = p + w * self.single(name, q)
        if P.get("tongueOut", 0.0):
            p = p + P["tongueOut"] * 0.35 * (self.single("mouthLowerDownLeft", q) + self.single("mouthLowerDownRight", q))
        turned = self.turn_jaw(p, self.m.jaw_angle * self.jaw_amount(P) * jaw_w)
        # at the corners the lower lip stays with the upper one, so the opening tapers to a rounded corner
        seal = (1.0 - self.corner_taper(q[:, 0])) * self.lip_w(q, 0.045, "l", reach=0.05)
        p = turned - (turned - p) * seal[:, None]
        p = p + self.after_turn(q, P, jaw_w)
        return p

    def after_turn(self, q, P: dict, jaw_w):
        v = np.zeros_like(q)
        if P.get("mouthClose", 0.0):
            # only the lower lip's loops, with a short falloff: exactly the negative of their own jaw movement, so
            # jawOpen + mouthClose cancels on the lips and leaves the cheek alone
            p0 = q + self.closure(q)
            full = self.turn_jaw(p0, self.m.jaw_angle * jaw_w) - p0
            v -= P["mouthClose"] * full * self.lip_w(q, 0.035, "l", reach=0.01)[:, None]
        v[:, 0] += 0.035 * (P.get("jawLeft", 0.0) - P.get("jawRight", 0.0)) * jaw_w
        v[:, 1] -= 0.035 * P.get("jawForward", 0.0) * jaw_w
        return v

    def upper_band(self, q, P: dict):
        """The upper tooth band is drawn, not anatomical: its ends rise with a smile so the grin is a white crescent
        that fills the opening to its tips."""
        p = q.copy()
        x = q[:, 0]
        lift = P.get("mouthSmileLeft", 0.0) * np.clip(x / 0.11, 0, 1) ** 2 +             P.get("mouthSmileRight", 0.0) * np.clip(-x / 0.11, 0, 1) ** 2
        p[:, 2] += 0.045 * lift
        p[:, 1] -= 0.012 * lift
        # in a small opening the band tucks up behind the upper lip, so no grey sliver shows: the opening is read
        # from the same keys (the jaw and the lower lip); a grin or a lip raised on purpose keeps the band showing
        opening = P.get("jawOpen", 0.0) + 0.25 * (P.get("mouthLowerDownLeft", 0.0) + P.get("mouthLowerDownRight", 0.0))             + 0.3 * P.get("tongueOut", 0.0)
        show = min(1.0, max(0.5 * (P.get("mouthSmileLeft", 0.0) + P.get("mouthSmileRight", 0.0)),
                            (P.get("mouthUpperUpLeft", 0.0) + P.get("mouthUpperUpRight", 0.0)) / 2 / 0.5))
        p[:, 2] += BAND_TUCK * max(0.0, 1.0 - opening / 0.26) * (1.0 - show)
        return p

    def lower_parts(self, q, P: dict, tongue: bool):
        """Lower teeth, gum and tongue: they turn with the jaw as a whole (weight 1); the tongue also slides out."""
        p = q.copy()
        if tongue and P.get("tongueOut", 0.0):
            tip = sstep(-0.12, -0.29, q[:, 1])
            p = p + P["tongueOut"] * (0.45 + 0.55 * tip)[:, None] * np.array((0.0, -0.13, -0.008))
        ones = np.ones(len(q))
        p = self.turn_jaw(p, self.m.jaw_angle * self.jaw_amount(P) * ones)
        p[:, 0] += 0.035 * (P.get("jawLeft", 0.0) - P.get("jawRight", 0.0))
        p[:, 1] -= 0.035 * P.get("jawForward", 0.0)
        return p

    # ------------------------------------------------------------ talk shapes on top of a state

    def lip_edges(self, n: int = 41):
        xs = np.linspace(-self.m.w * 0.96, self.m.w * 0.96, n)
        y = self.yf(xs)
        z = self.zl(xs)
        g = self.gap(xs)
        upper = np.stack((xs, y, z + g / 2 + 0.001), axis=1)
        lower = np.stack((xs, y, z - g / 2 - 0.001), axis=1)
        return xs, upper, lower

    def target_mix(self, state: dict, viseme: str) -> dict:
        """The mix a talk shape needs on top of a state before any sealing: B, M, P and F, V close the jaw; OO
        overrides the state's spread of the corners; EE and AH cap the sum."""
        P = dict(state)
        for k, w in VISEMES[viseme].items():
            P[k] = P.get(k, 0.0) + w
        if viseme == "viseme_BMP":
            P["jawOpen"] = min(P.get("jawOpen", 0.0), 0.03)
            for k in ("mouthUpperUpLeft", "mouthUpperUpRight", "mouthLowerDownLeft", "mouthLowerDownRight"):
                P[k] = P.get(k, 0.0) * 0.25
        elif viseme == "viseme_FV":
            P["jawOpen"] = min(P.get("jawOpen", 0.0), 0.08)
            for k in ("mouthLowerDownLeft", "mouthLowerDownRight"):
                P[k] = 0.0
        elif viseme == "viseme_OO":
            P["jawOpen"] = min(P.get("jawOpen", 0.0), 0.2)
            for k in ("mouthSmileLeft", "mouthSmileRight", "mouthStretchLeft", "mouthStretchRight",
                      "mouthDimpleLeft", "mouthDimpleRight", "mouthUpperUpLeft", "mouthUpperUpRight",
                      "mouthLowerDownLeft", "mouthLowerDownRight"):
                if k in P:
                    P[k] = state.get(k, 0.0) * 0.2
        elif viseme == "viseme_EE":
            P["jawOpen"] = min(P.get("jawOpen", 0.0), 0.16)
            for k in ("mouthSmileLeft", "mouthSmileRight", "mouthStretchLeft", "mouthStretchRight",
                      "mouthUpperUpLeft", "mouthUpperUpRight", "mouthLowerDownLeft", "mouthLowerDownRight"):
                if k in P:
                    P[k] = min(P[k], 1.0)
        elif viseme == "viseme_AH":
            P["jawOpen"] = min(max(P.get("jawOpen", 0.0), 0.6), 0.66)
        return P

    def seal(self, q, P: dict):
        """Head-local moves that close the lips of mix P along their whole length (B, M, P)."""
        xs, eu, el = self.lip_edges()
        jw_u, jw_l = self.jaw_w(eu), self.jaw_w(el)
        sep = self.skin(eu, P, jw_u) - self.skin(el, P, jw_l)          # upper edge minus lower edge, per x
        xc, _rho, upper, _dy = self.lip_coords(q)
        s = np.stack([np.interp(xc, xs, sep[:, i]) for i in range(3)], axis=1)
        w = self.lip_w(q, 0.06)
        return np.where(upper[:, None], -0.5, 0.5) * s * w[:, None]

    def tuck(self, q, P: dict, upper_teeth_edge):
        """Head-local moves that bring the lower lip of mix P under the upper teeth (F, V). `upper_teeth_edge`
        gives, for each x, the point just in front of and below the upper incisors' edge."""
        xs, _eu, el = self.lip_edges()
        now = self.skin(el, P, self.jaw_w(el))
        want = upper_teeth_edge(xs)
        delta = want - now
        fade = sstep(0.11, 0.06, np.abs(xs))
        delta = delta * fade[:, None]
        xc, _rho, _upper, _dy = self.lip_coords(q)
        d = np.stack([np.interp(xc, xs, delta[:, i]) for i in range(3)], axis=1)
        return d * self.lip_w(q, 0.06, "l")[:, None]
