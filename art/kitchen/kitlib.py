"""Small modelling helpers for the Fridge Wars Blender scripts (Blender 4.5, run headless).

Everything is built from bevelled primitives so edges catch light the way the reference studio's chunky, rounded
props do. Textures are painted procedurally with numpy and packed into the .blend so the glTF export embeds them.
"""

from __future__ import annotations

import math
import os
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

REPO = Path(__file__).resolve().parents[2]
# KITCHEN_ASSETS_OUT writes somewhere else first (a file in the served folder can be briefly locked while it is
# written; the caller then copies the results in)
OUT = Path(os.environ["KITCHEN_ASSETS_OUT"]) if os.environ.get("KITCHEN_ASSETS_OUT") else REPO / "web" / "public" / "assets" / "kitchen"
# How finely curved parts are cut, as a share of the segment counts written in the builders (the game's
# budget is 150k triangles in any view). 1 keeps the prototype's detail; the game's set is built at 0.4.
DETAIL = float(os.environ.get("KITCHEN_DETAIL", "1"))


def seg(n: int, least: int) -> int:
    """A segment count scaled by DETAIL, never below `least`."""
    return max(least, round(n * DETAIL))


# ---------------------------------------------------------------- scene


def reset() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.unit_settings.system = "METRIC"


def collection(name: str) -> bpy.types.Collection:
    col = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(col)
    return col


def link(obj: bpy.types.Object, col: bpy.types.Collection | None) -> bpy.types.Object:
    (col or bpy.context.scene.collection).objects.link(obj)
    return obj


