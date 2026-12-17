"""Runs inside Blender in background mode (blender -b --factory-startup --python this_file -- job.json).

Not imported by the agent: it needs the bpy module that only Blender provides.
Reads a job JSON, applies it to the scene file, and writes a result JSON to job["result"].

Job keys:
  scene      path of the working .blend (opened if it exists, else a new empty scene)
  result     path of the result JSON to write
  ops        list of operations, executed in order:
               {"op": "add_primitive", "shape": cube|sphere|cylinder|cone|torus|plane,
                "name": str, "location": [x,y,z], "scale": [x,y,z], "color": [r,g,b],
                "rotation": optional [x,y,z] in degrees}
               {"op": "delete", "names": [str, ...]}           (destructive: agent must confirm first)
               {"op": "import_glb", "path": str}               (adds the GLB's objects to the scene)
  render     optional PNG path for a framed preview of all mesh objects
  exports    optional {"glb": path, "obj": path, "fbx": path, "stl": path, "usdz": path, "blend": path}
  reduce     optional {"source": path, "output": path, "polygons": int | "ratio": float}: decimate the
             source .blend into a new output .blend instead of running ops; source and scene are not saved
Result keys: ok, error, objects (name, type, location, dimensions), render, exports
(reduce jobs add: output, before, after, skipped).
"""

import base64
import json
import math
import os
import sys
import tempfile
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
    if op.get("rotation"):  # Euler XYZ in degrees
        obj.rotation_euler = tuple(math.radians(v) for v in op["rotation"])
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


def import_glb(path):
    before = {o.name for o in bpy.data.objects}
    bpy.ops.import_scene.gltf(filepath=path)
    created = [o for o in bpy.data.objects if o.name not in before]
    if not any(o.type == "MESH" for o in created):
        raise ValueError("the GLB has no mesh objects")
    return [o.name for o in created]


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


def base_color_image(material):
    """The image wired into the material's Principled Base Color, or None."""
    if material is None or material.node_tree is None:
        return None
    for node in material.node_tree.nodes:
        if node.type != "BSDF_PRINCIPLED":
            continue
        for link in node.inputs["Base Color"].links:
            source = link.from_node
            if source.type == "TEX_IMAGE" and source.image is not None:
                return source.image
    return None


def encode_image(image):
    """The image as base64 PNG or JPEG bytes, or None if Blender cannot provide them."""
    if image.packed_file is not None and not image.is_dirty:
        data = bytes(image.packed_file.data)
        if data.startswith((b"\x89PNG", b"\xff\xd8\xff")):
            return base64.b64encode(data).decode("ascii")
    copy = image.copy()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "texture.png")
            copy.file_format = "PNG"
            copy.save(filepath=target)
            with open(target, "rb") as fh:
                return base64.b64encode(fh.read()).decode("ascii")
    except RuntimeError:  # missing source file or no pixel data: show the base colour instead
        return None
    finally:
        bpy.data.images.remove(copy)


