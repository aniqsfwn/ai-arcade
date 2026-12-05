"""Builds a Midnight Mansion character in Blender with MPFB (MakeHuman), then renders previews and/or exports glTF.

Run headless:
  blender -b --python art/blender/build_character.py -- --character graves --preview var/art/graves
The character specs live in art/characters/<id>.json. All assets are CC0 (MakeHuman system assets, MPFB face packs).
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

from bl_ext.user_default.mpfb.services.exportservice import ExportService
from bl_ext.user_default.mpfb.services.faceservice import FaceService
from bl_ext.user_default.mpfb.services.humanservice import HumanService
from bl_ext.user_default.mpfb.services.objectservice import ObjectService

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))

# Face shapes shipped to the game: blinks and eye direction, brows, mouth expressions, jaw, and Meta visemes for
# lip sync. Everything else (body-shape targets, unused face units) is baked into the mesh or dropped.
FACE_KEYS = [
    "eyeBlinkLeft", "eyeBlinkRight", "eyeLookUpLeft", "eyeLookUpRight", "eyeLookDownLeft", "eyeLookDownRight",
    "eyeLookInLeft", "eyeLookInRight", "eyeLookOutLeft", "eyeLookOutRight", "eyeSquintLeft", "eyeSquintRight",
    "eyeWideLeft", "eyeWideRight", "browDownLeft", "browDownRight", "browInnerUp", "browOuterUpLeft",
    "browOuterUpRight", "mouthSmileLeft", "mouthSmileRight", "mouthFrownLeft", "mouthFrownRight", "mouthPucker",
    "mouthPressLeft", "mouthPressRight", "mouthStretchLeft", "mouthStretchRight", "jawOpen", "cheekSquintLeft",
    "cheekSquintRight", "noseSneerLeft", "noseSneerRight",
    "mouthClose", "mouthFunnel",  # lips pressed for B, M and P; rounded for O and U (speech in character.ts)
    "viseme_sil", "viseme_PP", "viseme_FF", "viseme_TH", "viseme_DD", "viseme_kk", "viseme_CH", "viseme_SS",
    "viseme_nn", "viseme_RR", "viseme_aa", "viseme_E", "viseme_I", "viseme_O", "viseme_U",
]
ROUGHNESS = {"skin": 0.62, "suit": 0.78, "shoes": 0.32, "hair": 0.55, "eyebrow": 0.7, "eyelash": 0.7,
             "teeth": 0.3, "tongue": 0.45, "eye": 0.08}
ALPHA_PARTS = ("hair", "short", "long", "bob", "ponytail", "braid", "afro", "eyebrow", "eyelash")


def args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--character", required=True)
    parser.add_argument("--preview", help="folder for preview renders")
    parser.add_argument("--save", help="save the .blend here")
    parser.add_argument("--export", help="write the game-ready .glb here")
    parser.add_argument("--anim-preview", help="folder for animation contact-sheet frames")
    parser.add_argument("--face-preview", help="folder for facial expression renders")
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    return parser.parse_args(argv)


def clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def build(spec: dict):
    human_info = {
        "phenotype": spec["phenotype"],
        "rig": spec.get("rig", "game_engine"),
        "eyes": spec["eyes"],
        "eyebrows": spec["eyebrows"],
        "eyelashes": spec["eyelashes"],
        "teeth": spec["teeth"],
        "tongue": spec["tongue"],
        "hair": spec["hair"],
        "proxy": "",
        "targets": spec.get("targets", []),
        "clothes": spec["clothes"],
        "skin_mhmat": spec["skin"],
        "skin_material_type": "GAMEENGINE",
        "eyes_material_type": "MAKESKIN",
        "skin_material_settings": {},
        "eyes_material_settings": {},
        "expressions": [],
    }
    settings = HumanService.get_default_deserialization_settings()
    settings["subdiv_levels"] = 0
    basemesh = HumanService.deserialize_from_dict(human_info, settings)
    FaceService.load_targets(basemesh, load_microsoft_visemes=False, load_meta_visemes=True, load_arkit_faceunits=True)
    FaceService.interpolate_targets(basemesh)
    return basemesh


def tint_clothes(spec: dict) -> None:
    """Recolour clothing and hair materials (the CC0 textures are neutral; the character's palette comes from the spec)."""
    for obj in bpy.data.objects:
        if obj.type != "MESH":
            continue
        for slot in obj.material_slots:
            material = slot.material
            if not material or not material.use_nodes:
                continue
            for key, rgb in spec.get("tints", {}).items():
                if key in obj.name.lower() or key in material.name.lower():
                    for node in material.node_tree.nodes:
                        if node.type == "BSDF_PRINCIPLED":
                            image = next((l.from_node for l in node.inputs["Base Color"].links), None)
                            if image is not None:
                                mix = material.node_tree.nodes.new("ShaderNodeMix")
                                mix.data_type = "RGBA"
                                mix.blend_type = "MULTIPLY"
                                mix.inputs["Factor"].default_value = 1.0
                                material.node_tree.links.new(image.outputs["Color"], mix.inputs["A"])
                                mix.inputs["B"].default_value = (*rgb, 1)
                                material.node_tree.links.new(mix.outputs["Result"], node.inputs["Base Color"])
                            else:
                                node.inputs["Base Color"].default_value = (*rgb, 1)


def _image_pixels(image: bpy.types.Image) -> np.ndarray:
    pixels = np.empty(image.size[0] * image.size[1] * 4, dtype=np.float32)
    image.pixels.foreach_get(pixels)
    return pixels.reshape(-1, 4)


def _bake_tint(image: bpy.types.Image, tint: dict, out_dir: Path) -> bpy.types.Image:
    """Bake a colour change into a copy of the texture (glTF needs plain textures)."""
    px = _image_pixels(image)
    rgb = px[:, :3]
    if "grey" in tint:  # desaturate towards grey hair, then lift
        luma = rgb @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
        rgb[:] = np.clip(luma[:, None] * tint["grey"], 0, 1)
    if "saturation" in tint:  # towards grey by colour, keeping brightness (a red-brown iris to a dark brown one)
        luma = rgb @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
        rgb[:] = np.clip(luma[:, None] + (rgb - luma[:, None]) * tint["saturation"], 0, 1)
    if "multiply" in tint:
        rgb[:] = np.clip(rgb * np.array(tint["multiply"], dtype=np.float32), 0, 1)
    if "darken" in tint:  # a light part meant to stay hidden (a shoe's lining), made as dark as the outside
        d = tint["darken"]
        h, w = image.size[1], image.size[0]
        v, u = np.divmod(np.arange(h * w), w)
        u0, v0, u1, v1 = d["box"]
        luma = rgb @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
        hit = (u / w >= u0) & (u / w <= u1) & (v / h >= v0) & (v / h <= v1) & (luma > d["above"])
        rgb[hit] = rgb[hit] * (d["to"] / np.maximum(luma[hit], 1e-3))[:, None]
    copy = bpy.data.images.new(image.name + "_tinted", image.size[0], image.size[1], alpha=True)
    copy.pixels.foreach_set(px.ravel())
    out_dir.mkdir(parents=True, exist_ok=True)
    copy.filepath_raw = str(out_dir / f"{Path(image.name).stem}_tinted.png")
    copy.file_format = "PNG"
    copy.save()
    return copy


def normalize_materials(spec: dict, out_dir: Path) -> None:
    """One simple Principled BSDF per material: colour texture (tint baked in), normal map, roughness, and an
    alpha cut-out for hair, brows and lashes. This is what the glTF exporter understands exactly."""
    eye_texture = REPO / "var" / "art" / "eye_texture.png"
    for obj in [o for o in bpy.data.objects if o.type == "MESH"]:
        for slot in obj.material_slots:
            old = slot.material
            if not old:
                continue
            images = [n.image for n in (old.node_tree.nodes if old.use_nodes else []) if n.type == "TEX_IMAGE" and n.image]
            colour = next((i for i in images if not any(k in i.name.lower() for k in ("normal", "bump", "spec", "rough", "ao"))), None)
            normal = next((i for i in images if "normal" in i.name.lower()), None)
            name = obj.name.lower()
            if "low-poly" in name or "high-poly" in name:
                colour = bpy.data.images.load(spec["eye_texture_path"])
            tint = next((t for key, t in spec.get("tints", {}).items() if key in name), None)
            if colour is not None and tint:
                colour = _bake_tint(colour, tint, out_dir)
            material = bpy.data.materials.new(f"{spec['id']}_{obj.name.split('.')[-1]}")
            material.use_nodes = True
            nodes, links = material.node_tree.nodes, material.node_tree.links
            bsdf = nodes["Principled BSDF"]
            part = next((k for k in ROUGHNESS if k in name), "skin" if obj.name.endswith("Human") or name == "human" else "suit")
            bsdf.inputs["Roughness"].default_value = ROUGHNESS[part]
            bsdf.inputs["Metallic"].default_value = 0.0
            if colour is not None:
                tex = nodes.new("ShaderNodeTexImage")
                tex.image = colour
                links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
                if any(k in name for k in ALPHA_PARTS):
                    cut = nodes.new("ShaderNodeMath")
                    cut.operation = "ROUND"  # the glTF exporter writes alphaMode MASK, cutoff 0.5
                    links.new(tex.outputs["Alpha"], cut.inputs[0])
                    links.new(cut.outputs[0], bsdf.inputs["Alpha"])
            if normal is not None:
                ntex = nodes.new("ShaderNodeTexImage")
                ntex.image = normal
                ntex.image.colorspace_settings.name = "Non-Color"
                nmap = nodes.new("ShaderNodeNormalMap")
                links.new(ntex.outputs["Color"], nmap.inputs["Color"])
                links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
            slot.material = material


def bake_body_keep_face(basemesh) -> list[str]:
    """Fold every body-shape target into the base mesh; keep the FACE_KEYS as relative shape keys."""
    keys = basemesh.data.shape_keys.key_blocks
    count = len(basemesh.data.vertices)
    for key in keys:
        if key.name in FACE_KEYS:
            key.value = 0.0
    mixed = basemesh.shape_key_add(name="__mix", from_mix=True)
    baked = np.empty(count * 3, dtype=np.float32)
    mixed.data.foreach_get("co", baked)
    basis = np.empty(count * 3, dtype=np.float32)
    keys["Basis"].data.foreach_get("co", basis)
    deltas = {}
    for key in keys:
        if key.name in FACE_KEYS:
            co = np.empty(count * 3, dtype=np.float32)
            key.data.foreach_get("co", co)
            deltas[key.name] = co - basis
    for key in list(keys):
        if key.name != "Basis":
            basemesh.shape_key_remove(key)
    basemesh.shape_key_remove(basemesh.data.shape_keys.key_blocks["Basis"])
    basemesh.data.vertices.foreach_set("co", baked)
    basemesh.data.update()
    basemesh.shape_key_add(name="Basis", from_mix=False)
    kept = []
    for name in FACE_KEYS:
        if name in deltas:
            key = basemesh.shape_key_add(name=name, from_mix=False)
            key.data.foreach_set("co", baked + deltas[name])
            kept.append(name)
    return kept


def trim_child_keys() -> None:
    """Child meshes (brows, lashes, teeth...) keep only the face shapes too."""
    for obj in bpy.data.objects:
        if obj.type != "MESH" or not obj.data.shape_keys or obj.name == "Human":
            continue
        for key in list(obj.data.shape_keys.key_blocks):
            if key.name != "Basis" and key.name not in FACE_KEYS:
                obj.shape_key_remove(key)


def limit_influences() -> None:
    """At most four bones per vertex, in Blender as well as in the file (the exporter keeps four; doing it here first
    keeps the strongest four and renormalises them, so what is exported is what was checked): Clean (keep single),
    Limit Total 4, Normalize All on every skinned mesh."""
    for obj in [o for o in bpy.data.objects if o.type == "MESH" and o.vertex_groups]:
        bpy.context.view_layer.objects.active = obj
        for o in bpy.context.selected_objects:
            o.select_set(False)
        obj.select_set(True)
        bpy.ops.object.vertex_group_clean(group_select_mode="ALL", limit=0.001, keep_single=True)
        bpy.ops.object.vertex_group_limit_total(group_select_mode="ALL", limit=4)
        bpy.ops.object.vertex_group_normalize_all(group_select_mode="ALL", lock_active=False)


FINGERS = ("thumb", "index", "middle", "ring", "pinky")


def clean_weights() -> dict:
    """The weight clean-up, before the file is saved, so the saved scene is what ships (the audit,
    art/blender/rig_audit.py, reads it): no vertex on two fingers (each keeps its strongest finger), no vertex group
    that is not a bone, then Clean (Keep Single), Limit Total 4, Normalize All (limit_influences)."""
    rig = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
    if rig is None:
        return {}
    bones = {b.name for b in rig.data.bones}
    moved, removed = 0, 0
    for obj in [o for o in bpy.data.objects if o.type == "MESH" and o.vertex_groups]:
        names = {g.index: g.name for g in obj.vertex_groups}
        for v in obj.data.vertices:
            digits = {}
            for g in v.groups:
                name = names.get(g.group, "")
                digit = name.split("_")[0]
                if digit in FINGERS and g.weight > 1e-6:
                    side = name.rsplit("_", 1)[-1]
                    digits.setdefault((digit, side), 0.0)
                    digits[(digit, side)] += g.weight
            if len(digits) > 1:
                keep = max(digits, key=digits.get)
                for g in list(v.groups):
                    name = names.get(g.group, "")
                    if name.split("_")[0] in FINGERS and (name.split("_")[0], name.rsplit("_", 1)[-1]) != keep:
                        obj.vertex_groups[name].remove([v.index])
                        moved += 1
        for group in [g for g in obj.vertex_groups if g.name not in bones]:
            obj.vertex_groups.remove(group)
            removed += 1
    limit_influences()
    return {"finger_weights_removed": moved, "stale_groups_removed": removed}


def align_thumb_roll(rig) -> dict:
    """One curl axis and sign for every digit (the rig rule): MPFB rolls the fingers so a turn about their own +X
    closes them, but the thumbs close about Z (the left one +Z, the right one -Z). Each thumb bone's roll is turned in
    quarter turns until +X closes it too, judged as rig_audit.py judges it (the tip moving towards the palm). At rest
    nothing moves: only the bones' own axes turn."""
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")
    edit = rig.data.edit_bones
    changed = {}
    for side in "lr":
        mids = [edit[f"{f}_01_{side}"].head.copy() for f in ("index", "middle", "ring", "pinky") if f"{f}_01_{side}" in edit]
        if len(mids) < 2 or f"thumb_01_{side}" not in edit:
            continue
        across = (mids[-1] - mids[0]).normalized()
        along = (edit[f"middle_01_{side}"].head - edit[f"hand_{side}"].head).normalized()
        palm = across.cross(along).normalized()
        if palm.x * (1 if side == "l" else -1) > 0:
            palm = -palm
        for k in (1, 2, 3):
            name = f"thumb_0{k}_{side}"
            if name not in edit:
                continue
            bone = edit[name]
            tip = edit.get(f"thumb_03_{side}", bone).tail.copy()
            best = None
            for quarter in range(4):
                roll = bone.roll + quarter * math.pi / 2
                axis = (Matrix.Rotation(roll, 3, bone.vector.normalized()) @ _bone_x(bone)).normalized()
                turn = Matrix.Rotation(math.radians(30), 3, axis)
                moved = (turn @ (tip - bone.head)) - (tip - bone.head)
                score = moved.dot(palm)
                if best is None or score > best[0]:
                    best = (score, quarter)
            if best[1]:
                bone.roll += best[1] * math.pi / 2
                changed[name] = best[1] * 90
    bpy.ops.object.mode_set(mode="OBJECT")
    return changed


def _bone_x(bone) -> Vector:
    """An edit bone's local X axis at roll 0 (its matrix without the roll)."""
    roll = bone.roll
    m = bone.matrix.to_3x3()
    return (Matrix.Rotation(-roll, 3, bone.vector.normalized()) @ m.col[0]).normalized()


def rom_action(rig, spec: dict):
    """The range-of-motion clip, the acceptance test for a rig: key poses at the rigging
    table's working angles, each reached from the rest pose and back to it, all on deform bones so it exports as one
    more clip ("rom"). A pose is a list of bones, parents first, each pointed along a world direction ("dir"), turned
    about a world axis ("turn", degrees) or turned about its own axis ("own", degrees). Front is -Y, the character's
    left +X, up +Z; the armature is at the origin (the audit checks it)."""
    import math as _m
    L, R = ("l", 1), ("r", -1)
    s40, c40 = _m.sin(_m.radians(40)), _m.cos(_m.radians(40))
    poses = [
        ("arms forward 90", [(f"upperarm_{s}", "dir", (0.15 * g, -1, 0)) for s, g in (L, R)]),
        ("arms overhead", [(f"upperarm_{s}", "dir", (0.35 * g, 0, 1)) for s, g in (L, R)]),
        ("arms across the chest", [(f"upperarm_{s}", "dir", (-0.55 * g, -0.8, -0.1)) for s, g in (L, R)]),
        ("arms back 45", [(f"upperarm_{s}", "dir", (0.25 * g, 0.7, -0.7)) for s, g in (L, R)]),
        ("elbows 90", [(f"lowerarm_{s}", "dir", (0.1 * g, -1, 0)) for s, g in (L, R)]),
        ("elbows 140", [(f"lowerarm_{s}", "dir", (0.15 * g, -0.45, 0.88)) for s, g in (L, R)]),
        ("wrists turned 90", [(f"hand_{s}", "own", ((0, 1, 0), 90 * g)) for s, g in (L, R)]),
        ("thigh forward 90, knee 90", [("thigh_l", "dir", (0, -1, 0)), ("calf_l", "dir", (0, 0, -1))]),
        ("thigh forward 40, knee 120", [("thigh_r", "dir", (0, -s40, -c40)), ("calf_r", "dir", (0, 0.985, -0.174))]),
        ("bow 35", [("spine_01", "turn", ((1, 0, 0), 15)), ("spine_02", "turn", ((1, 0, 0), 10)), ("spine_03", "turn", ((1, 0, 0), 10))]),
        ("twist 40", [("spine_01", "turn", ((0, 0, 1), 15)), ("spine_02", "turn", ((0, 0, 1), 15)), ("spine_03", "turn", ((0, 0, 1), 10))]),
        ("head turned 70", [("neck_01", "turn", ((0, 0, 1), 25)), ("head", "turn", ((0, 0, 1), 45))]),
        ("nod 30", [("neck_01", "turn", ((1, 0, 0), 10)), ("head", "turn", ((1, 0, 0), 20))]),
        # Curl about each digit's own +X (one axis for every digit, align_thumb_roll): 70 degrees, the thumb 35.
        ("fists", [(f"{f}_0{k}_{s}", "own", ((1, 0, 0), 35 if f == "thumb" else 70)) for s in "lr" for f in FINGERS for k in (1, 2, 3)
                   if f"{f}_0{k}_{s}" in rig.pose.bones]),
    ]
    keyed = sorted({b for _, pose in poses for b, _, _ in pose if b in rig.pose.bones})
    for pb in rig.pose.bones:
        pb.rotation_mode = "QUATERNION"
    action = bpy.data.actions.new("rom")
    action.use_fake_user = True
    rig.animation_data_create()
    rig.animation_data.action = action

    def pose_at(pose: list, frame: int) -> None:
        for name in keyed:
            rig.pose.bones[name].rotation_quaternion = (1, 0, 0, 0)
        bpy.context.view_layer.update()
        for name, kind, value in pose:
            pb = rig.pose.bones.get(name)
            if pb is None:
                continue
            if kind == "own":
                axis, degrees = value
                pb.rotation_quaternion = Quaternion(axis, _m.radians(degrees))
            else:
                if kind == "dir":
                    turn = (pb.tail - pb.head).normalized().rotation_difference(Vector(value).normalized())
                else:
                    axis, degrees = value
                    turn = Quaternion(axis, _m.radians(degrees))
                pb.matrix = Matrix.Translation(pb.head) @ turn.to_matrix().to_4x4() @ Matrix.Translation(-pb.head) @ pb.matrix
            bpy.context.view_layer.update()
        for name in keyed:
            rig.pose.bones[name].keyframe_insert("rotation_quaternion", frame=frame)

    hold, move = 6, 12
    frame, marks = 1, []
    pose_at([], frame)
    for title, pose in poses:
        frame += move
        pose_at(pose, frame)
        frame += hold
        pose_at(pose, frame)
        marks.append((title, frame - hold // 2))
        frame += move
        pose_at([], frame)
    for name in keyed:
        rig.pose.bones[name].rotation_quaternion = (1, 0, 0, 0)
    rig.animation_data.action = None
    track = rig.animation_data.nla_tracks.new()
    track.name = "rom"
    track.strips.new("rom", 1, action)
    return {"frames": frame, "poses": marks}


def export_glb(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # The export settings, set explicitly; their 4.5 defaults were read
    # from the exporter itself (rig_audit.py --exporter-defaults, test T-1). Every bone of the game rig deforms, so
    # "deformation bones only" drops nothing; Shape Key Normals stay off (half the face data, no visible change).
    bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", export_skins=True, export_morph=True,
                              export_morph_normal=False, export_animations=True, export_apply=False,
                              export_yup=True, export_image_format="AUTO",
                              export_def_bones=True, export_rest_position_armature=True, export_influence_nb=4,
                              export_force_sampling=True, export_frame_step=1, export_reset_pose_bones=True,
                              export_optimize_animation_keep_anim_armature=True, export_animation_mode="ACTIONS",
                              export_hierarchy_flatten_bones=False, export_all_influences=False,
                              # The hair's fade at the hairline is a vertex alpha (skin_paint._fade_hairline): export the
                              # active colour attribute with its alpha; no mesh other than the hair has one.
                              export_vertex_color="ACTIVE", export_all_vertex_colors=False)


def animation_sheet(armature_obj, folder: Path) -> None:
    """Renders three moments of every clip from a three-quarter view, for review."""
    folder.mkdir(parents=True, exist_ok=True)
    stage()
    scene = bpy.context.scene
    scene.render.resolution_x, scene.render.resolution_y = 360, 480
    cam = scene.camera
    cam.location = (2.4, -3.0, 1.2)
    cam.rotation_euler = (Vector((0, 0, 0.9)) - Vector(cam.location)).to_track_quat("-Z", "Y").to_euler()
    cam.data.lens = 32
    tracks = list(armature_obj.animation_data.nla_tracks)
    for track in tracks:
        track.mute = True
    for track in tracks:
        action = track.strips[0].action
        armature_obj.animation_data.action = action
        last = int(action.frame_range[1])
        for k, frame in enumerate([1, max(1, last // 3), max(1, 2 * last // 3)]):
            scene.frame_set(frame)
            scene.render.filepath = str(folder / f"{track.name}_{k}.png")
            bpy.ops.render.render(write_still=True)
    armature_obj.animation_data.action = None
    for track in tracks:
        track.mute = False


def stage() -> None:
    """Lights, background and a camera for preview renders (created once)."""
    scene = bpy.context.scene
    if scene.camera:
        return
    scene.render.engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in {e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items} else "BLENDER_EEVEE"
    scene.render.resolution_x, scene.render.resolution_y = 720, 960
    scene.render.film_transparent = False
    world = bpy.data.worlds.new("preview")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.05, 0.05, 0.06, 1)
    scene.world = world
    for name, loc, energy in [("key", (2.0, -3.0, 3.0), 900), ("fill", (-3.0, -2.0, 2.0), 300), ("rim", (0.5, 3.0, 2.5), 500)]:
        light = bpy.data.lights.new(name, "AREA")
        light.energy = energy
        light.size = 2
        obj = bpy.data.objects.new(name, light)
        obj.location = loc
        obj.rotation_euler = (Vector((0, 0, 1.2)) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        scene.collection.objects.link(obj)
    camera = bpy.data.cameras.new("camera")
    cam = bpy.data.objects.new("camera", camera)
    scene.collection.objects.link(cam)
    scene.camera = cam


EXPRESSIONS = {
    "neutral": {},
    "suspicious": {"browDownLeft": 0.7, "browDownRight": 0.5, "eyeSquintLeft": 0.5, "eyeSquintRight": 0.4, "mouthPressLeft": 0.4, "mouthPressRight": 0.4},
    "frightened": {"browInnerUp": 0.9, "eyeWideLeft": 0.8, "eyeWideRight": 0.8, "jawOpen": 0.25, "mouthStretchLeft": 0.4, "mouthStretchRight": 0.4},
    "relieved": {"mouthSmileLeft": 0.55, "mouthSmileRight": 0.55, "browInnerUp": 0.25, "eyeSquintLeft": 0.2, "eyeSquintRight": 0.2},
    "speaking_aa": {"viseme_aa": 1.0},
    "blink": {"eyeBlinkLeft": 1.0, "eyeBlinkRight": 1.0},
}


def face_sheet(basemesh, folder: Path) -> None:
    """Renders the face in a few expressions (set through the same shape keys the game drives)."""
    folder.mkdir(parents=True, exist_ok=True)
    stage()
    scene = bpy.context.scene
    scene.render.resolution_x, scene.render.resolution_y = 360, 420
    cam = scene.camera
    cam.location = (0.18, -0.75, 1.62)
    cam.rotation_euler = (Vector((0, 0, 1.58)) - Vector(cam.location)).to_track_quat("-Z", "Y").to_euler()
    cam.data.lens = 55
    meshes = [o for o in bpy.data.objects if o.type == "MESH" and o.data.shape_keys]
    rig = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
    if rig and rig.animation_data:
        for track in rig.animation_data.nla_tracks:
            track.mute = True
        rig.animation_data.action = None
        for bone in rig.pose.bones:
            bone.location = (0, 0, 0)
            bone.rotation_quaternion = (1, 0, 0, 0)
        bpy.context.view_layer.update()
    for name, weights in EXPRESSIONS.items():
        for obj in meshes:
            for key in obj.data.shape_keys.key_blocks[1:]:
                key.value = weights.get(key.name, 0.0)
        scene.render.filepath = str(folder / f"face_{name}.png")
        bpy.ops.render.render(write_still=True)
    for obj in meshes:
        for key in obj.data.shape_keys.key_blocks[1:]:
            key.value = 0.0
    if rig and rig.animation_data:
        for track in rig.animation_data.nla_tracks:
            track.mute = False


def preview(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    stage()
    scene = bpy.context.scene
    rigs = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    for rig in rigs:  # the clothes and body as built, not in the last pose the clip retargeting left behind
        rig.data.pose_position = "REST"
    bpy.context.view_layer.update()
    cam, camera = scene.camera, scene.camera.data
    scene.render.resolution_x, scene.render.resolution_y = 720, 960
    shots = {"front": ((0, -3.6, 1.05), (0, 0, 0.95), 35), "three_quarter": ((2.2, -2.6, 1.15), (0, 0, 0.95), 35),
             "face": ((0.25, -0.95, 1.68), (0, 0, 1.62), 50), "back": ((0.4, 3.6, 1.05), (0, 0, 0.95), 35),
             "side": ((3.6, -0.4, 1.05), (0, 0, 0.95), 35), "chest": ((0.2, -1.15, 1.2), (0, 0, 1.12), 50)}
    for name, (location, target, lens) in shots.items():
        cam.location = location
        cam.rotation_euler = (Vector(target) - Vector(location)).to_track_quat("-Z", "Y").to_euler()
        camera.lens = lens
        scene.render.filepath = str(folder / f"{name}.png")
        bpy.ops.render.render(write_still=True)
    for rig in rigs:
        rig.data.pose_position = "POSE"
    bpy.context.view_layer.update()


def main() -> None:
    options = args()
    spec = json.loads((REPO / "art" / "characters" / f"{options.character}.json").read_text(encoding="utf-8"))
    spec["eye_texture_path"] = str(next(Path(bpy.utils.resource_path("USER")).rglob(f"eyes/materials/{spec.get('eye_colour', 'brown')}_eye.png")))
    clear_scene()
    basemesh = build(spec)
    work = REPO / "var" / "art" / spec["id"]
    normalize_materials(spec, work / "textures")
    from costume import apply as tailor

    tailor(spec)  # the clothes the case text describes (art/blender/costume.py); nothing for a spec without "costume"
    if options.export:
        kept = bake_body_keep_face(basemesh)
        trim_child_keys()
        ExportService.bake_modifiers_remove_helpers(basemesh, bake_masks=True, remove_helpers=True)
        print("FACE KEYS KEPT", len(kept))
    from skin_paint import paint as paint_skin

    paint_skin(spec, basemesh, work / "textures")  # brows into the skin, a hair shadow, calmer eye sockets
    armature_obj = ObjectService.find_object_of_type_amongst_nearest_relatives(basemesh, "Skeleton")
    if armature_obj is not None and spec.get("align_thumbs", True):
        print("THUMB ROLL", json.dumps(align_thumb_roll(armature_obj)))  # before any clip: one curl axis for every digit
    if spec.get("animations"):
        from retarget import natural_curve, retarget_clip

        bpy.context.scene.render.fps = 30
        bvh = REPO / "var" / "downloads" / "cmu" / "bvh"
        neutral = spec.get("neutral_reference")
        natural = natural_curve(bvh / f"{neutral['file']}.bvh", *neutral["range"]) if neutral else None
        if natural:
            print("NATURAL CURVE", {k: [round(math.degrees(a), 1) for a in m.to_euler()] for k, m in natural.items()})
        for clip in spec["animations"]:
            info = retarget_clip(armature_obj, bvh / f"{clip['file']}.bvh", clip, natural)
            print("CLIP", json.dumps(info))
        armature_obj.animation_data.action = None
        if spec.get("rom", True):
            print("ROM", json.dumps(rom_action(armature_obj, spec)))
    if options.export and spec.get("limit_influences", True):
        print("WEIGHTS", json.dumps(clean_weights()))  # before the save, so the saved scene is what ships
    print("BUILT", basemesh.name, "objects:", sorted(o.name for o in bpy.data.objects))
    keys = basemesh.data.shape_keys.key_blocks if basemesh.data.shape_keys else []
    print("SHAPE KEYS", len(keys), [k.name for k in keys][:12])
    armature = ObjectService.find_object_of_type_amongst_nearest_relatives(basemesh, "Skeleton")
    print("ARMATURE", armature.name if armature else None, len(armature.data.bones) if armature else 0)
    if options.preview:
        preview(Path(options.preview).resolve())  # Blender renders a relative path from the drive root
    if options.anim_preview and spec.get("animations"):
        animation_sheet(armature_obj, Path(options.anim_preview).resolve())
    if options.face_preview:
        face_sheet(basemesh, Path(options.face_preview).resolve())
    if options.save:
        bpy.ops.wm.save_as_mainfile(filepath=options.save)
    if options.export:
        if spec.get("limit_influences", True):
            limit_influences()
        export_glb(Path(options.export))
        print("EXPORTED", options.export)


if __name__ == "__main__":
    main()
