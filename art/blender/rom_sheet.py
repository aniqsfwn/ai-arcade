"""Renders a built character's range-of-motion clip ("rom", build_character.rom_action) at the middle of each held
pose, front three-quarter, for the rig acceptance test in Blender (the game half is
web/tests/e2e/mystery-rig.spec.ts). Writes rom_00.png ... into the folder given.

Run (after build_character.py --save):
  blender -b var/art/ada/ada.blend --python art/blender/rom_sheet.py -- --out var/art/ada/rom
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import bpy
from mathutils import Vector

POSES = 14


def main() -> None:
    options = argparse.ArgumentParser()
    options.add_argument("--out", required=True)
    args = options.parse_args(sys.argv[sys.argv.index("--") + 1:])
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    scene = bpy.context.scene
    rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    tracks = {t.name: t for t in rig.animation_data.nla_tracks}
    for track in tracks.values():
        track.mute = True
    rig.animation_data.action = tracks["rom"].strips[0].action
    scene.render.resolution_x, scene.render.resolution_y = 400, 520
    cam = scene.camera
    cam.location = (1.9, -3.1, 1.15)
    cam.rotation_euler = (Vector((0, 0, 0.9)) - Vector(cam.location)).to_track_quat("-Z", "Y").to_euler()
    cam.data.lens = 35
    for i in range(POSES):
        scene.frame_set(1 + 12 + 3 + i * 30)
        scene.render.filepath = str(out / f"rom_{i:02d}.png")
        bpy.ops.render.render(write_still=True)
    rig.animation_data.action = None


if __name__ == "__main__":
    main()
