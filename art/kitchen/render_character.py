"""Renders for judging the Fridge Wars chef (Blender 4.5 Eevee, headless).

    blender -b --factory-startup -P art/kitchen/render_character.py -- --mode station

Modes (pictures go to var/pictures/kitchen/, working tiles to var/kitchen/char_tests/):
  mannequin  the body as separate spindles before any clothes, with a head ruler (chef-mannequin.png)
  station    the gameplay camera at the station, and a side view with the ruler (chef-station.png)
  stationfaces  neutral, happy, surprised, frustrated from the gameplay camera (chef-station-faces.png)
  inspect    A-pose, lit and silhouette, front, three-quarter, side and above (chef-inspection.png)
  poses      pose sheet, the hips test first (chef-pose-sheet.png)
  posed      one posed picture (chef-posed.png)
  faces      the ten states with their gaze (chef-face-states.png)
  contact    every shape key, played from the face's test action (chef-face-contact-sheet.png)
  mouth      the real mouth beside the earlier decal: shout, grin, grimace (chef-mouth-decal-vs-real.png)
  speech     the five talk shapes alone and on happy and frustrated, with and without correctives
             (chef-speech-shapes.png)
  checks     jaw open, jaw open with mouthClose, tongue out, blink, eyes turning (chef-face-checks.png)
  head, body, look  quick looks while building

The station view reuses the station built by build_prototype.py (web/public/assets/kitchen/station.glb), the
floor texture and the studio HDR, and places the camera exactly where the browser prototype's "station" shot puts
it (an ArcRotateCamera at alpha = pi/2 - 0.42, beta = 1.02, radius 3.3 around (-0.3, 1.0, 0), vertical field of
view 0.72), converted from Babylon's y-up left-handed space to Blender's z-up space.
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_character as bc  # noqa: E402
import charlib as c  # noqa: E402

V = Vector
REPO = Path(__file__).resolve().parents[2]
TESTS = REPO / "var" / "kitchen" / "char_tests"
DOCS = REPO / "var" / "pictures" / "kitchen"
ASSETS = REPO / "web" / "public" / "assets" / "kitchen"


# ---------------------------------------------------------------- render plumbing


def eevee(res_x: int, res_y: int, samples: int = 64) -> None:
    sc = bpy.context.scene
    sc.render.engine = "BLENDER_EEVEE_NEXT"
    sc.render.resolution_x = res_x
    sc.render.resolution_y = res_y
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGB"
    sc.eevee.taa_render_samples = samples
    for attr, value in (("use_raytracing", True), ("use_shadows", True), ("shadow_ray_count", 2),
                        ("shadow_step_count", 8)):
        if hasattr(sc.eevee, attr):
            setattr(sc.eevee, attr, value)
    if hasattr(sc.eevee, "ray_tracing_options"):
        sc.eevee.ray_tracing_options.resolution_scale = "1"
    # the browser uses ACES tone mapping, which keeps cartoon colours saturated; AgX washes them out
    names = [i.identifier for i in sc.view_settings.bl_rna.properties["view_transform"].enum_items]
    sc.view_settings.view_transform = "Khronos PBR Neutral" if "Khronos PBR Neutral" in names else "Standard"
    sc.view_settings.look = "None"
    sc.view_settings.exposure = 0.0


def world_colour(colour: str, strength: float) -> None:
    w = bpy.data.worlds.new("world")
    w.use_nodes = True
    bg = w.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = (*c.srgb_to_linear(colour), 1)
    bg.inputs["Strength"].default_value = strength
    bpy.context.scene.world = w


def world_hdr(path: Path, strength: float) -> None:
    w = bpy.data.worlds.new("world")
    w.use_nodes = True
    nt = w.node_tree
    env = nt.nodes.new("ShaderNodeTexEnvironment")
    env.image = bpy.data.images.load(str(path))
    nt.links.new(env.outputs["Color"], nt.nodes["Background"].inputs["Color"])
    nt.nodes["Background"].inputs["Strength"].default_value = strength
    bpy.context.scene.world = w


def aim(obj: bpy.types.Object, target) -> None:
    d = V(target) - obj.location
    obj.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()


def light(name: str, kind: str, loc, target, power: float, colour: str = "#FFFFFF", size: float = 1.0,
          spot: float | None = None) -> bpy.types.Object:
    data = bpy.data.lights.new(name, kind)
    data.energy = power
    data.color = c.srgb_to_linear(colour)
    if kind == "AREA":
        data.size = size
        data.shape = "DISK"
    if kind == "SPOT" and spot:
        data.spot_size = spot
        data.spot_blend = 0.6
        data.shadow_soft_size = size
    if kind == "SUN":
        data.angle = math.radians(size)
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = loc
    aim(obj, target)
    return obj


def camera(loc, target, *, lens: float | None = None, vfov: float | None = None) -> bpy.types.Object:
    data = bpy.data.cameras.new("cam")
    if vfov is not None:
        data.sensor_fit = "VERTICAL"
        data.angle = vfov
    elif lens is not None:
        data.lens = lens
    data.clip_start = 0.02
    data.clip_end = 100
    obj = bpy.data.objects.new("cam", data)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = loc
    aim(obj, target)
    bpy.context.scene.camera = obj
    return obj


def render(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    bpy.context.scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
    return path


def read_png(path: Path) -> np.ndarray:
    img = bpy.data.images.load(str(path))
    arr = np.array(img.pixels[:], dtype=np.float32).reshape(img.size[1], img.size[0], 4)
    bpy.data.images.remove(img)
    return arr


def write_png(path: Path, arr: np.ndarray) -> Path:
    h, w, _ = arr.shape
    img = bpy.data.images.new(path.stem, w, h, alpha=False)
    img.pixels.foreach_set(arr.astype(np.float32).ravel())
    img.filepath_raw = str(path)
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)
    return path


def stitch(paths: list[Path], out: Path, gap: int = 8, gap_colour=(0.12, 0.08, 0.1)) -> Path:
    imgs = [read_png(p) for p in paths]
    h = max(i.shape[0] for i in imgs)
    cols = []
    for i, img in enumerate(imgs):
        pad = np.zeros((h, img.shape[1], 4), np.float32)
        pad[..., :3] = gap_colour
        pad[..., 3] = 1
        pad[h - img.shape[0]:] = img
        cols.append(pad)
        if i < len(imgs) - 1:
            g = np.zeros((h, gap, 4), np.float32)
            g[..., :3] = gap_colour
            g[..., 3] = 1
            cols.append(g)
    return write_png(out, np.concatenate(cols, axis=1))


def label(text: str, cam: bpy.types.Object, *, height: float = 0.045, at=(0.025, 0.04), bottom: bool = False) -> None:
    """A caption fixed to the camera (rendered into the picture): white text on a dark plate, upper-left corner.
    height is the text height as a share of the picture height; at is the corner offset as shares of it."""
    sc = bpy.context.scene
    aspect = sc.render.resolution_x / sc.render.resolution_y
    dist = 0.5
    half_h = math.tan(cam.data.angle / 2) * dist if cam.data.sensor_fit == "VERTICAL" else \
        math.tan(cam.data.angle / 2) * dist / aspect
    half_w = half_h * aspect
    cu = bpy.data.curves.new("label", "FONT")
    cu.body = text
    cu.size = height * 2 * half_h
    cu.materials.append(c.mat("label_text", "#FFFFFF", rough=1.0, emission=1.0))
    txt = bpy.data.objects.new("label", cu)
    sc.collection.objects.link(txt)
    txt.parent = cam
    x0 = -half_w + at[0] * 2 * half_h
    y0 = (-half_h + at[1] * 2 * half_h) if bottom else (half_h - at[1] * 2 * half_h - cu.size)
    txt.location = (x0, y0, -dist)
    bpy.context.view_layer.update()
    w = txt.dimensions.x
    pad = cu.size * 0.45
    verts = [(x0 - pad, y0 - pad, -dist - 0.001), (x0 + w + pad, y0 - pad, -dist - 0.001),
             (x0 + w + pad, y0 + cu.size * 1.05 + pad, -dist - 0.001), (x0 - pad, y0 + cu.size * 1.05 + pad, -dist - 0.001)]
    plate_m = bpy.data.materials.get("label_plate") or bpy.data.materials.new("label_plate")
    plate_m.use_nodes = True
    nt = plate_m.node_tree
    nt.nodes.clear()
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (0.012, 0.007, 0.01, 1)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    plate = c.mesh_from("label_plate", verts, [(0, 1, 2, 3)], [plate_m], smooth=False, recalc=False)
    plate.parent = cam
    plate.visible_shadow = False
    txt.visible_shadow = False


def pic(ch: bc.Chef, name: str) -> Path:
    """A picture, named after the character: chef-station.png, nutritionist-station.png..."""
    DOCS.mkdir(parents=True, exist_ok=True)
    return DOCS / f"{ch.look.pictures}-{name}.png"


# ---------------------------------------------------------------- quick looks


def three_views(ch: bc.Chef, target: Vector, dist: float, lens: float, prefix: str, res=(700, 900)) -> Path:
    eevee(*res, samples=32)
    world_colour("#8E8A9A", 0.4)
    k = dist / 1.6
    light("key", "AREA", target + V((-1.6, -2.2, 1.6)) * k, target, 160 * k * k, "#FFEBD6", size=1.5 * k)
    light("fill", "AREA", target + V((2.0, -1.5, 0.3)) * k, target, 60 * k * k, "#DDE6FF", size=2.0 * k)
    light("rim", "AREA", target + V((0.8, 2.2, 1.4)) * k, target, 140 * k * k, "#FFD7E8", size=1.0 * k)
    shots = []
    for name, ang in (("front", 0.0), ("three_quarter", -0.6), ("side", -math.pi / 2)):
        loc = target + V((math.sin(ang) * dist, -math.cos(ang) * dist, 0.0))
        cam = camera(loc, target, lens=lens)
        shots.append(render(TESTS / f"{prefix}_{name}.png"))
        bpy.data.objects.remove(cam)
    return stitch(shots, TESTS / f"{prefix}_views.png")


def mode_head(variant: str) -> None:
    ch = bc.build(variant, only="head")
    target = ch.H(0, 0, 0.55)
    print("SAVED", three_views(ch, target, 1.6 * ch.p.u / 0.366, 85, f"head_{variant}"))


def mode_body(variant: str) -> None:
    ch = bc.build(variant)
    h = ch.p.height
    target = V((0, 0, h * 0.58))
    print("SAVED", three_views(ch, target, h * 2.3, 50, f"body_{variant}", res=(700, 1000)))
    close = ch.landmarks["wrist.L"] + V((0.12, 0, -0.06))
    print("SAVED", three_views(ch, close, 0.9, 60, f"hand_{variant}", res=(600, 600)))


# ---------------------------------------------------------------- posing (world-space helpers on the chef's rig)


def update() -> None:
    bpy.context.view_layer.update()


def bone_matrix(rig, name: str) -> Matrix:
    return rig.matrix_world @ rig.pose.bones[name].matrix


def rotate_bone(rig, name: str, rot: Matrix) -> None:
    """Rotate a pose bone about its own head by a world-space rotation; children follow."""
    pb = rig.pose.bones[name]
    m = bone_matrix(rig, name)
    head = m.translation.copy()
    r = Matrix.Translation(head) @ rot.to_4x4() @ Matrix.Translation(-head)
    pb.matrix = rig.matrix_world.inverted() @ r @ m
    update()


def aim_bone(rig, name: str, direction: Vector, share: float = 1.0) -> None:
    y = bone_matrix(rig, name).col[1].xyz.normalized()
    q = y.rotation_difference(direction.normalized())
    if share != 1.0:
        q = Quaternion_identity().slerp(q, share)
    rotate_bone(rig, name, q.to_matrix())


def Quaternion_identity():
    from mathutils import Quaternion
    return Quaternion()


def reach(rig, s: str, target: Vector, pole: Vector, upper: str = "upper_arm", lower: str = "forearm") -> None:
    """Two-bone reach: put the end of the chain (wrist or ankle) on target, the middle joint bent towards pole."""
    shoulder = bone_matrix(rig, f"{upper}.{s}").translation
    l1 = rig.data.bones[f"{upper}.{s}"].length
    l2 = rig.data.bones[f"{lower}.{s}"].length
    d = target - shoulder
    dist = min(d.length, (l1 + l2) * 0.995)
    n = d.normalized()
    a = (l1 * l1 - l2 * l2 + dist * dist) / (2 * dist)
    h = math.sqrt(max(l1 * l1 - a * a, 0.0))
    side = (pole - n * pole.dot(n)).normalized()
    elbow = shoulder + n * a + side * h
    aim_bone(rig, f"{upper}.{s}", elbow - shoulder)
    aim_bone(rig, f"{lower}.{s}", shoulder + n * dist - elbow)


def orient_hand(rig, s: str, fwd: Vector, back: Vector) -> None:
    """Turn the hand so its fingers point along fwd and the back of the hand faces `back`."""
    m = bone_matrix(rig, f"hand.{s}").to_3x3().normalized()
    y = fwd.normalized()
    z = (back - y * back.dot(y)).normalized()
    x = y.cross(z)
    want = Matrix((x, y, z)).transposed()
    rotate_bone(rig, f"hand.{s}", want @ m.inverted())


def curl_fingers(rig, s: str, base: float, tip: float, thumb: float = 0.2, middle: float | None = None) -> None:
    """Curl every finger towards the palm: `base` at the knuckle, `middle` at the next joint, `tip` at the last."""
    middle = tip if middle is None else middle
    for f in ("index", "middle", "ring", "pinky"):
        for name, ang in ((f"{f}_01.{s}", base), (f"{f}_02.{s}", middle), (f"{f}_03.{s}", tip)):
            if name not in rig.pose.bones:
                continue
            axis = -bone_matrix(rig, name).col[0].xyz
            rotate_bone(rig, name, Matrix.Rotation(ang, 3, axis))
    for name in (f"thumb_01.{s}", f"thumb_02.{s}"):
        axis = -bone_matrix(rig, name).col[0].xyz
        rotate_bone(rig, name, Matrix.Rotation(thumb, 3, axis))


def look_at(ch: bc.Chef, target: Vector, head_share: float = 0.7) -> None:
    """Turn neck and head so the face points at target, then aim both eyes at it."""
    rig = ch.parts["rig"]
    rest_fwd = V((0, -1, 0))
    for name, share in (("neck", 0.35 * head_share), ("head", 0.65 * head_share)):
        m = bone_matrix(rig, name).to_3x3().normalized()
        rest = (rig.matrix_world.to_3x3() @ rig.data.bones[name].matrix_local.to_3x3()).normalized()
        fwd_now = m @ rest.inverted() @ (rig.matrix_world.to_3x3() @ rest_fwd)
        want = target - bone_matrix(rig, "head").translation
        q = fwd_now.rotation_difference(want.normalized())
        rotate_bone(rig, name, Quaternion_identity().slerp(q, share).to_matrix())
    for s in ("L", "R"):
        eye = bone_matrix(rig, f"eye.{s}").translation
        aim_bone(rig, f"eye.{s}", target - eye)


def set_expression(ch: bc.Chef, weights: dict[str, float]) -> None:
    """Set the face keys on both keyed meshes (skin and face parts). A corrective follows its state and talk shape:
    its weight is the product of theirs, as the engine will drive it."""
    weights = dict(weights)
    for name, (state, vis) in ch.correctives.items():
        weights.setdefault(name, weights.get(state, 0.0) * weights.get(vis, 0.0))
    for part in ("head", "face"):
        sk = ch.parts[part].data.shape_keys
        if sk is None:
            continue
        if sk.animation_data is not None:
            sk.animation_data.action = None
        for kb in sk.key_blocks[1:]:
            kb.value = weights.get(kb.name, 0.0)


def turn_eyes(ch: bc.Chef, yaw: float, pitch: float) -> None:
    """Without a rig: turn each eyeball about its own centre (yaw towards his left, pitch up)."""
    for sx, name in ((1, "chef_eye_L"), (-1, "chef_eye_R")):
        centre, _f, _s, _u, _r = bc.eye_frame(ch, sx)
        rot = Matrix.Rotation(yaw, 4, "Z") @ Matrix.Rotation(-pitch, 4, "X")
        ch.parts[name].matrix_world = Matrix.Translation(centre) @ rot @ Matrix.Translation(-centre)


def place(ch: bc.Chef, loc, yaw: float) -> None:
    rig = ch.parts["rig"]
    rig.location = loc
    rig.rotation_euler = (0, 0, yaw)
    update()


def relax_arms(ch: bc.Chef, drop: float) -> None:
    """Bring the arms down from the modelling pose by `drop` radians, elbows a little bent."""
    rig = ch.parts["rig"]
    for s, sgn in (("L", 1), ("R", -1)):
        rotate_bone(rig, f"upper_arm.{s}", Matrix.Rotation(drop * sgn, 3, rig.matrix_world.to_3x3() @ V((0, 1, 0))))
        curl_fingers(rig, s, 0.25, 0.35)


def stance(rig, look) -> None:
    """The character's own stance. cast.Look.lean_back: the spine and chest lean back, the neck brings the head part
    of the way forward again, so the belly goes out and the chin rises. cast.Look.peer: the back stays straight, the
    neck leans forward and the head tips back by most of it, so the face is pushed forward, level. Nothing for a look
    without either."""
    a, k = look.lean_back, look.peer
    if not a and not k:
        return
    axis = rig.matrix_world.to_3x3() @ V((1, 0, 0))
    if a:
        rotate_bone(rig, "spine", Matrix.Rotation(-a * 0.5, 3, axis))
        rotate_bone(rig, "chest", Matrix.Rotation(-a * 0.5, 3, axis))
        rotate_bone(rig, "neck", Matrix.Rotation(a * 0.6, 3, axis))
    if k:
        rotate_bone(rig, "neck", Matrix.Rotation(k, 3, axis))
        rotate_bone(rig, "head", Matrix.Rotation(-k * 0.85, 3, axis))


# ---------------------------------------------------------------- the studio station (the browser prototype's)

# Babylon (x, y, z), y up and left-handed, to Blender (x, y, z), z up: (-x, -z, y). The glTF loader mirrors x, so
# this mapping gives the same picture.


def bab(x: float, y: float, z: float) -> Vector:
    return V((-x, -z, y))


def arc_camera(target_bab, alpha: float, beta: float, radius: float):
    tx, ty, tz = target_bab
    pos = (tx + radius * math.cos(alpha) * math.sin(beta), ty + radius * math.cos(beta),
           tz + radius * math.sin(alpha) * math.sin(beta))
    return bab(*pos), bab(tx, ty, tz)


STATION_SHOT = arc_camera((-0.3, 1.0, 0.0), math.pi / 2 - 0.42, 1.02, 3.3)
STATION_VFOV = 0.72


def import_glb(path: Path) -> list[bpy.types.Object]:
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(path))
    return [o for o in bpy.data.objects if o not in before]


def studio() -> None:
    """Floor, walls, glow disc, station, fridge and the hero food, laid out as in web/app/kitchen/prototype.ts."""
    import_glb(ASSETS / "station.glb")
    fridge = import_glb(ASSETS / "fridge.glb")
    for o in fridge:
        if o.parent is None:
            o.location = bab(-3.7, 0, 0.2)
    # floor: 30 m with the plank texture repeating every 1.2 m
    floor_m = bpy.data.materials.new("floor")
    floor_m.use_nodes = True
    nt = floor_m.node_tree
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(str(ASSETS / "textures" / "floor_planks.png"))
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (30 / 1.2, 30 / 1.2, 1)
    coord = nt.nodes.new("ShaderNodeTexCoord")
    nt.links.new(coord.outputs["UV"], mapping.inputs["Vector"])
    nt.links.new(mapping.outputs["Vector"], tex.inputs["Vector"])
    bsdf = nt.nodes["Principled BSDF"]
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.55
    bpy.ops.mesh.primitive_plane_add(size=30, location=(0, 0, 0))
    bpy.context.active_object.data.materials.append(floor_m)
    wall = c.mat("wall", "#5A3626", rough=0.85)
    band = c.mat("wall_band", "#7A4A2C", rough=0.7)
    glow = c.mat("glow", "#E0559B", rough=1.0, emission=4.0)

    def plane(name, w, h, loc, rot, m):
        bpy.ops.mesh.primitive_plane_add(size=1, location=loc, rotation=rot)
        o = bpy.context.active_object
        o.name = name
        o.scale = (w, h, 1)
        o.data.materials.append(m)
        return o

    plane("back_wall", 18, 7, bab(-1, 3.5, -3.6), (math.pi / 2, 0, 0), wall)
    plane("wall_band", 18, 1.2, bab(-1, 0.6, -3.58), (math.pi / 2, 0, 0), band)
    plane("side_wall", 10, 7, bab(-6.2, 3.5, 1.4), (math.pi / 2, 0, math.pi / 2), wall)
    bpy.ops.mesh.primitive_circle_add(vertices=64, radius=1.25, fill_type="NGON", location=bab(-0.6, 2.3, -3.57),
                                      rotation=(math.pi / 2, 0, 0))
    bpy.context.active_object.data.materials.append(glow)
    # hero food on the board, as placeHero() does in the page
    food = import_glb(ASSETS / "food.glb")
    tops = {o.name.split(".")[0]: o for o in food if o.parent is None}
    board = bpy.data.objects.get("socket_board")
    bp = board.matrix_world.translation if board else V((0.62, -0.06, 0.965))
    for kind, (dx, dy, dz), yaw in (("food_tomato", (-0.08, 0.04, 0.03), 0.4), ("food_tomato", (0.04, 0.04, -0.06), 1.7),
                                     ("food_lemon", (0.12, 0.035, 0.06), 0.9), ("food_carrot", (-0.02, 0.028, 0.1), 0.3)):
        src = tops.get(kind)
        if src is None:
            continue
        dup = src.copy()
        bpy.context.scene.collection.objects.link(dup)
        for ch_ in src.children:
            cc = ch_.copy()
            bpy.context.scene.collection.objects.link(cc)
            cc.parent = dup
        dup.location = bp + V((-dx, -dz, dy))
        dup.rotation_euler = (0, 0, -yaw)
    for o in tops.values():
        o.location = (0, 0, -50)


def studio_lights() -> None:
    """The browser prototype's light set (lightAndLook), translated to Blender units by eye."""
    world_hdr(ASSETS / "env" / "studio.hdr", 0.45)
    sun = light("key", "SUN", (0, 0, 0), bab(0.45, -1, -0.6), 1.7, "#FFE3BC", size=4)
    sun.location = (0, 0, 10)
    aim(sun, V((0, 0, 10)) + bab(0.45, -1, -0.6))
    light("station_spot", "SPOT", bab(0.4, 5.4, 2.6), bab(0.4, 5.4, 2.6) + bab(-0.1, -1, -0.5), 1300, "#FFD29A",
          size=0.6, spot=1.1)
    light("rim_magenta", "POINT", bab(0.2, 1.3, -3.0), bab(0, 0, 0), 500, "#E0559B", size=0.3)
    light("rim_cyan", "POINT", bab(-3.7 + 1.4, 2.2, 0.2 - 0.8), bab(0, 0, 0), 200, "#7FD6E8", size=0.3)
    light("hemi_fill", "AREA", V((0, -3, 6)), V((0, 0, 0)), 350, "#FFEBD6", size=8)


