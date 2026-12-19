"""Text instructions sent together with a reference image (assignment A7)."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from studio_agent import agent as agent_module  # noqa: E402
from studio_agent import image_instructions as ii  # noqa: E402
from studio_agent.agent import Agent  # noqa: E402
from studio_agent.blender_runner import find_blender  # noqa: E402
from studio_agent.image_to_blend import BlendResult  # noqa: E402
from tests.fake_runner import FakeRunner  # noqa: E402


class ParseTests(unittest.TestCase):
    def test_path_alone_has_no_instructions(self):
        parsed = ii.parse('"C:/refs/make it red 2 m tall.png"')
        self.assertEqual(parsed, ii.Instructions())

    def test_filler_is_not_reported_as_unsupported(self):
        for text in ('make a 3d model from this image "C:/a b.png"', "model C:/a.jpg shape only", '"a.png" please'):
            self.assertEqual(parse_unsupported(text), [], text)

    def test_colour(self):
        for text in ('"a.png" make it red', 'a.png paint it red', 'a.png colour: red', 'a.png, in red'):
            self.assertEqual(ii.parse(text).color, "red", text)

    def test_colour_describing_the_picture_is_not_an_instruction(self):
        self.assertIsNone(ii.parse('"a.png" model the red car').color)

    def test_height_units(self):
        self.assertAlmostEqual(ii.parse("a.png 30 cm tall").height_m, 0.3)
        self.assertAlmostEqual(ii.parse("a.png make it 1.5 m high").height_m, 1.5)
        self.assertAlmostEqual(ii.parse("a.png height of 250mm").height_m, 0.25)

    def test_rotation(self):
        parsed = ii.parse("a.png rotate it 90 degrees around x")
        self.assertEqual((parsed.rotate_deg, parsed.axis), (90.0, "x"))
        self.assertEqual(ii.parse("a.png rotate by -45 deg").axis, "z")

    def test_reduce(self):
        self.assertEqual(ii.parse("a.png reduce the polygons to 20,000").polygons, 20000)
        self.assertAlmostEqual(ii.parse("a.png reduce the polygons by 90%").ratio, 0.1)

    def test_formats(self):
        self.assertEqual(ii.parse("a.png export stl and fbx").formats, ["stl", "fbx"])

    def test_several_instructions_in_one_request(self):
        parsed = ii.parse('"C:/x.png" make it blue, 40 cm tall and reduce the mesh to 5k, then export obj')
        self.assertEqual((parsed.color, parsed.polygons, parsed.formats), ("blue", 5000, ["obj"]))
        self.assertAlmostEqual(parsed.height_m, 0.4)
        self.assertEqual(parsed.unsupported, [])

    def test_text_no_rule_understands_is_kept_for_the_reply(self):
        parsed = ii.parse('"a.png" make it red and add dragon wings')
        self.assertEqual(parsed.unsupported, ["add dragon wings"])
        self.assertIn("add dragon wings", parsed.plan_note())

    def test_no_steps_means_blender_is_not_started(self):
        with mock.patch.object(ii.subprocess, "run") as run:
            note = ii.apply(ii.parse("a.png add wings"), Path("x.blend"), Path("x.glb"))
        run.assert_not_called()
        self.assertIn("add wings", note)


def parse_unsupported(text):
    return ii.parse(text).unsupported


class AgentTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.image = Path(tmp.name) / "ref.png"
        self.image.write_bytes(b"x" * 200)
        self.runner = FakeRunner(Path(tmp.name) / "ws")
        self.agent = Agent(self.runner)
        env = mock.patch.dict(os.environ, {}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop(agent_module.PROVIDER_ENV, None)
        os.environ.pop(agent_module.TEXTURE_ENV, None)
        self.kaggle = self.patch(agent_module.kaggle_backend, "is_configured", return_value=False)
        self.patch(agent_module.fal_backend, "is_configured", return_value=False)
        self.patch(agent_module, "image_to_blend", side_effect=self.fake_pipeline)
        self.events = []

    def patch(self, target, name, **kwargs):
        patcher = mock.patch.object(target, name, **kwargs)
        value = patcher.start()
        self.addCleanup(patcher.stop)
        return value

    @staticmethod
    def fake_pipeline(image, blend_out, **_):
        Path(blend_out).write_bytes(b"BLENDER-fake")
        glb = Path(blend_out).with_suffix(".glb")
        glb.write_bytes(b"glTF")
        return BlendResult(blend=Path(blend_out), glb=glb, polygons=12)

    def chat(self, text):
        return self.agent.handle_chat("1", text, self.events.append)

    def test_text_reaches_refinement_before_the_model_enters_the_scene(self):
        seen = []

        def fake_apply(instructions, blend, glb):
            seen.append((instructions, list(self.runner.calls)))
            return " From your text I coloured it red."

        self.patch(ii, "apply", side_effect=fake_apply)
        self.chat(f'"{self.image}" make it red')
        reply = self.chat("yes")
        self.assertEqual(seen[0][0].color, "red")
        self.assertEqual(seen[0][1], [], "refinement must run before import_glb")
        self.assertIn("coloured it red", reply["text"])

    def test_text_survives_the_upload_confirmation(self):
        self.kaggle.return_value = True
        apply = self.patch(ii, "apply", return_value="")
        question = self.chat(f'"{self.image}" 30 cm tall and add wings')["text"]
        self.assertIn("make it 0.3 m tall", question)
        self.assertIn("add wings", question)
        apply.assert_not_called()
        self.chat("yes")
        self.assertAlmostEqual(apply.call_args.args[0].height_m, 0.3)

    def test_colour_skips_the_texture_stage(self):
        self.kaggle.return_value = True
        self.chat(f'"{self.image}" make it green')
        self.assertFalse(self.agent.pending_texture)

    def test_text_of_a_cancelled_request_does_not_leak_into_the_next(self):
        self.kaggle.return_value = True
        apply = self.patch(ii, "apply", return_value="")
        self.chat(f'"{self.image}" make it red')
        self.chat("no")
        self.chat(f'"{self.image}"')
        self.chat("yes")
        self.assertEqual(apply.call_args.args[0], ii.Instructions())

    def test_failed_refinement_keeps_the_generated_model(self):
        self.patch(ii, "apply", side_effect=ii.RefineError("Blender crashed"))
        self.chat(f'"{self.image}" make it red')
        reply = self.chat("yes")
        self.assertIn("Blender crashed", reply["text"])
        self.assertIn("as generated", reply["text"])
        self.assertTrue(Path(reply["artifacts"]["exports"]["blend"]).exists())


@unittest.skipUnless(find_blender(), "needs Blender")
class BlenderRefineTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.blend, self.glb = self.dir / "gen.blend", self.dir / "gen.glb"
        self.blender(
            "import bpy\n"
            "bpy.ops.wm.read_factory_settings(use_empty=True)\n"
            "bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=5)\n"
            f"bpy.ops.wm.save_as_mainfile(filepath={str(self.blend)!r})\n"
            f"bpy.ops.export_scene.gltf(filepath={str(self.glb)!r}, export_format='GLB')\n")

    def blender(self, code):
        done = subprocess.run([find_blender(), "-b", "--factory-startup", "--python-exit-code", "1",
                               "--python-expr", code], capture_output=True, text=True, timeout=180)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def measure(self, path):
        opener = (f"bpy.ops.wm.open_mainfile(filepath={str(path)!r})" if path.suffix == ".blend" else
                  "bpy.ops.wm.read_factory_settings(use_empty=True)\n"
                  f"bpy.ops.import_scene.gltf(filepath={str(path)!r})")
        out = self.blender(
            "import bpy, json\nfrom mathutils import Vector\n" + opener + "\n"
            "bpy.context.view_layer.update()\n"
            "ms = [o for o in bpy.context.scene.objects if o.type == 'MESH']\n"
            "zs = [(o.matrix_world @ v.co).z for o in ms for v in o.data.vertices]\n"
            "b = ms[0].data.materials[0].node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value\n"
            "print('M ' + json.dumps([max(zs) - min(zs), sum(len(o.data.polygons) for o in ms), list(b)[:3]]))\n")
        return json.loads(next(l for l in out.splitlines() if l.startswith("M "))[2:])

    def test_colour_height_reduce_and_export_change_the_real_files(self):
        note = ii.apply(ii.parse("x.png make it red, 30 cm tall, reduce the polygons to 2000, export stl"),
                        self.blend, self.glb)
        self.assertIn("coloured it red", note)
        for path in (self.blend, self.glb):
            height, polygons, color = self.measure(path)
            self.assertAlmostEqual(height, 0.3, places=3)
            self.assertLess(polygons, 2300)
            for got, want in zip(color, (0.8, 0.15, 0.1)):
                self.assertAlmostEqual(got, want, places=2)
        self.assertGreater((self.dir / "gen.stl").stat().st_size, 0)

    def test_a_refused_instruction_leaves_the_generated_files_unchanged(self):
        before = self.blend.read_bytes(), self.glb.read_bytes()
        with self.assertRaisesRegex(ii.RefineError, "already at or below"):
            ii.apply(ii.parse("x.png reduce the polygons to 900k"), self.blend, self.glb)
        self.assertEqual((self.blend.read_bytes(), self.glb.read_bytes()), before)
        self.assertEqual(sorted(p.name for p in self.dir.iterdir() if p.suffix != ".blend1"),
                         ["gen.blend", "gen.glb"])


if __name__ == "__main__":
    unittest.main()
