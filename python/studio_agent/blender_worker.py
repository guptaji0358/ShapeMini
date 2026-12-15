"""Runs inside Blender in background mode (blender -b --factory-startup --python this_file -- job.json).

Not imported by the agent: it needs the bpy module that only Blender provides.
Reads a job JSON, applies it to the scene file, and writes a result JSON to job["result"].

Job keys:
  scene      path of the working .blend (opened if it exists, else a new empty scene)
  result     path of the result JSON to write
  ops        list of operations, executed in order:
               {"op": "add_primitive", "shape": cube|sphere|cylinder|cone|torus|plane,
                "name": str, "location": [x,y,z], "scale": [x,y,z], "color": [r,g,b]}
               {"op": "delete", "names": [str, ...]}           (destructive: agent must confirm first)
  render     optional PNG path for a framed preview of all mesh objects
  exports    optional {"glb": path, "obj": path, "blend": path}
Result keys: ok, error, objects (name, type, location, dimensions), render, exports.
"""

import json
import math
import os
import sys
import traceback

import bpy
from mathutils import Vector

PRIMITIVES = {
    "cube": lambda loc: bpy.ops.mesh.primitive_cube_add(size=1.0, location=loc),
    "sphere": lambda loc: bpy.ops.mesh.primitive_uv_sphere_add(radius=0.5, location=loc),
    "cylinder": lambda loc: bpy.ops.mesh.primitive_cylinder_add(radius=0.5, depth=1.0, location=loc),
    "cone": lambda loc: bpy.ops.mesh.primitive_cone_add(radius1=0.5, depth=1.0, location=loc),
    "torus": lambda loc: bpy.ops.mesh.primitive_torus_add(location=loc),
    "plane": lambda loc: bpy.ops.mesh.primitive_plane_add(size=1.0, location=loc),
}


def open_scene(path):
    if os.path.exists(path):
        bpy.ops.wm.open_mainfile(filepath=path)
    else:
        bpy.ops.wm.read_factory_settings(use_empty=True)


def add_primitive(op):
    shape = op["shape"]
    if shape not in PRIMITIVES:
        raise ValueError(f"unknown shape: {shape}")
    PRIMITIVES[shape](tuple(op.get("location", [0, 0, 0])))
    obj = bpy.context.active_object
    obj.name = op["name"]
    obj.scale = tuple(op.get("scale", [1, 1, 1]))
    color = op.get("color")
    if color:
        mat = bpy.data.materials.new(name=op["name"] + "_mat")
        mat.diffuse_color = (*color, 1.0)  # viewport/Workbench colour
        mat.use_nodes = True
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        if bsdf is not None:
            bsdf.inputs["Base Color"].default_value = (*color, 1.0)
        obj.data.materials.append(mat)
    return obj.name


def delete_objects(names):
    removed = []
    for name in names:
        obj = bpy.data.objects.get(name)
        if obj is not None:
            bpy.data.objects.remove(obj, do_unlink=True)
            removed.append(name)
    return removed


def mesh_objects():
    return [o for o in bpy.context.scene.objects if o.type == "MESH"]


def summarize():
    out = []
    for o in bpy.context.scene.objects:
        out.append({
            "name": o.name,
            "type": o.type,
            "location": [round(v, 4) for v in o.location],
            "dimensions": [round(v, 4) for v in o.dimensions],
        })
    return out