# ---------------------------------------------------------------- comparison pictures


def chef_at_station(variant: str) -> bc.Chef:
    """Builds the chef and stands him behind the worktop at the chopping board, facing the gameplay camera, hands
    resting on the worktop as he would between actions; a light smile."""
    ch = bc.build(variant)
    studio()
    studio_lights()
    p = ch.p
    u = p.u
    belly_front = max(p.waist[2] + p.belly, 1.05 * p.chest[2]) * u      # the front of the belly or the chest
    cam_loc, cam_target = STATION_SHOT
    pos = V((0.66, 0.36 + belly_front + 0.05, 0.0))
    to_cam = (cam_loc - pos)
    yaw = math.atan2(to_cam.x, -to_cam.y) * 0.55          # turned part of the way towards the camera
    place(ch, pos, yaw)
    rig = ch.parts["rig"]
    stance(rig, ch.look)
    top = 0.925 + 0.012
    hand_len = p.hand * u
    for s, sx in (("L", 1), ("R", -1)):
        sh = bone_matrix(rig, f"upper_arm.{s}").translation
        right = rig.matrix_world.to_3x3() @ V((sx, 0, 0))      # outward on this side
        fwd = rig.matrix_world.to_3x3() @ V((0, -1, 0))
        # the wrist just over the worktop's back edge, the palm flat on the top, the elbow out and back
        wrist = sh + right * (0.04 * u)
        wrist = V((wrist.x, 0.36 - 0.05, top + 0.13 * hand_len + 0.006))
        reach(rig, s, wrist, right + V((0, 0, -0.7)) - fwd * 0.4)
        orient_hand(rig, s, fwd * 0.9 - right * 0.3, V((0, 0, 1)))
        curl_fingers(rig, s, 0.12, 0.2, thumb=0.1)
    look_at(ch, cam_loc, head_share=0.8)
    set_expression(ch, {"happy": 0.4})
    return ch


