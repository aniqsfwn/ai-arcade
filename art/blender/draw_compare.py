"""Draws the source-versus-target pose comparison written by compare_pose.py: both skeletons on one ground line and
one scale (the source scaled to the target's hip height), side view and front view, for each sampled timestamp.

  python art/blender/draw_compare.py var/art/compare/idle.json
"""

import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw

BONES = [("pelvis", "spine_01"), ("spine_01", "spine_03"), ("spine_03", "neck_01"), ("neck_01", "head"),
         ("spine_03", "upperarm_l"), ("upperarm_l", "lowerarm_l"), ("lowerarm_l", "hand_l"),
         ("spine_03", "upperarm_r"), ("upperarm_r", "lowerarm_r"), ("lowerarm_r", "hand_r"),
         ("pelvis", "thigh_l"), ("thigh_l", "calf_l"), ("calf_l", "foot_l"),
         ("pelvis", "thigh_r"), ("thigh_r", "calf_r"), ("calf_r", "foot_r")]
SOURCE, TARGET = (90, 170, 255), (255, 150, 60)
PX = 300  # pixels per metre
W, H = 420, 640


def panel(frame: dict, view: str) -> Image.Image:
    image = Image.new("RGB", (W, H), (22, 24, 30))
    g = ImageDraw.Draw(image)
    ground = H - 50
    g.line([(0, ground), (W, ground)], fill=(90, 90, 90))
    for metres in (0.5, 1.0, 1.5):
        y = ground - metres * PX
        g.line([(0, y), (W, y)], fill=(45, 45, 52))
        g.text((4, y - 12), f"{metres} m", fill=(120, 120, 130))
    axis = 1 if view == "side" else 0  # side: forward to the right; front: the body's right to the right

    def xy(p):
        return W / 2 + p[axis] * PX, ground - p[2] * PX

    for key, colour in (("source_side", SOURCE), ("target_side", TARGET)):
        pts = frame[key]
        for a, b in BONES:
            g.line([xy(pts[a]), xy(pts[b])], fill=colour, width=3)
        for name, p in pts.items():
            x, y = xy(p)
            g.ellipse([x - 4, y - 4, x + 4, y + 4], fill=colour)
    g.text((8, 8), f"{view} view, target frame {frame['target_frame']} = source frame {frame['source_frame']}", fill=(220, 220, 220))
    g.text((8, 26), "blue: capture (scaled)   orange: butler", fill=(200, 200, 200))
    head_t, head_s = frame["target"], frame["source"]
    g.text((8, 44), f"head vs pelvis, forward / up (m): capture {head_s['head_forward_m']:+.3f} / {head_s['head_up_m']:.3f}", fill=SOURCE)
    g.text((8, 60), f"                                  butler  {head_t['head_forward_m']:+.3f} / {head_t['head_up_m']:.3f}", fill=TARGET)
    return image


def main(path: str) -> None:
    data = json.loads(Path(path).read_text())
    panels = [panel(f, v) for f in data["frames"] for v in ("side", "front")]
    sheet = Image.new("RGB", (W * len(panels), H), (0, 0, 0))
    for i, p in enumerate(panels):
        sheet.paste(p, (i * W, 0))
    out = Path(path).with_suffix(".png")
    sheet.save(out)
    print(out)


if __name__ == "__main__":
    main(sys.argv[1])
