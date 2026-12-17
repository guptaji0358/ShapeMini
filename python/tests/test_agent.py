import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fake_runner import FakeRunner  # noqa: E402
from studio_agent.agent import Agent  # noqa: E402
from studio_agent.planner import RuleReasoner  # noqa: E402


class AgentLoopTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.runner = FakeRunner(self.tmp.name)
        self.agent = Agent(self.runner)
        self.phases = []

    def tearDown(self):
        self.tmp.cleanup()

    def say(self, text):
        emitted = []
        reply = self.agent.handle_chat("1", text, emitted.append)
        self.phases = [e["phase"] for e in emitted]
        return reply

    def test_create_runs_all_six_phases_in_order(self):
        reply = self.say("make a red cube")
        self.assertEqual(self.phases, ["OBSERVE", "REASON", "PLAN", "ACT", "VERIFY"])
        self.assertIn("Verified 1 object(s)", reply["text"])
        self.assertEqual([o["name"] for o in self.runner.objects], ["Cube"])
        self.assertTrue(reply["artifacts"]["render"].endswith(".png"))

    def test_second_create_uses_unique_names_and_does_not_touch_existing(self):
        self.say("add a sphere")
        self.say("add a sphere")
        self.assertEqual([o["name"] for o in self.runner.objects], ["Sphere", "Sphere.001"])

    def test_new_objects_do_not_overlap_existing_ones(self):
        self.say("make a cube")
        self.say("make a table")
        cube, top = self.runner.objects[0], self.runner.objects[1]
        self.assertGreater(top["location"][0] - top["dimensions"][0] / 2,
                           cube["location"][0] + cube["dimensions"][0] / 2)

    def test_table_is_top_plus_four_legs(self):
        self.say("make a table")
        self.assertEqual(len(self.runner.objects), 5)
        self.assertEqual(self.runner.objects[0]["name"], "TableTop")

    def test_unknown_request_changes_nothing(self):
        reply = self.say("hello there")
        self.assertIn("I can create", reply["text"])
        self.assertEqual(self.runner.objects, [])
        self.assertEqual(self.runner.calls, [])

    def test_delete_requires_confirmation(self):
        self.say("make a cube")
        reply = self.say("delete the cube")
        self.assertIn("Reply 'yes'", reply["text"])
        self.assertEqual(len(self.runner.objects), 1)  # nothing removed yet
        reply = self.say("yes")
        self.assertEqual(self.runner.objects, [])
        self.assertIn("Verified 1 object(s)", reply["text"])

    def test_delete_cancelled_keeps_objects(self):
        self.say("make a cube")
        self.say("remove cube")
        reply = self.say("no")
        self.assertEqual(len(self.runner.objects), 1)
        self.assertIn("Cancelled", reply["text"])

    def test_clear_scene_asks_first(self):
        self.say("make a cube")
        self.say("make a sphere")
        reply = self.say("clear the scene")
        self.assertIn("2 object(s)", reply["text"])
        self.assertEqual(len(self.runner.objects), 2)

    def test_verify_failure_triggers_iterate_then_recovers(self):
        self.runner.drop_names = {"Cube"}  # first attempt silently produces nothing
        reply = self.say("make a cube")
        self.assertIn("ITERATE", self.phases)
        self.assertEqual([o["name"] for o in self.runner.objects], ["Cube"])
        self.assertIn("Verified", reply["text"])

    def test_export_writes_requested_formats(self):
        self.say("make a cube")
        reply = self.say("export glb and obj")
        self.assertEqual(self.phases, ["OBSERVE", "REASON", "PLAN", "ACT", "VERIFY"])
        exports = reply["artifacts"]["exports"]
        self.assertEqual(set(exports), {"glb", "obj"})
        for path in exports.values():
            self.assertTrue(Path(path).exists())

    def test_export_fbx_stl_usdz_write_to_exports_dir(self):
        self.say("make a cube")
        reply = self.say("export fbx, stl and usdz")
        exports = reply["artifacts"]["exports"]
        self.assertEqual(set(exports), {"fbx", "stl", "usdz"})
        exports_dir = Path(self.tmp.name) / "exports"
        for fmt in ("fbx", "stl", "usdz"):
            self.assertEqual(Path(exports[fmt]), exports_dir / f"model.{fmt}")
            self.assertGreater(Path(exports[fmt]).stat().st_size, 0)
        # The runner receives the same paths, so the worker writes exactly these files.
        self.assertEqual(self.runner.calls[-1][2], exports)

    def test_export_empty_scene_is_refused(self):
        reply = self.say("export glb")
        self.assertIn("empty", reply["text"])

    def test_missing_blender_is_reported(self):
        agent = Agent(FakeRunner(self.tmp.name, available=False))
        reply = agent.handle_chat("1", "make a cube", lambda e: None)
        self.assertIn("Blender is not available", reply["text"])

    def test_runner_error_becomes_reply(self):
        class Broken(FakeRunner):
            def run(self, *a, **k):
                raise RuntimeError("boom")
        agent = Agent(Broken(self.tmp.name))
        reply = agent.handle_chat("1", "make a cube", lambda e: None)
        self.assertIn("boom", reply["text"])


class RuleReasonerTests(unittest.TestCase):
    def setUp(self):
        self.r = RuleReasoner()

    def test_count_and_colour(self):
        intent = self.r.reason("make 3 blue cylinders", [])
        self.assertEqual((intent.kind, intent.shape, intent.count), ("create", "cylinder", 3))
        self.assertEqual(intent.color, (0.1, 0.3, 0.8))

    def test_count_is_capped(self):
        self.assertEqual(self.r.reason("make 99 cubes", []).count, 10)

    def test_export_formats(self):
        self.assertEqual(self.r.reason("export as gltf", []).formats, ["glb"])
        self.assertEqual(self.r.reason("export obj", []).formats, ["obj"])
        self.assertEqual(self.r.reason("save", []).formats, ["blend"])

    def test_export_fbx_stl_usdz_formats(self):
        self.assertEqual(self.r.reason("export fbx", []).formats, ["fbx"])
        self.assertEqual(self.r.reason("export stl", []).formats, ["stl"])
        self.assertEqual(self.r.reason("export usdz", []).formats, ["usdz"])
        self.assertEqual(self.r.reason("export glb, fbx and usdz", []).formats, ["glb", "fbx", "usdz"])
        self.assertEqual(self.r.plan(self.r.reason("export stl", []), []).exports, ["stl"])

    def test_table_legs_reach_from_the_floor_to_the_top(self):
        ops = self.r.plan(self.r.reason("make a table", []), []).ops

        def z_range(op):  # the worker's cube and cylinder are both 1 m tall before scaling
            z, height = op["location"][2], op["scale"][2]
            return z - height / 2, z + height / 2

        top, legs = ops[0], ops[1:]
        self.assertEqual([op["shape"] for op in legs], ["cylinder"] * 4)
        for leg in legs:
            bottom, upper = z_range(leg)
            self.assertAlmostEqual(bottom, 0.0)
            self.assertAlmostEqual(upper, z_range(top)[0])

    def test_delete_matches_scene_names(self):
        scene = [{"name": "Cube"}, {"name": "Sphere.001"}]
        intent = self.r.reason("delete the sphere", scene)
        self.assertEqual(intent.kind, "delete")
        self.assertEqual(intent.names, ["Sphere.001"])


if __name__ == "__main__":
    unittest.main()
