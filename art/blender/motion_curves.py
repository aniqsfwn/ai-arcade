"""Root-motion speed curves for in-place locomotion clips.

The walk is exported in place (the game moves the character). To keep the planted foot still, the game must move the
character at exactly the speed that foot travels backwards in the in-place clip, which changes through the stride.
This script evaluates the built character's walk frame by frame, takes the lower (planted) ball of the foot, and
writes its backward speed per frame to var/art/<id>/<id>.motion.json (copied next to the .glb by
web/scripts/build-character.mjs).

  blender -b var/art/graves/graves.blend --python art/blender/motion_curves.py -- --character graves
"""

import argparse
import json
import sys
from pathlib import Path

import bpy
from mathutils import Vector

REPO = Path(__file__).resolve().parents[2]
CLIPS = ("walk",)
FPS = 30


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--character", required=True)
    options = parser.parse_args(argv)
    armature = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    W = armature.matrix_world
    # The character faces -Y in Blender (MakeHuman's front); backward is +Y.
    backward = (W.to_3x3() @ Vector((0, 1, 0))).normalized()
    curves = {}
    for track in armature.animation_data.nla_tracks:
        track.mute = True
    for clip in CLIPS:
        action = armature.animation_data.nla_tracks[clip].strips[0].action
        armature.animation_data.action = action
        if getattr(action, "slots", None):
            armature.animation_data.action_slot = action.slots[0]
        first, last = (int(v) for v in action.frame_range)
        # A looping clip ends on a copy of its first frame (retarget._close_loop): that key is the loop's end, not a
        # step of its own, so it is left out here.
        layered = [fc for layer in getattr(action, "layers", []) for strip in layer.strips for bag in strip.channelbags
                   for fc in bag.fcurves]
        rotations = [fc for fc in (layered or list(action.fcurves)) if fc.data_path.endswith("rotation_quaternion")]
        if rotations and all(abs(fc.evaluate(last) - fc.evaluate(first)) < 1e-6 for fc in rotations):
            last -= 1
        positions = []
        for frame in range(first, last + 1):
            bpy.context.scene.frame_set(frame)
            bpy.context.view_layer.update()
            balls = [W @ armature.pose.bones[b].head for b in ("ball_l", "ball_r")]
            positions.append(balls)
        n = len(positions)
        speeds = []
        for i in range(n):
            a, b = positions[i], positions[(i + 1) % n]  # the cycle loops
            # The foot carrying him is the one travelling backwards (the swinging foot goes forwards). The lower foot is
            # not always it: at toe-off the swinging toe can dip below the planted one, which read as a stop.
            speeds.append(round(max((b[f] - a[f]).dot(backward) for f in (0, 1)) * FPS, 4))
        # A light smoothing (three frames) removes the jitter of the contact switching between feet.
        # Never backwards: at the moment of foot switch the lower foot is not yet the loaded one.
        speeds = [max(0.0, v) for v in speeds]
        smooth = [round((speeds[i - 1] + speeds[i] + speeds[(i + 1) % n]) / 3, 4) for i in range(n)]
        # With the feet locked in the build (retarget.lock_feet), a planted foot moves at one constant speed: the median
        # over the frames where a ball of the foot is on the floor. The game moves the character at exactly that speed.
        planted = sorted(raw for raw, pos in zip(speeds, positions) if min(pos[0].z, pos[1].z) < 0.015)
        stance = planted[len(planted) // 2] if planted else sum(smooth) / n
        # The rule: the clip stores the distance D its planted foot covers per cycle, and the game plays it at
        # speedRatio = groundSpeed / (D / cycleSeconds).
        curves[clip] = {"fps": FPS, "speed": smooth, "mean": round(sum(smooth) / n, 4), "stance": round(stance, 4),
                        "D": round(stance * n / FPS, 4), "cycle": round(n / FPS, 4)}
        print("MOTION", clip, "frames", n, "mean", curves[clip]["mean"], "stance", curves[clip]["stance"], "min", min(smooth), "max", max(smooth))
    out = REPO / "var" / "art" / options.character / f"{options.character}.motion.json"
    out.write_text(json.dumps(curves), encoding="utf-8")
    print("WROTE", out)


if __name__ == "__main__":
    main()
