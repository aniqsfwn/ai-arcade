"""Checks a saved character .blend against the rig rules (read only): bendy-bone segments,
Inherit Scale other than Full, bone constraints, drivers, the Armature modifiers' Preserve Volume, and the Deform
flag on the bone the eyes hang from. Prints one JSON line. Run from the repository root:
  "C:/Program Files/Blender Foundation/Blender 4.5/blender.exe" -b var/quiz/art/pip/pip.blend --python art/quiz/probes/rig_rules.py
"""

import json

import bpy

report = {"file": bpy.data.filepath.replace("\\", "/").split("/")[-1]}
for arm in [o for o in bpy.data.objects if o.type == "ARMATURE"]:
    bones = arm.data.bones
    report["bones"] = len(bones)
    report["bendy"] = [b.name for b in bones if b.bbone_segments > 1]
    report["inherit_scale_not_full"] = [b.name for b in bones if b.inherit_scale != "FULL"]
    report["constraints"] = {pb.name: [c.type for c in pb.constraints] for pb in arm.pose.bones if pb.constraints}
    report["deform_bones"] = sum(1 for b in bones if b.use_deform)
    report["head_deform"] = bones["head"].use_deform if "head" in bones else None
report["drivers"] = {o.name: len(o.animation_data.drivers) for o in bpy.data.objects
                     if o.animation_data and o.animation_data.drivers}
report["shape_key_drivers"] = {k.user.name: len(k.animation_data.drivers) for k in bpy.data.shape_keys
                               if k.animation_data and k.animation_data.drivers}
report["preserve_volume_on"] = [f"{o.name}/{m.name}" for o in bpy.data.objects for m in o.modifiers
                                if m.type == "ARMATURE" and m.use_deform_preserve_volume]
report["bone_parented"] = {o.name: (o.parent_bone, o.parent.data.bones[o.parent_bone].use_deform)
                           for o in bpy.data.objects if o.parent_type == "BONE" and o.parent}
print("RIGRULES " + json.dumps(report))
