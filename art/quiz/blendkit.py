"""Small Blender helpers shared by the Quiz Showdown character scripts: meshes from numpy, decimation without
operators, colour attributes, vertex-colour materials, a preview stage and renders."""

from __future__ import annotations

import json
import math
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector


def srgb_to_linear(rgb):
    return tuple(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb)


def make_mesh(name: str, verts, faces, offset=(0.0, 0.0, 0.0), link: bool = True):
    mesh = bpy.data.meshes.new(name)
    verts = np.asarray(verts, dtype=np.float64) + np.asarray(offset)
    mesh.from_pydata(verts.tolist(), [], [list(map(int, f)) for f in faces])
    mesh.validate(clean_customdata=False)
    mesh.update()
    for poly in mesh.polygons:
        poly.use_smooth = True
    obj = bpy.data.objects.new(name, mesh)
    if link:
        bpy.context.scene.collection.objects.link(obj)
    return obj


def mesh_coords(obj) -> np.ndarray:
    co = np.empty(len(obj.data.vertices) * 3)
    obj.data.vertices.foreach_get("co", co)
    return co.reshape(-1, 3)


def set_coords(obj, co) -> None:
    obj.data.vertices.foreach_set("co", np.asarray(co, dtype=np.float32).ravel())
    obj.data.update()


def decimate(obj, faces: int, symmetric: bool = True, protect: str | None = None) -> None:
    """Collapse-decimate to about `faces` triangles, keeping the result mirror-symmetric in x. protect: a vertex
    group whose vertices are (nearly) left alone, so a small detailed piece keeps its clean edges."""
    tris = sum(len(p.vertices) - 2 for p in obj.data.polygons)
    if tris <= faces:
        return
    mod = obj.modifiers.new("decimate", "DECIMATE")
    mod.decimate_type = "COLLAPSE"
    mod.ratio = faces / tris
    mod.use_symmetry = symmetric
    mod.symmetry_axis = "X"
    if protect:  # Blender penalises collapsing vertices of weight 0; inverted, the group's own vertices get 0
        mod.vertex_group = protect
        mod.invert_vertex_group = True
        mod.vertex_group_factor = 10.0
    dg = bpy.context.evaluated_depsgraph_get()
    new = bpy.data.meshes.new_from_object(obj.evaluated_get(dg))
    obj.modifiers.remove(mod)
    old = obj.data
    obj.data = new
    bpy.data.meshes.remove(old)
    for poly in obj.data.polygons:
        poly.use_smooth = True


def point_colours(obj, rgb: np.ndarray, name: str = "Col") -> None:
    """Per-vertex sRGB colours (each row r, g, b in 0..1)."""
    attr = obj.data.color_attributes.get(name) or obj.data.color_attributes.new(name, "BYTE_COLOR", "POINT")
    rgba = np.concatenate([np.clip(rgb, 0, 1), np.ones((len(rgb), 1))], axis=1)
    attr.data.foreach_set("color_srgb", rgba.astype(np.float32).ravel())
    obj.data.color_attributes.active_color = attr
    obj.data.color_attributes.render_color_index = obj.data.color_attributes.find(name)


def face_colours(obj, rgb_per_face, name: str = "Col") -> None:
    attr = obj.data.color_attributes.get(name) or obj.data.color_attributes.new(name, "BYTE_COLOR", "CORNER")
    out = []
    for poly, c in zip(obj.data.polygons, rgb_per_face):
        out.extend([(*c, 1.0)] * poly.loop_total)
    attr.data.foreach_set("color_srgb", np.array(out, dtype=np.float32).ravel())
    obj.data.color_attributes.active_color = attr
    obj.data.color_attributes.render_color_index = obj.data.color_attributes.find(name)


def vc_material(name: str, roughness: float = 0.5, coat: float = 0.0, specular: float = 0.5):
    """Principled BSDF whose base colour is the 'Col' attribute: exported to glTF as COLOR_0 times white."""
    material = bpy.data.materials.get(name)
    if material:
        return material
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    nodes, links = material.node_tree.nodes, material.node_tree.links
    bsdf = nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Coat Weight"].default_value = coat
    bsdf.inputs["Specular IOR Level"].default_value = specular
    vc = nodes.new("ShaderNodeVertexColor")
    vc.layer_name = "Col"
    links.new(vc.outputs["Color"], bsdf.inputs["Base Color"])
    return material


