import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from studio_agent import agent as agent_module  # noqa: E402
from studio_agent.agent import Agent  # noqa: E402
from studio_agent.image_to_blend import BlendResult, ImageToBlendError, find_image_path  # noqa: E402
from tests.fake_runner import FakeRunner  # noqa: E402


class FindImagePathTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.img = self.dir / "robot ref.jpg"
        self.img.write_bytes(b"x" * 200)

    def tearDown(self):
        self.tmp.cleanup()

    def test_quoted_path_with_spaces_is_found(self):
        self.assertEqual(find_image_path(f'make this "{self.img}" please'), self.img)

    def test_bare_path_with_trailing_punctuation_is_found(self):
        plain = self.dir / "ref.png"
        plain.write_bytes(b"x" * 200)
        self.assertEqual(find_image_path(f"from {plain}."), plain)

    def test_missing_file_is_ignored(self):
        self.assertIsNone(find_image_path(str(self.dir / "missing.png")))

    def test_non_image_text_is_ignored(self):
        self.assertIsNone(find_image_path("make a red cube"))
        self.assertIsNone(find_image_path("export glb"))


class _Recorder:
    def __init__(self):
        self.events = []

    def __call__(self, msg):
        self.events.append(msg)


class ImageRequestTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.image = self.dir / "ref.png"
        self.image.write_bytes(b"x" * 200)
        self.runner = FakeRunner(self.dir / "ws")
        self.agent = Agent(self.runner)
        # Default these to the Space fallback, whatever Kaggle/fal variables this machine has.
        env = mock.patch.dict(os.environ, {}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop(agent_module.PROVIDER_ENV, None)
        patcher = mock.patch.object(agent_module.kaggle_backend, "is_configured", return_value=False)
        patcher.start()
        self.addCleanup(patcher.stop)
        fal_patcher = mock.patch.object(agent_module.fal_backend, "is_configured", return_value=False)
        fal_patcher.start()
        self.addCleanup(fal_patcher.stop)

    def test_fal_route_asks_for_consent_first(self):
        with mock.patch.dict(os.environ, {agent_module.PROVIDER_ENV: "fal"}), \
             mock.patch.object(agent_module.fal_backend, "is_configured", return_value=True), \
             mock.patch.object(agent_module, "image_to_blend") as pipeline:
            reply = self.agent.handle_chat("5", f'"{self.image}"', _Recorder())
            self.assertIn("fal.ai", reply["text"])
            pipeline.assert_not_called()
            self.assertEqual(self.agent.pending_route, "fal")

    def test_yes_after_fal_consent_uses_the_fal_generator(self):
        seen = {}

        def fake_image_to_blend(image, blend_out, **options):
            seen["generate"] = options.get("generate")
            return BlendResult(blend=Path(blend_out), glb=Path(blend_out).with_suffix(".glb"), polygons=0)

        with mock.patch.dict(os.environ, {agent_module.PROVIDER_ENV: "fal"}), \
             mock.patch.object(agent_module.fal_backend, "is_configured", return_value=True):
            self.agent.handle_chat("6", f'"{self.image}"', _Recorder())
        with mock.patch.object(agent_module, "image_to_blend", side_effect=fake_image_to_blend):
            self.agent.handle_chat("7", "yes", _Recorder())
        self.assertIs(seen["generate"], agent_module.fal_backend.generate_glb)

    def test_fal_key_alone_does_not_select_fal(self):
        with mock.patch.object(agent_module.fal_backend, "is_configured", return_value=True), \
             mock.patch.object(agent_module.kaggle_backend, "is_configured", return_value=False):
            self.assertIsNone(Agent._image_route())

    def test_default_route_is_kaggle_even_when_fal_is_configured(self):
        with mock.patch.object(agent_module.fal_backend, "is_configured", return_value=True), \
             mock.patch.object(agent_module.kaggle_backend, "is_configured", return_value=True):
            self.assertEqual(Agent._image_route(), "kaggle")

    def test_space_selected_explicitly_wins_over_kaggle(self):
        with mock.patch.dict(os.environ, {agent_module.PROVIDER_ENV: "space"}), \
             mock.patch.object(agent_module.kaggle_backend, "is_configured", return_value=True):
            self.assertIsNone(Agent._image_route())

    def tearDown(self):
        self.tmp.cleanup()

    def test_image_request_creates_blend_and_adds_model_to_scene(self):
        def fake_image_to_blend(image, blend_out, **_):
            Path(blend_out).parent.mkdir(parents=True, exist_ok=True)
            Path(blend_out).write_bytes(b"BLENDER-fake")
            glb = Path(blend_out).with_suffix(".glb")
            glb.write_bytes(b"glTF")
            return BlendResult(blend=Path(blend_out), glb=glb, polygons=1234)

        emit = _Recorder()
        with mock.patch.object(agent_module, "image_to_blend", side_effect=fake_image_to_blend):
            reply = self.agent.handle_chat("1", f'model "{self.image}"', emit)

        self.assertIn("1234 polygons", reply["text"])
        exports = reply["artifacts"]["exports"]
        self.assertTrue(Path(exports["blend"]).exists())
        self.assertEqual(self.runner.calls,
                         [([{"op": "import_glb", "path": str(Path(exports["glb"]).resolve())}], None, None)])
        phases = [e["phase"] for e in emit.events if e.get("type") == "progress"]
        self.assertEqual(phases, ["REASON", "ACT", "VERIFY"])

    def test_save_after_image_request_is_not_an_empty_scene(self):
        def fake_image_to_blend(image, blend_out, **_):
            Path(blend_out).write_bytes(b"BLENDER-fake")
            glb = Path(blend_out).with_suffix(".glb")
            glb.write_bytes(b"glTF")
            return BlendResult(blend=Path(blend_out), glb=glb, polygons=12)

        with mock.patch.object(agent_module, "image_to_blend", side_effect=fake_image_to_blend):
            self.agent.handle_chat("8", f'"{self.image}"', _Recorder())
        reply = self.agent.handle_chat("9", "save", _Recorder())
        self.assertIn("Exported", reply["text"])
        self.assertTrue(Path(reply["artifacts"]["exports"]["blend"]).exists())

    def test_reply_carries_scene_json_built_from_the_generated_glb(self):
        self.runner._available = False  # no Blender: the pure-Python preview path
        from tests.test_glb_to_scene import make_glb, single_triangle_gltf, triangle_bytes  # noqa: E402

        tri = [(0.0, 0.0, 0.0), (2.0, 0.0, 0.0), (0.0, 2.0, 0.0)]

        def fake_image_to_blend(image, blend_out, **_):
            blend_out = Path(blend_out)
            blend_out.parent.mkdir(parents=True, exist_ok=True)
            blend_out.write_bytes(b"BLENDER-fake")
            glb = make_glb(blend_out.with_suffix(".glb"), single_triangle_gltf(), triangle_bytes(tri))
            return BlendResult(blend=blend_out, glb=glb, polygons=1)

        with mock.patch.object(agent_module, "image_to_blend", side_effect=fake_image_to_blend):
            reply = self.agent.handle_chat("3", f'"{self.image}"', _Recorder())

        scene_json = Path(reply["artifacts"]["scene_json"])
        self.assertEqual(scene_json, self.runner.workspace / "scene.json")
        self.assertTrue(scene_json.exists())
        self.assertIn("The viewport now shows the model (1 triangles)", reply["text"])
        self.assertEqual(self.runner.calls, [], "the open scene must not be touched")

    def test_failed_viewport_conversion_keeps_the_export_and_says_so(self):
        def fake_image_to_blend(image, blend_out, **_):
            Path(blend_out).parent.mkdir(parents=True, exist_ok=True)
            Path(blend_out).write_bytes(b"BLENDER-fake")
            glb = Path(blend_out).with_suffix(".glb")
            glb.write_bytes(b"not a glb at all")
            return BlendResult(blend=Path(blend_out), glb=glb, polygons=5)

        self.runner._available = False
        with mock.patch.object(agent_module, "image_to_blend", side_effect=fake_image_to_blend):
            reply = self.agent.handle_chat("4", f'"{self.image}"', _Recorder())
        self.assertIsNone(reply["artifacts"]["scene_json"])
        self.assertTrue(Path(reply["artifacts"]["exports"]["blend"]).exists())
        self.assertIn("The viewport was not updated", reply["text"])

    def test_pipeline_error_becomes_a_readable_reply(self):
        with mock.patch.object(agent_module, "image_to_blend",
                               side_effect=ImageToBlendError("the generation service failed: busy")):
            reply = self.agent.handle_chat("2", f'"{self.image}"', _Recorder())
        self.assertIn("busy", reply["text"])
        self.assertNotIn("artifacts", reply)
        self.assertEqual(self.runner.calls, [])


if __name__ == "__main__":
    unittest.main()
