"""Builds a Quiz Showdown character in Blender and exports it for the game.

Body: an MPFB (MakeHuman, CC0) human with its 53-bone game-engine rig, UVs and clothes. Head: the hand-built
stylized head of head.py, cut at a plane across the neck and joined to the MPFB neck by a band of faces, with its
own face blend shapes (headbuild.FACE_KEYS), eyelids, brows, teeth, freckles, cartoon eyes parented to the `head`
bone and sculpted hair. Skin, brows, mouth, teeth and shoes are coloured through vertex colours (one material);
the clothes keep a greyscale fabric texture from the MPFB asset, multiplied by flat part colours.

Run headless from the repository root (about two minutes):
  "C:/Program Files/Blender Foundation/Blender 4.5/blender.exe" -b --python art/quiz/build_character.py -- \
      --character pip --preview var/quiz/art/pip/v11 --export
Character specs: art/quiz/characters/<id>.json. Previews and the raw export stay under var/quiz/; the optimised
model is written to web/public/assets/quiz/characters/ by web/quiz-devserver/scripts/optimize-character.mjs.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector

from bl_ext.user_default.mpfb.services.humanservice import HumanService
from bl_ext.user_default.mpfb.services.objectservice import ObjectService

REPO = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import blendkit as bk  # noqa: E402
import headbuild as hb  # noqa: E402
import paint  # noqa: E402
import walk  # noqa: E402
from head import HeadDesign, smooth  # noqa: E402

# Body-only stylization (the head is replaced): slightly larger hands, so they read at stage distance.
STYLE_TARGETS = [
    {"target": "l-hand-scale-incr", "value": 0.3},
    {"target": "r-hand-scale-incr", "value": 0.3},
]
ASSETS = Path(bpy.utils.resource_path("USER")) / "extensions" / ".user" / "user_default" / "mpfb" / "data"
LEG_BONES = ("pelvis", "thigh_l", "thigh_r", "calf_l", "calf_r", "foot_l", "foot_r", "ball_l", "ball_r")
ARM_BONES = ("upperarm_l", "upperarm_r", "lowerarm_l", "lowerarm_r", "hand_l", "hand_r")


def args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--character", required=True)
    parser.add_argument("--preview", help="folder for preview renders")
    parser.add_argument("--expressions", action="store_true", help="also render the twelve expressions")
    parser.add_argument("--save", help="save the .blend here")
    parser.add_argument("--export", action="store_true", help="write var/quiz/art/<id>/<id>_raw.glb")
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    return parser.parse_args(argv)


# ---------------------------------------------------------------------------------------------------- MPFB body
def build(spec: dict):
    targets = {t["target"]: t["value"] for t in STYLE_TARGETS}
    targets.update({t["target"]: t["value"] for t in spec.get("targets", [])})
    human_info = {
        "phenotype": spec["phenotype"], "rig": "game_engine", "eyes": "", "eyebrows": "", "eyelashes": "",
        "teeth": "", "tongue": "", "hair": "", "proxy": "",
        "targets": [{"target": k, "value": v} for k, v in targets.items()],
        "clothes": spec["clothes"], "skin_mhmat": "", "skin_material_type": "NONE",
        "eyes_material_type": "NONE", "skin_material_settings": {}, "eyes_material_settings": {}, "expressions": [],
    }
    settings = HumanService.get_default_deserialization_settings()
    settings["subdiv_levels"] = 0
    return HumanService.deserialize_from_dict(human_info, settings)


def bake_shape(obj) -> None:
    """Fold every shape key (MPFB keeps body targets as keys) into the mesh, so its vertices are the real shape."""
    if not obj.data.shape_keys:
        return
    mixed = obj.shape_key_add(name="__mix", from_mix=True)
    co = np.empty(len(obj.data.vertices) * 3, dtype=np.float32)
    mixed.data.foreach_get("co", co)
    obj.shape_key_clear()
    obj.data.vertices.foreach_set("co", co)
    obj.data.update()


def world_coords(obj) -> np.ndarray:
    m = np.array(obj.matrix_world)
    return bk.mesh_coords(obj) @ m[:3, :3].T + m[:3, 3]


def bone_weights(obj, bones: set[str]) -> list[dict]:
    names = {g.index: g.name for g in obj.vertex_groups if g.name in bones}
    out = []
    for v in obj.data.vertices:
        w = {names[g.group]: g.weight for g in v.groups if g.group in names and g.weight > 1e-4}
        total = sum(w.values())
        out.append({k: x / total for k, x in w.items()} if total > 0 else {})
    return out


def apply_modifiers(obj, kinds=("MASK",)) -> None:
    for mod in list(obj.modifiers):
        if mod.type in kinds:
            with bpy.context.temp_override(object=obj, active_object=obj):
                bpy.ops.object.modifier_apply(modifier=mod.name)


def keep_neck(obj, plane: np.ndarray, normal: np.ndarray, margin: float, back: float | None = None) -> None:
    """Clothes hide the body under them with MASK modifiers; a high collar would hide the neck where the head is
    joined on, leaving an open ring. Keep every body vertex within `margin` below the neck cut visible (in front,
    where the open collar shows the throat) and within `back` behind, where the collar stands close to the neck and
    deeper skin would poke through it."""
    co = world_coords(obj)
    height = (co - plane) @ normal
    radial = np.linalg.norm(co - plane - np.outer(height, normal), axis=1)
    if back is not None:
        front = smooth((-(co[:, 1] - plane[1]) + 0.01) / 0.03)  # the character faces -y
        margin = back + (margin - back) * front
    near = (height > -margin) & (radial < 0.075)  # the neck only, not the shoulders it stands on
    idx = [int(i) for i in np.flatnonzero(near)]
    for mod in obj.modifiers:
        if mod.type != "MASK" or not mod.vertex_group:
            continue
        group = obj.vertex_groups.get(mod.vertex_group)
        if group is None:
            continue
        if mod.invert_vertex_group:  # the group lists what is hidden
            group.remove(idx)
        else:                        # the group lists what is shown
            group.add(idx, 1.0, "REPLACE")


def painted_body_colours(obj, png: Path) -> np.ndarray:
    """Per-vertex skin colour sampled from the painted skin texture through the body's UVs."""
    px = paint.load(png)
    h, w = px.shape[:2]
    uv = np.empty(len(obj.data.loops) * 2)
    obj.data.uv_layers.active.data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2)
    vidx = np.empty(len(obj.data.loops), dtype=np.int64)
    obj.data.loops.foreach_get("vertex_index", vidx)
    x = np.clip((uv[:, 0] % 1.0) * (w - 1), 0, w - 1).astype(int)
    y = np.clip((uv[:, 1] % 1.0) * (h - 1), 0, h - 1).astype(int)
    col = px[y, x, :3]
    acc = np.zeros((len(obj.data.vertices), 3))
    cnt = np.zeros(len(obj.data.vertices))
    np.add.at(acc, vidx, col)
    np.add.at(cnt, vidx, 1)
    return acc / np.maximum(cnt, 1)[:, None]