def hex_rgba(value: str, alpha: float = 1.0) -> tuple[float, float, float, float]:
    """sRGB hex to linear RGBA (Blender's colour inputs are linear)."""
    value = value.lstrip("#")
    srgb = [int(value[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb]
    return (*lin, alpha)


# ---------------------------------------------------------------- materials

_MATERIALS: dict[str, bpy.types.Material] = {}


def material(name: str, colour: str = "#ffffff", *, rough: float = 0.5, metal: float = 0.0, alpha: float = 1.0,
             image: bpy.types.Image | None = None, emission: str | None = None, strength: float = 1.0,
             coat: float = 0.0, normal_image: bpy.types.Image | None = None, normal_strength: float = 1.0,
             vertex_colors: bool = False) -> bpy.types.Material:
    if name in _MATERIALS:
        return _MATERIALS[name]
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    bsdf = nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = hex_rgba(colour)
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metal
    if coat:
        bsdf.inputs["Coat Weight"].default_value = coat
    if image is not None:
        tex = nodes.new("ShaderNodeTexImage")
        tex.image = image
        mat.node_tree.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    elif vertex_colors:
        attr = nodes.new("ShaderNodeVertexColor")
        attr.layer_name = "Col"
        mat.node_tree.links.new(attr.outputs["Color"], bsdf.inputs["Base Color"])
    if normal_image is not None:
        normal_image.colorspace_settings.name = "Non-Color"
        ntex = nodes.new("ShaderNodeTexImage")
        ntex.image = normal_image
        nmap = nodes.new("ShaderNodeNormalMap")
        nmap.inputs["Strength"].default_value = normal_strength
        mat.node_tree.links.new(ntex.outputs["Color"], nmap.inputs["Color"])
        mat.node_tree.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
    if emission:
        bsdf.inputs["Emission Color"].default_value = hex_rgba(emission)
        bsdf.inputs["Emission Strength"].default_value = strength
    if alpha < 1.0:
        bsdf.inputs["Alpha"].default_value = alpha
        mat.surface_render_method = "BLENDED"
    mat.diffuse_color = hex_rgba(colour, alpha)
    _MATERIALS[name] = mat
    return mat


def reset_materials() -> None:
    _MATERIALS.clear()


# ---------------------------------------------------------------- textures (numpy painted)


def image_from_array(name: str, rgb: np.ndarray) -> bpy.types.Image:
    """rgb: (h, w, 3) floats in sRGB 0..1. Stored as an 8-bit PNG packed into the .blend."""
    h, w, _ = rgb.shape
    img = bpy.data.images.new(name, w, h, alpha=False)
    rgba = np.concatenate([np.clip(rgb, 0, 1), np.ones((h, w, 1))], axis=2)[::-1]  # Blender rows start at bottom
    img.pixels.foreach_set(rgba.astype(np.float32).ravel())
    img.file_format = "PNG"
    img.pack()
    return img


def _noise(h: int, w: int, scale: int, seed: int) -> np.ndarray:
    """Smooth value noise in 0..1, tiling."""
    rng = np.random.default_rng(seed)
    grid = rng.random((scale, scale))
    ys = np.linspace(0, scale, h, endpoint=False)
    xs = np.linspace(0, scale, w, endpoint=False)
    y0, x0 = np.floor(ys).astype(int), np.floor(xs).astype(int)
    fy, fx = ys - y0, xs - x0
    fy, fx = fy * fy * (3 - 2 * fy), fx * fx * (3 - 2 * fx)
    y1, x1 = (y0 + 1) % scale, (x0 + 1) % scale
    a = grid[np.ix_(y0 % scale, x0 % scale)]
    b = grid[np.ix_(y0 % scale, x1)]
    c = grid[np.ix_(y1, x0 % scale)]
    d = grid[np.ix_(y1, x1)]
    fx2, fy2 = fx[None, :], fy[:, None]
    return (a * (1 - fx2) + b * fx2) * (1 - fy2) + (c * (1 - fx2) + d * fx2) * fy2


def wood_grain(name: str, base: str, grain: str, size: int = 512, seed: int = 1, stretch: float = 6.0,
               rings: float = 22.0) -> bpy.types.Image:
    """Stylised painted wood: long wavy grain lines along x, soft tone variation. Tiles in both directions."""
    h = w = size
    warp = _noise(h, w, 6, seed) * 1.6 + _noise(h, w, 18, seed + 1) * 0.35
    y = np.linspace(0, 1, h, endpoint=False)[:, None]
    lines = np.sin((y * rings + warp) * 2 * math.pi)
    lines = np.clip((lines - 0.35) / 0.65, 0, 1) ** 1.6
    streak = _noise(h, w, 40, seed + 2)
    t = np.clip(lines * 0.75 + (streak - 0.5) * 0.25, 0, 1)[..., None]
    b = np.array(hex_srgb(base))
    g = np.array(hex_srgb(grain))
    tone = (_noise(h, w, 3, seed + 3)[..., None] - 0.5) * 0.08
    return image_from_array(name, b * (1 - t) + g * t + tone)


def planks(name: str, boards: tuple[str, ...], grain: str, size: int = 1024, count: int = 6,
           seed: int = 7) -> bpy.types.Image:
    """A square tile of `count` boards running along x, each its own tone, with dark seams and staggered ends."""
    h = w = size
    out = np.zeros((h, w, 3))
    rng = np.random.default_rng(seed)
    board_h = h // count
    for i in range(count):
        tone = np.array(hex_srgb(boards[i % len(boards)])) * (0.94 + rng.random() * 0.12)
        tile = np.array(wood_pixels(board_h, w, tone, np.array(hex_srgb(grain)), seed + i))
        out[i * board_h:(i + 1) * board_h] = tile
        out[i * board_h:i * board_h + 3] *= 0.55          # seam between boards
        cut = int(rng.random() * w)                        # one end joint per board, staggered
        out[i * board_h:(i + 1) * board_h, cut:cut + 3] *= 0.6
    return image_from_array(name, out)


def wood_pixels(h: int, w: int, base: np.ndarray, grain: np.ndarray, seed: int, contrast: float = 0.6
                ) -> np.ndarray:
    warp = _noise(h, w, 4, seed) * 1.2 + _noise(h, w, 16, seed + 9) * 0.3
    y = np.linspace(0, 1, h, endpoint=False)[:, None]
    lines = np.clip((np.sin((y * 5 + warp) * 2 * math.pi) - 0.4) / 0.6, 0, 1) ** 1.5
    t = (lines * contrast)[..., None]
    return base * (1 - t) + grain * t


def soft_grain(name: str, base: str, grain: str, size: int = 512, seed: int = 1, lines_per_tile: float = 14.0,
               contrast: float = 0.35) -> bpy.types.Image:
    """Straight, soft painted grain running vertically (along v), gently wavering, low contrast: cabinet doors."""
    h = w = size
    warp = _noise(h, w, 3, seed) * 0.5 + _noise(h, w, 12, seed + 1) * 0.12
    x = np.linspace(0, 1, w, endpoint=False)[None, :]
    lines = np.sin((x * lines_per_tile + warp) * 2 * math.pi)
    lines = np.clip((lines - 0.55) / 0.45, 0, 1) ** 1.3
    streak = _noise(h, w, 48, seed + 2)
    t = np.clip(lines * contrast + (streak - 0.5) * 0.12, 0, 1)[..., None]
    b, g = np.array(hex_srgb(base)), np.array(hex_srgb(grain))
    tone = (_noise(h, w, 2, seed + 3)[..., None] - 0.5) * 0.05
    return image_from_array(name, b * (1 - t) + g * t + tone)


def plank_floor(name: str, boards: tuple[str, ...], grain: str, size: int = 1024, rows: int = 8,
                seed: int = 7) -> bpy.types.Image:
    """A tiling floor: `rows` boards across the tile, each row cut into staggered lengths, every plank its own tone
    (about +/- 8 percent), low-contrast grain, and a faint bevel (dark line with a light edge) between planks."""
    h = w = size
    out = np.zeros((h, w, 3))
    rng = np.random.default_rng(seed)
    row_h = h // rows
    grain_rgb = np.array(hex_srgb(grain))
    for r in range(rows):
        y0, y1 = r * row_h, (r + 1) * row_h
        cuts = [0]
        offset = int(rng.random() * w * 0.5)
        x = offset
        while x < w + offset:
            cuts.append(x % w)
            x += int(w * (0.45 + rng.random() * 0.4))
        cuts = sorted(set(cuts)) + [w]
        for a, b in zip(cuts[:-1], cuts[1:], strict=False):
            if b <= a:
                continue
            tone = np.array(hex_srgb(boards[int(rng.integers(len(boards)))])) * (0.92 + rng.random() * 0.16)
            plank = wood_pixels(row_h, b - a, tone, grain_rgb, int(rng.integers(1_000_000)), contrast=0.28)
            out[y0:y1, a:b] = plank
            out[y0:y1, a:a + 2] *= 0.72                    # end joint
            out[y0:y1, a + 2:a + 3] *= 1.06
        out[y0:y0 + 2] *= 0.7                              # long seam, then a light bevel edge
        out[y0 + 2:y0 + 3] *= 1.08
    return image_from_array(name, out)


def ao_panel(name: str, base: str, size: int = 256, edge: float = 0.16, strength: float = 0.28) -> bpy.types.Image:
    """A flat colour that darkens softly towards the panel edges: cheap corner shading for fridge walls.
    Use with face_uv01 so each panel maps the whole image once."""
    u = np.linspace(0, 1, size)
    du = np.minimum(u, 1 - u)
    fall = np.clip(du / edge, 0, 1) ** 0.7
    mask = np.minimum(fall[None, :], fall[:, None])
    shade = 1 - strength * (1 - mask)
    return image_from_array(name, np.array(hex_srgb(base))[None, None, :] * shade[..., None])


def label_image(name: str, bg: str, band: str, accent: str, size: int = 256, stripes: int = 2) -> bpy.types.Image:
    """A bold product label: background, two bands and a big round fruit badge. No text."""
    h = w = size
    img = np.ones((h, w, 3)) * np.array(hex_srgb(bg))
    for i in range(stripes):
        y = int(h * (0.12 + i * 0.7))
        img[y:y + int(h * 0.08)] = hex_srgb(band)
    yy, xx = np.mgrid[0:h, 0:w]
    disc = (xx - w * 0.5) ** 2 + (yy - h * 0.5) ** 2 < (w * 0.24) ** 2
    img[disc] = hex_srgb(accent)
    leaf = (xx - w * 0.6) ** 2 / 0.6 + (yy - h * 0.27) ** 2 * 2 < (w * 0.07) ** 2
    img[leaf] = hex_srgb("#3E9A2E")
    return image_from_array(name, img)


def hex_srgb(value: str) -> tuple[float, float, float]:
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) / 255 for i in (0, 2, 4))


