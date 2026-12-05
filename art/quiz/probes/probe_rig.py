import sys, json
from pathlib import Path
sys.path.insert(0, str(Path("art/quiz").resolve()))
sys.argv = ["x", "--", "--character", "pip"]
import bpy
import build_character as bc
spec = json.loads(Path("art/quiz/characters/pip.json").read_text())
bpy.ops.wm.read_factory_settings(use_empty=True)
base = bc.build(spec)
rig = bc.ObjectService.find_object_of_type_amongst_nearest_relatives(base, "Skeleton")
for o in bpy.data.objects:
    if o.type == "MESH":
        co = bc.world_coords(o)
        print("OBJ", o.name, len(co), "z", round(co[:,2].min(),3), round(co[:,2].max(),3), "mods", [m.type for m in o.modifiers], "keys", len(o.data.shape_keys.key_blocks) if o.data.shape_keys else 0)
print("RIGSCALE", tuple(rig.matrix_world.to_scale()))
for name in ["root","pelvis","spine_01","spine_03","neck_01","head","clavicle_l","upperarm_l","eye_l" ,"eye.L"]:
    b = rig.data.bones.get(name)
    if b: print("BONE", name, [round(c,3) for c in (rig.matrix_world @ b.head_local)], [round(c,3) for c in (rig.matrix_world @ b.tail_local)])
print("BONES", [b.name for b in rig.data.bones][:80])
vg = [g.name for g in base.vertex_groups]
print("VGROUPS", len(vg), vg[:120])