def mode_station(variant: str) -> None:
    """A check of the worktop: the chef behind the station from the browser prototype's gameplay camera,
    and the same moment from his side at worktop height with the head ruler, so where the 0.925 m top meets his
    body can be read off."""
    ch = chef_at_station(variant)
    eevee(1400, 860, samples=96)
    cam_loc, cam_target = STATION_SHOT
    cam = camera(cam_loc, cam_target, vfov=STATION_VFOV)
    p = ch.p
    label(f"{ch.look.name.split(',')[0]}, {p.heads:g} heads, {p.height:.2f} m to the crown - gameplay camera at "
          "the station", cam,
          height=0.035, bottom=True)
    shots = [render(TESTS / "station_gameplay.png")]
    clear_cams()
    rig = ch.parts["rig"]
    pos = rig.location.copy()
    eevee(700, 860, samples=96)
    head_ruler(ch, pos + V((0.75, 0.55, 0.0)))
    side_target = pos + V((0.0, -0.2, 0.62 * p.height))
    # from his right, along the worktop (the fridge and the side wall are on his left)
    cam = camera(side_target + V((-4.2, 0.0, 0.0)), side_target, vfov=2 * math.atan(0.6 * p.height / 4.2))
    rib = p.chest[0] - 0.6 * p.chest[3]
    label(f"side: worktop {0.925 / p.u:.2f} heads up; navel {p.waist[0]:.2f}, rib cage {rib:.2f}", cam, height=0.03)
    shots.append(render(TESTS / "station_side.png"))
    DOCS.mkdir(parents=True, exist_ok=True)
    print("SAVED", stitch(shots, pic(ch, "station")))


