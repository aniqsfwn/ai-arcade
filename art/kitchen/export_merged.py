"""Export-time merge: each built character as at most three skinned meshes for the engine.

The builds keep every part as its own object (about 13 to 30 per character) so they stay easy to work on. The game
draws each object, and each material inside it, as its own draw call, so this step runs on a finished build
(var/kitchen/characters/<variant>.blend, never changing it) and writes the engine's copy:

- every part gets one shared material: a small palette atlas, one cell per original material (base colour,
  roughness and metal, emission), each face's UVs pointing at its material's cell (nearest filtering, so no colour
  bleeds); parts painted with vertex colours (the skin) keep them, on a white cell;
- the parts are joined into at most three meshes: `<variant>_body` (everything opaque without shape keys),
  `<variant>_face` (every part that carries the face's shape keys, joined by key name) and `<variant>_extras` (thin
  parts that cast no shadow: glasses rims, the monocle and its chain). There are no transparent parts in the cast.

Before merging, the show's poses and loops are authored on the rig (clips.py) and exported with the model
as glTF animations. With --lod, a lighter copy is written too, `<variant>_lod.glb`: the body's parts decimated to that
share of their triangles (the face, which carries the keys, is left whole), for characters seen from further away.
--check renders the clips' key poses to var/kitchen/char_tests/clips_<variant>.png.

    blender -b var/kitchen/characters/<variant>.blend --factory-startup -P art/kitchen/export_merged.py -- --variant critic --lod 0.3

Writes web/public/assets/kitchen/characters/<variant>.glb (and _lod.glb) and var/kitchen/characters/merge_<variant>.json.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from pathlib import Path

from mathutils import Vector as V3

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_character_body as body  # noqa: E402
import clips  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "var" / "kitchen" / "characters"
# KITCHEN_ASSETS_OUT writes somewhere else first, as the build scripts do (kitlib.py): a file in the served folder can
# be locked while the development server is running; copy it over afterwards.
WEB = (Path(os.environ["KITCHEN_ASSETS_OUT"]) if os.environ.get("KITCHEN_ASSETS_OUT")
       else ROOT / "web" / "public" / "assets" / "kitchen") / "characters"
NO_SHADOW = ("glasses", "monocle")      # parts (by object name) that cast no shadow: thin rims ring the cheeks
CELL = 4                                # pixels per palette cell


def linear_to_srgb(c: float) -> float:
    c = min(max(c, 0.0), 1.0)
    return c * 12.92 if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def principled(mat: bpy.types.Material):
    for node in mat.node_tree.nodes:
        if node.type == "BSDF_PRINCIPLED":
            return node
    raise ValueError(f"material {mat.name} has no Principled BSDF")


def material_cell(mat: bpy.types.Material) -> dict:
    """The palette entry of one original material (all are flat colours, some multiplied by vertex colour)."""
    b = principled(mat)
    vertex_colour = b.inputs["Base Color"].is_linked
    base = (1.0, 1.0, 1.0) if vertex_colour else tuple(b.inputs["Base Color"].default_value[:3])
    strength = b.inputs["Emission Strength"].default_value
    em = tuple(min(1.0, c * strength) for c in b.inputs["Emission Color"].default_value[:3]) if strength > 0 \
        else (0.0, 0.0, 0.0)
    if vertex_colour and strength > 0:
        em = (0.0, 0.0, 0.0)            # no skin material glows; keep it that way if one ever did
    return {"base": base, "rough": float(b.inputs["Roughness"].default_value),
            "metal": float(b.inputs["Metallic"].default_value), "emission": em, "vertex_colour": vertex_colour}


def palette(cells: list[dict]) -> tuple[bpy.types.Material, int, int]:
    """One material with three tiny textures (base colour, metal/roughness, emission) in a square grid of cells."""
    per_row = max(1, math.ceil(math.sqrt(len(cells))))
    size = 2 ** math.ceil(math.log2(per_row * CELL))
    base = np.zeros((size, size, 4), dtype=np.float32)
    mr = np.zeros((size, size, 4), dtype=np.float32)
    em = np.zeros((size, size, 4), dtype=np.float32)
    base[..., 3] = mr[..., 3] = em[..., 3] = 1.0
    for i, cell in enumerate(cells):
        cx, cy = (i % per_row) * CELL, (i // per_row) * CELL
        base[cy:cy + CELL, cx:cx + CELL, :3] = [linear_to_srgb(c) for c in cell["base"]]
        mr[cy:cy + CELL, cx:cx + CELL, :3] = [0.0, cell["rough"], cell["metal"]]
        em[cy:cy + CELL, cx:cx + CELL, :3] = [linear_to_srgb(c) for c in cell["emission"]]
    mat = bpy.data.materials.new("atlas")
    mat.use_nodes = True
    nt = mat.node_tree
    b = principled(mat)
    images = {}
    for key, pixels, colourspace in (("base", base, "sRGB"), ("mr", mr, "Non-Color"), ("emission", em, "sRGB")):
        img = bpy.data.images.new(f"atlas_{key}", size, size, alpha=False)
        img.colorspace_settings.name = colourspace
        img.pixels.foreach_set(pixels.ravel())
        img.pack()
        node = nt.nodes.new("ShaderNodeTexImage")
        node.image = img
        node.interpolation = "Closest"
        images[key] = node
    nt.links.new(images["base"].outputs["Color"], b.inputs["Base Color"])
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(images["mr"].outputs["Color"], sep.inputs["Color"])
    nt.links.new(sep.outputs["Green"], b.inputs["Roughness"])
    nt.links.new(sep.outputs["Blue"], b.inputs["Metallic"])
    nt.links.new(images["emission"].outputs["Color"], b.inputs["Emission Color"])
    b.inputs["Emission Strength"].default_value = 1.0
    b.inputs["Specular IOR Level"].default_value = 0.4
    return mat, per_row, size


def cell_uv(index: int, per_row: int, size: int) -> tuple[float, float]:
    cx, cy = (index % per_row) * CELL + CELL / 2, (index // per_row) * CELL + CELL / 2
    return cx / size, cy / size


def prepare(obj: bpy.types.Object, cell_of: dict, cells: list[dict], per_row: int, size: int) -> None:
    """UVs to each face's palette cell and one "Col" corner attribute (the painted colour on vertex-coloured faces,
    white elsewhere), the same on every part so joining keeps both."""
    me = obj.data
    painted = me.color_attributes.get("Col")
    point_cols = None
    if painted is not None:
        values = np.zeros(len(painted.data) * 4, dtype=np.float32)
        painted.data.foreach_get("color", values)
        point_cols = values.reshape(-1, 4)
        domain = painted.domain
    for uv in list(me.uv_layers):
        me.uv_layers.remove(uv)
    uv = me.uv_layers.new(name="atlas")
    loop_uv = np.zeros((len(me.loops), 2), dtype=np.float32)
    loop_col = np.ones((len(me.loops), 4), dtype=np.float32)
    loop_vert = np.zeros(len(me.loops), dtype=np.int64)
    me.loops.foreach_get("vertex_index", loop_vert)
    for poly in me.polygons:
        mat = obj.material_slots[poly.material_index].material if obj.material_slots else None
        idx = cell_of[mat.name] if mat is not None else 0
        u, v = cell_uv(idx, per_row, size)
        rng = range(poly.loop_start, poly.loop_start + poly.loop_total)
        loop_uv[rng.start:rng.stop] = (u, v)
        if mat is not None and cells[idx]["vertex_colour"] and point_cols is not None:
            if domain == "POINT":
                loop_col[rng.start:rng.stop] = point_cols[loop_vert[rng.start:rng.stop]]
            else:
                loop_col[rng.start:rng.stop] = point_cols[rng.start:rng.stop]
    uv.data.foreach_set("uv", loop_uv.ravel())
    if painted is not None:
        me.color_attributes.remove(painted)
    col = me.color_attributes.new("Col", "FLOAT_COLOR", "CORNER")
    col.data.foreach_set("color", loop_col.ravel())
    me.color_attributes.active_color = col
    me.attributes.default_color_name = "Col"


def join(objs: list[bpy.types.Object], name: str, atlas: bpy.types.Material) -> bpy.types.Object:
    active = objs[0]
    with bpy.context.temp_override(active_object=active, object=active, selected_objects=objs,
                                   selected_editable_objects=objs):
        if len(objs) > 1:
            bpy.ops.object.join()
    out = active
    for me in [m for m in bpy.data.meshes if m.users == 0]:     # the joined parts' data, so names stay free
        bpy.data.meshes.remove(me)
    out.name = name
    out.data.name = name
    verts = len(out.data.vertices)
    keys = len(out.data.shape_keys.key_blocks) if out.data.shape_keys else 0
    if out.data.validate(verbose=True):            # loose or duplicate edges a cut left in an older build
        print("REPAIRED", name)
    assert len(out.data.vertices) == verts, f"{name}: validation changed the vertices"
    assert (len(out.data.shape_keys.key_blocks) if out.data.shape_keys else 0) == keys, name
    out.data.materials.clear()
    out.data.materials.append(atlas)
    out.data.polygons.foreach_set("material_index", [0] * len(out.data.polygons))
    mods = [m for m in out.modifiers if m.type == "ARMATURE"]
    for extra in mods[1:]:
        out.modifiers.remove(extra)
    return out


def counts(objs: list[bpy.types.Object]) -> dict:
    tris = sum(sum(len(p.vertices) - 2 for p in o.data.polygons) for o in objs)
    slots = sum(len({p.material_index for p in o.data.polygons}) for o in objs)
    return {"meshes": len(objs), "material slots in use (one draw call each)": slots, "triangles": tris,
            "vertices": sum(len(o.data.vertices) for o in objs)}


def decimate(objs: list[bpy.types.Object], ratio: float) -> None:
    """Collapse each part to `ratio` of its triangles (before the atlas UVs, so no face spans two cells), then keep
    each vertex's four strongest bone weights again (a collapse blends the weights of the vertices it merges)."""
    for obj in objs:
        mod = obj.modifiers.new("lod", "DECIMATE")
        mod.ratio = ratio
        mod.use_collapse_triangulate = True
        obj.modifiers.move(len(obj.modifiers) - 1, 0)
        with bpy.context.temp_override(object=obj, active_object=obj):
            bpy.ops.object.modifier_apply(modifier="lod")
        body.limit_influences(obj)


