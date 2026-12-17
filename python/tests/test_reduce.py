"""Reducing a mesh from chat: request parsing, agent logic (fake runner), and headless Blender."""

import hashlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fake_runner import FakeRunner  # noqa: E402
from studio_agent.agent import Agent  # noqa: E402
from studio_agent.blender_runner import BlenderRunner, find_blender  # noqa: E402
from studio_agent.planner import RuleReasoner  # noqa: E402

BLENDER = find_blender()


class ReduceReasonerTests(unittest.TestCase):
    def reason(self, text):
        return RuleReasoner().reason(text, [])

    def test_target_counts(self):
        for text, expected in [("decimate to 100k", 100_000), ("reduce the polygons to 50,000", 50_000),
                               ("lower the poly count to 1.5m", 1_500_000), ("remesh to under 8000 faces", 8000)]:
            intent = self.reason(text)
            self.assertEqual((intent.kind, intent.polygons), ("reduce", expected), text)

    def test_ratios(self):
        for text, expected in [("reduce polygons to 10%", 0.1), ("reduce the mesh by 90 percent", 0.1),
                               ("cut the triangles in half", 0.5), ("simplify the mesh", 0.25)]:
            intent = self.reason(text)
            self.assertEqual(intent.kind, "reduce", text)
            self.assertAlmostEqual(intent.ratio, expected, msg=text)

    def test_file_name_is_not_read_as_the_request(self):
        intent = self.reason(r'reduce "D:\my exports\face to 5-20261217.blend" to 20k')
        self.assertEqual(intent.source, r"D:\my exports\face to 5-20261217.blend")
        self.assertEqual(intent.polygons, 20_000)

    def test_unquoted_windows_path_with_spaces(self):
        intent = self.reason(r"decimate D:\a b\Starburst Face.blend to 30k")
        self.assertEqual(intent.source, r"D:\a b\Starburst Face.blend")

    def test_save_as_new_file_is_still_a_reduce(self):
        self.assertEqual(self.reason("reduce the polygons to 10k and save it as a new file").kind, "reduce")

    def test_other_requests_are_not_reduce(self):
        for text in ("make a cube", "export glb", "delete the cube", "lower the table", "save"):
            self.assertNotEqual(self.reason(text).kind, "reduce", text)

    def test_impossible_ratio_has_no_ops(self):
        r = RuleReasoner()
        for text in ("reduce polygons to 100%", "reduce polygons by 100%", "reduce polygons to 0"):
            self.assertEqual(r.plan(r.reason(text, []), []).ops, [], text)


class ReduceAgentTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.runner = FakeRunner(tmp.name)
        self.agent = Agent(self.runner)
        self.exports = Path(tmp.name) / "exports"
        self.exports.mkdir()
        self.source = self.exports / "Heavy Face-1.blend"
        self.source.write_bytes(b"BLENDER-original")
        self.phases = []

    def say(self, text):
        emitted = []
        reply = self.agent.handle_chat("1", text, emitted.append)
        self.phases = [e["phase"] for e in emitted]
        return reply

    def test_named_export_with_spaces_is_reduced_into_a_new_file(self):
        reply = self.say("reduce Heavy Face-1.blend to 200 polygons")
        _, source, output, spec = self.runner.calls[-1]
        self.assertEqual(source, self.source.resolve())
        self.assertEqual(spec["polygons"], 200)
        self.assertNotEqual(output, source)
        self.assertEqual(reply["artifacts"]["exports"], {"blend": str(output)})
        self.assertIn("from 1,000 to 200 polygons", reply["text"])
        self.assertEqual(self.source.read_bytes(), b"BLENDER-original")
        self.assertEqual(self.phases, ["OBSERVE", "REASON", "PLAN", "ACT", "VERIFY"])

    def test_second_run_does_not_overwrite_the_first(self):
        first = self.say("decimate Heavy Face-1.blend to 200")["artifacts"]["exports"]["blend"]
        second = self.say("decimate Heavy Face-1.blend to 300")["artifacts"]["exports"]["blend"]
        self.assertNotEqual(first, second)

    def test_no_file_uses_the_working_scene(self):
        self.say("make a cube")
        self.say("reduce the polygons in half")
        self.assertEqual(self.runner.calls[-1][1], self.runner.scene_path)

    def test_empty_scene_is_refused(self):
        reply = self.say("reduce the polygons")
        self.assertIn("empty", reply["text"])
        self.assertEqual(self.runner.calls, [])

    def test_missing_file_never_falls_back_to_the_scene(self):
        self.say("make a cube")
        reply = self.say("decimate nope.blend to 10k")
        self.assertIn("could not find nope.blend", reply["text"])
        self.assertFalse(any(c[0] == "reduce" for c in self.runner.calls))

    def test_result_that_is_not_smaller_fails_verification(self):
        reply = self.say("decimate Heavy Face-1.blend to 5000")
        self.assertIn("did not pass the check", reply["text"])
        self.assertNotIn("artifacts", reply)


MAKE_FIXTURE = """
import bpy, sys
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_uv_sphere_add(segments=128, ring_count=64)
ball = bpy.context.active_object
ball.name = "Ball"
twin = bpy.data.objects.new("Twin", ball.data)
twin.location.x = 3
bpy.context.scene.collection.objects.link(twin)
bpy.ops.wm.save_as_mainfile(filepath=sys.argv[-1])
"""


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


@unittest.skipUnless(BLENDER, "Blender not installed (set AI3D_BLENDER)")
class ReduceBlenderTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.runner = BlenderRunner(Path(tmp.name), blender_exe=BLENDER, timeout=180)
        self.agent = Agent(self.runner)
        (Path(tmp.name) / "exports").mkdir()
        self.source = Path(tmp.name) / "exports" / "Heavy Balls.blend"
        subprocess.run([BLENDER, "-b", "--factory-startup", "-noaudio", "--python-expr", MAKE_FIXTURE,
                        "--", str(self.source)], check=True, capture_output=True, timeout=120)

    def test_chat_reduces_a_file_with_linked_duplicates_and_keeps_the_original(self):
        original = digest(self.source)
        reply = self.agent.handle_chat("1", "reduce Heavy Balls.blend to 4k polygons", lambda e: None)
        self.assertIn("Reduced Heavy Balls.blend from 16,384", reply["text"], reply["text"])
        output = Path(reply["artifacts"]["exports"]["blend"])
        self.assertTrue(output.stat().st_size > 0)
        self.assertEqual(digest(self.source), original)
        self.assertFalse(self.runner.scene_path.exists())  # the working scene was not created or touched
        self.assertTrue(Path(reply["artifacts"]["render"]).stat().st_size > 1000)

        # Count again from a separate Blender process, on the file that was written.
        probe = self.source.parent.parent / "probe"
        probe.mkdir()
        expr = ("import bpy, sys; bpy.ops.wm.open_mainfile(filepath=sys.argv[-2]);"
                "open(sys.argv[-1], 'w').write(str(sum(len(o.data.polygons) for o in bpy.data.objects "
                "if o.type == 'MESH')) + ' ' + str(len(bpy.data.meshes)))")
        subprocess.run([BLENDER, "-b", "--factory-startup", "-noaudio", "--python-expr", expr,
                        "--", str(output), str(probe / "count.txt")], check=True, capture_output=True, timeout=120)
        polygons, meshes = map(int, (probe / "count.txt").read_text().split())
        self.assertLess(polygons, 5000)
        self.assertGreater(polygons, 3000)
        self.assertEqual(meshes, 1)  # the two objects still share one mesh


if __name__ == "__main__":
    unittest.main()
