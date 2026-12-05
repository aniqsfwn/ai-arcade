"""Chunky cartoon props for the Fridge Wars cast: rounded edges, the cast's colours, real sizes for
the big cartoon hands. Each is built in its own grip frame and placed by export_merged.py against the hand in the
clip that uses it, then parented to the hand's socket bone, so it rides in the hand in every frame.

The grip frame: the origin where the hand holds the prop, +x as named per prop and +z its "up", in Blender's own
z-up frame; the glTF exporter turns that into the engine's y-up, so in the page a prop's +x is still +x and its up is
+y (the convention the page's own plate and food use).
"""

from __future__ import annotations

import math

import bmesh
import bpy
from mathutils import Matrix, Vector

import kitlib as k

TOMATO, LEMON, CREAM, STEEL, WOOD = "#E8412C", "#F5D03B", "#FBF7EE", "#D9DEE4", "#C88A4E"
PLUM, GOLD = "#5B2A4E", "#E5B53A"


def _mats() -> dict[str, bpy.types.Material]:
    return {"tomato": k.material("prop_tomato", TOMATO, rough=0.35), "lemon": k.material("prop_lemon", LEMON, rough=0.4),
            "cream": k.material("prop_cream", CREAM, rough=0.3), "steel": k.material("prop_steel", STEEL, rough=0.22,
                                                                                    metal=0.85),
            "wood": k.material("prop_wood", WOOD, rough=0.55), "plum": k.material("prop_plum", PLUM, rough=0.4),
            "gold": k.material("prop_gold", GOLD, rough=0.3, metal=0.8)}


def _finish(name: str, parts: list[bpy.types.Object]) -> bpy.types.Object:
    """Apply modifiers and join the parts into one object with its origin at the grip."""
    for obj in parts:
        bpy.context.view_layer.objects.active = obj
        for mod in list(obj.modifiers):
            with bpy.context.temp_override(object=obj, active_object=obj):
                bpy.ops.object.modifier_apply(modifier=mod.name)
    with bpy.context.temp_override(active_object=parts[0], object=parts[0], selected_objects=parts,
                                   selected_editable_objects=parts):
        if len(parts) > 1:
            bpy.ops.object.join()
    obj = parts[0]
    obj.name = obj.data.name = name
    obj.data.transform(obj.matrix_basis)
    obj.matrix_basis = Matrix.Identity(4)
    for poly in obj.data.polygons:
        poly.use_smooth = True
    return obj