def mode_faces(variant: str) -> None:
    """The ten states, each with its gaze, front three-quarter."""
    ch = bc.build(variant, only="head")
    eevee(420, 460, samples=48)
    world_colour("#3A2A35", 0.3)
    face_lights(ch)
    tiles = []
    for name in ["neutral"] + list(bc.fr.STATES):
        set_expression(ch, {} if name == "neutral" else {name: 1.0})
        turn_eyes(ch, *bc.fr.GAZE.get(name, (0.0, 0.0)))
        cam = face_camera(ch, yaw=-0.3, frame_h=0.95, centre_z=0.45)
        label(name, cam, height=0.06)
        tiles.append(render(TESTS / "states" / f"{name}.png"))
        clear_cams()
    turn_eyes(ch, 0.0, 0.0)
    print("SAVED", grid(tiles, 5, pic(ch, "face-states")))


# ---------------------------------------------------------------- inspection sheets


def stack(rows: list[Path], out: Path, gap: int = 8) -> Path:
    """Rows of pictures (each already stitched) on top of each other."""
    arrs = [read_png(r) for r in rows]
    width = max(a.shape[1] for a in arrs)
    padded = []
    for a in arrs:
        pad = np.zeros((a.shape[0], width, 4), np.float32)
        pad[..., :3] = (0.12, 0.08, 0.1)
        pad[..., 3] = 1
        pad[:, :a.shape[1]] = a
        padded.append(pad)
    g = np.zeros((gap, width, 4), np.float32)
    g[..., :3] = (0.12, 0.08, 0.1)
    g[..., 3] = 1
    parts = []
    for a in reversed(padded):                  # image rows are stored bottom-up
        parts += [a, g]
    return write_png(out, np.concatenate(parts[:-1], axis=0))


def reset_pose(ch: bc.Chef) -> None:
    rig = ch.parts["rig"]
    for pb in rig.pose.bones:
        pb.rotation_mode = "QUATERNION"
        pb.rotation_quaternion = (1, 0, 0, 0)
        pb.location = (0, 0, 0)
    update()


def inspection_lights(target: Vector, scale: float) -> None:
    light("key", "AREA", target + V((-2.0, -3.0, 2.4)) * scale, target, 300 * scale * scale, "#FFEBD6", size=2.2 * scale)
    light("fill", "AREA", target + V((3.0, -2.2, 0.8)) * scale, target, 100 * scale * scale, "#DDE6FF", size=2.6 * scale)
    light("rim", "AREA", target + V((1.0, 3.0, 2.4)) * scale, target, 300 * scale * scale, "#FFB8DA", size=1.4 * scale)


_SAVED_MATS: dict = {}


def silhouette(on: bool) -> None:
    """Flat black figure on white: every material swapped for black, a white world."""
    if on:
        m = bpy.data.materials.get("silhouette") or bpy.data.materials.new("silhouette")
        m.use_nodes = True
        nt = m.node_tree
        nt.nodes.clear()
        em = nt.nodes.new("ShaderNodeEmission")
        em.inputs["Color"].default_value = (0, 0, 0, 1)
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
        for obj in bpy.data.objects:
            if obj.type == "MESH" and obj.name not in _SAVED_MATS:
                _SAVED_MATS[obj.name] = list(obj.data.materials)
                for i in range(len(obj.data.materials)):
                    obj.data.materials[i] = m
        world_colour("#FFFFFF", 1.0)
        bpy.context.scene.view_settings.view_transform = "Standard"
    else:
        for name, mats in _SAVED_MATS.items():
            obj = bpy.data.objects.get(name)
            if obj is not None:
                for i, mat in enumerate(mats):
                    obj.data.materials[i] = mat
        _SAVED_MATS.clear()


