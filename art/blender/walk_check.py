"""Renders a built character's walk from the side, from behind and from the front at four moments of the stride, to
check a skirt (no cloth simulation): the hem must follow the legs without the legs cutting through.

Run (after build_character.py --save):
  blender -b var/art/ada/ada.blend --python art/blender/walk_check.py -- --out var/art/ada/walk
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import bpy
from mathutils import Vector


def args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--clip", default="walk")
    return parser.parse_args(sys.argv[sys.argv.index("--") + 1:])


def main() -> None:
    options = args()
    out = Path(options.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    scene = bpy.context.scene
    rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    tracks = {t.name: t for t in rig.animation_data.nla_tracks}
    for track in tracks.values():
        track.mute = True
    action = tracks[options.clip].strips[0].action
    rig.animation_data.action = action
    first, last = (int(round(x)) for x in action.frame_range)
    scene.render.resolution_x, scene.render.resolution_y = 480, 640
    cam = scene.camera
    views = {"side": (3.0, 0.0, 0.8), "behind": (0.0, 3.0, 0.8), "front": (0.0, -3.0, 0.8)}
    for k in range(4):
        frame = first + (last - first) * k // 4
        scene.frame_set(frame)
        for name, location in views.items():
            cam.location = location
            cam.rotation_euler = (Vector((0, 0, 0.75)) - Vector(location)).to_track_quat("-Z", "Y").to_euler()
            cam.data.lens = 45
            scene.render.filepath = str(out / f"{options.clip}_{name}_{k}.png")
            bpy.ops.render.render(write_still=True)
    rig.animation_data.action = None


if __name__ == "__main__":
    main()