def knife(m) -> bpy.types.Object:
    """A chef's knife, 30 cm: a fat rounded red handle in the fist (the origin at its middle), a lemon bolster, and a
    thick steel blade ahead along +x, its back edge up (+z) and its belly curving down to a rounded point."""
    handle = k.cylinder("knife_handle", 0.024, 0.13, (0, 0, 0), m["tomato"], segments=20, bevel=0.012,
                        rot=(0, math.pi / 2, 0))
    bolster = k.cylinder("knife_bolster", 0.027, 0.02, (0.073, 0, 0), m["lemon"], segments=20, bevel=0.006,
                         rot=(0, math.pi / 2, 0))
    bm = bmesh.new()
    outline = [(0.08, 0.018), (0.30, 0.016), (0.335, 0.0), (0.30, -0.035), (0.20, -0.07), (0.08, -0.072)]
    verts_top = [bm.verts.new((x, 0.007, z)) for x, z in outline]
    verts_bot = [bm.verts.new((x, -0.007, z)) for x, z in outline]
    bm.faces.new(verts_top)
    bm.faces.new(list(reversed(verts_bot)))
    n = len(outline)
    for i in range(n):
        bm.faces.new((verts_top[i], verts_bot[i], verts_bot[(i + 1) % n], verts_top[(i + 1) % n]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    blade = k.mesh_object("knife_blade", bm, m["steel"], bevel=0.005, segments=3, uv_scale=None)
    return _finish("prop_knife", [handle, bolster, blade])


def spoon(m) -> bpy.types.Object:
    """A wooden spoon held two thirds up its handle: the handle along z (14 cm above the fist, 10 below) to a deep
    oval bowl 13 cm below the fist."""
    handle = k.cylinder("spoon_handle", 0.014, 0.24, (0, 0, 0.02), m["wood"], segments=14, bevel=0.007)
    bowl = k.lathe("spoon_bowl", [(0.0, -0.012), (0.03, -0.006), (0.038, 0.01), (0.034, 0.018), (0.0, 0.012)],
                   (0, 0, -0.13), m["wood"], segments=20, uv_scale=None)
    bowl.scale = (0.85, 1.3, 1.0)
    bowl.rotation_euler = (math.pi / 2, 0, 0)
    bpy.context.view_layer.update()
    bowl.data.transform(bowl.matrix_basis)
    bowl.matrix_basis = Matrix.Translation((0, 0, 0))
    return _finish("prop_spoon", [handle, bowl])


def pan(m) -> bpy.types.Object:
    """A red saucepan held by its handle: the hand at the origin, the stubby wooden handle along +x to the pot, whose
    centre is 30 cm along and whose base is 8 cm below the hand; a lemon band under the rim."""
    handle = k.cylinder("pan_handle", 0.02, 0.16, (0.05, 0, 0), m["wood"], segments=16, bevel=0.01,
                        rot=(0, math.pi / 2, 0))
    body = k.lathe("pan_body", [(0.0, -0.08), (0.13, -0.08), (0.145, -0.07), (0.15, 0.03), (0.158, 0.045),
                                (0.15, 0.05), (0.138, 0.04), (0.135, -0.065), (0.0, -0.065)],
                   (0.3, 0, 0), m["tomato"], segments=36, uv_scale=None)
    band = k.torus("pan_band", 0.152, 0.009, (0.3, 0, 0.012), m["lemon"], major_segments=36, minor_segments=8)
    return _finish("prop_pan", [handle, body, band])


def fork(m) -> bpy.types.Object:
    """Montague's tasting fork, 20 cm, held in a pinch at the origin: a gold handle with a plum ring along -x, three
    fat rounded gold tines ahead along +x, flat in the x-y plane (so they scoop level)."""
    handle = k.cylinder("fork_handle", 0.011, 0.12, (-0.03, 0, 0), m["gold"], segments=14, bevel=0.0055,
                        rot=(0, math.pi / 2, 0))
    ring = k.torus("fork_ring", 0.0115, 0.004, (-0.075, 0, 0), m["plum"], rot=(0, math.pi / 2, 0),
                   major_segments=16, minor_segments=6)
    neck = k.box("fork_neck", (0.05, 0.032, 0.008), (0.055, 0, 0), m["gold"], bevel=0.0035, segments=2,
                 uv_scale=None)
    tines = [k.box(f"fork_tine_{i}", (0.06, 0.008, 0.008), (0.11, (i - 1) * 0.012, 0), m["gold"], bevel=0.0035,
                   segments=2, uv_scale=None) for i in range(3)]
    return _finish("prop_fork", [handle, ring, neck, *tines])


def plate(m) -> bpy.types.Object:
    """A deep cream plate, 30 cm across, with a tomato-red rim band; the origin at the middle of its base."""
    body = k.lathe("plate_body", [(0.0, 0.0), (0.09, 0.0), (0.1, 0.008), (0.15, 0.022), (0.152, 0.03),
                                  (0.146, 0.031), (0.098, 0.016), (0.0, 0.014)], (0, 0, 0), m["cream"], segments=40,
                   uv_scale=None)
    rim = k.torus("plate_rim", 0.149, 0.0045, (0, 0, 0.029), m["tomato"], major_segments=40, minor_segments=6)
    return _finish("prop_plate", [body, rim])


BUILDERS = {"knife": knife, "spoon": spoon, "pan": pan, "fork": fork, "plate": plate}


def build(names: list[str]) -> dict[str, bpy.types.Object]:
    m = _mats()
    out = {}
    for name in names:
        bpy.ops.object.select_all(action="DESELECT")
        out[name] = BUILDERS[name](m)
    return out


def place(obj: bpy.types.Object, at: Vector, x_axis: Vector, up_axis: Vector, keep: str = "x") -> Matrix:
    """The prop's world matrix: its grip at `at`, its +x along x_axis and its up (+z) along up_axis (one kept exactly,
    the other squared to it)."""
    if keep == "x":
        x = x_axis.normalized()
        z = (up_axis - x * up_axis.dot(x)).normalized()
    else:
        z = up_axis.normalized()
        x = (x_axis - z * x_axis.dot(z)).normalized()
    y = z.cross(x)
    mat = Matrix.Identity(4)
    for row in range(3):
        mat[row][0], mat[row][1], mat[row][2], mat[row][3] = x[row], y[row], z[row], at[row]
    return mat


def _unused(v: Vector) -> Vector:  # keep the import of Vector used for type hints in other modules
    return v