def head_ruler(ch: bc.Chef, at: Vector) -> None:
    """A column of head-height blocks beside the figure, the way the sculptor stacks copies of the head."""
    u = ch.p.u
    tone = ("#E2412E", "#F3EFE7")
    i = 0
    while i * u < ch.p.height - 1e-6:
        h = min(u, ch.p.height - i * u)
        bpy.ops.mesh.primitive_cylinder_add(radius=0.03, depth=h * 0.97, location=at + V((0, 0, i * u + h / 2)))
        bpy.context.active_object.name = f"ruler_{i}"
        bpy.context.active_object.data.materials.append(c.mat(f"ruler_{i % 2}", tone[i % 2], rough=0.6))
        i += 1


def mode_inspect(variant: str) -> None:
    """Neutral A-pose: lit and flat-black silhouette from the front, three-quarter and side (long lens), and a view
    from directly above."""
    ch = bc.build(variant)
    stance(ch.parts["rig"], ch.look)
    h = ch.p.height
    target = V((0, 0, h * 0.6))
    dist = h * 4.6
    span = max(h, 1.45 * ch.p.u * 3.3)                  # wide enough for the arms in the A-pose
    vfov = 2 * math.atan(0.62 * span / dist)
    target = V((0, 0, 0.6 * h - 0.05 * (span - h)))
    head_ruler(ch, V((0.42 * span, 0.25, 0.0)))
    rows = []
    for mode in ("lit", "silhouette"):
        for o in [o for o in bpy.data.objects if o.type in ("LIGHT", "CAMERA") or o.name.startswith("label")]:
            bpy.data.objects.remove(o)
        eevee(620, 820, samples=48)
        if mode == "lit":
            world_colour("#7E7A8A", 0.45)
            inspection_lights(target, h / 1.74)
            silhouette(False)
        else:
            silhouette(True)
        shots = []
        for name, ang in (("front", 0.0), ("three_quarter", -0.6), ("side", -math.pi / 2)):
            cam = camera(target + V((math.sin(ang) * dist, -math.cos(ang) * dist, 0.0)), target, vfov=vfov)
            label(f"{mode}, {name.replace('_', '-')}", cam, height=0.032)
            shots.append(render(TESTS / f"inspect_{mode}_{name}.png"))
            clear_cams()
        top = camera(V((0, 0, h + 6.0)), V((0, 0, 0)), vfov=2 * math.atan(0.62 * h / 6.0))
        top.rotation_euler = (0, 0, 0)
        label(f"{mode}, from above", top, height=0.032)
        shots.append(render(TESTS / f"inspect_{mode}_top.png"))
        clear_cams()
        rows.append(stitch(shots, TESTS / f"inspect_{mode}.png"))
    silhouette(False)
    print("SAVED", stack(rows, pic(ch, "inspection")))


def pose_hips(ch: bc.Chef) -> None:
    """The first rig test: lower and turn the hips; the feet stay planted and
    the knees bend forward (a two-bone solve per leg, the knee pointing forward)."""
    rig = ch.parts["rig"]
    u = ch.p.u
    ankles = {s: bone_matrix(rig, f"foot.{s}").translation.copy() for s in ("L", "R")}
    feet = {s: bone_matrix(rig, f"foot.{s}").to_3x3().normalized() for s in ("L", "R")}
    pb = rig.pose.bones["hips"]
    m = bone_matrix(rig, "hips")
    pb.matrix = rig.matrix_world.inverted() @ (Matrix.Translation(V((0, 0.03 * u, -0.22 * u))) @ m)
    update()
    rotate_bone(rig, "hips", Matrix.Rotation(0.18, 3, V((0, 0, 1))))
    rotate_bone(rig, "spine", Matrix.Rotation(-0.12, 3, V((0, 0, 1))))
    for s in ("L", "R"):
        reach(rig, s, ankles[s], V((0, -1, 0)), upper="thigh", lower="shin")
        now = bone_matrix(rig, f"foot.{s}").to_3x3().normalized()
        rotate_bone(rig, f"foot.{s}", feet[s] @ now.inverted())          # the sole stays flat on the floor


def pose_arm_out(ch: bc.Chef) -> None:
    rig = ch.parts["rig"]
    rotate_bone(rig, "upper_arm.L", Matrix.Rotation(-math.radians(90 - ch.p.arm_angle), 3, V((0, 1, 0))))


def pose_arm_up(ch: bc.Chef) -> None:
    rig = ch.parts["rig"]
    rotate_bone(rig, "upper_arm.L", Matrix.Rotation(-math.radians(160 - ch.p.arm_angle), 3, V((0, 1, 0))))


def pose_elbow(ch: bc.Chef) -> None:
    rig = ch.parts["rig"]
    for s in ("L", "R"):
        d = bone_matrix(rig, f"forearm.{s}").col[1].xyz.normalized()
        rotate_bone(rig, f"forearm.{s}", Matrix.Rotation(2.2, 3, d.cross(V((0, -1, 0))).normalized()))


def pose_knee(ch: bc.Chef) -> None:
    rig = ch.parts["rig"]
    d = bone_matrix(rig, "thigh.L").col[1].xyz.normalized()
    rotate_bone(rig, "thigh.L", Matrix.Rotation(1.35, 3, d.cross(V((0, -1, 0))).normalized()))
    d = bone_matrix(rig, "shin.L").col[1].xyz.normalized()
    rotate_bone(rig, "shin.L", Matrix.Rotation(2.0, 3, d.cross(V((0, 1, 0))).normalized()))


def pose_twist(ch: bc.Chef) -> None:
    rig = ch.parts["rig"]
    for name, ang in (("spine", 0.28), ("chest", 0.3), ("neck", 0.3), ("head", 0.35)):
        rotate_bone(rig, name, Matrix.Rotation(ang, 3, V((0, 0, 1))))


def pose_fist(ch: bc.Chef) -> None:
    """Each finger curled about 85, 95 and 70 degrees from the knuckle; the thumb's base turned towards the palm so it
    lies across the index and middle fingers, its tip bent about 40 degrees."""
    rig = ch.parts["rig"]
    curl_fingers(rig, "L", math.radians(85), math.radians(70), thumb=0.0, middle=math.radians(95))
    hand = bone_matrix(rig, "hand.L")
    along = hand.col[1].xyz.normalized()                       # wrist to knuckles
    rotate_bone(rig, "thumb_01.L", Matrix.Rotation(math.radians(FIST_THUMB[0]), 3, along))
    axis = -bone_matrix(rig, "thumb_01.L").col[0].xyz
    rotate_bone(rig, "thumb_01.L", Matrix.Rotation(math.radians(FIST_THUMB[1]), 3, axis))
    axis = -bone_matrix(rig, "thumb_02.L").col[0].xyz
    rotate_bone(rig, "thumb_02.L", Matrix.Rotation(math.radians(FIST_THUMB[2]), 3, axis))


# thumb base turned towards the palm, its base flexed, its tip bent towards the fingers (degrees, this rig's axes):
# found in the live window by measuring where the tip lands; it lies across the index and middle fingers
FIST_THUMB = (75.0, 0.0, -40.0)


