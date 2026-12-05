"""Per-second survey of a CMU BVH capture: how high each hand goes relative to its shoulder (in hip heights), how far
the torso bends forward, the head's pitch relative to the chest, and how much the hips move. Used to choose clip
windows (for example a talk without arms thrown over the head).

  blender -b --python art/blender/survey_clip.py -- 18_08
"""
import math
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from retarget import _import_bvh  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
name = sys.argv[sys.argv.index("--") + 1]
bpy.ops.wm.read_factory_settings(use_empty=True)
src = _import_bvh(REPO / "var" / "downloads" / "cmu" / "bvh" / f"{name}.bvh")
W = src.matrix_world
start, end = (int(v) for v in src.animation_data.action.frame_range)
P = lambda b: W @ src.pose.bones[b].head
bpy.context.scene.frame_set(start)
hip_h = P("hip").z - min(P("lFoot").z, P("rFoot").z)
print(f"SURVEY {name} frames {start}-{end}")
for block in range(start, end, 30):
    hands, bend, head, xs = [], [], [], []
    for f in range(block, min(end, block + 30), 3):
        bpy.context.scene.frame_set(f)
        hands.append(max(P("lHand").z - P("lShldr").z, P("rHand").z - P("rShldr").z) / hip_h)
        torso = P("neck") - P("hip")
        bend.append(math.degrees(math.atan2(math.hypot(torso.x, torso.y), torso.z)))
        hd = P("head") - P("neck")
        head.append(math.degrees(math.atan2(math.hypot(hd.x, hd.y), hd.z)))
        xs.append((P("hip").x, P("hip").y, P("hip").z / hip_h))
    move = max(max(abs(a[0] - xs[0][0]), abs(a[1] - xs[0][1])) for a in xs) / hip_h
    print(f"  {block:4d}: hand-over-shoulder max {max(hands):+.2f}  torso bend max {max(bend):4.0f}  "
          f"neck-head tilt {sum(head)/len(head):4.0f}  hips moved {move:.2f}  hip height min {min(x[2] for x in xs):.2f}")