def animation_module():
    """animation_worker.py from this folder, loaded by path (the folder is not on Blender's sys.path)."""
    module = sys.modules.get("ai3d_animation_worker")
    if module is None:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "ai3d_animation_worker", os.path.join(os.path.dirname(os.path.abspath(__file__)), "animation_worker.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        sys.modules["ai3d_animation_worker"] = module
    return module


def export_scene_json(path, animate_frames=True):
    """Write the mesh objects as world-space triangles for the app's live 3D view.

    Coordinates are converted from Blender (Z up) to Qt Quick 3D (Y up): (x, y, z) -> (x, z, -y).
    Each mesh has a flat list of positions (9 floats per triangle) and a "#rrggbb" colour.
    Faces whose material has an image on its Base Color, on a mesh with UVs, become their own entry
    with "uvs" (6 floats per triangle, origin bottom-left) and "texture", an index into the
    document's "textures" list of base64 PNG/JPEG images. The file stays self-contained, so a copy
    of it (session recordings) still shows the texture.
    """
    depsgraph = bpy.context.evaluated_depsgraph_get()
    meshes = []
    textures = []
    texture_index = {}  # image name -> index in textures, or None if it could not be encoded
    for obj in mesh_objects():
        evaluated = obj.evaluated_get(depsgraph)
        mesh = evaluated.to_mesh()
        try:
            mesh.calc_loop_triangles()
            world = obj.matrix_world
            verts = [world @ v.co for v in mesh.vertices]
            slots = obj.material_slots
            uv_layer = next((layer for layer in mesh.uv_layers if layer.active_render), mesh.uv_layers.active)
            slot_texture = {}
            if uv_layer is not None:
                for i, slot in enumerate(slots):
                    image = base_color_image(slot.material)
                    if image is None:
                        continue
                    if image.name not in texture_index:
                        encoded = encode_image(image)
                        texture_index[image.name] = None if encoded is None else len(textures)
                        if encoded is not None:
                            textures.append(encoded)
                    if texture_index[image.name] is not None:
                        slot_texture[i] = texture_index[image.name]
            # Key None collects every untextured face; textured faces are grouped by material slot.
            groups = {}
            for tri in mesh.loop_triangles:
                key = tri.material_index if tri.material_index in slot_texture else None
                positions, uvs = groups.setdefault(key, ([], []))
                for idx in tri.vertices:
                    v = verts[idx]
                    positions.extend([round(v.x, 5), round(v.z, 5), round(-v.y, 5)])
                if key is not None:
                    for loop in tri.loops:
                        u, w = uv_layer.uv[loop].vector
                        uvs.extend([round(u, 5), round(w, 5)])
            if not groups:
                groups[None] = ([], [])
            color = (0.8, 0.8, 0.8)
            if slots and slots[0].material is not None:
                color = tuple(slots[0].material.diffuse_color[:3])
            hex_color = "#%02x%02x%02x" % tuple(max(0, min(255, round(c * 255))) for c in color)
            for key, (positions, uvs) in groups.items():
                entry = {"name": obj.name, "color": hex_color, "positions": positions}
                if key is not None:
                    entry.update(uvs=uvs, texture=slot_texture[key])
                meshes.append(entry)
        finally:
            evaluated.to_mesh_clear()
    document = {"meshes": meshes}
    if textures:
        document["textures"] = textures
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(document, fh)
    if animate_frames and animation_module().has_animation():
        animation_module().add_frames(path, export_scene_json)
    return path


def export_files(exports):
    done = {}
    if "glb" in exports:
        bpy.ops.export_scene.gltf(filepath=exports["glb"], export_format="GLB", use_selection=False)
        done["glb"] = exports["glb"]
    if "obj" in exports:
        bpy.ops.wm.obj_export(filepath=exports["obj"], export_selected_objects=False)
        done["obj"] = exports["obj"]
    if "fbx" in exports:
        bpy.ops.export_scene.fbx(filepath=exports["fbx"], use_selection=False)
        done["fbx"] = exports["fbx"]
    if "stl" in exports:
        bpy.ops.wm.stl_export(filepath=exports["stl"], export_selected_objects=False)
        done["stl"] = exports["stl"]
    if "usdz" in exports:
        bpy.ops.wm.usd_export(filepath=exports["usdz"], selected_objects_only=False,
                              export_animation=animation_module().has_animation())
        done["usdz"] = exports["usdz"]
    if "blend" in exports:
        bpy.ops.wm.save_as_mainfile(filepath=exports["blend"], copy=True)
        done["blend"] = exports["blend"]
    return done


def polygon_count():
    return sum(len(o.data.polygons) for o in mesh_objects())


def _decimated(mesh, ratio):
    """A new mesh datablock: `mesh` collapsed to `ratio` of its triangles. `mesh` is not changed."""
    temp = bpy.data.objects.new("AI3D_Decimate", mesh)
    bpy.context.scene.collection.objects.link(temp)
    try:
        modifier = temp.modifiers.new("AI3D_Decimate", "DECIMATE")
        modifier.decimate_type = "COLLAPSE"
        modifier.ratio = ratio
        depsgraph = bpy.context.evaluated_depsgraph_get()
        depsgraph.update()
        return bpy.data.meshes.new_from_object(temp.evaluated_get(depsgraph),
                                               preserve_all_data_layers=True, depsgraph=depsgraph)
    finally:
        bpy.data.objects.remove(temp, do_unlink=True)


def reduce_meshes(spec):
    """Collapse the scene's meshes in memory. Returns the names of meshes left as they were."""
    before = polygon_count()
    if before == 0:
        raise ValueError("there are no mesh polygons to reduce")
    target = spec.get("polygons")
    if target is not None and target >= before:
        raise ValueError(f"the model has {before:,} polygons, which is already at or below {target:,}")
    ratio = target / before if target is not None else spec["ratio"]
    skipped = []
    for mesh in {o.data for o in mesh_objects()}:  # linked duplicates share one datablock
        if not mesh.polygons:
            continue
        if mesh.shape_keys is not None or mesh.library is not None:
            skipped.append(mesh.name)  # collapsing would drop shape keys; linked data is read-only
            continue
        goal = len(mesh.polygons) * ratio
        attempt = ratio
        reduced = _decimated(mesh, attempt)
        # The modifier's ratio counts triangles, so a mesh with quads or n-gons needs a second pass.
        for _ in range(2):
            got = len(reduced.polygons)
            if not got or abs(got - goal) <= goal * 0.05:
                break
            bpy.data.meshes.remove(reduced)
            attempt = min(1.0, attempt * goal / got)
            reduced = _decimated(mesh, attempt)
        name = mesh.name
        mesh.user_remap(reduced)
        bpy.data.meshes.remove(mesh)
        reduced.name = name
    return sorted(skipped)


def run_reduce(job):
    """Open the source, reduce it, save it under a new name. The source and the working scene are not saved."""
    spec = job["reduce"]
    source, output = spec["source"], spec["output"]
    if os.path.exists(output):
        raise ValueError(f"output already exists: {output}")
    bpy.ops.wm.open_mainfile(filepath=source, load_ui=False, use_scripts=False)
    before = polygon_count()
    skipped = reduce_meshes(spec)
    if polygon_count() >= before:
        detail = f" (skipped: {', '.join(skipped)})" if skipped else ""
        raise ValueError(f"the polygon count could not be lowered{detail}")
    bpy.ops.wm.save_as_mainfile(filepath=output, copy=True, compress=True)
    bpy.ops.wm.open_mainfile(filepath=output, load_ui=False, use_scripts=False)  # measure what was written
    result = {"ok": True, "error": None, "output": output, "before": before, "after": polygon_count(),
              "skipped": skipped, "objects": summarize(), "render": None,
              "scene_json": export_scene_json(os.path.join(os.path.dirname(job["scene"]), "scene.json"))}
    if job.get("render"):
        result["render"] = render_preview(job["render"])
    return result


def run(job):
    if job.get("reduce"):
        return run_reduce(job)
    result = {"ok": True, "error": None, "objects": [], "render": None, "exports": {}, "removed": [], "created": []}
    open_scene(job["scene"])
    for op in job.get("ops", []):
        kind = op.get("op")
        if kind == "add_primitive":
            result["created"].append(add_primitive(op))
        elif kind == "import_glb":
            result["created"].extend(import_glb(op["path"]))
        elif kind == "animate":
            result["animation"] = animation_module().animate(op)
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