POSES = (("hips lowered and turned, feet planted", pose_hips), ("arm out to the side", pose_arm_out), ("arm overhead", pose_arm_up),
         ("elbows bent fully", pose_elbow), ("knee and hip bent", pose_knee), ("torso twist, head turned", pose_twist),
         ("fist", pose_fist))


def mode_poses(variant: str) -> None:
    """The rig is judged in test poses, not when it was generated."""
    ch = bc.build(variant)
    h = ch.p.height
    eevee(520, 720, samples=40)
    world_colour("#7E7A8A", 0.45)
    target = V((0, 0, h * 0.55))
    inspection_lights(target, h / 1.74)
    tiles = []
    for name, fn in [("A-pose", None)] + [p for p in POSES if p[1] is not None]:
        if name == "A-pose":
            continue
        reset_pose(ch)
        if fn is not None:
            fn(ch)
        if name == "fist":
            # looking at the fist's face, a little from the thumb side, so the thumb across the fingers shows
            rig = ch.parts["rig"]
            mid = (bone_matrix(rig, "index_02.L").translation + bone_matrix(rig, "middle_02.L").translation) / 2
            out = (mid - bone_matrix(rig, "hand.L").translation).normalized()
            cam = camera(mid + (out + V((0, -0.5, 0.3))).normalized() * (0.5 * ch.p.u / 0.366), mid, vfov=0.5)
        else:
            dist = h * 4.2
            ang = -0.55
            cam = camera(target + V((math.sin(ang) * dist, -math.cos(ang) * dist, 0.15 * h)), target,
                         vfov=2 * math.atan(0.68 * h / dist))
        label(name, cam, height=0.045)
        tiles.append(render(TESTS / f"pose_{name.replace(' ', '_').replace(',', '')}.png"))
        for o in [o for o in bpy.data.objects if o.type == "CAMERA" or o.name.startswith("label")]:
            bpy.data.objects.remove(o)
    rows = [stitch(tiles[:4], TESTS / "pose_row0.png"), stitch(tiles[4:], TESTS / "pose_row1.png")]
    # the A-pose itself is in the inspection sheet
    print("SAVED", stack(rows, pic(ch, "pose-sheet")))