# ---------------------------------------------------------------- geometry


def box_uv(bm: bmesh.types.BMesh, scale: float = 1.0) -> None:
    """Box-project UVs in world-size units, so a texture's grain runs the same way on every face."""
    uv = bm.loops.layers.uv.verify()
    for face in bm.faces:
        n = face.normal
        axis = max(range(3), key=lambda i: abs(n[i]))
        for loop in face.loops:
            co = loop.vert.co
            if axis == 0:
                loop[uv].uv = (co.y * scale, co.z * scale)
            elif axis == 1:
                loop[uv].uv = (co.x * scale, co.z * scale)
            else:
                loop[uv].uv = (co.x * scale, co.y * scale)


def face_uv01(bm: bmesh.types.BMesh) -> None:
    """UVs from 0 to 1 across each face's own extent (for panel textures that must fit one face once)."""
    uv = bm.loops.layers.uv.verify()
    for face in bm.faces:
        n = face.normal
        axis = max(range(3), key=lambda i: abs(n[i]))
        a, b = [(1, 2), (0, 2), (0, 1)][axis]
        us = [loop.vert.co[a] for loop in face.loops]
        vs = [loop.vert.co[b] for loop in face.loops]
        du, dv = (max(us) - min(us)) or 1.0, (max(vs) - min(vs)) or 1.0
        for loop in face.loops:
            loop[uv].uv = ((loop.vert.co[a] - min(us)) / du, (loop.vert.co[b] - min(vs)) / dv)