def check_render(variant: str, rig) -> None:
    """Each clip's key poses from the front three-quarter and the side, before the parts are merged."""
    import render_character as rc  # noqa: PLC0415
    keys = {"chef": [("idle", 0), ("chop", 0), ("chop", 3), ("stir", 0), ("stir", 12), ("present", 0)],
            "critic": [("idle", 0), ("taste", 7), ("taste", 13), ("taste", 20)]}
    shots = keys.get(variant, [("idle", 0)])
    top = None
    if variant == "chef":
        bpy.ops.mesh.primitive_cube_add(size=1)
        top = bpy.context.active_object
        bf = clips.belly_front(bc_props(variant))
        top.scale = (1.6, 0.62, clips.TOP)
        top.location = (0, -(bf + 0.05) - 0.31, clips.TOP / 2)
    rc.eevee(480, 600, samples=24)
    shown = {name: clip for name, (_s, clip, *_rest) in PROPS.get(variant, {}).items()}
    rc.world_colour("#8E8A9A", 0.45)
    target = V3((0, -0.2, 1.0))
    rc.inspection_lights(target, 1.0)
    tiles = []
    for name, frame in shots:
        clips.pose_at(rig, name, frame)
        for prop, clip in shown.items():          # each prop only in its own clip, as the page shows it
            obj = bpy.data.objects.get(f"prop_{prop}")
            if obj is not None:
                obj.hide_render = clip != name
        for view, ang in (("3q", -0.6), ("side", -math.pi / 2)):
            cam = rc.camera(target + V3((math.sin(ang) * 5.2, -math.cos(ang) * 5.2, 0.4)), target, vfov=0.42)
            rc.label(f"{variant} {name} {frame} {view}", cam, height=0.04)
            tiles.append(rc.render(rc.TESTS / f"clip_{variant}_{name}_{frame}_{view}.png"))
            rc.clear_cams()
    clips.unpose(rig)
    if top is not None:
        bpy.data.objects.remove(top)
    print("SAVED", rc.grid(tiles, 4, rc.TESTS / f"clips_{variant}.png"))