def dish(at: Vector, normal: Vector, u: float) -> None:
    """A plate with a few of the studio's own food models on it (food.glb), for the presenting pose."""
    r = 0.32 * u
    prof = [(0.0, 0.0), (r * 0.62, 0.0), (r * 0.66, 0.006), (r * 0.7, 0.012), (r * 0.98, 0.03), (r, 0.036),
            (r * 0.97, 0.038), (r * 0.7, 0.018), (r * 0.6, 0.014), (0.0, 0.014)]
    bm_verts, faces = [], []
    seg = 48
    for i, (rr, z) in enumerate(prof):
        for j in range(seg):
            a = 2 * math.pi * j / seg
            bm_verts.append(V((rr * math.cos(a), rr * math.sin(a), z)))
    faces = c.grid_faces(len(prof), seg, closed_cols=True)
    rot = normal.to_track_quat("Z", "Y").to_matrix()
    verts = [at + rot @ v for v in bm_verts]
    fm = [1 if 3 <= i // seg <= 5 else 0 for i in range(len(faces))]
    c.mesh_from("plate", verts, faces, [c.mat("plate", "#FBFAF6", rough=0.25), c.mat("plate_rim", bc.TOMATO, rough=0.3)],
                fm)
    food = import_glb(ASSETS / "food.glb")
    tops = {o.name.split(".")[0]: o for o in food if o.parent is None}
    for kind, (dx, dy), yaw in (("food_tomato", (-0.07, 0.02), 0.3), ("food_tomato", (0.03, 0.07), 1.1),
                                ("food_tomato", (0.02, -0.05), 2.0), ("food_carrot", (-0.02, -0.02), 0.6),
                                ("food_lemon", (0.08, -0.01), 0.9)):
        src = tops.get(kind)
        if src is None:
            continue
        dup = src.copy()
        bpy.context.scene.collection.objects.link(dup)
        for child in src.children:
            cc = child.copy()
            bpy.context.scene.collection.objects.link(cc)
            cc.parent = dup
        k = u / 0.366
        dup.scale = (k, k, k)
        dup.location = at + rot @ V((dx * k, dy * k, 0.03 * k))
        dup.rotation_euler = (0, 0, yaw)
    for o in tops.values():
        o.location = (0, 0, -50)


def present_dish(ch: bc.Chef) -> None:
    """A chef presenting his dish: weight on the left leg (hips tilt one way, shoulders the other), the plate held up
    on the right palm, the left hand open towards it, the head tipped towards the plate and a big grin."""
    rig = ch.parts["rig"]
    u = ch.p.u
    reset_pose(ch)
    fwd = V((0, -1, 0))
    rotate_bone(rig, "hips", Matrix.Rotation(-0.08, 3, fwd))            # left hip up: the weight is on the left leg
    rotate_bone(rig, "thigh.R", Matrix.Rotation(0.18, 3, V((1, 0, 0))))
    d = bone_matrix(rig, "shin.R").col[1].xyz.normalized()
    rotate_bone(rig, "shin.R", Matrix.Rotation(0.35, 3, d.cross(V((0, 1, 0))).normalized()))
    rotate_bone(rig, "thigh.L", Matrix.Rotation(0.08, 3, fwd))
    rotate_bone(rig, "spine", Matrix.Rotation(0.1, 3, fwd))              # shoulders counter the hips
    rotate_bone(rig, "chest", Matrix.Rotation(0.06, 3, fwd) @ Matrix.Rotation(-0.15, 3, V((1, 0, 0))))
    rotate_bone(rig, "chest", Matrix.Rotation(-0.25, 3, V((0, 0, 1))))   # turned towards the plate side
    # right hand: the plate held up on the palm, out in front
    sh = bone_matrix(rig, "upper_arm.R").translation
    arm_len = rig.data.bones["upper_arm.R"].length + rig.data.bones["forearm.R"].length
    wrist = sh + V((-0.35, -0.62, 0.08)).normalized() * (arm_len * 0.82)
    reach(rig, "R", wrist, V((-0.4, 0.3, -1.0)))
    orient_hand(rig, "R", V((-0.3, -1.0, 0.6)), V((-0.1, 0.5, -0.86)))  # palm up, tipped forward with the plate
    curl_fingers(rig, "R", -0.12, -0.05, thumb=-0.1)                  # a flat, open palm under the plate
    hand = bone_matrix(rig, "hand.R")
    palm_c = hand.translation + hand.col[1].xyz.normalized() * (0.38 * ch.p.hand * u)
    tilt = V((0.1, -0.5, 0.86)).normalized()                         # shown to the audience, tipped forward
    dish(palm_c + tilt * (0.24 * ch.p.hand * u + 0.012), tilt, u)
    # left hand: open, palm towards the plate, at chest height
    sh = bone_matrix(rig, "upper_arm.L").translation
    wrist = sh + V((0.75, -0.55, -0.25)).normalized() * (arm_len * 0.86)
    reach(rig, "L", wrist, V((0.6, 0.4, -1.0)))
    orient_hand(rig, "L", V((0.55, -0.6, 0.45)), V((0.2, 0.6, 0.2)))
    rotate_bone(rig, "neck", Matrix.Rotation(-0.12, 3, fwd))
    rotate_bone(rig, "head", Matrix.Rotation(-0.1, 3, fwd) @ Matrix.Rotation(-0.25, 3, V((0, 0, 1))))
    set_expression(ch, {"excited": 0.85})


def mode_posed(variant: str) -> None:
    """One posed picture, with a line of action and no symmetry."""
    ch = bc.build(variant)
    present_dish(ch)
    h = ch.p.height
    target = V((-0.05, 0, h * 0.62))
    eevee(900, 1150, samples=96)
    world_colour("#3A2A35", 0.5)
    inspection_lights(target, h / 1.74)
    bpy.ops.mesh.primitive_plane_add(size=12)
    bpy.context.active_object.data.materials.append(c.mat("lineup_floor", "#8A5A36", rough=0.7))
    cam = camera(target + V((-0.18, -1.0, 0.22)).normalized() * (h * 4.4), target,
                 vfov=2 * math.atan(0.7 * h / (h * 4.4)))
    for s in ("L", "R"):
        aim_bone(ch.parts["rig"], f"eye.{s}", cam.location - bone_matrix(ch.parts["rig"], f"eye.{s}").translation)
    label("Rocco presenting a dish", cam, height=0.03)
    print("SAVED", render(pic(ch, "posed")))


# ---------------------------------------------------------------- the face


def face_lights(ch: bc.Chef) -> Vector:
    u = ch.p.u
    face_c = ch.H(0, -0.12, 0.45)
    k = u / 0.366
    light("key", "AREA", face_c + V((-0.7, -1.0, 0.7)) * k, face_c, 24 * k * k, "#FFEBD6", size=0.6 * k)
    light("fill", "AREA", face_c + V((0.9, -0.8, 0.0)) * k, face_c, 6 * k * k, "#DDE6FF", size=0.8 * k)
    light("rim", "AREA", face_c + V((0.4, 1.0, 0.6)) * k, face_c, 24 * k * k, "#FFB8DA", size=0.5 * k)
    light("under", "AREA", face_c + V((0.0, -1.0, -0.6)) * k, face_c, 2.5 * k * k, "#FFE6D8", size=0.8 * k)
    return face_c


def face_camera(ch: bc.Chef, yaw: float = -0.25, frame_h: float = 0.72, centre_z: float = 0.42,
                pitch: float = 0.04) -> bpy.types.Object:
    """A portrait camera on the face: yaw negative turns towards his right side (the viewer's left)."""
    u = ch.p.u
    target = ch.H(0, -0.15, centre_z)
    dist = 2.6 * u
    loc = target + V((math.sin(yaw) * dist, -math.cos(yaw) * dist, math.sin(pitch) * dist))
    return camera(loc, target, vfov=2 * math.atan(frame_h * u / 2 / dist))


def clear_cams() -> None:
    for o in [o for o in bpy.data.objects if o.type == "CAMERA" or o.name.startswith("label")]:
        bpy.data.objects.remove(o)


def grid(tiles: list[Path], cols: int, out: Path, gap: int = 4) -> Path:
    rows = [stitch(tiles[i:i + cols], TESTS / f"{out.stem}_row{i // cols}.png", gap=gap)
            for i in range(0, len(tiles), cols)]
    return stack(rows, out, gap=gap)


def append_character(variant: str) -> bpy.types.Object:
    """Bring a built character (var/kitchen/characters/<variant>.blend) into this scene beside the one built here;
    returns its rig."""
    path = bc.OUT / f"{variant}.blend"
    with bpy.data.libraries.load(str(path), link=False) as (src, dst):
        dst.objects = list(src.objects)
    rig = None
    for obj in dst.objects:
        if obj is None:
            continue
        bpy.context.scene.collection.objects.link(obj)
        if obj.type == "ARMATURE":
            rig = obj
    return rig


class _Other:
    """Just enough of a Chef for the posing helpers, for a character appended from its file."""

    def __init__(self, rig: bpy.types.Object, variant: str):
        self.parts = {"rig": rig}
        self.p = bc.PROPORTIONS[variant]


def mode_lineup(variant: str) -> None:
    """The cast so far at one scale: Rocco built here, each character named in `variant` (comma
    separated) brought in from its file; lit from the front, then flat black silhouettes from the front and in
    profile, with a ruler of 0.25 m blocks. They must never be confused."""
    others = [v for v in variant.split(",") if v]
    ch = bc.build("chef")
    rigs = [(ch.parts["rig"], ch, bc.cast.CAST["chef"])]
    for v in others:
        rig = append_character(v)
        rigs.append((rig, _Other(rig, v), bc.cast.CAST[v]))
    n = len(rigs)
    xs = [1.1 * (i - (n - 1) / 2) for i in range(n)]
    for (rig, who, look), x in zip(rigs, xs, strict=True):
        rig.location = (x, 0.0, 0.0)
        update()
        relax_arms(who, math.radians(who.p.arm_angle - 12))
        stance(rig, look)
    for obj in bpy.data.objects:
        if obj.type == "MESH" and obj.data.shape_keys is not None:
            for kb in obj.data.shape_keys.key_blocks[1:]:
                kb.value = 0.35 if kb.name == "happy" else 0.0
    tone = ("#E2412E", "#F3EFE7")
    ruler_x = xs[0] - 0.8
    for i in range(8):
        bpy.ops.mesh.primitive_cylinder_add(radius=0.025, depth=0.25 * 0.97, location=(ruler_x, 0.3, i * 0.25 + 0.125))
        bpy.context.active_object.name = f"ruler_{i}"
        bpy.context.active_object.data.materials.append(c.mat(f"ruler_{i % 2}", tone[i % 2], rough=0.6))
    target = V((0.0, 0, 1.05))
    dist = 9.0
    names = [[w for w in look.name.split(",")[0].split() if w not in ("Dr", "Inspector")][0]
             for _r, _w, look in rigs]                                                          # first names
    who = ", ".join(names[:-1]) + " and " + names[-1]
    rows = []
    for name, sil, yaw in (("front", False, 0.0), ("silhouette, front", True, 0.0), ("silhouette, profile", True,
                                                                                         math.pi / 2)):
        for rig, _who, _look in rigs:
            rig.rotation_euler = (0, 0, yaw)
        update()
        clear_cams()
        for o in [o for o in bpy.data.objects if o.type == "LIGHT"]:
            bpy.data.objects.remove(o)
        eevee(400 + 450 * n, 1000, samples=64)
        if sil:
            silhouette(True)
        else:
            silhouette(False)
            world_colour("#3A2A35", 0.5)
            inspection_lights(target, 1.0)
        cam = camera(target + V((0, -dist, 0.1)), target, vfov=2 * math.atan(1.25 / dist))
        label(f"{who}: {name}", cam, height=0.032)
        rows.append(render(TESTS / f"lineup_{'_'.join(others)}_{name.replace(', ', '_')}.png"))
    silhouette(False)
    out = DOCS / ("cast-lineup.png" if n > 2 else f"cast-lineup-chef-{others[0]}.png")
    print("SAVED", stack(rows, out))


def mode_station_faces(variant: str) -> None:
    """Neutral, happy, surprised and frustrated from the gameplay camera at the station: the distance the player
    sees most."""
    ch = chef_at_station(variant)
    eevee(1120, 688, samples=96)
    cam_loc, cam_target = STATION_SHOT
    tiles = []
    for state in ("neutral", "happy", "surprised", "frustrated"):
        set_expression(ch, {} if state == "neutral" else {state: 1.0})
        cam = camera(cam_loc, cam_target, vfov=STATION_VFOV)
        label(f"gameplay camera: {state}", cam, height=0.045)
        tiles.append(render(TESTS / f"station_face_{state}.png"))
        clear_cams()
    print("SAVED", grid(tiles, 2, pic(ch, "station-faces")))


def mode_mannequin(variant: str) -> None:
    """The body as separate spindles before any clothes, with a head-height ruler: front,
    three-quarter, side and back three-quarter, long lens."""
    ch = bc.build(variant, only="mannequin")
    h = ch.p.height
    head_ruler(ch, V((0.95, 0.15, 0.0)))
    eevee(820, 900, samples=48)
    world_colour("#7E7A8A", 0.45)
    target = V((0.08, 0, 0.5 * h))
    inspection_lights(target, h / 1.74)
    dist = h * 4.6
    vfov = 2 * math.atan(0.64 * h / dist)
    shots = []
    for name, ang in (("front", 0.0), ("three-quarter", -0.6), ("side", -math.pi / 2), ("back three-quarter", -2.5)):
        cam = camera(target + V((math.sin(ang) * dist, -math.cos(ang) * dist, 0.05 * h)), target, vfov=vfov)
        label(f"mannequin, {name}", cam, height=0.032)
        shots.append(render(TESTS / f"mannequin_{name.replace(' ', '_')}.png"))
        clear_cams()
    print("SAVED", stitch(shots, pic(ch, "mannequin")))


def mode_look(variant: str) -> None:
    """Quick look while building the face: a few keys, front three-quarter."""
    ch = bc.build(variant, only="head")
    eevee(520, 560, samples=32)
    world_colour("#3A2A35", 0.3)
    face_lights(ch)
    tiles = []
    for name in ("neutral", "happy", "surprised", "frustrated", "confident", "viseme_FV"):
        set_expression(ch, {} if name == "neutral" else {name: 1.0})
        cam = face_camera(ch, frame_h=1.0, centre_z=0.45)
        label(name, cam, height=0.055)
        tiles.append(render(TESTS / f"look_{name}.png"))
        clear_cams()
    print("SAVED", grid(tiles, 3, TESTS / "look.png"))


def mode_contact(variant: str) -> None:
    """The contact sheet of every shape: the test action played frame by frame."""
    ch = bc.build(variant, only="head")
    frames = bc.face_test_action(ch)
    eevee(300, 330, samples=24)
    world_colour("#3A2A35", 0.3)
    face_lights(ch)
    tiles = []
    for frame, text, _values in frames:
        bpy.context.scene.frame_set(frame)
        cam = face_camera(ch, yaw=-0.18, frame_h=0.74)
        label(f"{frame} {text}", cam, height=0.05)
        tiles.append(render(TESTS / "contact" / f"f{frame:03d}.png"))
        clear_cams()
    DOCS.mkdir(parents=True, exist_ok=True)
    print("SAVED", grid(tiles, 9, pic(ch, "face-contact-sheet")))


def mode_mouth(variant: str) -> None:
    """The real mouth beside the earlier decal, in close-up: shout (surprised), grin (happy), grimace
    (frustrated). Same head, same brows, lids and cheeks; only the mouth differs."""
    rows = []
    for mouth in ("decal", "real"):
        ch = bc.build(variant, only="head", mouth=mouth)
        eevee(640, 640, samples=64)
        world_colour("#3A2A35", 0.5)
        face_lights(ch)
        tiles = []
        for state, text in (("surprised", "shout (surprised)"), ("happy", "grin (happy)"),
                            ("frustrated", "grimace (frustrated)")):
            set_expression(ch, {state: 1.0})
            cam = face_camera(ch, yaw=-0.3, frame_h=0.58, centre_z=0.3)
            label(f"{mouth} mouth: {text}", cam, height=0.045)
            tiles.append(render(TESTS / f"mouth_{mouth}_{state}.png"))
            clear_cams()
        rows.append(stitch(tiles, TESTS / f"mouth_{mouth}.png"))
    print("SAVED", stack(rows, pic(ch, "mouth-decal-vs-real")))


def mode_speech(variant: str) -> None:
    """Each talk shape alone, then on top of happy and of frustrated: the plain sum of the keys, and with the
    corrective."""
    ch = bc.build(variant, only="head")
    eevee(330, 330, samples=32)
    world_colour("#3A2A35", 0.3)
    face_lights(ch)
    rows = []
    plan = [("alone", None, False)]
    for state in bc.fr.SPEECH_STATES:
        plan += [(f"{state}, sum only", state, False), (f"{state} + corrective", state, True)]
    for text, state, corrected in plan:
        tiles = []
        for vis in bc.fr.VISEMES:
            w = {vis: 1.0}
            if state:
                w[state] = 1.0
                name = f"corr_{state}_{vis.split('_')[1]}"
                w[name] = 1.0 if corrected else 0.0
            set_expression(ch, w)
            cam = face_camera(ch, yaw=-0.3, frame_h=0.46, centre_z=0.3)
            label(f"{vis.split('_')[1]}: {text}", cam, height=0.06)
            tiles.append(render(TESTS / "speech" / f"{vis}_{text.replace(' ', '_').replace(',', '')}.png"))
            clear_cams()
        rows.append(stitch(tiles, TESTS / f"speech_{text.replace(' ', '_').replace(',', '')}.png", gap=4))
    print("SAVED", stack(rows, pic(ch, "speech-shapes"), gap=4))


def mode_checks(variant: str) -> None:
    """The first tests after any change to a head: jaw open, jaw open with mouthClose,
    mouthClose alone, tongue out, the blink in close-up, the eyes turning about their own centres."""
    ch = bc.build(variant, only="head")
    eevee(420, 420, samples=40)
    world_colour("#3A2A35", 0.3)
    face_lights(ch)
    tiles = []
    for text, w, eyes, cam_args in (
            ("jawOpen", {"jawOpen": 1.0}, (0, 0), {"yaw": -0.35, "frame_h": 0.62, "centre_z": 0.28}),
            ("jawOpen + mouthClose", {"jawOpen": 1.0, "mouthClose": 1.0}, (0, 0),
             {"yaw": -0.35, "frame_h": 0.62, "centre_z": 0.28}),
            ("mouthClose alone", {"mouthClose": 1.0}, (0, 0), {"yaw": -0.35, "frame_h": 0.62, "centre_z": 0.28}),
            ("tongueOut", {"tongueOut": 1.0}, (0, 0), {"yaw": -0.5, "frame_h": 0.62, "centre_z": 0.28}),
            ("blink, close-up", {"eyeBlinkLeft": 1.0, "eyeBlinkRight": 1.0}, (0, 0),
             {"yaw": -0.2, "frame_h": 0.62, "centre_z": 0.47}),
            ("eyes to his left", {}, (0.45, 0), {"yaw": 0.0, "frame_h": 0.62, "centre_z": 0.47}),
            ("eyes to his right", {}, (-0.45, 0), {"yaw": 0.0, "frame_h": 0.62, "centre_z": 0.47}),
            ("eyes up", {}, (0, 0.35), {"yaw": 0.0, "frame_h": 0.62, "centre_z": 0.47})):
        set_expression(ch, w)
        turn_eyes(ch, *eyes)
        cam = face_camera(ch, **cam_args)
        label(text, cam, height=0.055)
        tiles.append(render(TESTS / "checks" / f"{text.replace(' ', '_').replace(',', '').replace('+', 'and')}.png"))
        clear_cams()
    turn_eyes(ch, 0, 0)
    print("SAVED", grid(tiles, 4, pic(ch, "face-checks")))


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="head")
    ap.add_argument("--variant", default="chef")
    args = ap.parse_args(argv)
    {"head": mode_head, "body": mode_body, "station": mode_station,
     "faces": mode_faces, "inspect": mode_inspect, "poses": mode_poses, "posed": mode_posed,
     "look": mode_look, "mannequin": mode_mannequin, "stationfaces": mode_station_faces, "lineup": mode_lineup, "contact": mode_contact, "mouth": mode_mouth, "speech": mode_speech,
     "checks": mode_checks}[args.mode](args.variant)


if __name__ == "__main__":
    main()
