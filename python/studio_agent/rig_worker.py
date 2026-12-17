"""Runs inside Blender (blender -b --factory-startup --python this_file -- job.json): skeleton + skin weights.

Separate from blender_worker.py. Started by rigging.py; not importable outside Blender.

Job keys:
  source    .blend, .glb or .gltf to rig (never saved over)
  output    new .blend to write
  result    path of the result JSON
  template  "auto" | "humanoid" | "chain"
  bones     bone count for the chain template
  render    optional PNG of the result with one bone bent
Result keys: ok, error, output, template, armature, bones, meshes, vertices, weighting,
pose (bone, degrees, moved, max_displacement, size) measured on the reopened output file, render.
"""

import json
import math
import os
import sys
import traceback

import bmesh
import bpy
import numpy as np
from mathutils import Vector
from mathutils.kdtree import KDTree

sys.path.append(os.path.dirname(os.path.abspath(__file__)))
import rig_geometry  # noqa: E402

RIG_NAME = "AI3D_Rig"
RIG_PROPERTY = "ai3d_rig"
PROXY_FACES = 40_000
TEST_DEGREES = 35.0


def load(source):
    if source.lower().endswith((".glb", ".gltf")):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=source)
    else:
        bpy.ops.wm.open_mainfile(filepath=source, load_ui=False, use_scripts=False)


def target_meshes():
    objects = bpy.context.scene.objects
    if any(o.type == "ARMATURE" for o in objects):
        raise ValueError("the model already has a skeleton")
    meshes = [o for o in objects if o.type == "MESH" and len(o.data.vertices) and o.visible_get()]
    if not meshes:
        raise ValueError("there is no mesh to rig")
    for obj in meshes:
        if obj.library is not None or obj.data.library is not None:
            raise ValueError(f"{obj.name} is linked from another file and cannot be skinned")
        if obj.data.users > 1:  # skin weights live on the mesh, so linked duplicates need their own
            obj.data = obj.data.copy()
    return meshes


def world_points(obj, mesh=None):
    mesh = mesh or obj.data
    co = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
    mesh.vertices.foreach_get("co", co)
    matrix = np.array(obj.matrix_world, dtype=np.float64)
    return co.reshape(-1, 3).astype(np.float64) @ matrix[:3, :3].T + matrix[:3, 3]


def make_armature(name, bones):
    data = bpy.data.armatures.new(name)
    rig = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    for bone_name, parent, head, tail in bones:
        bone = data.edit_bones.new(bone_name)
        bone.head, bone.tail = head, tail
        if parent:
            bone.parent = data.edit_bones[parent]
            bone.use_connect = (bone.parent.tail - bone.head).length < 1e-6
    bpy.ops.object.mode_set(mode="OBJECT")
    return rig


