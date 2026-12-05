"""Fridge Wars phase 2 prototype assets: one cooking station, the food set, the fridge, floor texture, studio light.

Run headless from the repository root:
    "C:/Program Files/Blender Foundation/Blender 4.5/blender.exe" -b --factory-startup -P art/kitchen/build_prototype.py

Writes to web/public/assets/kitchen/: station.glb, food.glb, fridge.glb, textures/floor_planks.png,
env/studio.hdr. Blender works in metres with z up; the glTF export turns it to y up (fronts face +z in the browser).

Style (the game's art direction): toy-like chunkiness. Worktops 7.5 cm thick with a 2 cm rounded edge,
handles 2.8 cm thick on fat posts, an oversized tap, knobs, burners and boards about 1.3 to 1.5 times real size, every
hard edge bevelled so it catches a highlight.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitlib as k  # noqa: E402

W, D = 0.9, 0.72           # module width and depth
PLINTH, BODY = 0.08, 0.85  # plinth top, carcass top
TOP_T = 0.075              # worktop thickness
TOP = BODY + TOP_T         # worktop surface height
FRAME, GAP, PROUD = 0.045, 0.014, 0.014


def materials() -> dict:
    walnut = k.soft_grain("walnut", "#62391F", "#45271A", seed=3, lines_per_tile=12, contrast=0.32)
    walnut_dark = k.soft_grain("walnut_dark", "#4A2A18", "#331C10", seed=4, lines_per_tile=12, contrast=0.25)
    board = k.soft_grain("board", "#C48A52", "#9E6638", seed=5, lines_per_tile=9, contrast=0.3)
    mill = k.soft_grain("mill", "#7A4A2C", "#4E2C18", seed=8, lines_per_tile=20, contrast=0.3)
    return {
        "walnut": k.material("Walnut", "#ffffff", rough=0.5, image=walnut),
        "walnut_dark": k.material("WalnutDark", "#ffffff", rough=0.6, image=walnut_dark),
        "frame": k.material("CharcoalFrame", "#5E616B", rough=0.38, metal=0.55),
        "plinth": k.material("Plinth", "#24252B", rough=0.7),
        "steel": k.material("BrushedSteel", "#C6CAD0", rough=0.45, metal=0.8),
        "chrome": k.material("Chrome", "#E6EAF0", rough=0.16, metal=1.0),
        "glass_black": k.material("BlackGlass", "#121317", rough=0.12, coat=1.0),
        "burner": k.material("BurnerRing", "#EDE8E0", rough=0.35, emission="#FFE6C8", strength=0.1),
        "basin": k.material("Basin", "#3C4048", rough=0.4, metal=0.6),
        "oven_window": k.material("OvenWindow", "#1E1612", rough=0.12, coat=1.0, emission="#FF9A3C", strength=0.05),
        "purple": k.material("CrockPurple", "#7350A0", rough=0.42, coat=0.4),
        "oil": k.material("OilGlass", "#F7B81E", rough=0.14, coat=1.0),
        "mill": k.material("MillWood", "#ffffff", rough=0.45, image=mill),
        "board": k.material("BoardWood", "#ffffff", rough=0.55, image=board),
        "spoon": k.material("SpoonWood", "#DDA468", rough=0.55),
        "black_plastic": k.material("BlackPlastic", "#2A2B31", rough=0.45),
        "plate": k.material("PlateWhite", "#F6F2EA", rough=0.25, coat=0.6),
        "crate": k.material("CrateWhite", "#EFE8DC", rough=0.7),
        "bin_red": k.material("BinRed", "#E0342A", rough=0.3, coat=0.6),
        "bin_amber": k.material("BinAmber", "#F7A53A", rough=0.3, coat=0.6),
        "towel": k.material("TowelRed", "#E24B3B", rough=0.85),
        "towel_stripe": k.material("TowelStripe", "#F5EFE6", rough=0.85),
        "pot": k.material("PotSteel", "#D5D9DF", rough=0.3, metal=0.9),
    }


# ---------------------------------------------------------------- the cooking station


def handle(name, a, b, m, col, radius=0.014, post=0.012, standoff=0.05):
    """A chunky bar handle from a to b (points on the door face), standing off on two fat rounded posts."""
    a, b = Vector(a), Vector(b)
    mid = (a + b) / 2
    length = (b - a).length
    direction = (b - a).normalized()
    out = Vector((0, -standoff, 0))
    bar = k.cylinder(name, radius, length + radius * 2, mid + out, m["chrome"], col, segments=20, bevel=radius * 0.9)
    bar.rotation_euler = direction.to_track_quat("Z", "Y").to_euler()
    for i, p in enumerate((a + direction * 0.03, b - direction * 0.03)):
        k.cylinder(f"{name}_post{i}", post, standoff, p + out / 2, m["chrome"], col, segments=16, bevel=0.004,
                   rot=(math.pi / 2, 0, 0))
    return bar


def carcass(i, x0, m, col):
    cx = x0 + W / 2
    k.box(f"carcass_{i}", (W, D, BODY - PLINTH), (cx, 0, PLINTH + (BODY - PLINTH) / 2), m["frame"], col, bevel=0.01)
    k.box(f"plinth_{i}", (W - 0.02, D - 0.1, PLINTH), (cx, 0.05, PLINTH / 2), m["plinth"], col, bevel=0.004)
    return cx


def front_panel(name, cx, z0, z1, width, m, col):
    h = z1 - z0
    return k.box(name, (width, 0.026, h), (cx, -D / 2 - PROUD / 2, z0 + h / 2), m["walnut"], col, bevel=0.009,
                 segments=3, uv_scale=1.3)


def module_doors(i, x0, m, col):
    cx = carcass(i, x0, m, col)
    z0, z1 = PLINTH + FRAME, BODY - FRAME
    door_w = (W - 2 * FRAME - GAP) / 2
    face = -D / 2 - PROUD - 0.013
    for side in (-1, 1):
        dx = side * (GAP / 2 + door_w / 2)
        front_panel(f"door_{i}_{side}", cx + dx, z0, z1, door_w, m, col)
        hx = cx + side * (GAP / 2 + 0.06)
        handle(f"door_handle_{i}_{side}", (hx, face, z1 - 0.07), (hx, face, z1 - 0.33), m, col)


def module_drawers(i, x0, m, col):
    cx = carcass(i, x0, m, col)
    z0, z1 = PLINTH + FRAME, BODY - FRAME
    mid = z0 + (z1 - z0) * 0.48
    face = -D / 2 - PROUD - 0.013
    front_panel(f"drawer_{i}_low", cx, z0, mid - GAP / 2, W - 2 * FRAME, m, col)
    front_panel(f"drawer_{i}_high", cx, mid + GAP / 2, z1, W - 2 * FRAME, m, col)
    handle(f"drawer_handle_{i}_low", (cx - 0.17, face, mid - 0.08), (cx + 0.17, face, mid - 0.08), m, col)
    handle(f"drawer_handle_{i}_high", (cx - 0.17, face, z1 - 0.08), (cx + 0.17, face, z1 - 0.08), m, col)


def module_oven(i, x0, m, col):
    cx = carcass(i, x0, m, col)
    z0, z1 = PLINTH + FRAME, BODY - FRAME
    fascia = z1 - 0.11
    k.box(f"oven_door_{i}", (W - 2 * FRAME, 0.04, fascia - GAP - z0), (cx, -D / 2 - 0.02,
          z0 + (fascia - GAP - z0) / 2), m["steel"], col, bevel=0.012)
    k.box(f"oven_window_{i}", (W - 2 * FRAME - 0.18, 0.012, (fascia - z0) * 0.48),
          (cx, -D / 2 - 0.042, z0 + (fascia - z0) * 0.42), m["oven_window"], col, bevel=0.02, segments=4)
    face = -D / 2 - 0.04
    handle(f"oven_handle_{i}", (cx - 0.3, face, fascia - 0.065), (cx + 0.3, face, fascia - 0.065), m, col,
           radius=0.015)
    for j in range(4):                                  # four chunky chrome control knobs
        kx = cx - 0.28 + j * 0.187
        k.cylinder(f"knob_{i}_{j}", 0.035, 0.045, (kx, -D / 2 - 0.022, fascia + 0.052), m["chrome"], col,
                   segments=28, bevel=0.008, rot=(math.pi / 2, 0, 0))
        k.box(f"knob_mark_{i}_{j}", (0.007, 0.01, 0.03), (kx, -D / 2 - 0.046, fascia + 0.064), m["plinth"], col,
              bevel=0.002)
    towel = k.box(f"towel_{i}", (0.22, 0.016, 0.32), (cx + 0.13, face - 0.07, fascia - 0.22), m["towel"], col,
                  bevel=0.006)
    k.subdivide(towel, 1)
    for s in range(3):
        k.box(f"towel_stripe_{i}_{s}", (0.222, 0.018, 0.018), (cx + 0.13, face - 0.07, fascia - 0.33 + s * 0.045),
              m["towel_stripe"], col, bevel=0.003)


def module_shelf(i, x0, m, col):
    """An open module: a frame box with no front, a walnut back, a shelf, plates and a crate inside."""
    cx = x0 + W / 2
    t = FRAME
    z0, z1 = PLINTH, BODY
    k.box(f"plinth_{i}", (W - 0.02, D - 0.1, PLINTH), (cx, 0.05, PLINTH / 2), m["plinth"], col, bevel=0.004)
    for name, size, loc in (("l", (t, D, z1 - z0), (x0 + t / 2, 0, (z0 + z1) / 2)),
                            ("r", (t, D, z1 - z0), (x0 + W - t / 2, 0, (z0 + z1) / 2)),
                            ("b", (W, D, t), (cx, 0, z0 + t / 2)),
                            ("t", (W, D, t), (cx, 0, z1 - t / 2)),
                            ("back", (W, t, z1 - z0), (cx, D / 2 - t / 2, (z0 + z1) / 2))):
        k.box(f"shelf_frame_{i}_{name}", size, loc, m["frame"], col, bevel=0.01)
    k.box(f"shelf_back_{i}", (W - 2 * t, 0.012, z1 - z0 - 2 * t), (cx, D / 2 - t - 0.006, (z0 + z1) / 2),
          m["walnut_dark"], col, bevel=0.0, uv_scale=1.3)
    mid = (z0 + z1) / 2
    k.box(f"shelf_board_{i}", (W - 2 * t, D - t - 0.03, 0.03), (cx, -0.01, mid), m["walnut"], col, bevel=0.008)
    for p in range(7):
        k.cylinder(f"plate_{i}_{p}", 0.125, 0.016, (cx - 0.17, -0.08, z0 + t + 0.009 + p * 0.018), m["plate"],
                   col, segments=40, bevel=0.006, radius2=0.135)
    k.box(f"crate_{i}", (0.3, 0.26, 0.17), (cx + 0.16, -0.04, z0 + t + 0.085), m["crate"], col, bevel=0.014)
    for p in range(3):
        k.lathe(f"bowl_{i}_{p}", [(0.0, 0.0), (0.06, 0.0), (0.09, 0.04), (0.1, 0.07), (0.085, 0.07), (0.075, 0.045),
                                  (0.0, 0.025)], (cx - 0.14 + p * 0.0, -0.06, mid + 0.015 + p * 0.03), m["plate"],
                col, segments=32)
    k.box(f"jar_{i}", (0.1, 0.1, 0.16), (cx + 0.18, -0.06, mid + 0.095), m["oil"], col, bevel=0.03, segments=4)


def worktop(x_start, x_end, sink_x, hob_x, m, col):
    length = x_end - x_start + 0.08
    top = k.box("worktop", (length, D + 0.08, TOP_T), ((x_start + x_end) / 2, 0, BODY + TOP_T / 2), m["steel"], col,
                bevel=0.02, segments=5, uv_scale=2.0)
    cutter = k.box("sink_cutter", (0.54, 0.44, 0.3), (sink_x, 0.0, TOP), m["steel"], col, bevel=0.0)
    mod = top.modifiers.new("SinkHole", "BOOLEAN")      # after the bevel: the outer edge rounds, the hole stays crisp
    mod.object, mod.operation, mod.solver = cutter, "DIFFERENCE", "EXACT"
    cutter.hide_set(True)
    cutter.hide_render = True
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=Vector((0.52, 0.42, 0.22)), verts=bm.verts)
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.normal.z > 0.9], context="FACES")
    bmesh.ops.reverse_faces(bm, faces=bm.faces)
    basin = k.mesh_object("sink_basin", bm, m["basin"], col, bevel=0.04, segments=4)
    basin.location = (sink_x, 0.0, TOP - 0.11)
    k.cylinder("sink_drain", 0.045, 0.008, (sink_x, 0.05, TOP - 0.219), m["chrome"], col, segments=28)
    ty = 0.27                                            # an oversized gooseneck tap on a fat base
    k.cylinder("tap_base", 0.052, 0.07, (sink_x, ty, TOP + 0.035), m["chrome"], col, segments=28, bevel=0.014)
    k.tube("tap_neck", [(sink_x, ty, TOP + 0.06), (sink_x, ty, TOP + 0.34), (sink_x, ty - 0.12, TOP + 0.46),
                        (sink_x, ty - 0.24, TOP + 0.38), (sink_x, ty - 0.25, TOP + 0.28)], 0.028, m["chrome"], col)
    lever = k.cylinder("tap_lever", 0.016, 0.13, (sink_x + 0.07, ty, TOP + 0.13), m["chrome"], col, segments=16,
                       rot=(0, math.radians(68), 0), bevel=0.006)
    k.subdivide(lever, 1)
    k.box("hob_glass", (0.7, 0.58, 0.016), (hob_x, 0.0, TOP + 0.006), m["glass_black"], col, bevel=0.014)
    for j, (dx, dy, r) in enumerate(((-0.17, -0.13, 0.085), (0.16, -0.13, 0.12), (-0.16, 0.14, 0.12),
                                     (0.17, 0.14, 0.085))):
        k.torus(f"burner_{j}", r, 0.008, (hob_x + dx, dy, TOP + 0.015), m["burner"], col)
        k.torus(f"burner_in_{j}", r * 0.55, 0.007, (hob_x + dx, dy, TOP + 0.015), m["burner"], col)
    return top


def props(x_start, x_end, sink_x, hob_x, m, col):
    cx, cy = x_start + 0.34, 0.16                       # a big utensil crock full of tools
    k.lathe("crock", [(0.0, 0.0), (0.09, 0.0), (0.095, 0.015), (0.098, 0.22), (0.106, 0.24), (0.088, 0.244),
                      (0.086, 0.03), (0.0, 0.03)], (cx, cy, TOP), m["purple"], col, segments=40)
    for j in range(3):
        k.torus(f"crock_band_{j}", 0.1, 0.006, (cx, cy, TOP + 0.05 + j * 0.065), m["purple"], col)
    tools = (("spoon", m["spoon"], 0.02, -0.02, 0.14), ("spatula", m["black_plastic"], -0.025, 0.01, -0.16),
             ("whisk", m["chrome"], 0.0, 0.03, 0.05))
    for name, mat, dx, dy, tilt in tools:
        k.cylinder(f"tool_{name}", 0.012, 0.34, (cx + dx, cy + dy, TOP + 0.27), mat, col, segments=14,
                   rot=(tilt, tilt * 0.6, 0), bevel=0.005)
        top = (cx + dx + math.sin(tilt * 0.6) * 0.17, cy + dy - math.sin(tilt) * 0.17, TOP + 0.44)
        if name == "spoon":
            head = k.lathe("tool_spoon_head", [(0.0, 0.0), (0.035, 0.014), (0.04, 0.05), (0.0, 0.07)], top, mat, col,
                           segments=20)
            head.scale = (1.0, 0.45, 1.0)
        elif name == "spatula":
            k.box("tool_spatula_blade", (0.09, 0.012, 0.11), top, mat, col, bevel=0.01)
        else:
            for w in range(3):
                k.torus(f"tool_whisk_loop_{w}", 0.036, 0.0028, (top[0], top[1], top[2] + 0.02), m["chrome"], col,
                        rot=(math.pi / 2, 0, w * math.pi / 3), major_segments=24, minor_segments=6)
    k.lathe("oil_bottle", [(0.0, 0.0), (0.055, 0.0), (0.058, 0.015), (0.058, 0.2), (0.042, 0.255), (0.02, 0.275),
                           (0.02, 0.31), (0.0, 0.31)], (x_start + 0.62, 0.22, TOP), m["oil"], col, segments=32)
    k.cylinder("oil_pourer", 0.009, 0.07, (x_start + 0.62, 0.21, TOP + 0.34), m["chrome"], col, segments=12,
               rot=(math.radians(-25), 0, 0))
    k.lathe("pepper_mill", [(0.0, 0.0), (0.045, 0.0), (0.047, 0.03), (0.036, 0.1), (0.042, 0.21), (0.05, 0.24),
                            (0.042, 0.265), (0.02, 0.285), (0.0, 0.29)], (hob_x + 0.47, 0.22, TOP), m["mill"], col)
    k.lathe("salt_mill", [(0.0, 0.0), (0.04, 0.0), (0.042, 0.03), (0.031, 0.085), (0.037, 0.17), (0.042, 0.19),
                          (0.035, 0.21), (0.017, 0.225), (0.0, 0.23)], (hob_x + 0.57, 0.19, TOP), m["walnut"], col)
    board = k.box("chopping_board", (0.52, 0.34, 0.04), (sink_x + 0.64, -0.06, TOP + 0.02), m["board"], col,
                  bevel=0.025, segments=5, uv_scale=1.1)
    board.rotation_euler.z = math.radians(-7)
    k.box("chopping_board_handle", (0.14, 0.09, 0.04), (sink_x + 0.95, -0.1, TOP + 0.02), m["board"], col,
          bevel=0.025, segments=5, rot_z=math.radians(-7))
    # a pot on the back burner and a frying pan on the front one
    k.lathe("pot", [(0.0, 0.0), (0.13, 0.0), (0.14, 0.02), (0.14, 0.15), (0.15, 0.16), (0.142, 0.165),
                    (0.13, 0.16), (0.13, 0.015), (0.0, 0.015)], (hob_x - 0.16, 0.14, TOP + 0.015), m["pot"], col,
            segments=40)
    k.lathe("pot_lid", [(0.0, 0.06), (0.03, 0.058), (0.035, 0.045), (0.05, 0.035), (0.145, 0.0), (0.0, 0.0)],
            (hob_x - 0.16, 0.14, TOP + 0.175), m["pot"], col, segments=40)
    for side in (-1, 1):
        k.box(f"pot_handle_{side}", (0.07, 0.04, 0.025), (hob_x - 0.16 + side * 0.17, 0.14, TOP + 0.14),
              m["black_plastic"], col, bevel=0.012)
    k.lathe("pan", [(0.0, 0.0), (0.13, 0.0), (0.15, 0.04), (0.155, 0.05), (0.145, 0.05), (0.126, 0.012),
                    (0.0, 0.012)], (hob_x + 0.17, -0.13, TOP + 0.015), m["black_plastic"], col, segments=40)
    k.cylinder("pan_handle", 0.02, 0.26, (hob_x + 0.43, -0.2, TOP + 0.05), m["black_plastic"], col, segments=16,
               rot=(0, math.radians(84), math.radians(-15)), bevel=0.008)
    # row-end bins, about worktop height, with smooth chrome dome lids
    for name, mat, x in (("bin_red", m["bin_red"], x_end + 0.32), ("bin_amber", m["bin_amber"], x_start - 0.32)):
        k.cylinder(name, 0.24, 0.84, (x, 0.0, 0.42), mat, col, segments=48, bevel=0.03)
        k.lathe(f"{name}_lid", [(0.0, 0.0), (0.246, 0.0), (0.248, 0.035)] +
                [(0.248 * math.cos(a), 0.035 + 0.13 * math.sin(a)) for a in np.linspace(0.15, math.pi / 2, 10)],
                (x, 0.0, 0.84), m["chrome"], col, segments=64)
        k.box(f"{name}_pedal", (0.13, 0.08, 0.03), (x, -0.27, 0.04), m["chrome"], col, bevel=0.012)


def build_station() -> list:
    k.reset_materials()
    m = materials()
    col = k.collection("station")
    builders = [module_drawers, module_oven, module_doors, module_doors, module_shelf]
    x_start = -len(builders) * W / 2
    for i, build in enumerate(builders):
        build(i, x_start + i * W, m, col)
    x_end = x_start + len(builders) * W
    hob_x = x_start + 1.5 * W
    sink_x = x_start + 2.5 * W
    worktop(x_start, x_end, sink_x, hob_x, m, col)
    props(x_start, x_end, sink_x, hob_x, m, col)
    k.empty("socket_hob_front_right", (hob_x + 0.17, -0.13, TOP + 0.03), col)
    k.empty("socket_board", (sink_x + 0.62, -0.06, TOP + 0.04), col)
    k.empty("socket_chef", (hob_x + 0.4, -D / 2 - 0.55, 0.0), col)
    return [o for o in col.objects if not o.name.startswith("sink_cutter")]


# ---------------------------------------------------------------- food (one mesh per food, instanced by the page)


def cyl_uv(bm: bmesh.types.BMesh, length: float, axis: int = 2) -> None:
    """Wrap UVs around a long food (u around, v along), so kernel and ridge textures run the right way."""
    uv = bm.loops.layers.uv.verify()
    a, b = [(1, 2), (0, 2), (0, 1)][axis]
    for face in bm.faces:
        for loop in face.loops:
            co = loop.vert.co
            loop[uv].uv = ((math.atan2(co[b], co[a]) / (2 * math.pi)) % 1.0, co[axis] / length + 0.5)


def normal_from_height(height: np.ndarray, strength: float) -> np.ndarray:
    dy, dx = np.gradient(height)
    n = np.dstack([-dx * strength, dy * strength, np.ones_like(height)])
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    return n * 0.5 + 0.5


def food_textures() -> dict:
    s = 256
    u = np.linspace(0, 1, s, endpoint=False)[None, :]
    v = np.linspace(0, 1, s, endpoint=False)[:, None]
    kernels = np.clip(np.abs(np.sin(u * math.pi * 14)) * np.abs(np.sin((v + (np.floor(u * 14) % 2) * 0.03)
                                                                         * math.pi * 22)), 0, 1) ** 0.45
    corn_rgb = np.array(k.hex_srgb("#E9A817"))[None, None] * (1 - kernels[..., None]) + \
        np.array(k.hex_srgb("#FFD93A"))[None, None] * kernels[..., None]
    ridges = (np.sin(v * math.pi * 26) * 0.5 + 0.5) ** 3 * np.ones_like(u)
    bumps = np.zeros((s, s))
    rng = np.random.default_rng(4)
    yy, xx = np.mgrid[0:s, 0:s]
    for _ in range(70):
        cx, cy = rng.random() * s, rng.random() * s
        bumps += np.exp(-(((xx - cx) ** 2 + (yy - cy) ** 2) / 18.0))
    cuc_rgb = np.array(k.hex_srgb("#2F8F38"))[None, None] * np.ones((s, s, 1))
    stripe = (np.sin(u * math.pi * 12) * 0.5 + 0.5) ** 4
    cuc_rgb = cuc_rgb * (1 - 0.25 * stripe[..., None]) + np.array(k.hex_srgb("#7CC24E")) * 0.25 * stripe[..., None]
    return {
        "corn": k.image_from_array("corn_kernels", corn_rgb),
        "corn_n": k.image_from_array("corn_normal", normal_from_height(kernels, 3.0)),
        "carrot_n": k.image_from_array("carrot_normal", normal_from_height(ridges, 1.6)),
        "cucumber": k.image_from_array("cucumber_skin", cuc_rgb),
        "cucumber_n": k.image_from_array("cucumber_normal", normal_from_height(bumps, 2.0)),
    }


def sphere_bm(radius, segments=24, rings=12):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=segments, v_segments=rings, radius=radius)
    return bm


def deform(bm, fn):
    for v in bm.verts:
        v.co = fn(v.co.copy())
    return bm


def leaves(prefix, parent_obj, count, length, width, at, tilt, mat, col, droop=0.0):
    for j in range(count):
        leaf = k.box(f"{prefix}{j}", (length, width, 0.004), (0, 0, 0), mat, col, bevel=0.0035)
        a = j * 2 * math.pi / count
        leaf.location = (at[0] + math.cos(a) * length * 0.45, at[1] + math.sin(a) * length * 0.45, at[2])
        leaf.rotation_euler = (0, math.radians(tilt), a)
        k.subdivide(leaf, 1)
        k.parent(leaf, parent_obj)


def build_food() -> list:
    k.reset_materials()
    tex = food_textures()
    mats = {
        "tomato": k.material("Tomato", "#F2311D", rough=0.3, coat=0.5),
        "leaf": k.material("Leaf", "#3FA62F", rough=0.5),
        "orange": k.material("Orange", "#FF8A14", rough=0.5, coat=0.25),
        "lemon": k.material("Lemon", "#FFE135", rough=0.42, coat=0.3),
        "egg": k.material("Egg", "#F7F0E4", rough=0.8),
        "peach": k.material("Peach", "#ffffff", rough=0.6, vertex_colors=True),
        "corn": k.material("Corn", "#ffffff", rough=0.45, image=tex["corn"], normal_image=tex["corn_n"]),
        "husk": k.material("Husk", "#8DCB4F", rough=0.6),
        "cucumber": k.material("Cucumber", "#ffffff", rough=0.4, image=tex["cucumber"], normal_image=tex["cucumber_n"],
                               coat=0.3),
        "carrot": k.material("Carrot", "#FF7816", rough=0.5, normal_image=tex["carrot_n"]),
        "tuft": k.material("CarrotTuft", "#4CBA3A", rough=0.5),
        "stem": k.material("Stem", "#6B8F2A", rough=0.6),
    }
    col = k.collection("food")
    out = []

    r = 0.05                                                      # tomato: lobed, glossy, a green star on top

    def tomato(co):
        phi = math.atan2(co.y, co.x)
        lat = co.z / r
        lobes = 1 + 0.05 * math.cos(5 * phi) * (1 - lat * lat)
        co.x *= lobes
        co.y *= lobes
        co.z *= 0.8
        if co.z > r * 0.5:
            co.z -= (co.z - r * 0.5) * 0.7 * (1 - min(1, math.hypot(co.x, co.y) / (r * 0.5)))
        return co

    t = k.mesh_object("food_tomato", deform(sphere_bm(r), tomato), mats["tomato"], col)
    k.subdivide(t, 1)
    leaves("food_tomato_leaf", t, 6, 0.036, 0.011, (0, 0, r * 0.8 - 0.004), -10, mats["leaf"], col)
    k.parent(k.cylinder("food_tomato_stalk", 0.0045, 0.026, (0.002, 0, r * 0.8 + 0.008), mats["stem"], col,
                        segments=8, bevel=0.0, rot=(0, math.radians(14), 0)), t)
    out.append(t)

    ro = 0.048                                                    # orange: round, a dimple, a little stem

    def orange(co):
        co.z *= 0.93
        if co.z > ro * 0.8:
            co.z -= (co.z - ro * 0.8) * 0.8 * (1 - min(1, math.hypot(co.x, co.y) / (ro * 0.35)))
        return co

    o = k.mesh_object("food_orange", deform(sphere_bm(ro), orange), mats["orange"], col)
    k.subdivide(o, 1)
    k.parent(k.cylinder("food_orange_stem", 0.005, 0.008, (0, 0, ro * 0.84), mats["stem"], col, segments=8,
                        bevel=0.0), o)
    out.append(o)

    rl = 0.038                                                    # lemon: an oval with pointed ends

    def lemon(co):
        tx = co.x / rl
        radial = math.hypot(co.y, co.z) / rl
        co.x *= 1.28
        if abs(tx) > 0.7:                                       # a little nub at each end
            co.x += math.copysign(0.012 * (abs(tx) - 0.7) / 0.3 * (1 - radial), co.x)
        return co

    lm = k.mesh_object("food_lemon", deform(sphere_bm(rl), lemon), mats["lemon"], col)
    k.subdivide(lm, 1)
    out.append(lm)

    re = 0.031                                                    # egg: matte, narrower at the top

    def egg(co):
        co.z *= 1.3
        if co.z > 0:
            f = 1 - 0.2 * (co.z / (re * 1.3))
            co.x *= f
            co.y *= f
        return co

    e = k.mesh_object("food_egg", deform(sphere_bm(re), egg), mats["egg"], col)
    k.subdivide(e, 1)
    out.append(e)

    rp = 0.047                                                    # peach: a groove and a red blush on one side

    def peach(co):
        phi = math.atan2(co.y, co.x)
        groove = 1 - 0.07 * math.exp(-((math.sin(phi)) ** 2) * 30) * (co.x > 0)
        co.x *= groove
        co.y *= groove
        return co

    bm = deform(sphere_bm(rp), peach)
    colour = bm.loops.layers.color.new("Col")
    base, blush = np.array(k.hex_srgb("#FFB25E")), np.array(k.hex_srgb("#F0524A"))
    for face in bm.faces:
        for loop in face.loops:
            d = loop.vert.co.normalized()
            mix = np.clip(0.5 + 0.6 * (d.x * 0.6 + d.z * 0.5), 0, 1) ** 1.4
            rgb = base * (1 - mix) + blush * mix
            loop[colour] = (*[c ** 2.2 for c in rgb], 1.0)
    pc = k.mesh_object("food_peach", bm, mats["peach"], col)
    k.subdivide(pc, 1)
    leaf = k.box("food_peach_leaf", (0.034, 0.014, 0.003), (0.01, 0, rp + 0.002), mats["leaf"], col, bevel=0.004)
    leaf.rotation_euler = (0, math.radians(-22), 0.4)
    k.subdivide(leaf, 1)
    k.parent(leaf, pc)
    out.append(pc)

    bm = bmesh.new()                                              # corn: a kernel-textured cob with green husks
    bmesh.ops.create_cone(bm, cap_ends=True, segments=28, radius1=0.035, radius2=0.026, depth=0.2)
    cyl_uv(bm, 0.2)
    corn = k.mesh_object("food_corn", bm, mats["corn"], col, bevel=0.016, segments=4, uv_mode="none")
    k.subdivide(corn, 1)
    for j, a in enumerate((0.0, 2.1, 4.2)):
        husk = k.cylinder(f"food_corn_husk{j}", 0.02, 0.11, (math.cos(a) * 0.026, math.sin(a) * 0.026, -0.075),
                          mats["husk"], col, segments=10, radius2=0.002, bevel=0.0)
        husk.rotation_euler = (math.sin(a) * 0.35, -math.cos(a) * 0.35, 0)
        husk.scale = (1, 0.35, 1)
        k.parent(husk, corn)
    corn.rotation_euler = (0, math.pi / 2, 0)
    out.append(corn)

    bm = bmesh.new()                                              # cucumber: dark green, pale stripes, bumps
    bmesh.ops.create_cone(bm, cap_ends=True, segments=24, radius1=0.026, radius2=0.026, depth=0.22)
    cyl_uv(bm, 0.22)
    cuc = k.mesh_object("food_cucumber", bm, mats["cucumber"], col, bevel=0.024, segments=5, uv_mode="none")
    k.subdivide(cuc, 1)
    cuc.rotation_euler = (0, math.pi / 2, 0)
    out.append(cuc)

    bm = bmesh.new()                                              # carrot: ridged taper with a bright tuft
    bmesh.ops.create_cone(bm, cap_ends=True, segments=20, radius1=0.028, radius2=0.005, depth=0.17)
    cyl_uv(bm, 0.17)
    carrot = k.mesh_object("food_carrot", bm, mats["carrot"], col, bevel=0.006, uv_mode="none")
    k.subdivide(carrot, 1)
    for j in range(5):
        frond = k.cylinder(f"food_carrot_frond{j}", 0.007, 0.08, (0, 0, 0), mats["tuft"], col, segments=8,
                           radius2=0.002, bevel=0.0)
        a = (j - 2) * 0.32
        frond.location = (math.sin(a) * 0.012, 0.0, 0.085 + 0.035)
        frond.rotation_euler = (0, a, 0)
        frond.scale = (1, 0.45, 1)
        k.parent(frond, carrot)
    carrot.rotation_euler = (0, -math.pi / 2, 0)
    out.append(carrot)
    return out


# ---------------------------------------------------------------- the fridge

FW, FD, FH = 0.95, 0.75, 1.9      # outer size; corners rounded at about 7 cm
WALL = 0.07
FEET = 0.05
FREEZER_H = 0.46                   # the freezer drawer at the bottom
CAV_Z0 = FEET + FREEZER_H + 0.03   # the fridge cavity floor
CAV_Z1 = FEET + FH - WALL          # the cavity ceiling
INNER_W = FW - 2 * WALL


def fridge_materials() -> dict:
    lining = k.ao_panel("fridge_lining", "#9DB7F0", edge=0.18, strength=0.3)
    labels = {name: k.label_image(f"label_{name}", bg, band, accent) for name, bg, band, accent in (
        ("pink", "#FFF4F6", "#F0507A", "#E8412C"), ("grape", "#F6F0FF", "#7C45C2", "#5B2E9E"),
        ("orange", "#FFF7EC", "#F39A2E", "#FF8A14"), ("lime", "#F4FFEA", "#4CB83A", "#B4EB5A"),
        ("milk", "#FFFFFF", "#4E8FE0", "#9DB7F0"))}
    m = {
        "shell": k.material("FridgeShell", "#7FD6E8", rough=0.28, coat=0.8),
        "trim": k.material("FridgeTrim", "#F5ECDC", rough=0.35),
        "seal": k.material("FridgeSeal", "#2C2E36", rough=0.75),
        "lining": k.material("FridgeLining", "#ffffff", rough=0.5, image=lining),
        "glass": k.material("ShelfGlass", "#E8F2FF", rough=0.05, alpha=0.12),
        "bin": k.material("BinPlastic", "#F2F8FF", rough=0.06, alpha=0.1),
        "rim": k.material("BinRim", "#B4EB5A", rough=0.35),
        "coral": k.material("ShelfCoral", "#F0675E", rough=0.4),
        "chrome": k.material("FridgeChrome", "#E6EAF0", rough=0.15, metal=1.0),
        "light": k.material("FridgeLight", "#FFFFFF", rough=0.3, emission="#F6F9FF", strength=1.5),
        "pink": k.material("JuicePink", "#F0507A", rough=0.2, coat=0.6),
        "grape": k.material("JuicePurple", "#8A4FC8", rough=0.2, coat=0.6),
        "green": k.material("JuiceGreen", "#5CC24A", rough=0.2, coat=0.6),
        "ketchup": k.material("KetchupRed", "#D8261C", rough=0.25, coat=0.6),
        "mustard": k.material("MustardYellow", "#F5C22B", rough=0.3, coat=0.5),
        "cap": k.material("CapWhite", "#FBF7EE", rough=0.4),
        "carton_orange": k.material("CartonOrange", "#F39A2E", rough=0.6),
        "carton_milk": k.material("CartonMilk", "#F7F7F2", rough=0.6),
        "cake": k.material("CakeSponge", "#F4C44E", rough=0.7),
        "icing": k.material("CakeIcing", "#6B3A22", rough=0.4, coat=0.4),
        "cake_plate": k.material("CakePlate", "#3CC6C0", rough=0.3, coat=0.5),
        "badge": k.material("BadgeMagenta", "#E0559B", rough=0.3, coat=0.6),
        "badge_text": k.material("BadgeText", "#FFF6EC", rough=0.35),
    }
    for name, image in labels.items():
        m[f"label_{name}"] = k.material(f"Label_{name}", "#ffffff", rough=0.45, image=image)
    return m


def boolean_cut(obj, cutter):
    mod = obj.modifiers.new("Cut", "BOOLEAN")
    mod.object, mod.operation, mod.solver = cutter, "DIFFERENCE", "EXACT"
    cutter.hide_set(True)
    cutter.hide_render = True


def build_fridge() -> list:
    k.reset_materials()
    m = fridge_materials()
    col = k.collection("fridge")
    cutters = []
    root = k.empty("fridge_root", (0, 0, 0), col)
    parts = []
    shell = k.box("fridge_shell", (FW, FD, FH), (0, 0, FEET + FH / 2), m["shell"], col, bevel=0.07, segments=6)
    cavity = k.box("fridge_cavity_cut", (INNER_W, FD, CAV_Z1 - CAV_Z0), (0, -WALL - 0.02, (CAV_Z0 + CAV_Z1) / 2),
                   m["shell"], col, bevel=0.0)
    boolean_cut(shell, cavity)
    cutters.append(cavity)
    parts.append(shell)
    # the cream frame round the opening, with a coral pin line
    frame = k.box("fridge_frame", (FW - 0.04, 0.025, CAV_Z1 - CAV_Z0 + 0.06), (0, -FD / 2 - 0.006,
                  (CAV_Z0 + CAV_Z1) / 2), m["trim"], col, bevel=0.012)
    hole = k.box("fridge_frame_cut", (INNER_W - 0.02, 0.2, CAV_Z1 - CAV_Z0 - 0.02), (0, -FD / 2,
                 (CAV_Z0 + CAV_Z1) / 2), m["trim"], col, bevel=0.0)
    boolean_cut(frame, hole)
    cutters.append(hole)
    parts.append(frame)
    # lining panels with soft corner shading
    inner_d = FD - WALL
    cz = (CAV_Z0 + CAV_Z1) / 2
    ch = CAV_Z1 - CAV_Z0
    cav_back = -WALL - 0.02 + FD / 2                     # the back face of the boolean cavity
    for name, size, loc in (("back", (INNER_W, 0.01, ch), (0, cav_back - 0.006, cz)),
                            ("left", (0.01, inner_d, ch), (-INNER_W / 2 + 0.005, -WALL / 2, cz)),
                            ("right", (0.01, inner_d, ch), (INNER_W / 2 - 0.005, -WALL / 2, cz)),
                            ("top", (INNER_W, inner_d, 0.01), (0, -WALL / 2, CAV_Z1 - 0.005)),
                            ("floor", (INNER_W, inner_d, 0.01), (0, -WALL / 2, CAV_Z0 + 0.005))):
        parts.append(k.box(f"fridge_lining_{name}", size, loc, m["lining"], col, bevel=0.0, uv_mode="panel"))
    parts.append(k.box("fridge_light", (INNER_W * 0.6, 0.06, 0.02), (0, 0.0, CAV_Z1 - 0.02), m["light"], col,
                       bevel=0.008))
    for i, x in enumerate((-FW / 2 + 0.1, FW / 2 - 0.1)):
        for j, y in enumerate((-FD / 2 + 0.1, FD / 2 - 0.1)):
            parts.append(k.cylinder(f"fridge_foot_{i}{j}", 0.035, FEET + 0.01, (x, y, FEET / 2), m["chrome"], col,
                                    segments=20, bevel=0.01))
    # freezer drawer: a chunky rounded front with its own handle
    parts.append(k.box("freezer_front", (FW - 0.03, 0.09, FREEZER_H - 0.02), (0, -FD / 2 - 0.045,
                       FEET + FREEZER_H / 2 + 0.01), m["shell"], col, bevel=0.05, segments=5))
    parts.append(k.box("freezer_seal", (FW - 0.06, 0.01, 0.012), (0, -FD / 2 - 0.002, FEET + FREEZER_H + 0.012),
                       m["seal"], col, bevel=0.003))
    parts.append(k.cylinder("freezer_handle", 0.02, 0.5, (0, -FD / 2 - 0.16, FEET + FREEZER_H - 0.1), m["chrome"],
                            col, segments=20, rot=(0, math.pi / 2, 0), bevel=0.016))
    for side in (-1, 1):
        parts.append(k.cylinder(f"freezer_handle_post_{side}", 0.016, 0.07, (side * 0.2, -FD / 2 - 0.115,
                                FEET + FREEZER_H - 0.1), m["chrome"], col, segments=14, rot=(math.pi / 2, 0, 0)))
    # shelves: clear glass, a solid lime front rim and a coral line; two rows of clear bins; crispers on the floor
    shelf_z = [CAV_Z0 + 0.42, CAV_Z0 + 0.84]
    bins_per_shelf = 4
    bin_w = (INNER_W - 0.06) / bins_per_shelf - 0.012
    for s, z in enumerate(shelf_z):
        parts.append(k.box(f"shelf_glass_{s}", (INNER_W - 0.01, inner_d - 0.06, 0.01), (0, -0.01, z), m["glass"], col,
                           bevel=0.003))
        parts.append(k.box(f"shelf_rim_{s}", (INNER_W - 0.01, 0.02, 0.035), (0, -FD / 2 + 0.05, z + 0.006),
                           m["rim"], col, bevel=0.008))
        parts.append(k.box(f"shelf_coral_{s}", (INNER_W - 0.02, 0.006, 0.008), (0, -FD / 2 + 0.039, z - 0.004),
                           m["coral"], col, bevel=0.002))
        for b in range(bins_per_shelf):
            x = -INNER_W / 2 + 0.035 + b * (bin_w + 0.012) + bin_w / 2
            parts += clear_bin(f"bin_{s}_{b}", x, -0.04, z + 0.008, bin_w, 0.4, 0.16, m, col)
    crisper_w = (INNER_W - 0.05) / 2
    for b in range(2):
        x = -INNER_W / 2 + 0.02 + b * (crisper_w + 0.01) + crisper_w / 2
        parts += clear_bin(f"crisper_{b}", x, -0.05, CAV_Z0 + 0.012, crisper_w - 0.01, 0.52, 0.24, m, col,
                           handle=True)
    top_z = shelf_z[1] + 0.01
    parts += [
        k.box("top_shelf_glass", (INNER_W - 0.01, inner_d - 0.06, 0.01), (0, -0.01, CAV_Z1 - 0.24), m["glass"], col,
              bevel=0.003),
        k.box("top_shelf_rim", (INNER_W - 0.01, 0.02, 0.035), (0, -FD / 2 + 0.05, CAV_Z1 - 0.234), m["rim"], col,
              bevel=0.008),
        k.box("top_shelf_coral", (INNER_W - 0.02, 0.006, 0.008), (0, -FD / 2 + 0.039, CAV_Z1 - 0.244), m["coral"],
              col, bevel=0.002),
    ]
    del top_z
    # the door, hinged on the left: 9 cm thick, rounded, a dark seal, a cream liner and full shelves
    hinge = k.empty("fridge_door_hinge", (-FW / 2, -FD / 2, 0), col)
    door_z0, door_z1 = CAV_Z0 - 0.02, FEET + FH - 0.005
    door_h = door_z1 - door_z0
    dz = (door_z0 + door_z1) / 2
    dy = -FD / 2 - 0.045
    door = [
        k.box("door_panel", (FW - 0.01, 0.09, door_h), (0, dy, dz), m["shell"], col, bevel=0.06, segments=6),
        k.box("door_liner", (FW - 0.13, 0.02, door_h - 0.14), (0, -FD / 2 + 0.008, dz), m["trim"], col,
              bevel=0.02),
        k.box("door_seal_top", (FW - 0.07, 0.014, 0.018), (0, -FD / 2 + 0.004, door_z1 - 0.04), m["seal"], col,
              bevel=0.004),
        k.box("door_seal_bottom", (FW - 0.07, 0.014, 0.018), (0, -FD / 2 + 0.004, door_z0 + 0.04), m["seal"], col,
              bevel=0.004),
        k.box("door_seal_left", (0.018, 0.014, door_h - 0.08), (-FW / 2 + 0.04, -FD / 2 + 0.004, dz), m["seal"], col,
              bevel=0.004),
        k.box("door_seal_right", (0.018, 0.014, door_h - 0.08), (FW / 2 - 0.04, -FD / 2 + 0.004, dz), m["seal"], col,
              bevel=0.004),
        k.cylinder("door_handle", 0.022, 0.56, (FW / 2 - 0.1, dy - 0.12, dz + 0.05), m["chrome"], col, segments=24,
                   bevel=0.018),
        k.cylinder("door_handle_post_a", 0.018, 0.08, (FW / 2 - 0.1, dy - 0.08, dz - 0.18), m["chrome"], col,
                   segments=16, rot=(math.pi / 2, 0, 0)),
        k.cylinder("door_handle_post_b", 0.018, 0.08, (FW / 2 - 0.1, dy - 0.08, dz + 0.28), m["chrome"], col,
                   segments=16, rot=(math.pi / 2, 0, 0)),
    ]
    door += badge(0, dy - 0.046, door_z1 - 0.2, m, col)
    shelf_heights = (door_z0 + 0.12, door_z0 + 0.55, door_z0 + 0.98)
    for s, z in enumerate(shelf_heights):
        door.append(k.box(f"door_shelf_{s}", (FW - 0.19, 0.12, 0.014), (0, -FD / 2 + 0.075, z), m["trim"], col,
                          bevel=0.005))
        door.append(k.box(f"door_rim_{s}", (FW - 0.19, 0.018, 0.09), (0, -FD / 2 + 0.135, z + 0.045), m["rim"],
                          col, bevel=0.007))
        door.append(k.box(f"door_coral_{s}", (FW - 0.2, 0.006, 0.008), (0, -FD / 2 + 0.145, z + 0.015), m["coral"],
                          col, bevel=0.002))
    y_door = -FD / 2 + 0.075
    for j, (x, kind) in enumerate(((-0.3, "orange"), (-0.18, "orange"), (-0.06, "milk"), (0.06, "milk"),
                                   (0.18, "orange"), (0.3, "lime"))):
        door += carton(f"door_carton_{j}", x, y_door, shelf_heights[0] + 0.007,
                       m["carton_milk"] if kind == "milk" else m["carton_orange"], m[f"label_{kind}"], col)
    for j, (x, kind, mat) in enumerate(((-0.31, "pink", "pink"), (-0.21, "pink", "pink"), (-0.11, "grape", "grape"),
                                        (-0.01, "grape", "grape"), (0.09, "lime", "green"), (0.19, "pink", "pink"),
                                        (0.29, "grape", "grape"))):
        door += bottle(f"door_bottle_{j}", x, y_door, shelf_heights[1] + 0.007, m[mat], m[f"label_{kind}"], m["cap"],
                       col)
    for j, (x, mat) in enumerate(((-0.28, "ketchup"), (-0.16, "mustard"), (-0.04, "ketchup"), (0.08, "mustard"),
                                  (0.2, "green"), (0.31, "ketchup"))):
        door += squeezy(f"door_sauce_{j}", x, y_door, shelf_heights[2] + 0.007, m[mat], m["cap"], col)
    for obj in door:
        k.parent(obj, hinge)
    # the top shelf: a cake on a turquoise plate and two milk cartons
    cake_z = CAV_Z1 - 0.234
    parts += [k.cylinder("cake_plate", 0.15, 0.018, (-0.2, 0.0, cake_z + 0.014), m["cake_plate"], col, segments=48,
                         bevel=0.007),
              k.cylinder("cake", 0.12, 0.1, (-0.2, 0.0, cake_z + 0.075), m["cake"], col, segments=48, bevel=0.016),
              k.cylinder("cake_icing", 0.123, 0.035, (-0.2, 0.0, cake_z + 0.115), m["icing"], col, segments=48,
                         bevel=0.016)]
    parts += carton("top_carton_a", 0.14, 0.02, cake_z + 0.006, m["carton_milk"], m["label_milk"], col)
    parts += carton("top_carton_b", 0.25, 0.02, cake_z + 0.006, m["carton_orange"], m["label_orange"], col)
    for obj in parts + [hinge]:
        if obj.parent is None:
            k.parent(obj, root)
    return [root]


def badge(x, y, z, m, col):
    plate = k.box("fridge_badge", (0.42, 0.02, 0.1), (x, y, z), m["badge"], col, bevel=0.03, segments=5)
    bpy.ops.object.text_add(location=(x, y - 0.012, z))
    text = bpy.context.active_object
    text.name = "fridge_badge_text"
    text.data.body = "FRIDGE WARS"
    text.data.align_x = "CENTER"
    text.data.align_y = "CENTER"
    text.data.size = 0.055
    text.data.extrude = 0.004
    text.rotation_euler = (math.pi / 2, 0, 0)
    text.data.materials.append(m["badge_text"])
    for c in text.users_collection:
        c.objects.unlink(text)
    col.objects.link(text)
    for other in bpy.context.selected_objects:
        other.select_set(False)
    bpy.context.view_layer.objects.active = text
    text.select_set(True)
    bpy.ops.object.convert(target="MESH")
    return [plate, bpy.context.active_object]


def clear_bin(name, x, y, z, w, d, h, m, col, handle=False):
    """Clear plastic walls (no floor fill) with a solid 1.5 cm lime frame on every edge."""
    t, r = 0.004, 0.015
    out = [
        k.box(f"{name}_floor", (w, d, t), (x, y, z + t / 2), m["bin"], col, bevel=0.001),
        k.box(f"{name}_front", (w, t, h), (x, y - d / 2, z + h / 2), m["bin"], col, bevel=0.001),
        k.box(f"{name}_back", (w, t, h), (x, y + d / 2, z + h / 2), m["bin"], col, bevel=0.001),
        k.box(f"{name}_left", (t, d, h), (x - w / 2, y, z + h / 2), m["bin"], col, bevel=0.001),
        k.box(f"{name}_right", (t, d, h), (x + w / 2, y, z + h / 2), m["bin"], col, bevel=0.001),
    ]
    for edge, size, loc in (("tf", (w + r, r, r), (x, y - d / 2, z + h)), ("tb", (w + r, r, r), (x, y + d / 2, z + h)),
                            ("tl", (r, d + r, r), (x - w / 2, y, z + h)), ("tr", (r, d + r, r), (x + w / 2, y, z + h)),
                            ("bf", (w + r, r, r), (x, y - d / 2, z + r / 2)),
                            ("bl", (r, d + r, r), (x - w / 2, y, z + r / 2)),
                            ("br", (r, d + r, r), (x + w / 2, y, z + r / 2)),
                            ("cl", (r, r, h), (x - w / 2, y - d / 2, z + h / 2)),
                            ("cr", (r, r, h), (x + w / 2, y - d / 2, z + h / 2))):
        out.append(k.box(f"{name}_rim_{edge}", size, loc, m["rim"], col, bevel=0.005))
    if handle:
        out.append(k.box(f"{name}_handle", (w * 0.4, 0.024, 0.03), (x, y - d / 2 - 0.014, z + h - 0.045), m["rim"],
                         col, bevel=0.01))
    slot = k.empty(f"slot_{name}", (x, y, z + t), col)
    slot["size"] = [w - 0.02, d - 0.02, h]
    out.append(slot)
    return out


def bottle(name, x, y, z, mat, label, capm, col):
    body = k.lathe(name, [(0.0, 0.0), (0.042, 0.0), (0.045, 0.016), (0.045, 0.19), (0.032, 0.24), (0.017, 0.258),
                          (0.017, 0.28), (0.0, 0.28)], (x, y, z), mat, col)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=False, segments=32, radius1=0.0465, radius2=0.0465, depth=0.1)
    cyl_uv(bm, 0.1)
    band = k.mesh_object(f"{name}_label", bm, label, col, uv_mode="none")
    band.location = (x, y, z + 0.1)
    cap = k.cylinder(f"{name}_cap", 0.02, 0.026, (x, y, z + 0.29), capm, col, segments=16, bevel=0.005)
    return [body, band, cap]


def squeezy(name, x, y, z, mat, capm, col):
    body = k.lathe(name, [(0.0, 0.0), (0.035, 0.0), (0.038, 0.02), (0.038, 0.12), (0.03, 0.15), (0.0, 0.155)],
                   (x, y, z), mat, col)
    nozzle = k.cylinder(f"{name}_nozzle", 0.012, 0.05, (x, y, z + 0.175), capm, col, segments=12, radius2=0.004,
                        bevel=0.0)
    return [body, nozzle]


def carton(name, x, y, z, mat, label, col, height=0.22):
    w = 0.085
    body = k.box(name, (w, w, height), (x, y, z + height / 2), mat, col, bevel=0.006)
    bm = bmesh.new()
    verts = [bm.verts.new(v) for v in ((-w / 2, -w / 2, 0), (w / 2, -w / 2, 0), (w / 2, w / 2, 0), (-w / 2, w / 2, 0),
                                       (-w / 2, 0, 0.04), (w / 2, 0, 0.04))]
    for face in ((0, 1, 5, 4), (3, 4, 5, 2), (0, 4, 3), (1, 2, 5), (0, 3, 2, 1)):
        bm.faces.new([verts[i] for i in face])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    gable = k.mesh_object(f"{name}_gable", bm, mat, col, bevel=0.003, smooth=False)
    gable.location = (x, y, z + height)
    face = k.box(f"{name}_label", (w * 0.86, 0.004, height * 0.6), (x, y - w / 2 - 0.002, z + height * 0.45), label,
                 col, bevel=0.0, uv_mode="panel")
    return [body, gable, face]


# ---------------------------------------------------------------- textures and light


def save_image(img, path: Path, fmt: str = "PNG") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    img.filepath_raw = str(path)
    img.file_format = fmt
    img.save()


def build_floor_texture() -> None:
    img = k.plank_floor("floor_planks", ("#C98B4F", "#D49A5C", "#BE8145", "#CF9255", "#C48A4E"), "#A06A38",
                        size=1024, rows=8)
    save_image(img, k.OUT / "textures" / "floor_planks.png")


def build_studio_hdr() -> None:
    """A studio environment for reflections: warm mid-grey walls, three warm softboxes overhead, a magenta glow on
    one side and a cool cyan glow on the other, a warm wooden floor. Equirectangular, linear, Radiance .hdr."""
    w, h = 1024, 512
    u = (np.arange(w) + 0.5) / w
    v = (np.arange(h) + 0.5) / h
    lon = (u - 0.5) * 2 * math.pi
    lat = (0.5 - v) * math.pi
    lon, lat = np.meshgrid(lon, lat)
    img = np.zeros((h, w, 3))
    wall = np.clip(1 - np.abs(lat) / (math.pi / 2), 0, 1)[..., None]
    img += np.array([0.34, 0.28, 0.25]) * wall
    sky = np.clip(lat / (math.pi / 2), 0, 1)[..., None]
    img += np.array([0.22, 0.2, 0.19]) * sky
    floor = np.clip(-lat / (math.pi / 2), 0, 1)[..., None]
    img = img * (1 - floor) + np.array([0.42, 0.25, 0.13]) * floor
    for centre_lon in (-1.2, 0.3, 1.8):
        d = np.hypot((lon - centre_lon) * 1.3, (lat - 1.0) * 2.2)
        img += np.array([5.0, 4.3, 3.4])[None, None, :] * np.exp(-(d / 0.24) ** 4)[..., None]
    magenta = np.exp(-(((lon + 1.9) / 0.6) ** 2 + ((lat - 0.15) / 0.35) ** 2))[..., None]
    cyan = np.exp(-(((lon - 2.4) / 0.5) ** 2 + ((lat - 0.1) / 0.3) ** 2))[..., None]
    img += magenta * np.array([1.2, 0.2, 0.7]) + cyan * np.array([0.2, 0.7, 0.85])
    rgba = np.concatenate([img, np.ones((h, w, 1))], axis=2)[::-1].astype(np.float32)
    hdr = bpy.data.images.new("studio_env", w, h, alpha=False, float_buffer=True)
    hdr.pixels.foreach_set(rgba.ravel())
    save_image(hdr, k.OUT / "env" / "studio.hdr", "HDR")


def main() -> None:
    k.reset()
    build_floor_texture()
    build_studio_hdr()
    k.export_glb(k.OUT / "station.glb", build_station())
    k.reset()
    k.export_glb(k.OUT / "food.glb", build_food())
    k.reset()
    k.export_glb(k.OUT / "fridge.glb", build_fridge())
    print("FRIDGE WARS ASSETS WRITTEN TO", k.OUT)


main()