def render_preview(path):
    scene = bpy.context.scene
    meshes = mesh_objects()
    if not meshes:
        raise ValueError("nothing to render: scene has no mesh objects")
    corners = [o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box]
    lo = Vector((min(c.x for c in corners), min(c.y for c in corners), min(c.z for c in corners)))
    hi = Vector((max(c.x for c in corners), max(c.y for c in corners), max(c.z for c in corners)))
    center = (lo + hi) / 2
    radius = max((hi - lo).length / 2, 0.5)

    cam_data = bpy.data.cameras.new("AI3D_PreviewCam")
    cam = bpy.data.objects.new("AI3D_PreviewCam", cam_data)
    # Distance so the bounding sphere fits the lens field of view, with a 30% margin.
    distance = radius / math.sin(cam_data.angle / 2) * 1.3
    cam_pos = center + Vector((1.0, -1.0, 0.7)).normalized() * distance
    cam.location = cam_pos
    cam.rotation_euler = (center - cam_pos).to_track_quat("-Z", "Y").to_euler()
    light_data = bpy.data.lights.new("AI3D_PreviewSun", "SUN")
    light_data.energy = 3.0
    light = bpy.data.objects.new("AI3D_PreviewSun", light_data)
    light.rotation_euler = (0.8, 0.0, 0.6)
    scene.collection.objects.link(cam)
    scene.collection.objects.link(light)

    previous_camera = scene.camera
    previous_engine = scene.render.engine
    scene.camera = cam
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.display.shading.color_type = "MATERIAL"
    scene.render.resolution_x = 960
    scene.render.resolution_y = 600
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = path
    try:
        bpy.ops.render.render(write_still=True)
    finally:
        scene.camera = previous_camera
        scene.render.engine = previous_engine
        bpy.data.objects.remove(cam, do_unlink=True)
        bpy.data.objects.remove(light, do_unlink=True)
        bpy.data.cameras.remove(cam_data)
        bpy.data.lights.remove(light_data)
    return path


def export_scene_json(path):
    """Write the mesh objects as world-space triangles for the app's live 3D view.

    Coordinates are converted from Blender (Z up) to Qt Quick 3D (Y up): (x, y, z) -> (x, z, -y).
    Each mesh has a flat list of positions (9 floats per triangle) and a "#rrggbb" colour.
    """
    depsgraph = bpy.context.evaluated_depsgraph_get()
    meshes = []
    for obj in mesh_objects():
        evaluated = obj.evaluated_get(depsgraph)
        mesh = evaluated.to_mesh()
        try:
            mesh.calc_loop_triangles()
            world = obj.matrix_world
            verts = [world @ v.co for v in mesh.vertices]
            positions = []
            for tri in mesh.loop_triangles:
                for idx in tri.vertices:
                    v = verts[idx]
                    positions.extend([round(v.x, 5), round(v.z, 5), round(-v.y, 5)])
            color = (0.8, 0.8, 0.8)
            if obj.material_slots and obj.material_slots[0].material is not None:
                color = tuple(obj.material_slots[0].material.diffuse_color[:3])
            hex_color = "#%02x%02x%02x" % tuple(max(0, min(255, round(c * 255))) for c in color)
            meshes.append({"name": obj.name, "color": hex_color, "positions": positions})
        finally:
            evaluated.to_mesh_clear()
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"meshes": meshes}, fh)
    return path


def export_files(exports):
    done = {}
    if "glb" in exports:
        bpy.ops.export_scene.gltf(filepath=exports["glb"], export_format="GLB", use_selection=False)
        done["glb"] = exports["glb"]
    if "obj" in exports:
        bpy.ops.wm.obj_export(filepath=exports["obj"], export_selected_objects=False)
        done["obj"] = exports["obj"]
    if "blend" in exports:
        bpy.ops.wm.save_as_mainfile(filepath=exports["blend"], copy=True)
        done["blend"] = exports["blend"]
    return done


def run(job):
    result = {"ok": True, "error": None, "objects": [], "render": None, "exports": {}, "removed": [], "created": []}
    open_scene(job["scene"])
    for op in job.get("ops", []):
        kind = op.get("op")
        if kind == "add_primitive":
            result["created"].append(add_primitive(op))
        elif kind == "delete":
            result["removed"].extend(delete_objects(op.get("names", [])))
        else:
            raise ValueError(f"unknown op: {kind!r}")
    if job.get("render"):
        result["render"] = render_preview(job["render"])
    # Save the working scene before exporting so exports match it.
    bpy.ops.wm.save_as_mainfile(filepath=job["scene"])
    # Live 3D view data, written beside the working scene on every run.
    result["scene_json"] = export_scene_json(os.path.join(os.path.dirname(job["scene"]), "scene.json"))
    if job.get("exports"):
        result["exports"] = export_files(job["exports"])
    result["objects"] = summarize()
    return result


def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    with open(argv[0], encoding="utf-8") as fh:
        job = json.load(fh)
    try:
        result = run(job)
    except Exception as exc:  # report every failure in the result file, never silently
        result = {"ok": False, "error": f"{type(exc).__name__}: {exc}",
                  "trace": traceback.format_exc(), "objects": [], "render": None, "exports": {}}
    with open(job["result"], "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=1)


main()
