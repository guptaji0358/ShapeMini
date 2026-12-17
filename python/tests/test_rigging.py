"""Auto rigging: request parsing, chat handling (fake Blender), and real headless Blender runs."""

import hashlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fake_runner import FakeRunner  # noqa: E402
from studio_agent import rigging  # noqa: E402
from studio_agent.agent import Agent  # noqa: E402
from studio_agent.blender_runner import BlenderError, BlenderRunner, find_blender  # noqa: E402

BLENDER = find_blender()


class RequestTests(unittest.TestCase):
    def test_rig_requests(self):
        for text in ("rig the model", "Rig it", "please auto-rig this", "can you rig it with 6 bones",
                     "add a skeleton", "add bones to the model", "give it an armature", 'rig "my model.glb"'):
            self.assertTrue(rigging.is_rig_request(text), text)

    def test_other_requests(self):
        for text in ("make an oil rig", "make a cube", "create a skeleton warrior", "export the rig as fbx",
                     "animate the rig", "delete the armature", "reduce rig.blend to 10k", "save"):
            self.assertFalse(rigging.is_rig_request(text), text)

    def test_options(self):
        self.assertEqual(rigging.options("rig the model"), {"template": "auto", "bones": 4})
        self.assertEqual(rigging.options("rig it as a humanoid"), {"template": "humanoid", "bones": 4})
        self.assertEqual(rigging.options("rig it with 7 bones"), {"template": "chain", "bones": 7})
        self.assertEqual(rigging.options("rig it with 999 bones")["bones"], rigging.MAX_BONES)
        self.assertEqual(rigging.options('rig "simple human 3 bones.glb"')["template"], "auto")


class HandlerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.runner = FakeRunner(tmp.name)
        self.runner.blender_exe = "blender"
        self.runner.jobs_dir = Path(tmp.name) / ".jobs"
        self.runner.scene_path.write_bytes(b"BLENDER-unrigged")
        self.agent = Agent(self.runner)
        self.calls = []
        self.mesh = [{"name": "Model", "type": "MESH"}]

    def fake_rig(self, exe, jobs, source, output, render=None, **opts):
        self.calls.append(Path(source))
        Path(output).write_bytes(b"BLENDER-rigged")
        return {"template": "chain", "bones": ["a", "b"], "weighting": "bone heat", "render": None,
                "pose": {"bone": "b", "degrees": 35.0, "moved": 0.5, "max_displacement": 0.4, "size": 2.0}}

    def ask(self, text, scene, rig=None):
        return rigging.handle_rig(self.agent, text, scene, lambda e: None, rig=rig or self.fake_rig)

    def test_working_scene_becomes_the_rigged_model(self):
        reply = self.ask("rig the model", self.mesh)
        self.assertEqual(self.runner.scene_path.read_bytes(), b"BLENDER-rigged")
        self.assertTrue(Path(reply["artifacts"]["exports"]["blend"]).exists())
        self.assertIn("moved 50% of the vertices", reply["text"])

    def test_named_file_leaves_the_scene_and_the_source_alone(self):
        self.agent.exports_dir.mkdir(parents=True)
        source = self.agent.exports_dir / "Star Face.glb"
        source.write_bytes(b"glTF-original")
        reply = self.ask("rig Star Face.glb", self.mesh)
        self.assertEqual(self.calls, [source.resolve()])
        self.assertEqual(source.read_bytes(), b"glTF-original")
        self.assertEqual(self.runner.scene_path.read_bytes(), b"BLENDER-unrigged")
        self.assertNotIn("scene", reply["artifacts"])

    def test_missing_file_never_falls_back_to_the_scene(self):
        self.assertIn("could not find", self.ask("rig nope.glb", self.mesh)["text"])
        self.assertEqual(self.calls, [])

    def test_empty_scene(self):
        self.assertIn("no model in the scene", self.ask("rig the model", [])["text"])

    def test_already_rigged(self):
        scene = self.mesh + [{"name": "AI3D_Rig", "type": "ARMATURE"}]
        self.assertIn("already has a skeleton", self.ask("rig it", scene)["text"])

    def test_failure_changes_nothing(self):
        def broken(*args, **kwargs):
            raise BlenderError("ValueError: there is no mesh to rig")
        reply = self.ask("rig it", self.mesh, rig=broken)
        self.assertEqual(reply["text"], "I could not rig the model: there is no mesh to rig. Nothing was changed.")
        self.assertEqual(self.runner.scene_path.read_bytes(), b"BLENDER-unrigged")