def cut_body(obj, point: np.ndarray, normal: np.ndarray) -> None:
    """Remove everything of the body mesh above the neck plane (the old head)."""
    m = np.array(obj.matrix_world)
    inv = np.linalg.inv(m)
    local_point = inv[:3, :3] @ point + inv[:3, 3]
    local_normal = (np.array(obj.matrix_world.to_3x3().inverted().transposed()) @ normal)
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], dist=1e-6,
                           plane_co=Vector(local_point), plane_no=Vector(local_normal), clear_outer=True)
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()


def boundary_vertices(faces, count) -> np.ndarray:
    edges = {}
    for f in faces:
        for a, b in zip(f, list(f[1:]) + [f[0]]):
            key = (min(a, b), max(a, b))
            edges[key] = edges.get(key, 0) + 1
    out = np.zeros(count, dtype=bool)
    for (a, b), n in edges.items():
        if n == 1:
            out[a] = out[b] = True
    return out


def ring_order(co: np.ndarray, idx: np.ndarray, centre: np.ndarray, normal: np.ndarray):
    u = np.cross(normal, [0.0, 1.0, 0.0])
    u /= np.linalg.norm(u)
    v = np.cross(normal, u)
    rel = co[idx] - centre
    angle = np.arctan2(rel @ v, rel @ u)
    order = np.argsort(angle)
    return idx[order], angle[order]


def nearest_index(points: np.ndarray, queries: np.ndarray, chunk: int = 512) -> np.ndarray:
    """Index of the nearest of `points` for each query (brute force in chunks; a few thousand points)."""
    out = np.empty(len(queries), dtype=np.int64)
    for i in range(0, len(queries), chunk):
        q = queries[i:i + chunk]
        d = ((q[:, None, :] - points[None, :, :]) ** 2).sum(axis=2)
        out[i:i + chunk] = d.argmin(axis=1)
    return out


def smooth_normals(obj, co, faces, offset, ranges, head_co, design, J, S, plane, normal, gap) -> None:
    """Custom normals where separate or stretched surfaces meet, so the shading runs on without a rim or a streak:
    - the eyelid shells take the normal of the skin they lie against, fading to their own towards the lash line;
    - under the jaw and round the neck join (head skin below the jaw line, the band, the body's collar ring) the
      normals are averaged with their neighbours' several times.
    Shape keys keep these: the optimiser zeroes the normal change of every vertex a key does not move."""
    mesh = obj.data
    n = np.array([v.vector[:] for v in mesh.vertex_normals], dtype=np.float64)
    s0, s1 = ranges["skin"]
    skin_co = head_co[s0:s1]
    for name, (a0, a1) in ranges.items():
        if not name.startswith("lid_"):
            continue
        idx = np.arange(a0, a1)
        nearest = nearest_index(skin_co, head_co[idx])
        dist = np.linalg.norm(head_co[idx] - skin_co[nearest], axis=1)
        w = 1.0 - smooth((dist - 0.0008) / 0.0016)
        n[offset + idx] = n[offset + idx] * (1 - w[:, None]) + n[offset + s0 + nearest] * w[:, None]
    # the neck: below the under-jaw plane (behind the chin) and within 3 cm of the join, both sides
    p0, n0 = design.p["cuts"]["planes"][6][0], design.p["cuts"]["planes"][6][1]
    d = (co - J) / S
    z_line = design.at(p0)[2] - n0[1] / n0[2] * (d[:, 1] - design.at(p0)[1])
    chin_y = design.at(design.p["chin_box"]["c"])[1]
    under = (1.0 - smooth((d[:, 2] - (z_line + 0.004)) / 0.008)) * smooth((d[:, 1] - (chin_y + 0.008)) / 0.012)
    near_join = 1.0 - smooth((np.abs((co - plane) @ normal - gap / 2) - 0.03) / 0.015)
    head_skin = np.zeros(len(co), dtype=bool)
    head_skin[offset + s0:offset + s1] = True
    under[~head_skin] = 0.0                                   # the body below is not "under the jaw"
    region = np.maximum(under, near_join)
    region[offset + s1:] = 0.0                                # not the teeth, lids or brows
    neighbours = [[] for _ in range(len(co))]
    for f in faces:
        for a, b in zip(f, f[1:] + f[:1]):
            neighbours[a].append(b)
    active = np.flatnonzero(region > 1e-3)
    for _ in range(10):
        avg = n.copy()
        for i in active:
            if neighbours[i]:
                avg[i] = n[neighbours[i]].mean(axis=0)
        n[active] = n[active] * (1 - region[active, None] * 0.8) + avg[active] * region[active, None] * 0.8
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
    mesh.normals_split_custom_set_from_vertices([tuple(v) for v in n])


def zipper(ring_a, ang_a, ring_b, ang_b) -> list[list[int]]:
    """Triangles joining two closed rings sorted by angle around the same axis (walks both rings together)."""
    faces = []
    na, nb = len(ring_a), len(ring_b)
    i = j = 0
    # start both rings at their vertex nearest to angle -pi
    while i < na or j < nb:
        a0, a1 = ring_a[i % na], ring_a[(i + 1) % na]
        b0, b1 = ring_b[j % nb], ring_b[(j + 1) % nb]
        next_a = ang_a[(i + 1) % na] + (2 * math.pi if i + 1 >= na else 0)
        next_b = ang_b[(j + 1) % nb] + (2 * math.pi if j + 1 >= nb else 0)
        if (next_a <= next_b and i < na) or j >= nb:
            faces.append([a0, a1, b0])
            i += 1
        else:
            faces.append([a0, b1, b0])
            j += 1
    return faces


