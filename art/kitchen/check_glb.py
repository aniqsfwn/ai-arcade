"""Check an exported Fridge Wars character file against the project's export rules, reading the .glb itself (no Blender):

- every skinned primitive has exactly one JOINTS_0/WEIGHTS_0 set (four influences, the only portable count), each
  vertex's weights summing to 1 and none all zero;
- the joints: how many, whether the non-deform `root` was left out, and which socket bones are present (test T-10);
- each animation: its name, its time span, and whether its first and last keys hold the same value on every channel
  (a loop's seam).

    python art/kitchen/check_glb.py web/public/assets/kitchen/characters/chef.glb [...]
"""

from __future__ import annotations

import json
import struct
import sys
from pathlib import Path

import numpy as np

TYPES = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}
COMPONENTS = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}


def load(path: Path) -> tuple[dict, bytes]:
    data = path.read_bytes()
    _magic, _version, _length = struct.unpack_from("<III", data, 0)
    json_len, _ = struct.unpack_from("<II", data, 12)
    doc = json.loads(data[20:20 + json_len])
    offset = 20 + json_len
    bin_len, _ = struct.unpack_from("<II", data, offset)
    return doc, data[offset + 8:offset + 8 + bin_len]


def accessor(doc: dict, blob: bytes, index: int) -> np.ndarray:
    acc = doc["accessors"][index]
    view = doc["bufferViews"][acc["bufferView"]]
    dtype = np.dtype(COMPONENTS[acc["componentType"]])
    width = TYPES[acc["type"]]
    start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    stride = view.get("byteStride", 0) or dtype.itemsize * width
    rows = np.ndarray((acc["count"], width), dtype=dtype, buffer=blob, offset=start, strides=(stride, dtype.itemsize))
    out = rows.astype(np.float64)
    if acc.get("normalized"):
        out /= np.iinfo(dtype).max
    return out


def check(path: Path) -> dict:
    doc, blob = load(path)
    joints = [doc["nodes"][j]["name"] for skin in doc.get("skins", []) for j in skin["joints"]]
    report = {"file": path.name, "joints": len(joints), "root_joint_present": "root" in joints,
              "sockets": [j for j in joints if j.startswith("socket_")], "primitives": [], "animations": []}
    for mesh in doc["meshes"]:
        for prim in mesh["primitives"]:
            attrs = prim["attributes"]
            sets = sorted(k for k in attrs if k.startswith("WEIGHTS_"))
            if not sets:
                continue
            w = accessor(doc, blob, attrs["WEIGHTS_0"])
            sums = w.sum(axis=1)
            report["primitives"].append({"mesh": mesh["name"], "vertices": len(w), "weight_sets": len(sets),
                                         "sum_off_by_more_than_1e-3": int((np.abs(sums - 1) > 1e-3).sum()),
                                         "all_zero": int((sums == 0).sum()),
                                         "most_influences": int((w > 0).sum(axis=1).max())})
    for anim in doc.get("animations", []):
        worst = 0.0
        span = [1e9, -1e9]
        for ch in anim["channels"]:
            sampler = anim["samplers"][ch["sampler"]]
            t = accessor(doc, blob, sampler["input"])[:, 0]
            v = accessor(doc, blob, sampler["output"])
            span = [min(span[0], float(t[0])), max(span[1], float(t[-1]))]
            if len(v) != len(t):           # cubic spline or morph weights: compare whole key rows
                v = v.reshape(len(t), -1)
            a, b = v[0], v[-1]
            if ch["target"]["path"] == "rotation":
                diff = 1 - abs(float(np.dot(a, b)))           # q and -q are the same rotation
            else:
                diff = float(np.abs(a - b).max())
            worst = max(worst, diff)
        report["animations"].append({"name": anim["name"], "seconds": [round(span[0], 4), round(span[1], 4)],
                                     "channels": len(anim["channels"]), "seam_worst": round(worst, 6)})
    return report


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        print(json.dumps(check(Path(arg))))