# A T-posed figure built from overlapping boxes and remeshed into one surface.
FIGURE = """
import bpy, sys
bpy.ops.wm.read_factory_settings(use_empty=True)
parts = [((0, 0, 1.2), (.34, .2, .65)), ((0, 0, 1.68), (.2, .2, .32)),
         ((.52, 0, 1.4), (.75, .11, .11)), ((-.52, 0, 1.4), (.75, .11, .11)),
         ((.12, 0, .46), (.14, .14, .92)), ((-.12, 0, .46), (.14, .14, .92))]
for location, size in parts:
    bpy.ops.mesh.primitive_cube_add(size=1, location=location)
    bpy.context.object.scale = size
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.join()
body = bpy.context.object
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
body.data.remesh_voxel_size = 0.03
bpy.ops.object.voxel_remesh()
body.name = "Figure"
bpy.ops.wm.save_as_mainfile(filepath=sys.argv[-1])
"""

# Opens an exported GLB in a fresh Blender, poses a bone and reports how far the mesh moved.
CHECK_GLB = """
import bpy, math, sys
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=sys.argv[-2])
rig = next(o for o in bpy.context.scene.objects if o.type == "ARMATURE")
meshes = [o for o in bpy.context.scene.objects if any(m.type == "ARMATURE" for m in o.modifiers)]
def points():
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    out = []
    for o in meshes:
        e = o.evaluated_get(dg)
        m = e.to_mesh()
        out += [e.matrix_world @ v.co for v in m.vertices]
        e.to_mesh_clear()
    return out
before = points()
bone = rig.pose.bones["bone.03"]
bone.rotation_mode = "XYZ"
bone.rotation_euler = (math.radians(40), 0, 0)
moved = max((a - b).length for a, b in zip(before, points()))
open(sys.argv[-1], "w").write(f"{len(rig.data.bones)} {moved}")
"""


def blender(expr, *args):
    subprocess.run([BLENDER, "-b", "--factory-startup", "-noaudio", "--python-expr", expr, "--", *map(str, args)],
                   check=True, capture_output=True, timeout=180)


@unittest.skipUnless(BLENDER, "Blender not installed (set AI3D_BLENDER)")
class BlenderRigTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.runner = BlenderRunner(self.root, blender_exe=BLENDER, timeout=180)
        self.agent = Agent(self.runner)

    def say(self, text):
        return self.agent.handle_chat("1", text, lambda e: None)

    def test_figure_is_detected_as_humanoid_and_the_arm_bends(self):
        source, output = self.root / "figure.blend", self.root / "figure-rigged.blend"
        blender(FIGURE, source)
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        result = rigging.rig_file(BLENDER, self.runner.jobs_dir, source, output)
        self.assertEqual(result["template"], "humanoid")
        self.assertEqual(len(result["bones"]), 17)
        self.assertEqual(result["pose"]["bone"], "upper_arm.L")
        self.assertGreater(result["pose"]["max_displacement"], 0.1)
        self.assertLess(result["pose"]["moved"], 0.5)  # an arm moves, not the whole body
        self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), digest)

    def test_chat_rigs_the_working_scene_and_the_exported_glb_is_skinned(self):
        self.runner.run([{"op": "add_primitive", "shape": "cylinder", "name": "Pole",
                          "location": [0, 0, 1], "scale": [0.4, 0.4, 2], "color": None}])
        reply = self.say("rig the model with 5 bones")
        self.assertIn("Rigged the model with 5 bones", reply["text"], reply["text"])
        self.assertTrue(any(o["type"] == "ARMATURE" for o in self.runner.observe()))
        self.assertIn("already has a skeleton", self.say("rig it")["text"])
        glb = self.say("export glb")["artifacts"]["exports"]["glb"]
        report = self.root / "glb.txt"
        blender(CHECK_GLB, glb, report)
        bones, moved = report.read_text().split()
        self.assertEqual(int(bones), 5)
        self.assertGreater(float(moved), 0.05)


if __name__ == "__main__":
    unittest.main()