# ---------------------------------------------------------------------------------------------------- clothes
def clothes(spec: dict, work: Path, toon) -> None:
    for obj in [o for o in bpy.data.objects if o.type == "MESH"]:
        name = obj.name.lower()
        key = next((k for k in spec.get("outfit", {}) if k in name), None)
        if key is None:
            continue
        parts = spec["outfit"][key]
        if parts.get("flat"):  # shoes and other simple pieces: vertex colours through the shared material
            if parts.get("tris"):
                bk.decimate(obj, parts["tris"])
            co = world_coords(obj)
            colour = np.tile(np.array(parts["colour"]), (len(co), 1))
            if "sole" in parts:
                low = co[:, 2] < co[:, 2].min() + parts.get("sole_height", 0.022)
                colour[low] = parts["sole"]
            bk.point_colours(obj, colour)
            bk.assign(obj, toon)
            continue
        shirt = parts.get("shirt_island")  # [u, v] inside the shirt-front piece (collar and tie)
        protect = None
        if shirt:
            group = obj.vertex_groups.new(name="quiz_keep")
            keep = {v for f in uv_island(obj, shirt) for v in obj.data.polygons[f].vertices}
            group.add(sorted(keep), 1.0, "REPLACE")
            protect = group.name
            print("SHIRT island", len(keep), "verts before decimation")
        if parts.get("tris"):  # heavy garments are reduced (collapse keeps the UVs)
            bk.decimate(obj, parts["tris"], protect=protect)
        if protect:  # only for the decimation: not a bone, and it would count as a fifth weight
            obj.vertex_groups.remove(obj.vertex_groups[protect])
        regions, island = [], []
        if shirt:
            island = uv_island(obj, shirt)
            uv = _loop_uvs(obj)
            polys = [uv[obj.data.polygons[f].loop_start:obj.data.polygons[f].loop_start + obj.data.polygons[f].loop_total]
                     for f in island]
            regions.append({"mask": paint.uv_mask(polys, 1024, grow=3), "rgb": parts["shirt"],
                            "tie": parts["trim"] if parts.get("tie", True) else None})
            print("SHIRT island", len(island), "faces after decimation")
        if parts.get("tailor"):
            tailor(obj, parts["tailor"], island)
        src = _original_image(obj)
        detail_png = paint.detail(src, work / f"{key}_detail.png", patches=parts.get("patches", []),
                                  regions=regions, contrast=parts.get("contrast", 0.55)) if src else None
        # cloth is matte (wool, cotton, denim): rough, no sheen, a weak specular
        material = _textured_material(f"{spec['id']}_{key}", detail_png, parts.get("roughness", 0.88),
                                      sheen=parts.get("sheen", 0.0), specular=parts.get("specular", 0.25))

        if "uv_regions" in parts:
            _paint_by_uv(obj, parts)
        else:
            def colour_for(bone, p=parts):
                if bone in LEG_BONES and "legs" in p:
                    return p["legs"]
                if bone in ARM_BONES and "sleeves" in p:
                    return p["sleeves"]
                return p["colour"]
            _paint_by_bone(obj, colour_for)
        if island:  # the shirt piece takes its colours from the texture
            _set_face_colours(obj, island, (1.0, 1.0, 1.0))
        for u, v, name in parts.get("island_colours", []):  # whole pattern pieces (a skirt, a collar) by UV island
            _set_face_colours(obj, uv_island(obj, (u, v)), tuple(parts[name]))
        bk.assign(obj, material)


def _loop_uvs(obj) -> np.ndarray:
    uv = np.empty(len(obj.data.loops) * 2)
    obj.data.uv_layers.active.data.foreach_get("uv", uv)
    return uv.reshape(-1, 2)