def heat_weights(meshes, bones, points, center, scale):
    """Blender's bone-heat weights, solved on a welded, decimated, unit-sized proxy of the model.

    Generated meshes are heavy and split along UV seams, both of which break bone heat on the
    original. Returns (N, B) weights for `points`, or None when the solver does not cover the mesh.
    """
    bm = bmesh.new()
    for obj in meshes:
        first = len(bm.verts)
        bm.from_mesh(obj.data)
        bm.verts.ensure_lookup_table()
        matrix = obj.matrix_world
        for vert in bm.verts[first:]:
            vert.co = ((matrix @ vert.co) - center) * scale
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    data = bpy.data.meshes.new("AI3D_RigProxy")
    bm.to_mesh(data)
    bm.free()
    proxy = bpy.data.objects.new("AI3D_RigProxy", data)
    bpy.context.scene.collection.objects.link(proxy)
    temp = None
    try:
        if len(data.polygons) > PROXY_FACES:
            modifier = proxy.modifiers.new("decimate", "DECIMATE")
            modifier.ratio = PROXY_FACES / len(data.polygons)
            depsgraph = bpy.context.evaluated_depsgraph_get()
            small = bpy.data.meshes.new_from_object(proxy.evaluated_get(depsgraph))
            proxy.modifiers.clear()
            proxy.data = small
            bpy.data.meshes.remove(data)
            data = small
        if not data.polygons:
            return None
        local = [(n, p, tuple((Vector(h) - center) * scale), tuple((Vector(t) - center) * scale))
                 for n, p, h, t in bones]
        temp = make_armature("AI3D_RigTemp", local)
        bpy.ops.object.select_all(action="DESELECT")
        proxy.select_set(True)
        temp.select_set(True)
        bpy.context.view_layer.objects.active = temp
        bpy.ops.object.parent_set(type="ARMATURE_AUTO")
        column = {b[0]: i for i, b in enumerate(bones)}
        groups = {g.index: column[g.name] for g in proxy.vertex_groups if g.name in column}
        solved = np.zeros((len(data.vertices), len(bones)), dtype=np.float32)
        for vert in data.vertices:
            for g in vert.groups:
                if g.group in groups:
                    solved[vert.index, groups[g.group]] = g.weight
        valid = np.flatnonzero(solved.sum(1) > 1e-4)
        if len(valid) < 0.95 * len(data.vertices):
            return None
        tree = KDTree(len(valid))
        for i in valid:
            tree.insert(data.vertices[int(i)].co, int(i))
        tree.balance()
        c = np.array(center)
        nearest = np.fromiter((tree.find(p)[1] for p in (points - c) * scale), dtype=np.int64, count=len(points))
        weights = solved[nearest]
        if weights.shape[1] > 4:  # glTF skins carry four influences per vertex
            drop = np.argsort(weights, axis=1)[:, :-4]
            np.put_along_axis(weights, drop, 0, axis=1)
        return weights / weights.sum(1, keepdims=True)
    except RuntimeError:
        return None
    finally:
        temp_data = temp.data if temp else None
        bpy.data.objects.remove(proxy, do_unlink=True)
        bpy.data.meshes.remove(data)
        if temp:
            bpy.data.objects.remove(temp, do_unlink=True)
            bpy.data.armatures.remove(temp_data)


def bind(obj, rig, bones, weights):
    obj.vertex_groups.clear()
    quantised = np.round(weights * 255).astype(np.int16)
    for column, bone in enumerate(bones):
        group = obj.vertex_groups.new(name=bone[0])
        values = quantised[:, column]
        for value in np.unique(values[values > 0]):
            group.add(np.flatnonzero(values == value).tolist(), float(value) / 255, "REPLACE")
    world = obj.matrix_world.copy()
    obj.parent = rig
    obj.parent_type = "OBJECT"
    obj.matrix_parent_inverse = rig.matrix_world.inverted()
    obj.matrix_world = world
    obj.modifiers.new("AI3D_Armature", "ARMATURE").object = rig


def evaluated_points(meshes):
    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    out = []
    for obj in meshes:
        evaluated = obj.evaluated_get(depsgraph)
        mesh = evaluated.to_mesh()
        out.append(world_points(evaluated, mesh))
        evaluated.to_mesh_clear()
    return np.concatenate(out)


