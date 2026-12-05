"""Tries the walk author on a saved character .blend without rebuilding it: prepares the rig, writes the two actions,
prints the checks, and renders side and front views of chosen frames into a folder (for review only).
  "C:/Program Files/Blender Foundation/Blender 4.5/blender.exe" -b var/quiz/art/pip/pip.blend --python art/quiz/probes/walk_test.py -- --character pip --out var/quiz/art/pip/walk
"""

import json
import sys
from pathlib import Path

import bpy
from mathutils import Vector

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import walk  # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
character = argv[argv.index("--character") + 1]
out = Path(argv[argv.index("--out") + 1]).resolve()
out.mkdir(parents=True, exist_ok=True)
spec = json.loads((HERE / "characters" / f"{character}.json").read_text(encoding="utf-8"))
rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
report = walk.prepare_rig(rig)
info = walk.author_walk(rig, spec)
print("WALKINFO " + json.dumps({k: v for k, v in info.items() if k != "stop_travel"}))

# review renders: the walk action on the armature, side and front orthographic views of chosen frames
scene = bpy.context.scene
for track in rig.animation_data.nla_tracks:
    track.mute = True
scene.render.engine = "BLENDER_EEVEE_NEXT"
scene.render.resolution_x, scene.render.resolution_y = 480, 640
cam = bpy.data.objects.get("walk_cam") or bpy.data.objects.new("walk_cam", bpy.data.cameras.new("walk_cam"))
if cam.name not in scene.collection.objects:
    scene.collection.objects.link(cam)
cam.data.type = "ORTHO"
cam.data.ortho_scale = 2.0
scene.camera = cam
if not any(o.type == "LIGHT" for o in bpy.data.objects):
    sun = bpy.data.objects.new("walk_sun", bpy.data.lights.new("walk_sun", "SUN"))
    scene.collection.objects.link(sun)
    sun.rotation_euler = (0.8, 0.2, 0.5)
N = info["frames"]
for action, frames in (("walk", [0, round(N * 0.17), round(N * 0.25), round(N * 0.38), N // 2]), ("walk_stop", [0, info["stop_frames"] // 2, info["stop_frames"]])):
    rig.animation_data.action = bpy.data.actions[action]
    for f in frames:
        scene.frame_set(f)
        for view, loc, rot in (("side", (3.0, -0.0, 0.85), (1.5708, 0, 1.5708)), ("front", (0.0, -3.0, 0.85), (1.5708, 0, 0))):
            cam.location = loc
            cam.rotation_euler = rot
            scene.render.filepath = str(out / f"{action}_{f:02d}_{view}.png")
            bpy.ops.render.render(write_still=True)
print("DONE")