def mesh_object(name: str, bm: bmesh.types.BMesh, mat: bpy.types.Material | list, col=None, *, smooth=True,
                bevel: float = 0.0, segments: int = 3, uv_scale: float | None = 1.0,
                uv_mode: str = "box") -> bpy.types.Object:
    if uv_mode == "panel":
        face_uv01(bm)
    elif uv_mode == "box":
        box_uv(bm, 1.0 if uv_scale is None else uv_scale)   # every mesh gets UVs, so meshes can be merged
    else:
        bm.loops.layers.uv.verify()                          # "none": the caller already wrote UVs
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for poly in me.polygons:
        poly.use_smooth = smooth
    obj = bpy.data.objects.new(name, me)
    for m in mat if isinstance(mat, list) else [mat]:
        me.materials.append(m)
    link(obj, col)
    if bevel > 0:
        mod = obj.modifiers.new("Bevel", "BEVEL")
        mod.width = bevel
        mod.segments = seg(segments, 1)
        mod.limit_method = "ANGLE"
        mod.angle_limit = math.radians(35)
        mod.harden_normals = True
    return obj


def box(name: str, size, loc, mat, col=None, *, bevel: float = 0.006, segments: int = 3,
        uv_scale: float | None = 1.0, rot_z: float = 0.0, uv_mode: str = "box") -> bpy.types.Object:
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=Vector(size), verts=bm.verts)
    obj = mesh_object(name, bm, mat, col, bevel=bevel, segments=segments, uv_scale=uv_scale, uv_mode=uv_mode)
    obj.location = loc
    obj.rotation_euler.z = rot_z
    return obj


def cylinder(name: str, radius: float, depth: float, loc, mat, col=None, *, segments: int = 32,
             bevel: float = 0.004, rot=(0.0, 0.0, 0.0), radius2: float | None = None, cap: bool = True,
             uv_scale: float | None = 1.0) -> bpy.types.Object:
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=cap, cap_tris=False, segments=seg(segments, 8), radius1=radius,
                          radius2=radius if radius2 is None else radius2, depth=depth)
    obj = mesh_object(name, bm, mat, col, bevel=bevel, uv_scale=uv_scale)
    obj.location = loc
    obj.rotation_euler = rot
    return obj


