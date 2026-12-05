"""Fast iteration on the face shapes: the slow part (meshing the skin) is done once and cached; every later run only
recomputes the blend shapes (headbuild.skin_keys, teeth, lids, brows) on the cached skin and renders the poses.
Head only, no body. Run from the repository root (both commands render):
  blender -b --python art/quiz/probes/key_lab.py -- --cache var/quiz/scratch/pip_skin.npz
  blender -b --python art/quiz/probes/key_lab.py -- --load var/quiz/scratch/pip_skin.npz --out var/quiz/scratch/keys \
      --poses neutral OO EE curious thinking
A pose is an expression name, a viseme name (spoken over neutral) or expression+viseme. Each is rendered from the
front and the side with a 100 mm lens; geometry changes to the head need a new --cache.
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
ap.add_argument("--cache")
ap.add_argument("--load")
ap.add_argument("--out")
ap.add_argument("--poses", nargs="*", default=["neutral", "OO", "EE"])
ap.add_argument("--hair", help="build the hair mesh and save it here (npz), then render --view")
ap.add_argument("--hair-cache", help="load the hair mesh saved by --hair")
ap.add_argument("--view", help="hair views: front, three_quarter, side, back, top (one per call)")
ap.add_argument("--size", type=int, default=480)
opt, _ = ap.parse_known_args(argv)

repo = Path(__file__).resolve().parents[3]
spec = json.loads((repo / "art" / "quiz" / "characters" / f"{opt.character}.json").read_text("utf-8"))
bpy.ops.wm.read_factory_settings(use_empty=True)
J = np.array([0.0, -0.04, 1.556])
t0 = time.time()
design = HeadDesign(spec.get("head"))
look = spec["look"]
builder = hb.HeadBuilder(design, look, skin_tris=spec.get("skin_tris", 9000), max_edge=0.01)

if opt.cache:
    skin = builder.skin()
    np.savez(repo / opt.cache, co=skin.co, faces=np.array(skin.faces, dtype=object), rgb=skin.rgb,
             lower=builder.lower, open_co=builder.open_co, below_cut=np.array(getattr(builder, "below_cut", 0)))
    print("CACHED", len(skin.co), "verts", round(time.time() - t0, 1), "s")
    sys.exit(0)

data = np.load(repo / opt.load, allow_pickle=True)
skin = hb.Part("skin", data["co"], [list(f) for f in data["faces"]], data["rgb"])
builder.lower, builder.open_co, builder.below_cut = data["lower"], data["open_co"], data["below_cut"].item()
builder.skin_keys(skin)
parts = [skin, builder.teeth("upper"), builder.teeth("lower"), *builder.lids(), *builder.brows()]
co, faces, rgb, keys, ranges = hb.assemble(parts)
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
print("KEYS", len(keys), round(time.time() - t0, 1), "s")

out = repo / opt.out
if opt.hair or opt.hair_cache:
    # the hair on the cached head, one small JPEG view per call (keeps each Blender job short)
    if opt.hair:
        hp = builder.hair(spec["hair"])
        np.savez(repo / opt.hair, co=hp.co, faces=np.array(hp.faces, dtype=object), rgb=hp.rgb)
        print("HAIR", len(hp.co), "verts", round(time.time() - t0, 1), "s")
        hco, hfaces, hrgb = hp.co, hp.faces, hp.rgb
    else:
        hd = np.load(repo / opt.hair_cache, allow_pickle=True)
        hco, hfaces, hrgb = hd["co"], [list(f) for f in hd["faces"]], hd["rgb"]
    hobj = bk.make_mesh("hair", hco, hfaces, offset=J)
    bk.point_colours(hobj, hrgb)
    bk.assign(hobj, bk.vc_material("hair", spec["hair"].get("roughness", 0.6), specular=0.4))
    bpy.context.scene.render.image_settings.file_format = "JPEG"
    bpy.context.scene.render.image_settings.quality = 88
    cz = J[2] + 0.06
    views = {"front": ((0.0, -1.0, cz), (0.0, 0.0, cz)), "three_quarter": ((-0.62, -0.78, cz + 0.05), (0.0, -0.02, cz)),
             "side": ((1.0, -0.06, cz), (0.0, -0.04, cz)), "back": ((-0.55, 0.85, cz + 0.12), (0.0, 0.0, cz)),
             "top": ((0.0, 0.05, cz + 0.9), (0.0, 0.0, cz))}
    loc, target = views[opt.view or "front"]
    bk.render(out / f"hair_{opt.view or 'front'}.jpg", loc, target, 85, (opt.size, opt.size))
    print("DONE", round(time.time() - t0, 1), "s")
    sys.exit(0)
face_z = J[2] + 0.04
for pose in opt.poses:
    if "=" in pose:  # raw weights: key=value,key=value
        weights = {k: float(v) for k, v in (item.split("=") for item in pose.split(","))}
    else:
        expression, _, viseme = pose.partition("+")
        if expression in hb.VISEMES:
            expression, viseme = "neutral", expression
        weights = hb.character_expressions(spec)[expression]
        if viseme:
            weights = hb.speak(weights, viseme)
    for kb in obj.data.shape_keys.key_blocks[1:]:
        kb.value = weights.get(kb.name, 0.0)
    bk.render(out / f"{pose}_front.png", (0.0, -0.75, face_z - 0.03), (0.0, -0.1, face_z - 0.04), 100, (480, 480))
    bk.render(out / f"{pose}_side.png", (0.75, -0.1, face_z - 0.03), (0.0, -0.1, face_z - 0.04), 100, (480, 480))
    bk.render(out / f"{pose}_three_quarter.png", (-0.5, -0.56, face_z), (0.0, -0.1, face_z - 0.02), 100, (480, 480))
print("DONE", round(time.time() - t0, 1), "s")
