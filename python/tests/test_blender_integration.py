"""End-to-end: the real agent loop against headless Blender. Skipped when Blender is not installed."""

import base64
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from studio_agent.agent import Agent  # noqa: E402
from studio_agent.blender_runner import BlenderRunner, find_blender  # noqa: E402
from studio_agent.image_to_blend import glb_to_blend  # noqa: E402

BLENDER = find_blender()


@unittest.skipUnless(BLENDER, "Blender not installed (set AI3D_BLENDER)")
class BlenderIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.runner = BlenderRunner(Path(self.tmp.name), blender_exe=BLENDER, timeout=180)
        self.agent = Agent(self.runner)

    def say(self, text):
        return self.agent.handle_chat("1", text, lambda e: None)

    def test_fbx_stl_usdz_exports_are_written_by_headless_blender(self):
        self.say("make a cube")
        reply = self.say("export fbx, stl and usdz")
        exports = reply["artifacts"]["exports"]
        self.assertEqual(set(exports), {"fbx", "stl", "usdz"}, reply["text"])
        for fmt, path in exports.items():
            data = Path(path).read_bytes()
            self.assertGreater(len(data), 0, path)
            if fmt == "fbx":
                self.assertTrue(data.startswith(b"Kaydara FBX Binary"), path)
            elif fmt == "usdz":
                self.assertTrue(data.startswith(b"PK"), path)  # USDZ is a zip archive
            elif fmt == "stl":
                self.assertGreater(len(data), 84, path)  # binary STL: 80-byte header + count + triangles

    def test_table_then_export_and_delete_with_confirmation(self):
        reply = self.say("make a table")
        self.assertIn("Verified 5 object(s)", reply["text"], reply["text"])
        self.assertEqual(len(self.runner.observe()), 5)
        render = Path(reply["artifacts"]["render"])
        self.assertTrue(render.exists() and render.stat().st_size > 1000)

        reply = self.say("export glb and obj")
        for path in reply["artifacts"]["exports"].values():
            self.assertTrue(Path(path).exists() and Path(path).stat().st_size > 0, path)

        reply = self.say("delete the table legs")
        self.assertIn("Reply 'yes'", reply["text"])
        self.assertEqual(len(self.runner.observe()), 5)  # not removed before confirmation
        reply = self.say("yes")
        self.assertIn("Verified", reply["text"], reply["text"])
        names = [o["name"] for o in self.runner.observe()]
        self.assertEqual(names, ["TableTop"])


@unittest.skipUnless(find_blender(), "Blender is not installed")
class TexturedModelTests(unittest.TestCase):
    """A small GLB with UVs and an embedded image, through the real import and scene.json export."""

    MAKE_GLB = '''
import bpy, sys
out = sys.argv[sys.argv.index("--") + 1]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_plane_add()
image = bpy.data.images.new("checker", 8, 8)
image.pixels = [1.0, 0.0, 0.0, 1.0] * 64
image.pack()
material = bpy.data.materials.new("painted")
material.use_nodes = True
nodes = material.node_tree.nodes
texture = nodes.new("ShaderNodeTexImage")
texture.image = image
material.node_tree.links.new(texture.outputs["Color"], nodes["Principled BSDF"].inputs["Base Color"])
bpy.context.active_object.data.materials.append(material)
bpy.ops.export_scene.gltf(filepath=out, export_format="GLB")
'''

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        script = self.dir / "make.py"
        script.write_text(self.MAKE_GLB, encoding="utf-8")
        self.glb = self.dir / "textured.glb"
        subprocess.run([find_blender(), "-b", "--factory-startup", "-noaudio", "--python", str(script),
                        "--", str(self.glb)], check=True, capture_output=True, timeout=180)

    def test_glb_to_blend_reports_the_texture(self):
        polygons, textured = glb_to_blend(self.glb, self.dir / "out.blend")
        self.assertGreater(polygons, 0)
        self.assertTrue(textured)

    def test_scene_json_carries_uvs_and_the_image(self):
        runner = BlenderRunner(self.dir / "ws")
        runner.run([{"op": "import_glb", "path": str(self.glb)},
                    {"op": "add_primitive", "shape": "cube", "name": "plain", "location": [5, 0, 0]}])
        document = json.loads((self.dir / "ws" / "scene.json").read_text(encoding="utf-8"))
        self.assertEqual(len(document["textures"]), 1)
        self.assertTrue(base64.b64decode(document["textures"][0]).startswith((b"\x89PNG", b"\xff\xd8\xff")))
        textured = [m for m in document["meshes"] if "texture" in m]
        self.assertEqual(len(textured), 1)
        self.assertEqual(textured[0]["texture"], 0)
        self.assertEqual(len(textured[0]["uvs"]) // 6, len(textured[0]["positions"]) // 9)
        plain = next(m for m in document["meshes"] if m["name"] == "plain")
        self.assertNotIn("uvs", plain)


if __name__ == "__main__":
    unittest.main()