def bc_props(variant: str):
    import build_character as bc  # noqa: PLC0415
    return bc.PROPORTIONS[variant]


# What each character holds (a held object rides on a socket bone under the hand):
# every character has a socket bone under each hand (hands.add_hand_sockets: Deform on, at the grip centre of the
# palm). Each prop is built in props.py, placed against the hand in the clip and frame named, and parented to that
# hand's socket, so it rides in the hand in every frame and the engine only shows or hides it.
#   prop: (socket, clip, frame, where its grip sits, its +x, its up (+z in Blender, +y in the engine), the axis kept)
PROPS = {
    "chef": {
        "knife": ("socket_hand.R", "chop", 0, "grip.R", clips.KNIFE_DIR, V3((0.0, 0.0, 1.0)), "x"),
        "spoon": ("socket_hand.R", "stir", 0, "grip.R", V3((1.0, 0.0, 0.0)), clips.SPOON_DIR, "up"),
        "pan": ("socket_hand.L", "stir", 0, "grip.L", clips.PAN_DIR, V3((0.0, 0.0, 1.0)), "x"),
        "plate": ("socket_hand.L", "present", 0, "between_hands", V3((1.0, 0.0, 0.0)), V3((0.0, 0.0, 1.0)), "up"),
    },
    "critic": {
        "fork": ("socket_hand.R", "taste", 7, "pinch.R", None, None, "x"),
    },
}


