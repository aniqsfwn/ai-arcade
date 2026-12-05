"""Head-only preview for shaping the stylized head quickly (no body, no rig). Run from the repository root:
  blender -b --python art/quiz/probes/head_preview.py -- --character pip --out var/quiz/art/pip/head_v1 [--expressions]
"""

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import bpy  # noqa: E402
import numpy as np  # noqa: E402

import blendkit as bk  # noqa: E402
import headbuild as hb  # noqa: E402
from head import HeadDesign  # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--character", default="pip")
ap.add_argument("--out", required=True)
ap.add_argument("--expressions", action="store_true")
ap.add_argument("--step", type=float, default=0.0009)
opt, _ = ap.parse_known_args(argv)

spec = json.loads((Path(__file__).resolve().parents[1] / "characters" / f"{opt.character}.json").read_text("utf-8"))
bpy.ops.wm.read_factory_settings(use_empty=True)
J = np.array([0.0, -0.04, 1.556])
t0 = time.time()
design = HeadDesign(spec.get("head"))
look = spec["look"]
builder = hb.HeadBuilder(design, look, step=opt.step, skin_tris=8000, max_edge=(None if "--nosplit" in sys.argv else 0.01))
skin = builder.skin()
print("SKIN", len(skin.co), "verts", round(time.time() - t0, 1), "s")
builder.skin_keys(skin)
parts = [skin, builder.teeth("upper"), builder.teeth("lower"), *builder.lids(), *builder.brows()]
co, faces, rgb, keys, ranges = hb.assemble(parts)
print("ASSEMBLED", len(co), "verts", len(faces), "faces", len(keys), "keys", round(time.time() - t0, 1), "s")
obj = bk.make_mesh("head", co, faces, offset=J)
bk.point_colours(obj, rgb)
bk.assign(obj, bk.vc_material("toon", 0.5))
obj.shape_key_add(name="Basis", from_mix=False)
for name, k in keys.items():
    sk = obj.shape_key_add(name=name, from_mix=False)
    sk.data.foreach_set("co", (k + J).astype(np.float32).ravel())
for s in (1, -1):
    v, f, cols, centre = design.eyeball(s, look["iris"])
    eye = bk.make_mesh(f"eye{s}", v, f, offset=J)
    bk.face_colours(eye, cols)
    bk.assign(eye, bk.vc_material("eye", 0.08, coat=1.0))
    hv, hf = design.highlights(s)
    hl = bk.make_mesh(f"hl{s}", hv, hf, offset=J)
    bk.point_colours(hl, np.ones((len(hv), 3)))
    bk.assign(hl, bk.vc_material("eye", 0.08, coat=1.0))
if spec.get("hair") and "--hair" in sys.argv:
    hp = builder.hair(spec["hair"])
    hobj = bk.make_mesh("hair", hp.co, hp.faces, offset=J)
    bk.point_colours(hobj, hp.rgb)
    bk.assign(hobj, bk.vc_material("hair", spec["hair"].get("roughness", 0.6), specular=0.4))
print("BUILT", round(time.time() - t0, 1), "s")

out = Path(opt.out).resolve()
face_z = J[2] + 0.06
bk.render(out / "front.png", (0, -1.0, face_z), (0, 0, face_z), 85, (700, 800))
bk.render(out / "three_quarter.png", (-0.62, -0.78, face_z + 0.05), (0, -0.02, face_z), 85, (700, 800))
bk.render(out / "side.png", (1.0, -0.06, face_z), (0, -0.04, face_z), 85, (700, 800))
bk.render(out / "close.png", (0.12, -0.55, face_z + 0.01), (0, -0.06, face_z - 0.005), 85, (800, 800))
bk.render(out / "top.png", (0.0, 0.05, face_z + 0.9), (0, -0.0, face_z), 85, (700, 700))
bk.render(out / "back_three_quarter.png", (-0.62, 0.78, face_z + 0.12), (0, 0.0, face_z), 85, (700, 800))
if opt.expressions:
    for name, weights in hb.EXPRESSIONS.items():
        for kb in obj.data.shape_keys.key_blocks[1:]:
            kb.value = weights.get(kb.name, 0.0)
        bk.render(out / "expr" / f"{name}.png", (0.1, -0.6, face_z + 0.01), (0, -0.05, face_z - 0.005), 85, (520, 560))
print("DONE", round(time.time() - t0, 1), "s")
