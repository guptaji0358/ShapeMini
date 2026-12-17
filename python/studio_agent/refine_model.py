"""Runs inside headless Blender: apply text instructions to a freshly generated model.

Usage: blender -b --factory-startup --python refine_model.py -- <job.json>
Started by image_instructions.apply(), which also describes the job. Opens job["source"], applies
colour, polygon reduction, rotation and height in that order, writes every file in job["outputs"]
(format -> path) and a result JSON with the polygon counts and the final size in metres.
"""

import json
import math
import sys
import traceback

import bpy
from mathutils import Matrix, Vector


def meshes():
    return [o for o in bpy.context.scene.objects if o.type == "MESH"]


def polygon_count():
    return sum(len(o.data.polygons) for o in meshes())


def bounds():
    bpy.context.view_layer.update()
    corners = [o.matrix_world @ Vector(c) for o in meshes() for c in o.bound_box]
    lo = Vector([min(c[i] for c in corners) for i in range(3)])
    hi = Vector([max(c[i] for c in corners) for i in range(3)])
    return lo, hi


def paint(color):
    material = bpy.data.materials.new("AI3D_Color")
    material.diffuse_color = (*color, 1.0)
    material.use_nodes = True
    material.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (*color, 1.0)
    for obj in meshes():
        obj.data.materials.clear()
        obj.data.materials.append(material)


def decimate(ratio):
    for mesh in {o.data for o in meshes()}:
        if not mesh.polygons:
            continue
        temp = bpy.data.objects.new("AI3D_Decimate", mesh)
        bpy.context.scene.collection.objects.link(temp)
        modifier = temp.modifiers.new("AI3D_Decimate", "DECIMATE")
        modifier.ratio = ratio
        depsgraph = bpy.context.evaluated_depsgraph_get()
        depsgraph.update()
        reduced = bpy.data.meshes.new_from_object(temp.evaluated_get(depsgraph),
                                                  preserve_all_data_layers=True, depsgraph=depsgraph)
        bpy.data.objects.remove(temp, do_unlink=True)
        name = mesh.name
        mesh.user_remap(reduced)
        bpy.data.meshes.remove(mesh)
        reduced.name = name


def transform(matrix):
    bpy.context.view_layer.update()
    for obj in [o for o in bpy.context.scene.objects if o.parent is None]:
        obj.matrix_world = matrix @ obj.matrix_world


def run(job):
    bpy.ops.wm.open_mainfile(filepath=job["source"], load_ui=False, use_scripts=False)
    if not meshes():
        raise ValueError("the generated model has no mesh objects")
    before = polygon_count()
    if job["color"]:
        paint(job["color"])
    target = job["polygons"]
    if target is not None:
        if target >= before:
            raise ValueError(f"the model has {before:,} polygons, which is already at or below {target:,}")
        decimate(target / before)
    elif job["ratio"] is not None:
        decimate(job["ratio"])
    if job["rotate"] is not None:
        lo, hi = bounds()
        pivot = Matrix.Translation((lo + hi) / 2)
        turn = Matrix.Rotation(math.radians(job["rotate"]), 4, job["axis"].upper())
        transform(pivot @ turn @ pivot.inverted())
    if job["height"] is not None:
        lo, hi = bounds()
        if hi.z - lo.z <= 0:
            raise ValueError("the generated model has no height to scale")
        base = Matrix.Translation(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, lo.z))
        transform(base @ Matrix.Scale(job["height"] / (hi.z - lo.z), 4) @ base.inverted())

    lo, hi = bounds()
    out = job["outputs"]
    bpy.ops.wm.save_as_mainfile(filepath=out["blend"], copy=True)
    bpy.ops.export_scene.gltf(filepath=out["glb"], export_format="GLB", use_selection=False)
    if "obj" in out:
        bpy.ops.wm.obj_export(filepath=out["obj"], export_selected_objects=False)
    if "fbx" in out:
        bpy.ops.export_scene.fbx(filepath=out["fbx"], use_selection=False)
    if "stl" in out:
        bpy.ops.wm.stl_export(filepath=out["stl"], export_selected_objects=False)
    if "usdz" in out:
        bpy.ops.wm.usd_export(filepath=out["usdz"], selected_objects_only=False)
    return {"ok": True, "before": before, "after": polygon_count(), "dimensions": list(hi - lo)}


def main():
    with open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8") as fh:
        job = json.load(fh)
    try:
        result = run(job)
    except Exception as exc:  # report every failure in the result file, never silently
        result = {"ok": False, "error": f"{type(exc).__name__}: {exc}", "trace": traceback.format_exc()}
    with open(job["result"], "w", encoding="utf-8") as fh:
        json.dump(result, fh)


main()
