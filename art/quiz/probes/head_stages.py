"""The head in its two stages, rendered from the same cameras: the hard-edged planar block (the sculptor's blocky
stage) and the finished smooth head with its features. Views: front, side, top and bottom (orthographic, with the
proportion guide lines of the head drawn in), three-quarter with a 90 mm lens. Run from the repository root:
  blender -b --python art/quiz/probes/head_stages.py -- --character pip --out var/quiz/art/pip/stages_v1
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import bpy  # noqa: E402
import numpy as np  # noqa: E402
from mathutils import Vector  # noqa: E402

import blendkit as bk  # noqa: E402
import headbuild as hb  # noqa: E402
import sdf  # noqa: E402
from head import HeadDesign  # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--character", default="pip")
ap.add_argument("--out", required=True)
ap.add_argument("--skip-smooth", action="store_true")
opt, _ = ap.parse_known_args(argv)

spec = json.loads((Path(__file__).resolve().parents[1] / "characters" / f"{opt.character}.json").read_text("utf-8"))
out = Path(opt.out).resolve()
J = np.array([0.0, 0.0, 1.5])


def clay(name, rgb=(0.5, 0.5, 0.53)):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (*bk.srgb_to_linear(rgb), 1)
    m.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.6
    return m


def guides(design: HeadDesign, hair_line_z: float, skull_top: float, jaw_bottom: float):
    """Thin bright bars at the proportion lines (they show in the front and side views)."""
    lines = {
        "skull top": (skull_top, (1, 1, 1)), "jaw bottom": (jaw_bottom, (1, 1, 1)),
        "half (eye line guide)": ((skull_top + jaw_bottom) / 2, (0.2, 0.9, 1.0)),
        "hairline": (hair_line_z, (1.0, 0.8, 0.2)),
        "brow line (1/3)": (hair_line_z - (hair_line_z - jaw_bottom) / 3, (1.0, 0.3, 0.6)),
        "nose bottom (2/3)": (hair_line_z - 2 * (hair_line_z - jaw_bottom) / 3, (1.0, 0.3, 0.6)),
        "eye centre": (design.eye_frame(1)[0][2], (0.3, 1.0, 0.5)),
    }
    objs = []
    for name, (z, colour) in lines.items():
        m = bpy.data.materials.new(f"guide {name}")
        m.use_nodes = True
        nodes = m.node_tree.nodes
        emit = nodes.new("ShaderNodeEmission")
        emit.inputs["Color"].default_value = (*colour, 1)
        emit.inputs["Strength"].default_value = 3.0
        m.node_tree.links.new(emit.outputs[0], nodes["Material Output"].inputs["Surface"])
        for axis in ("x", "y"):  # one bar across for the front view, one along for the side view
            mesh = bpy.data.meshes.new(f"guide {name} {axis}")
            size = (0.16, 0.0004, 0.0004) if axis == "x" else (0.0004, 0.16, 0.0004)
            hx, hy, hz = size
            v = [(sx * hx, sy * hy, sz * hz) for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]
            f = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
            mesh.from_pydata(v, [], f)
            o = bpy.data.objects.new(mesh.name, mesh)
            o.location = (0, -0.16 if axis == "x" else 0, z + J[2]) if axis == "x" else (0.16, 0, z + J[2])
            o.data.materials.append(m)
            bpy.context.scene.collection.objects.link(o)
            objs.append(o)
    return objs


def views(folder: Path, tag: str, centre_z: float, guide_objs) -> None:
    scene = bpy.context.scene
    bk.stage()
    cam = scene.camera
    shots = {
        "front": ((0, -1.0, centre_z), (0, 0, centre_z), "ORTHO"),
        "side": ((1.0, -0.02, centre_z), (0, -0.02, centre_z), "ORTHO"),
        "top": ((0, -0.0201, centre_z + 1.0), (0, -0.02, centre_z), "ORTHO"),
        "bottom": ((0, -0.0201, centre_z - 1.0), (0, -0.02, centre_z), "ORTHO"),
        "three_quarter": ((0.72, -0.9, centre_z + 0.06), (0, -0.03, centre_z - 0.005), "PERSP"),
    }
    for name, (loc, target, kind) in shots.items():
        for o in guide_objs:
            o.hide_render = name not in ("front", "side") or (name == "front") != o.name.endswith(" x")
        cam.data.type = kind
        cam.data.ortho_scale = 0.34
        cam.data.lens = 90
        scene.render.resolution_x, scene.render.resolution_y = 700, 700
        cam.location = Vector(loc) + Vector((0, 0, 0))
        cam.location.z += 0  # (positions are already in world space)
        cam.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        cam.data.clip_start = 0.01
        scene.render.filepath = str(folder / f"{tag}_{name}.png")
        bpy.ops.render.render(write_still=True)


bpy.ops.wm.read_factory_settings(use_empty=True)
design = HeadDesign(spec.get("head"))
F_block = design.skin_field(blocky=True)
lo, hi = design.at([-0.118, -0.142, -0.12]), design.at([0.118, 0.135, 0.228])
verts, quads = sdf.surface_nets(F_block, lo, hi, 0.0016)
block = bk.make_mesh("block", verts, quads, offset=J)
bk.decimate(block, 6000, symmetric=False)
for poly in block.data.polygons:
    poly.use_smooth = False
block.data.materials.append(clay("clay"))
co = bk.mesh_coords(block) - J
skull_top = float(co[:, 2].max())
front = co[(co[:, 1] < -0.06) & (np.abs(co[:, 0]) < 0.012)]
jaw_bottom = float(front[:, 2].min())
hair_line = float(np.interp(0.0, *np.array(spec["hair"]["hairline"], dtype=float).T)) + design.lift[2]
g = guides(design, hair_line, skull_top, jaw_bottom)
centre_z = J[2] + (skull_top + jaw_bottom) / 2
views(out, "blocky", centre_z, g)
print("PROPORTIONS", json.dumps({"skull_top": round(skull_top, 4), "jaw_bottom": round(jaw_bottom, 4),
                                  "half": round((skull_top + jaw_bottom) / 2, 4),
                                  "eye_centre": round(float(design.eye_frame(1)[0][2]), 4),
                                  "hairline": round(hair_line, 4)}))
if not opt.skip_smooth:
    bpy.data.objects.remove(block)
    builder = hb.HeadBuilder(design, spec["look"], skin_tris=spec.get("skin_tris", 11000), max_edge=None)
    skin = builder.skin()
    builder.skin_keys(skin)
    parts = [skin, builder.teeth("upper"), builder.teeth("lower"), *builder.lids(), *builder.brows()]
    co, faces, rgb, keys, ranges = hb.assemble(parts)
    head = bk.make_mesh("head", co, faces, offset=J)
    bk.point_colours(head, rgb)
    bk.assign(head, bk.vc_material("toon", 0.5))
    for s in (1, -1):
        v, f, cols, centre = design.eyeball(s, spec["look"]["iris"])
        hv, hf = design.highlights(s)
        eye = bk.make_mesh(f"eye{s}", np.vstack([v, hv]), f + [[i + len(v) for i in fc] for fc in hf], offset=J)
        bk.face_colours(eye, cols + [(1.0, 1.0, 1.0)] * len(hf))
        bk.assign(eye, bk.vc_material("eye", 0.08, coat=1.0))
    if "--hair" in argv:
        hp = builder.hair(spec["hair"])
        hobj = bk.make_mesh("hair", hp.co, hp.faces, offset=J)
        bk.point_colours(hobj, hp.rgb)
        bk.assign(hobj, bk.vc_material("hair", 0.5, specular=0.4))
    views(out, "smooth", centre_z, g)
print("DONE")