def add_props(variant: str, rig) -> list[bpy.types.Object]:
    import hands  # noqa: PLC0415
    import props  # noqa: PLC0415
    specs = PROPS.get(variant, {})
    if not specs:
        return []
    built = props.build(list(specs))
    placed = []
    for name, (socket, clip_name, frame, where, x_axis, y_axis, keep) in specs.items():
        clips.pose_at(rig, clip_name, frame)
        if where.startswith("grip."):
            at = hands.grip_centre(rig, where[-1])
        elif where == "pinch.R":
            wrist, fwd, back, _x = hands.palm_frame(rig, "R")
            at = hands.grip_centre(rig, "R") + fwd * 0.05
            x_axis, y_axis = fwd, back            # the fork follows the pinching fingers, tines ahead of them
        else:
            left = rc_bone(rig, "hand.L").translation
            right = rc_bone(rig, "hand.R").translation
            at = (left + right) / 2 + V3((0.0, -0.04, 0.03))
        obj = built[name]
        wanted = props.place(obj, at, V3(x_axis), V3(y_axis), keep)
        obj.parent = rig
        obj.parent_type = "BONE"
        obj.parent_bone = socket
        bpy.context.view_layer.update()
        obj.matrix_world = wanted
        bpy.context.view_layer.update()
        placed.append(obj)
    clips.unpose(rig)
    return placed


def rc_bone(rig, name: str):
    import render_character as rc  # noqa: PLC0415
    return rc.bone_matrix(rig, name)


def run(variant: str, lod: float | None, check: bool) -> dict:
    rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    names = clips.author(variant, rig)
    import hands  # noqa: PLC0415
    sockets = hands.add_hand_sockets(rig)
    held = add_props(variant, rig)
    if check:
        check_render(variant, rig)
    parts = [o for o in bpy.data.objects if o.type == "MESH" and o.parent == rig and o not in held]
    before = counts(parts)
    keyed = [o for o in parts if o.data.shape_keys is not None]
    keyed.sort(key=lambda o: o.name != "chef_head")              # the head first: its keys lead the join
    extras = [o for o in parts if o not in keyed and any(k in o.name for k in NO_SHADOW)]
    body_parts = [o for o in parts if o not in keyed and o not in extras]
    if lod:
        decimate(body_parts, lod)
    mats = []
    for o in parts + held:
        for slot in o.material_slots:
            if slot.material is not None and slot.material.name not in [m.name for m in mats]:
                mats.append(slot.material)
    cells = [material_cell(m) for m in mats]
    cell_of = {m.name: i for i, m in enumerate(mats)}
    atlas, per_row, size = palette(cells)
    for o in parts + held:
        prepare(o, cell_of, cells, per_row, size)
    for o in held:                     # a prop is its own small mesh on the atlas, hidden until its clip shows it
        o.data.materials.clear()
        o.data.materials.append(atlas)
        o.data.polygons.foreach_set("material_index", [0] * len(o.data.polygons))
    merged = [join(body_parts, f"{variant}_body", atlas), join(keyed, f"{variant}_face", atlas)]
    if extras:
        ex = join(extras, f"{variant}_extras", atlas)
        ex.visible_shadow = False
        merged.append(ex)
    after = counts(merged)
    keys = [kb.name for kb in merged[1].data.shape_keys.key_blocks[1:]]
    WEB.mkdir(parents=True, exist_ok=True)
    path = WEB / (f"{variant}_lod.glb" if lod else f"{variant}.glb")
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    for o in [rig, *merged, *held]:
        o.select_set(True)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", use_selection=True, export_apply=False,
                              export_yup=True, export_skins=True, export_morph=True, export_morph_normal=False,
                              export_def_bones=True, export_influence_nb=4,
                              export_animations=bool(names), export_animation_mode="NLA_TRACKS",
                              export_materials="EXPORT", export_vertex_color="ACTIVE",
                              export_all_vertex_colors=False)
    return {"file": path.name, "before": before, "after": after, "palette": f"{size}x{size}, {len(cells)} cells",
            "meshes": [o.name for o in merged], "props": [o.name for o in held], "morph targets": len(keys),
            "clips": names, "sockets": sockets,
            "glb bytes": path.stat().st_size}


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", required=True)
    ap.add_argument("--lod", type=float, default=None)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)
    report = {"variant": args.variant, "full": run(args.variant, None, args.check)}
    if args.lod:
        bpy.ops.wm.revert_mainfile()                 # back to the build as saved, then the lighter copy
        report["lod"] = run(args.variant, args.lod, False)
    (OUT / f"merge_{args.variant}.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print("MERGED", json.dumps(report))


if __name__ == "__main__":
    main()
