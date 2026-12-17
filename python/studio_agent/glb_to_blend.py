"""Run inside headless Blender: import a GLB and save it as a .blend.

Usage: blender -b --factory-startup -P glb_to_blend.py -- <out.blend> <in.glb>
Prints "POLYGONS <n>" on success so the caller can check the result, and "TEXTURED 1" if every
mesh has UVs and a material with an image texture ("TEXTURED 0" otherwise).
"""

import sys

import bpy

argv = sys.argv[sys.argv.index("--") + 1:]
out_blend, in_glb = argv[0], argv[1]

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=in_glb)
meshes = [o for o in bpy.data.objects if o.type == "MESH"]
polygons = sum(len(m.data.polygons) for m in meshes)



def has_texture(obj):
    return bool(obj.data.uv_layers) and any(
        node.type == "TEX_IMAGE" and node.image is not None
        for material in obj.data.materials if material is not None and material.node_tree is not None
        for node in material.node_tree.nodes)


bpy.ops.wm.save_as_mainfile(filepath=out_blend)
print("POLYGONS", polygons)
print("TEXTURED", int(bool(meshes) and all(has_texture(o) for o in meshes)))