def assign(obj, material) -> None:
    obj.data.materials.clear()
    obj.data.materials.append(material)


LIGHT_RIG = Path(__file__).resolve().parents[2] / "web" / "app" / "quiz" / "lightRig.json"


def _hex(code: str) -> tuple[float, float, float]:
    return tuple(int(code[i:i + 2], 16) / 255.0 for i in (1, 3, 5))


def stage(head=(0.0, -0.046, 1.45)) -> None:
    """The engine's character lights (web/app/quiz/lightRig.json) rebuilt in Blender, so review renders show the
    skin as the game does: the hemispheric ambient as a sky/ground world seen only by the surfaces (both give
    albedo x colour x intensity), the directional lights as suns of the same strength (both give albedo x E / pi in
    their PBR shading), the magenta spot at 4 pi times (Blender's radiant power against Babylon's intensity with
    1/d^2 falloff), no shadows (the engine has none); Standard view transform, the engine's background colour."""
    scene = bpy.context.scene
    if scene.camera:
        return
    rig = json.loads(LIGHT_RIG.read_text("utf-8"))
    engines = {e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items}
    scene.render.engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in engines else "BLENDER_EEVEE"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"

    def frame(v):  # [forward, the character's right, up] -> Blender: the character faces -y, its right is -x
        return Vector((-v[1], -v[0], v[2]))

    world = bpy.data.worlds.new("engine_lights")
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    coords = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(coords.outputs["Generated"], sep.inputs[0])
    ramp = nt.nodes.new("ShaderNodeMapRange")  # z of the direction, -1..1 -> 0..1 (ground to sky)
    ramp.inputs["From Min"].default_value, ramp.inputs["From Max"].default_value = -1.0, 1.0
    nt.links.new(sep.outputs["Z"], ramp.inputs["Value"])
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    nt.links.new(ramp.outputs["Result"], mix.inputs["Factor"])
    amb = rig["ambient"]
    mix.inputs[6].default_value = (*_hex(amb["ground"]), 1.0)
    mix.inputs[7].default_value = (*_hex(amb["sky"]), 1.0)
    lit = nt.nodes.new("ShaderNodeBackground")
    nt.links.new(mix.outputs[2], lit.inputs["Color"])
    lit.inputs["Strength"].default_value = amb["intensity"]
    seen = nt.nodes.new("ShaderNodeBackground")
    seen.inputs["Color"].default_value = (*(srgb_to_linear(np.array(_hex(rig["background"])))), 1.0)
    path = nt.nodes.new("ShaderNodeLightPath")
    pick = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(path.outputs["Is Camera Ray"], pick.inputs[0])
    nt.links.new(lit.outputs[0], pick.inputs[1])
    nt.links.new(seen.outputs[0], pick.inputs[2])
    nt.links.new(pick.outputs[0], out.inputs["Surface"])
    scene.world = world

    def place(obj, direction):
        obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
        scene.collection.objects.link(obj)

    for d in rig["directional"]:
        light = bpy.data.lights.new(d["name"], "SUN")
        light.energy = d["intensity"]
        light.color = _hex(d["colour"])
        light.angle = math.radians(1.0)
        light.use_shadow = False
        light.specular_factor = 1.0 if d["specular"] else 0.0
        obj = bpy.data.objects.new(d["name"], light)
        place(obj, -frame(d["from"]).normalized())
    sp = rig["spot"]
    light = bpy.data.lights.new(sp["name"], "SPOT")
    light.energy = 4 * math.pi * sp["intensity"]
    light.color = _hex(sp["colour"])
    light.spot_size = math.radians(sp["angle"])
    light.spot_blend = 0.6
    light.shadow_soft_size = 0.0
    light.use_shadow = False
    obj = bpy.data.objects.new(sp["name"], light)
    obj.location = Vector(head) + frame(sp["at"])
    place(obj, frame(sp["towards"]).normalized())
    cam = bpy.data.objects.new("camera", bpy.data.cameras.new("camera"))
    scene.collection.objects.link(cam)
    scene.camera = cam


def render(path: Path, location, target, lens: float, size=(640, 900)) -> None:
    scene = bpy.context.scene
    stage()
    cam = scene.camera
    scene.render.resolution_x, scene.render.resolution_y = size
    cam.location = location
    cam.rotation_euler = (Vector(target) - Vector(location)).to_track_quat("-Z", "Y").to_euler()
    cam.data.lens = lens
    cam.data.clip_start = 0.01
    path.parent.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