def lathe(name: str, profile: list[tuple[float, float]], loc, mat, col=None, *, segments: int = 32,
          uv_scale: float | None = 1.0) -> bpy.types.Object:
    """Revolve a (radius, height) profile around z: bottles, mills, crocks, bowls."""
    bm = bmesh.new()
    verts = [bm.verts.new((r, 0.0, z)) for r, z in profile]
    edges = [bm.edges.new((verts[i], verts[i + 1])) for i in range(len(verts) - 1)]
    bmesh.ops.spin(bm, geom=verts + edges, cent=(0, 0, 0), axis=(0, 0, 1), steps=seg(segments, 8),
                   angle=math.radians(360), use_duplicate=False)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    obj = mesh_object(name, bm, mat, col, uv_scale=uv_scale)
    obj.location = loc
    return obj


def torus(name: str, major: float, minor: float, loc, mat, col=None, *, rot=(0.0, 0.0, 0.0),
          major_segments: int = 48, minor_segments: int = 12) -> bpy.types.Object:
    bpy.ops.mesh.primitive_torus_add(major_radius=major, minor_radius=minor, major_segments=seg(major_segments, 12),
                                     minor_segments=seg(minor_segments, 4), location=loc, rotation=rot)
    obj = bpy.context.active_object
    obj.name = name
    for poly in obj.data.polygons:
        poly.use_smooth = True
    obj.data.materials.append(mat)
    if col is not None:
        for c in obj.users_collection:
            c.objects.unlink(obj)
        col.objects.link(obj)
    return obj


def tube(name: str, points: list[tuple[float, float, float]], radius: float, mat, col=None,
         *, resolution: int = 12) -> bpy.types.Object:
    """A smooth pipe along points (taps, handles), converted to a mesh."""
    curve = bpy.data.curves.new(name, "CURVE")
    curve.dimensions = "3D"
    curve.bevel_depth = radius
    curve.bevel_resolution = seg(4, 1)
    curve.resolution_u = seg(resolution, 3)
    curve.use_fill_caps = True
    spline = curve.splines.new("BEZIER")
    spline.bezier_points.add(len(points) - 1)
    for bp, co in zip(spline.bezier_points, points, strict=True):
        bp.co = co
        bp.handle_left_type = bp.handle_right_type = "AUTO"
    obj = bpy.data.objects.new(name, curve)
    link(obj, col)
    obj.data.materials.append(mat)
    bpy.context.view_layer.objects.active = obj
    for other in bpy.context.selected_objects:
        other.select_set(False)
    obj.select_set(True)
    bpy.ops.object.convert(target="MESH")
    return bpy.context.active_object


def subdivide(obj: bpy.types.Object, levels: int = 2) -> bpy.types.Object:
    mod = obj.modifiers.new("Subsurf", "SUBSURF")
    mod.levels = levels
    mod.render_levels = levels
    return obj


def parent(child: bpy.types.Object, parent_obj: bpy.types.Object) -> None:
    bpy.context.view_layer.update()
    child.parent = parent_obj
    child.matrix_parent_inverse = parent_obj.matrix_world.inverted()


def empty(name: str, loc=(0, 0, 0), col=None) -> bpy.types.Object:
    obj = bpy.data.objects.new(name, None)
    obj.location = loc
    link(obj, col)
    return obj


def export_glb(path: Path, objects: list[bpy.types.Object]) -> None:
    bpy.context.view_layer.update()
    for obj in bpy.context.view_layer.objects:
        obj.select_set(False)
    for obj in objects:
        for o in [obj, *obj.children_recursive]:
            o.select_set(True)
    path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", use_selection=True, export_apply=True,
                              export_yup=True, export_texcoords=True, export_normals=True, export_materials="EXPORT",
                              export_extras=True)


def matrix_identity() -> Matrix:
    return Matrix.Identity(4)