def pose_test(template):
    """Bend one bone of the open file and measure how the evaluated mesh follows it."""
    rig = bpy.data.objects[RIG_NAME]
    meshes = [o for o in bpy.context.scene.objects
              if o.type == "MESH" and any(m.type == "ARMATURE" and m.object == rig for m in o.modifiers)]
    names = [b.name for b in rig.data.bones]
    bone = "upper_arm.L" if template == "humanoid" else names[len(names) // 2]
    rest = evaluated_points(meshes)
    pose = rig.pose.bones[bone]
    pose.rotation_mode = "XYZ"
    axis = 2 if template == "humanoid" else 0
    pose.rotation_euler[axis] = math.radians(TEST_DEGREES)
    moved = np.linalg.norm(evaluated_points(meshes) - rest, axis=1)
    size = float((rest.max(0) - rest.min(0)).max())
    return {"bone": bone, "degrees": TEST_DEGREES, "size": round(size, 5),
            "moved": round(float(np.mean(moved > 1e-3 * size)), 4),
            "max_displacement": round(float(moved.max()), 5)}


def render(path):
    """Workbench render of the currently posed scene. Nothing is saved afterwards."""
    scene = bpy.context.scene
    points = evaluated_points([o for o in scene.objects if o.type == "MESH" and o.visible_get()])
    lo, hi = Vector(points.min(0)), Vector(points.max(0))
    center = (lo + hi) / 2
    cam = bpy.data.objects.new("AI3D_RigCam", bpy.data.cameras.new("AI3D_RigCam"))
    distance = max((hi - lo).length / 2, 0.01) / math.sin(cam.data.angle / 2) * 1.3
    cam.location = center + Vector((0.6, -1.0, 0.4)).normalized() * distance
    cam.rotation_euler = (center - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.clip_start, cam.data.clip_end = distance / 1000, distance * 10
    scene.collection.objects.link(cam)
    scene.camera = cam
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.display.shading.color_type = "MATERIAL"
    scene.render.resolution_x, scene.render.resolution_y = 960, 600
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    return path


def run(job):
    output = job["output"]
    if os.path.exists(output):
        raise ValueError(f"output already exists: {output}")
    load(job["source"])
    meshes = target_meshes()
    per_object = [world_points(o) for o in meshes]
    points = np.concatenate(per_object)
    lo, hi = points.min(0), points.max(0)
    extent = float((hi - lo).max())
    if extent <= 0:
        raise ValueError("the mesh has no size")

    template = job.get("template", "auto")
    if template == "auto":
        template = rig_geometry.choose_template(points)
    if template == "humanoid":
        bones = rig_geometry.humanoid_bones(points)
    elif template == "chain":
        bones = rig_geometry.chain_bones(points, int(job.get("bones", 4)))
    else:
        raise ValueError(f"unknown template: {template}")

    weights = heat_weights(meshes, bones, points, Vector((lo + hi) / 2), 2.0 / extent)
    weighting = "bone heat"
    if weights is None:
        weights = rig_geometry.distance_weights(points, bones)
        weighting = "distance to bone"

    rig = make_armature(RIG_NAME, bones)
    rig.show_in_front = True
    rig[RIG_PROPERTY] = json.dumps({"version": 1, "template": template, "bones": [b[0] for b in bones]})
    bpy.context.view_layer.update()
    start = 0
    for obj, own in zip(meshes, per_object):
        bind(obj, rig, bones, weights[start:start + len(own)])
        start += len(own)

    try:
        bpy.ops.file.pack_all()  # textures imported from a GLB must travel with the .blend
    except RuntimeError:  # an image whose file is already missing; it was missing before rigging too
        traceback.print_exc()
    bpy.ops.wm.save_as_mainfile(filepath=output, copy=True, compress=True)
    bpy.ops.wm.open_mainfile(filepath=output, load_ui=False, use_scripts=False)  # test what was written
    pose = pose_test(template)
    if pose["moved"] <= 0 or pose["max_displacement"] < 0.005 * pose["size"]:
        os.remove(output)
        raise ValueError(f"posing {pose['bone']} did not deform the mesh, so no file was kept")
    result = {"ok": True, "error": None, "output": output, "template": template, "armature": RIG_NAME,
              "bones": [b[0] for b in bones], "meshes": len(meshes), "vertices": int(len(points)),
              "weighting": weighting, "pose": pose, "render": None}
    if job.get("render"):
        try:
            result["render"] = render(job["render"])
        except Exception:  # the preview is optional; the rig is already verified
            traceback.print_exc()
    return result


def main():
    with open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8") as fh:
        job = json.load(fh)
    try:
        result = run(job)
    except Exception as exc:
        result = {"ok": False, "error": f"{type(exc).__name__}: {exc}", "trace": traceback.format_exc()}
    with open(job["result"], "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=1)


main()