def uv_island(obj, at) -> list[int]:
    """The faces of the UV island (one pattern piece of a garment) whose UV centre lies nearest `at`: faces are
    joined where they share a corner with the same vertex and the same UV."""
    mesh = obj.data
    uv = _loop_uvs(obj)
    vidx = np.empty(len(mesh.loops), dtype=np.int64)
    mesh.loops.foreach_get("vertex_index", vidx)
    parent = list(range(len(mesh.polygons)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    owner: dict = {}
    centres = np.empty((len(mesh.polygons), 2))
    for poly in mesh.polygons:
        loops = range(poly.loop_start, poly.loop_start + poly.loop_total)
        centres[poly.index] = uv[poly.loop_start:poly.loop_start + poly.loop_total].mean(axis=0)
        for li in loops:
            key = (int(vidx[li]), round(float(uv[li, 0]), 4), round(float(uv[li, 1]), 4))
            if key in owner:
                a, b = find(poly.index), find(owner[key])
                if a != b:
                    parent[a] = b
            else:
                owner[key] = poly.index
    root = find(int(np.argmin(np.linalg.norm(centres - np.asarray(at), axis=1))))
    return [i for i in range(len(parent)) if find(i) == root]


def _set_face_colours(obj, faces, rgb) -> None:
    attr = obj.data.color_attributes["Col"]
    data = np.empty(len(attr.data) * 4, dtype=np.float32)
    attr.data.foreach_get("color_srgb", data)
    data = data.reshape(-1, 4)
    for f in faces:
        poly = obj.data.polygons[f]
        data[poly.loop_start:poly.loop_start + poly.loop_total, :3] = rgb
    attr.data.foreach_set("color_srgb", data.ravel())


def tailor(obj, cfg: dict, shirt_faces) -> None:
    """Gives a tailored jacket its shape in silhouette, by moving the garment's vertices by position (world z up,
    the character facing -y), so the pieces layered at one place (jacket, shirt, trousers) move together:
    - waist: everything within the torso is drawn in round the waist (x by waist[0], y by waist[1], fraction);
    - flare: the jacket's own pieces (UV v at or above jacket_v) open out below the waist to the hem;
    - shoulders: lifted and squared outward over the shoulder tops (padding), sleeves with them.
    cfg: {"waist_z", "waist": [fx, fy], "flare": [fx, fy], "shoulder_z", "shoulder": [up, out] (m), "jacket_v"}"""
    co = world_coords(obj)
    uv = _loop_uvs(obj)
    vidx = np.empty(len(obj.data.loops), dtype=np.int64)
    obj.data.loops.foreach_get("vertex_index", vidx)
    vmax = np.zeros(len(co))
    umin = np.ones(len(co))
    np.maximum.at(vmax, vidx, uv[:, 1])
    np.minimum.at(umin, vidx, uv[:, 0])
    jacket = (vmax >= cfg.get("jacket_v", 0.535)) & (umin < cfg.get("jacket_u", 0.73))  # body pieces, not sleeves
    shirt = np.zeros(len(co), dtype=bool)
    for f in shirt_faces:
        shirt[list(obj.data.polygons[f].vertices)] = True
    jacket &= ~shirt
    x, y, z = co[:, 0], co[:, 1], co[:, 2]
    torso = 1.0 - smooth((np.abs(x) - cfg.get("torso_x", 0.17)) / 0.03)
    wz = cfg["waist_z"]
    hem = float(z[jacket].min())
    cy = float(np.median(y[(np.abs(z - wz) < 0.05) & (torso > 0.5)]))
    w = np.exp(-((z - wz) / cfg.get("waist_width", 0.07)) ** 2) * torso
    fx, fy = cfg.get("waist", [0.07, 0.04])
    h = smooth((wz - z) / max(wz - hem, 1e-3)) * jacket * torso
    gx, gy = cfg.get("flare", [0.1, 0.06])
    sx = (1 - fx * w) * (1 + gx * h)
    sy = (1 - fy * w) * (1 + gy * h)
    s = np.exp(-((z - cfg["shoulder_z"]) / 0.05) ** 2) * smooth((np.abs(x) - 0.08) / 0.05) * ~shirt
    up, out = cfg.get("shoulder", [0.008, 0.006])
    new = co.copy()
    new[:, 0] = x * sx + np.sign(x) * out * s
    new[:, 1] = cy + (y - cy) * sy
    new[:, 2] = z + up * s
    m = np.array(obj.matrix_world)
    inv = np.linalg.inv(m)
    bk.set_coords(obj, new @ inv[:3, :3].T + inv[:3, 3])
    print("TAILOR hem", round(hem, 3), "waist centre y", round(cy, 3), "moved", int((np.abs(new - co).max(axis=1) > 1e-4).sum()), "verts")


def _original_image(obj):
    for slot in obj.material_slots:
        if slot.material and slot.material.use_nodes:
            for node in slot.material.node_tree.nodes:
                if node.type == "TEX_IMAGE" and node.image and "normal" not in node.image.name.lower() \
                        and "_ao" not in node.image.name.lower():
                    return Path(bpy.path.abspath(node.image.filepath))
    return None


def _textured_material(name: str, image_path: Path, roughness: float, sheen: float = 0.0, specular: float = 0.5):
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    nodes, links = material.node_tree.nodes, material.node_tree.links
    bsdf = nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Sheen Weight"].default_value = sheen
    bsdf.inputs["Specular IOR Level"].default_value = specular
    bsdf.inputs["Coat Weight"].default_value = 0.0
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(str(image_path), check_existing=True)
    attr = nodes.new("ShaderNodeVertexColor")
    attr.layer_name = "Col"
    mix = nodes.new("ShaderNodeMix")
    mix.data_type, mix.blend_type = "RGBA", "MULTIPLY"
    mix.inputs["Factor"].default_value = 1.0
    links.new(tex.outputs["Color"], mix.inputs["A"])
    links.new(attr.outputs["Color"], mix.inputs["B"])
    links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
    return material


def _paint_by_uv(obj, parts: dict) -> None:
    """Per-face colour from where the face lies in the garment's texture: the UV islands are the garment's own
    pattern pieces (front, back, sleeves, legs), so colour changes fall exactly on its seams.
    uv_regions: [[u_min, u_max, v_min, v_max, part name], ...], first match wins; otherwise "colour"."""
    uv = np.empty(len(obj.data.loops) * 2)
    obj.data.uv_layers.active.data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2)
    names = {g.index: g.name for g in obj.vertex_groups}
    groups = [{names.get(g.group, ""): g.weight for g in v.groups} for v in obj.data.vertices]
    colours = []
    for poly in obj.data.polygons:
        u, v = uv[poly.loop_start:poly.loop_start + poly.loop_total].mean(axis=0)
        weight: dict[str, float] = {}
        for vi in poly.vertices:
            for bone, w in groups[vi].items():
                weight[bone] = weight.get(bone, 0.0) + w
        bone = max(weight, key=weight.get) if weight else ""
        colour = parts["colour"]
        for region in parts["uv_regions"]:
            u0, u1, v0, v1, name = region[:5]
            limb = region[5] if len(region) > 5 else None
            if limb == "arm" and bone not in ARM_BONES:
                continue
            if limb == "collar" and bone not in ("neck_01", "spine_03", "spine_02", "head"):
                continue
            if u0 <= u <= u1 and v0 <= v <= v1:
                colour = parts[name]
                break
        colours.append(colour)
    bk.face_colours(obj, colours)


def _paint_by_bone(obj, colour_for) -> None:
    """Per-face colour from the bone that dominates the face, so hems and cuffs are clean edges."""
    names = {g.index: g.name for g in obj.vertex_groups}
    totals = [{names.get(g.group, ""): g.weight for g in v.groups} for v in obj.data.vertices]
    colours = []
    for poly in obj.data.polygons:
        weight: dict[str, float] = {}
        for vi in poly.vertices:
            for bone, w in totals[vi].items():
                weight[bone] = weight.get(bone, 0.0) + w
        colours.append(colour_for(max(weight, key=weight.get) if weight else ""))
    bk.face_colours(obj, colours)


# ---------------------------------------------------------------------------------------------------- assembly
def main() -> None:
    options = args()
    t0 = time.time()
    spec = json.loads((HERE / "characters" / f"{options.character}.json").read_text(encoding="utf-8"))
    look = spec["look"]
    work = REPO / "var" / "quiz" / "art" / spec["id"]
    (work / "textures").mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    basemesh = build(spec)
    rig = ObjectService.find_object_of_type_amongst_nearest_relatives(basemesh, "Skeleton")
    bones = {b.name for b in rig.data.bones}
    for obj in [o for o in bpy.data.objects if o.type == "MESH"]:
        bake_shape(obj)
    original = measure_mpfb_head(basemesh, rig)
    # skin, lids, brows and mouth share one vertex-colour material: matte, so thin edges (lid rims) do not sparkle
    toon = bk.vc_material(f"{spec['id']}_toon", look.get("skin_roughness", 0.75), specular=look.get("skin_specular", 0.2))

    # --- body: painted skin as vertex colours, hidden parts and helpers removed, old head cut off at the neck
    skin_png = paint.painted_skin(ASSETS / "skins" / "young_caucasian_male" / "young_lightskinned_male_diffuse.png",
                                  look["skin"], work / "textures" / "skin.png")
    bk.point_colours(basemesh, painted_body_colours(basemesh, skin_png))
    neck = rig.data.bones["neck_01"]
    n_head, n_tail = np.array(rig.matrix_world @ neck.head_local), np.array(rig.matrix_world @ neck.tail_local)
    normal = (n_tail - n_head) / np.linalg.norm(n_tail - n_head)
    plane = n_head + (n_tail - n_head) * spec.get("neck_cut", 0.35)
    if spec.get("neck_keep"):  # only where a collar would hide the join (not needed for Pip)
        keep_neck(basemesh, plane, normal, spec["neck_keep"], spec.get("neck_keep_back"))
    apply_modifiers(basemesh)
    cut_body(basemesh, plane, normal)
    body_co = world_coords(basemesh)
    body_faces = [list(p.vertices) for p in basemesh.data.polygons]
    attr = basemesh.data.color_attributes["Col"]
    body_rgb = np.empty(len(attr.data) * 4, dtype=np.float32)
    attr.data.foreach_get("color_srgb", body_rgb)
    body_rgb = body_rgb.reshape(-1, 4)[:, :3].astype(np.float64)
    body_w = bone_weights(basemesh, bones)
    on_plane = np.abs((body_co - plane) @ normal) < 1e-4
    ring_body = np.flatnonzero(on_plane & boundary_vertices(body_faces, len(body_co)))
    ring_span = np.ptp(body_co[ring_body], axis=0) if len(ring_body) else np.zeros(3)
    print("BODY", len(body_co), "verts; neck ring", len(ring_body), "span", np.round(ring_span, 3), round(time.time() - t0, 1), "s")

    # --- the new head, fitted to the head joint and to the body's neck ring
    J = np.array(rig.matrix_world @ rig.data.bones["head"].head_local)
    S = spec.get("head_scale", 1.0)  # the head is designed in its own units; world = J + S * design
    ring_h = (body_co[ring_body] - J) / S
    centre = ring_h.mean(axis=0)
    head_params = json.loads(json.dumps(spec.get("head", {})))
    neck_r = [(ring_h[:, 0].max() - ring_h[:, 0].min()) / 2 * 0.985, (ring_h[:, 1].max() - ring_h[:, 1].min()) / 2 * 0.985]
    head_params.setdefault("neck", {})
    lift = np.array([0.0, 0.0, head_params.get("lift", 0.0)])  # the design adds its lift; the neck must not move
    neck_a = centre - normal * 0.04 - lift
    neck_b = centre + normal * (float((-centre) @ normal) + 0.03) - lift
    # the neck narrows towards the head (taper); widen its base so that it matches the body's ring at the cut
    taper = head_params["neck"].get("taper", 1.0)
    at_cut = 1.0 - (1.0 - taper) * 0.04 / float(np.linalg.norm(neck_b - neck_a))
    neck_r = [r / at_cut for r in neck_r]
    head_params["neck"].update({"a": neck_a.tolist(), "b": neck_b.tolist(), "r": neck_r})
    design = HeadDesign(head_params)
    builder = hb.HeadBuilder(design, look, skin_tris=spec.get("skin_tris", 8000), max_edge=spec.get("max_edge", 0.01))
    gap = spec.get("neck_gap", 0.006)
    skin = builder.skin(cut=(centre + normal * gap / S, normal))
    print("HEAD skin", len(skin.co), "verts; below the cut:", builder.below_cut, round(time.time() - t0, 1), "s")
    builder.skin_keys(skin)
    parts = [skin, builder.teeth("upper"), builder.teeth("lower"), *builder.lids(), *builder.brows()]
    if spec.get("headset"):
        parts.append(builder.headset(spec["headset"]))
    if spec.get("props"):
        parts.append(builder.props(spec["props"]))
    freckles = builder.freckles(skin)
    if freckles is not None:
        parts.append(freckles)
    head_co, head_faces, head_rgb, head_keys, ranges = hb.assemble(parts)
    head_co_w = head_co * S + J
    # the eyelids take the colour of the skin they lie against (all but the dark lash line), so no lighter rim
    s0, s1 = ranges["skin"]
    for name, (a0, a1) in ranges.items():
        if not name.startswith("lid_"):
            continue
        lid = np.arange(a0, a1)
        lid = lid[head_rgb[lid].sum(axis=1) > 0.8]
        nearest = nearest_index(head_co[s0:s1], head_co[lid]) + s0
        head_rgb[lid] = head_rgb[nearest] * 0.96
    # and the first ring of skin round each eye is a few percent darker than the cheek, so no pale outline
    for side in (1, -1):
        centre = design.eye_frame(side)[0]
        dist = np.linalg.norm(head_co[s0:s1] - centre, axis=1)
        ring = 1.0 - smooth((dist - (design.p["eye"]["R"] + 0.003)) / 0.005)
        head_rgb[s0:s1] *= (1.0 - 0.035 * ring)[:, None]

    # --- one skinned mesh: body skin + head, the neck rings joined by a band of triangles
    offset = len(body_co)
    s0, s1 = ranges["skin"]
    skin_bound = boundary_vertices([f for f in head_faces if f[0] < s1 and f[0] >= s0], len(head_co))
    head_ring = np.flatnonzero(skin_bound[s0:s1]) + s0
    head_ring = head_ring[np.abs((head_co_w[head_ring] - (plane + normal * gap)) @ normal) < 0.003]
    axis_point = plane
    rb, ab = ring_order(body_co, ring_body, axis_point, normal)
    rh, ah = ring_order(head_co_w, head_ring, axis_point + normal * gap, normal)
    for label, ang in (("body", ab), ("head", ah)):
        widest = float(np.degrees(np.max(np.diff(np.concatenate([ang, ang[:1] + 2 * np.pi])))))
        if widest > 30:
            raise RuntimeError(f"the {label} neck ring is not closed (gap of {widest:.0f} degrees)")
    band = zipper(list(rb), ab, list(rh + offset), ah)
    all_co = np.vstack([body_co, head_co_w])
    oriented = []
    for tri in band:  # every band triangle faces away from the neck axis
        nrm = np.cross(all_co[tri[1]] - all_co[tri[0]], all_co[tri[2]] - all_co[tri[0]])
        radial = all_co[tri].mean(axis=0) - axis_point
        radial -= normal * (radial @ normal)
        oriented.append(tri if nrm @ radial >= 0 else list(reversed(tri)))
    band = oriented
    faces = body_faces + [[i + offset for i in f] for f in head_faces] + band
    before = all_co.copy()
    # match the head's neck to the body's ring, angle by angle, fading out over 2.5 cm above the band
    u = np.cross(normal, [0.0, 1.0, 0.0])
    u /= np.linalg.norm(u)
    v = np.cross(normal, u)

    def polar(points, base):
        rel = points - base
        rel -= np.outer(rel @ normal, normal)
        return np.arctan2(rel @ v, rel @ u), np.linalg.norm(rel, axis=1), rel

    ang_b, rad_b, _ = polar(all_co[rb], axis_point)
    ang_h, rad_h, _ = polar(all_co[rh + offset], axis_point)
    head_idx = np.arange(offset + s0, offset + s1)
    hgt = (all_co[head_idx] - axis_point) @ normal
    near_join = hgt < gap + 0.025
    idx = head_idx[near_join]
    ang_p, rad_p, rel_p = polar(all_co[idx], axis_point)
    order_b, order_h = np.argsort(ang_b), np.argsort(ang_h)
    want = np.interp(ang_p, ang_b[order_b], rad_b[order_b], period=2 * np.pi)
    have = np.interp(ang_p, ang_h[order_h], rad_h[order_h], period=2 * np.pi)
    fade = 1.0 - smooth((hgt[near_join] - gap) / 0.025)
    all_co[idx] += rel_p / np.maximum(rad_p, 1e-9)[:, None] * ((want - have) * fade)[:, None]
    print("JOIN radius body", round(float(rad_b.mean()), 4), "head", round(float(rad_h.mean()), 4))
    # relax the joint: head vertices just above the band move towards their neighbours (the body ring stays)
    joint = np.zeros(len(all_co), dtype=bool)
    rel_h = (all_co - plane) @ normal
    joint[offset + s0:offset + s1] = rel_h[offset + s0:offset + s1] < gap + 0.012
    neighbours = [[] for _ in range(len(all_co))]
    for f in faces:
        for a, b in zip(f, f[1:] + f[:1]):
            neighbours[a].append(b)
            neighbours[b].append(a)
    for _ in range(4):
        avg = np.array([all_co[nb].mean(axis=0) if (j and nb) else all_co[i]
                        for i, (j, nb) in enumerate(zip(joint, neighbours))])
        all_co[joint] += (avg[joint] - all_co[joint]) * 0.5
    shift = all_co[offset:] - before[offset:]
    head_co_w = all_co[offset:]
    for name in head_keys:
        head_keys[name] = head_keys[name] * S + J + shift
    rgb = np.vstack([body_rgb, head_rgb])
    # the neck colour runs smoothly from the body into the new head
    # (the painted texture is dark along MakeHuman's UV seams around the neck, so the neck takes the plain tone)
    blend = 1.0 - smooth((np.abs((all_co - plane) @ normal) - 0.04) / 0.03)
    rgb = rgb * (1 - blend[:, None]) + np.array(look["skin"]) * blend[:, None]
    print("JOIN rings", len(rb), "+", len(rh), "band", len(band), "faces", round(time.time() - t0, 1), "s")

    obj = bk.make_mesh(f"{spec['id']}_body", all_co, faces)
    smooth_normals(obj, all_co, faces, offset, ranges, head_co, design, J, S, plane, normal, gap)
    bk.point_colours(obj, rgb)
    bk.assign(obj, toon)
    # skin weights: the body keeps MPFB's; the head is on `head`, its neck blends into `neck_01`
    groups = {b: obj.vertex_groups.new(name=b) for b in bones}
    for i, w in enumerate(body_w):
        for bone, x in w.items():
            groups[bone].add([i], x, "REPLACE")
    height = (head_co_w - plane) @ normal
    radial = head_co_w - plane - np.outer(height, normal)
    rdist = np.linalg.norm(radial, axis=1)
    neck_w = (1 - smooth(height / 0.05)) * (1 - smooth((rdist - (max(neck_r) * S + 0.006)) / 0.01))
    neck_w[np.arange(len(head_co)) >= s1] = 0.0
    neck_w[np.arange(len(head_co)) < s0] = 0.0
    for i, w in enumerate(neck_w):
        if w > 1e-3:
            groups["neck_01"].add([offset + i], float(w), "REPLACE")
        if w < 1 - 1e-3:
            groups["head"].add([offset + i], float(1 - w), "REPLACE")
    # face blend shapes (body vertices unchanged in every key)
    obj.shape_key_add(name="Basis", from_mix=False)
    for name, key in head_keys.items():
        # drop the far tails of the smooth falloffs (under 0.03 mm), so each shape is sparse in the file
        tiny = np.linalg.norm(key - head_co_w, axis=1) < 3e-5
        key = np.where(tiny[:, None], head_co_w, key)
        kb = obj.shape_key_add(name=name, from_mix=False)
        kb.data.foreach_set("co", np.vstack([body_co, key]).astype(np.float32).ravel())
    face_test_action(obj)
    obj.parent = rig
    obj.modifiers.new("Armature", "ARMATURE").object = rig
    bpy.data.objects.remove(basemesh)
    print("BODY MESH", len(obj.data.vertices), "verts", len(obj.data.polygons), "faces", len(head_keys), "keys")

    # --- eyes: rigid children of the head bone, each with its origin at the eyeball centre
    eyes = {}
    for s, side in ((1, "l"), (-1, "r")):
        v, f, cols, centre_e = design.eyeball(s, look["iris"])
        hv, hf = design.highlights(s)
        allv = (np.vstack([v, hv]) - centre_e) * S
        centre_e = centre_e * S
        allf = f + [[i + len(v) for i in fc] for fc in hf]
        eye = bk.make_mesh(f"{spec['id']}_eye_{side}", allv, allf)
        bk.face_colours(eye, cols + [(1.0, 1.0, 1.0)] * len(hf))
        bk.assign(eye, bk.vc_material(f"{spec['id']}_eye", 0.08, coat=1.0, specular=0.6))
        eye.parent = rig
        eye.parent_type = "BONE"
        eye.parent_bone = "head"
        bpy.context.view_layer.update()
        eye.matrix_world = Matrix.Translation(Vector(centre_e + J))
        eyes[side] = {"node": eye.name, "centre": (centre_e + J).round(5).tolist(),
                      "forward": design.eye_frame(s)[1].round(5).tolist()}

    # --- hair
    hair_part = builder.hair(spec["hair"])
    hair = bk.make_mesh(f"{spec['id']}_hair", hair_part.co * S + J, hair_part.faces)
    bk.point_colours(hair, hair_part.rgb)
    bk.assign(hair, bk.vc_material(f"{spec['id']}_hair", spec["hair"].get("roughness", 0.5), specular=0.4))
    group = hair.vertex_groups.new(name="head")
    group.add(list(range(len(hair.data.vertices))), 1.0, "REPLACE")
    hair.parent = rig
    hair.modifiers.new("Armature", "ARMATURE").object = rig
    print("HAIR", len(hair_part.co), "verts", round(time.time() - t0, 1), "s")

    clothes(spec, work / "textures", toon)
    limit_weights([o for o in bpy.data.objects if o.type == "MESH"])
    numbers = measure(obj, hair, J, head_co_w[s0:s1], original)
    numbers["triangles"] = {o.name: sum(len(p.vertices) - 2 for p in o.data.polygons)
                            for o in bpy.data.objects if o.type == "MESH"}
    numbers["triangles_total"] = sum(numbers["triangles"].values())
    print("MEASURE", json.dumps(numbers))
    numbers["symmetry"] = builder.symmetry
    expressions = hb.character_expressions(spec)
    sidecar = {"id": spec["id"], "name": spec["name"], "face_keys": list(head_keys), "expressions": expressions,
               "visemes": hb.VISEMES,
               "speech": {e: {v: hb.speak(w, v) for v in hb.VISEMES} for e, w in expressions.items()},
               "poses": hb.EXPRESSION_POSE, "eye_node_only": sorted(hb.EYE_NODE_ONLY), "eyes": eyes, "measure": numbers,
               "jaw_hinge": (builder.hinge * S + J).round(5).tolist()}
    (work / f"{spec['id']}.face.json").write_text(json.dumps(sidecar, indent=1), encoding="utf-8")
    if options.preview:
        preview(Path(options.preview).resolve(), numbers, obj, J, expressions if options.expressions else None)
    # the walk-on clips (art/quiz/walk.py): the finger rolls and rig checks first, then the walk and its stop, their
    # numbers and checks into the sidecar for the game (stride, speed, the stop's travel) and for the audit
    sidecar["rig"] = walk.prepare_rig(rig)
    sidecar["walk"] = walk.author_walk(rig, spec)
    for pb in rig.pose.bones:  # leave the pose at rest after keying (the export binds and places nodes at rest)
        pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
        pb.location = (0.0, 0.0, 0.0)
    (work / f"{spec['id']}.face.json").write_text(json.dumps(sidecar, indent=1), encoding="utf-8")
    if options.save:
        bpy.ops.wm.save_as_mainfile(filepath=str(Path(options.save).resolve()))
    if options.export:
        export(work / f"{spec['id']}_raw.glb", rig)
    print("DONE", round(time.time() - t0, 1), "s")


def face_test_action(obj, spacing: int = 10) -> None:
    """A test action that plays every face shape in turn (each rises to 1 and back over `spacing` frames), so one
    contact sheet or one playback shows all of them. Exported with the model as the animation "face_test"."""
    keys = obj.data.shape_keys
    keys.animation_data_create()
    action = bpy.data.actions.new("face_test")
    action.use_fake_user = True
    keys.animation_data.action = action
    for i, kb in enumerate(keys.key_blocks[1:]):
        peak = 1 + spacing * (i + 1)
        for frame, value in ((peak - spacing / 2, 0.0), (peak, 1.0), (peak + spacing / 2, 0.0)):
            kb.value = value
            kb.keyframe_insert("value", frame=frame)
        kb.value = 0.0
    bpy.context.scene.frame_start, bpy.context.scene.frame_end = 1, 1 + spacing * len(keys.key_blocks)
    track = keys.animation_data.nla_tracks.new()
    track.name = "face_test"
    track.strips.new("face_test", 1, action)
    keys.animation_data.action = None


def measure_mpfb_head(basemesh, rig) -> dict:
    """The original (realistic) MPFB head's height, chin to crown, for the scale comparison."""
    co = world_coords(basemesh)
    body = basemesh.vertex_groups["body"].index
    visible = np.array([any(g.group == body for g in v.groups) for v in basemesh.data.vertices])
    head_z = (rig.matrix_world @ rig.data.bones["head"].head_local).z
    head_y = (rig.matrix_world @ rig.data.bones["head"].head_local).y
    c = co[visible]
    jaw = c[(c[:, 2] > head_z - 0.11) & (c[:, 2] < head_z + 0.05) & (c[:, 1] < head_y - 0.068) & (np.abs(c[:, 0]) < 0.012)]
    top = c[:, 2].max()
    width = c[(c[:, 2] > head_z + 0.03) & (c[:, 2] < head_z + 0.12)]
    return {"head_m": round(float(top - jaw[:, 2].min()), 4), "height_m": round(float(top - c[:, 2].min()), 4),
            "head_width_m": round(float(np.ptp(width[:, 0])), 4)}


def limit_weights(objects, limit: int = 4) -> None:
    """glTF carries four bone influences per vertex and Babylon.js uses four, so the Blender renders must deform
    the same way: at most `limit` deform-bone weights per vertex, normalised, and no Preserve Volume (linear blend
    skinning only). Prints the largest count per mesh before and after."""
    report = {}
    for obj in objects:
        if not obj.vertex_groups or not any(m.type == "ARMATURE" for m in obj.modifiers):
            continue
        for mod in obj.modifiers:
            if mod.type == "ARMATURE":
                mod.use_deform_preserve_volume = False
        before = max((sum(1 for g in v.groups if g.weight > 1e-6) for v in obj.data.vertices), default=0)
        for other in bpy.context.view_layer.objects:
            other.select_set(False)
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.vertex_group_limit_total(group_select_mode="BONE_DEFORM", limit=limit)
        bpy.ops.object.vertex_group_normalize_all(group_select_mode="BONE_DEFORM", lock_active=False)
        after = max((sum(1 for g in v.groups if g.weight > 1e-6) for v in obj.data.vertices), default=0)
        report[obj.name] = [before, after]
    print("WEIGHTS most bones per vertex, before and after:", report)


def measure(body, hair, J, head_skin_w, original) -> dict:
    co = world_coords(body)
    hair_top = world_coords(hair)[:, 2].max()
    skull_top = head_skin_w[:, 2].max()
    # the chin: the lowest point of the face in front of the neck (the neck's front is about 6 cm before the joint)
    front = head_skin_w[(head_skin_w[:, 1] < J[1] - 0.068) & (np.abs(head_skin_w[:, 0]) < 0.012)
                        & (head_skin_w[:, 2] > J[2] - 0.11)]
    chin = front[:, 2].min()
    floor = min([co[:, 2].min(), *(world_coords(o)[:, 2].min() for o in bpy.data.objects
                                     if o.type == "MESH" and ("shoes" in o.name.lower() or "suit" in o.name.lower()))])
    head = skull_top - chin
    width = head_skin_w[(head_skin_w[:, 2] > J[2] + 0.03) & (head_skin_w[:, 2] < J[2] + 0.12)]
    return {"height_m": round(float(skull_top - floor), 3), "height_with_hair_m": round(float(hair_top - floor), 3),
            "head_m": round(float(head), 4), "heads_tall": round(float((skull_top - floor) / head), 2),
            "head_vs_mpfb": round(float(head / original["head_m"]), 3),
            "head_width_m": round(float(np.ptp(width[:, 0])), 4),
            "width_vs_mpfb": round(float(np.ptp(width[:, 0]) / original["head_width_m"]), 3),
            "mpfb_head_m": original["head_m"], "mpfb_heads_tall": round(original["height_m"] / original["head_m"], 2),
            "head_joint": [round(float(c), 4) for c in J], "face_z": round(float(J[2] + 0.06), 3)}


def preview(folder: Path, numbers: dict, body, J, expressions: dict | None) -> None:
    height = numbers["height_with_hair_m"]
    mid = height * 0.52
    bk.render(folder / "front.png", (0, -4.2, mid), (0, 0, mid), 40)
    bk.render(folder / "three_quarter.png", (-2.5, -3.2, mid + 0.1), (0, 0, mid), 40)
    face = numbers["face_z"]
    # faces are judged with a long lens (about 90 mm), from about 1.4 m
    bk.render(folder / "face.png", (0.0, -1.45, face + 0.03), (0, J[1], face + 0.0), 90, (640, 800))
    bk.render(folder / "face_three_quarter.png", (-0.95, -1.1, face + 0.06), (0, J[1], face + 0.0), 90, (640, 800))
    bk.render(folder / "side.png", (1.45, J[1] - 0.02, face + 0.02), (0, J[1], face + 0.0), 90, (640, 800))
    bk.render(folder / "top.png", (0.0, J[1] - 0.001, face + 1.4), (0, J[1], face), 90, (640, 640))
    if expressions:
        tracks = body.data.shape_keys.animation_data.nla_tracks if body.data.shape_keys.animation_data else []
        for track in tracks:  # the face test action would override the values set here
            track.mute = True
        keys = body.data.shape_keys.key_blocks
        for name, weights in expressions.items():
            for kb in keys[1:]:
                kb.value = weights.get(kb.name, 0.0)
            pose_face(body, hb.EXPRESSION_POSE.get(name, {}))
            bk.render(folder / "expr" / f"{name}.png", (0.1, -1.4, face + 0.02), (0, J[1] - 0.04, face - 0.01),
                      100, (520, 600))
        pose_face(body, {})
        for kb in keys[1:]:
            kb.value = 0.0
        for track in tracks:
            track.mute = False


def pose_face(body, pose: dict) -> None:
    """The expression's gaze and head pose for a review render: the head bone rolled (tilt) and tipped (nod) about
    the head joint, then the eyeballs turned about their own centres. pose = {} puts everything back."""
    rig = body.parent
    pb = rig.pose.bones["head"]
    h = pb.bone.head_local
    turn = Euler((math.radians(-pose.get("nod", 0.0)), math.radians(pose.get("tilt", 0.0)), 0.0)).to_matrix().to_4x4()
    pb.matrix = Matrix.Translation(h) @ turn @ Matrix.Translation(-h) @ pb.bone.matrix_local
    eyes = [o for o in bpy.data.objects if "_eye_" in o.name]
    for eye in eyes:
        if "rest_basis" not in eye:
            eye["rest_basis"] = [v for row in eye.matrix_basis for v in row]
        r = eye["rest_basis"]
        eye.matrix_basis = Matrix([r[0:4], r[4:8], r[8:12], r[12:16]])
    bpy.context.view_layer.update()
    yaw, pitch = pose.get("look", [0, 0])
    for eye in eyes:
        m0 = eye.matrix_world.copy()
        c = m0.to_translation()
        look = Euler((math.radians(-pitch), 0.0, math.radians(yaw))).to_matrix().to_4x4()
        eye.matrix_world = Matrix.Translation(c) @ look @ Matrix.Translation(-c) @ m0
    bpy.context.view_layer.update()


def export(path: Path, rig) -> None:
    bpy.ops.object.select_all(action="DESELECT")
    for o in bpy.data.objects:
        if o.type in ("MESH", "ARMATURE"):
            o.select_set(True)
    props = set(bpy.ops.export_scene.gltf.get_rna_type().properties.keys())
    wanted = dict(filepath=str(path), export_format="GLB", use_selection=True, export_skins=True, export_morph=True,
                  export_morph_normal=True, export_try_sparse_sk=True, export_animations=True, export_influence_nb=4,
                  export_morph_animation=True, export_animation_mode="NLA_TRACKS", export_apply=False,
                  export_yup=True, export_image_format="AUTO", export_vertex_color="MATERIAL",
                  export_all_vertex_colors=False)
    # every setting must exist in this Blender's exporter (checked in 4.5.10 LTS, 5 December 2026): a misspelt or
    # renamed one would otherwise be dropped without a word and the exporter's default used instead
    unknown = [k for k in wanted if k not in props and k != "filepath"]
    if unknown:
        raise RuntimeError(f"glTF exporter settings unknown to this Blender: {unknown}")
    bpy.ops.export_scene.gltf(**wanted)
    print("EXPORT", path, round(path.stat().st_size / 1048576, 2), "MB")


if __name__ == "__main__":
    main()
