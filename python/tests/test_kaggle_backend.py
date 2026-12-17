"""Offline tests for the Kaggle route: the kaggle CLI is stubbed, nothing is uploaded."""

import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from studio_agent import agent as agent_module  # noqa: E402
from studio_agent import kaggle_backend as kb  # noqa: E402
from studio_agent.agent import Agent  # noqa: E402
from studio_agent.image_to_blend import BlendResult, ImageToBlendError  # noqa: E402
from tests.fake_runner import FakeRunner  # noqa: E402

GLB = b"glTF" + b"\0" * 2048


class FakeCli:
    def __init__(self, statuses, glb=GLB, stale_first=False, push_reply="Kernel version 3 successfully pushed.",
                 texture_error=None, script_name=kb.SCRIPT_NAME):
        self.texture_error = texture_error
        self.script_name = script_name
        self.statuses = list(statuses)
        self.glb = glb
        self.stale_first = stale_first
        self.push_reply = push_reply
        self.calls = []
        self.run_id = None
        self.outputs = 0

    def __call__(self, args):
        self.calls.append(args)
        action = args[1]
        if action == "push":
            job = Path(args[3])
            script = (job / self.script_name).read_text(encoding="utf-8")
            self.run_id = re.search(r'^RUN_ID = "([^"]+)"', script, re.M).group(1)
            self.metadata = (job / kb.METADATA_NAME).read_text(encoding="utf-8")
            return self.push_reply
        if action == "status":
            return f'status "KernelWorkerStatus.{self.statuses.pop(0)}"'
        out = Path(args[4])
        self.outputs += 1
        stale = self.stale_first and self.outputs == 1
        (out / "run_id.txt").write_text("previous" if stale else self.run_id, encoding="utf-8")
        (out / "output.glb").write_bytes(self.glb)
        if self.texture_error:
            (out / kb.TEXTURE_ERROR_NAME).write_text(self.texture_error, encoding="utf-8")
        return "ok"


class GenerateTests(unittest.TestCase):
    def setUp(self):
        from PIL import Image
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.png = self.dir / "in.png"
        Image.new("RGB", (128, 128), "red").save(self.png)
        self.out = self.dir / "out.glb"
        env = mock.patch.dict(os.environ, {"KAGGLE_USERNAME": "someone"})
        env.start()
        self.addCleanup(env.stop)

    def run_backend(self, cli, clock=lambda: 0.0):
        kb.generate_glb(self.png, self.out, cli=cli, sleep=lambda _: None, clock=clock)

    def test_waits_for_completion_and_copies_the_glb(self):
        cli = FakeCli(["QUEUED", "RUNNING", "COMPLETE"])
        self.run_backend(cli)
        self.assertEqual(self.out.read_bytes(), GLB)
        self.assertEqual([c[1] for c in cli.calls], ["push", "status", "status", "status", "output"])

    def test_kernel_is_private_without_datasets(self):
        cli = FakeCli(["COMPLETE"])
        self.run_backend(cli)
        self.assertIn('"is_private": true', cli.metadata)
        self.assertIn('"dataset_sources": []', cli.metadata)
        self.assertIn('"id": "someone/hunyuan3d-shape"', cli.metadata)
        self.assertFalse(any(c[0] == "datasets" for c in cli.calls))

    def test_output_of_a_previous_run_is_not_accepted(self):
        cli = FakeCli(["COMPLETE", "COMPLETE"], stale_first=True)
        self.run_backend(cli)
        self.assertEqual(cli.outputs, 2)

    def test_failed_run_raises(self):
        with self.assertRaisesRegex(ImageToBlendError, "Kaggle run failed"):
            self.run_backend(FakeCli(["ERROR"]))
        self.assertFalse(self.out.exists())

    def test_invalid_glb_raises(self):
        with self.assertRaisesRegex(ImageToBlendError, "valid GLB"):
            self.run_backend(FakeCli(["COMPLETE"], glb=b"<html>"))
        self.assertFalse(self.out.exists())

    def test_rejected_push_raises(self):
        with self.assertRaisesRegex(ImageToBlendError, "did not accept"):
            self.run_backend(FakeCli([], push_reply="Kernel push error: quota exceeded"))

    def test_timeout_raises(self):
        ticks = iter([0.0, 1.0, float(kb.TIMEOUT_SECONDS + 1)])
        with self.assertRaisesRegex(ImageToBlendError, "did not finish"):
            self.run_backend(FakeCli(["RUNNING"]), clock=lambda: next(ticks))

    def test_not_configured_without_token(self):
        with mock.patch.dict(os.environ, {"KAGGLE_API_TOKEN": ""}):
            self.assertFalse(kb.is_configured())


class TexturedGenerateTests(unittest.TestCase):
    def setUp(self):
        from PIL import Image
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.png = Path(tmp.name) / "in.png"
        Image.new("RGB", (128, 128), "red").save(self.png)
        self.out = Path(tmp.name) / "out.glb"
        env = mock.patch.dict(os.environ, {"KAGGLE_USERNAME": "someone"})
        env.start()
        self.addCleanup(env.stop)

    def run_backend(self, **options):
        cli = FakeCli(["COMPLETE"], script_name=kb.TEXTURED_SCRIPT_NAME, **options)
        kb.generate_textured_glb(self.png, self.out, cli=cli, sleep=lambda _: None, clock=lambda: 0.0)
        return cli

    def test_pushes_the_private_textured_kernel(self):
        cli = self.run_backend()
        self.assertIn('"id": "someone/hunyuan3d-textured"', cli.metadata)
        self.assertIn('"is_private": true', cli.metadata)
        self.assertEqual(self.out.read_bytes(), GLB)
        self.assertFalse(kb.texture_error_path(self.out).exists())

    def test_output_download_includes_the_error_file(self):
        cli = self.run_backend()
        pattern = cli.calls[-1][cli.calls[-1].index("--file-pattern") + 1]
        for name in ("output.glb", "run_id.txt", "texture_error.txt"):
            self.assertRegex(name, pattern)

    def test_texture_failure_is_kept_beside_the_shape(self):
        self.run_backend(texture_error="Traceback\nRuntimeError: CUDA out of memory")
        self.assertIn("CUDA out of memory", kb.texture_error_path(self.out).read_text(encoding="utf-8"))

    def test_an_old_error_file_is_removed_by_a_clean_run(self):
        kb.texture_error_path(self.out).write_text("old", encoding="utf-8")
        self.run_backend()
        self.assertFalse(kb.texture_error_path(self.out).exists())

    def test_the_kernel_script_compiles(self):
        source = (kb.TEXTURED_KERNEL_DIR / kb.TEXTURED_SCRIPT_NAME).read_text(encoding="utf-8")
        compile(source, kb.TEXTURED_SCRIPT_NAME, "exec")


class CliEnvTests(unittest.TestCase):
    def env_for(self, token):
        with mock.patch.dict(os.environ, {"KAGGLE_API_TOKEN": token}, clear=True):
            return kb.cli_env()

    def test_legacy_key_is_passed_as_kaggle_key(self):
        env = self.env_for("0123456789abcdef" * 2)
        self.assertEqual(env["KAGGLE_KEY"], "0123456789abcdef" * 2)
        self.assertNotIn("KAGGLE_API_TOKEN", env)

    def test_new_style_token_is_left_alone(self):
        env = self.env_for("KGAT_" + "a" * 32)
        self.assertEqual(env["KAGGLE_API_TOKEN"], "KGAT_" + "a" * 32)
        self.assertNotIn("KAGGLE_KEY", env)


class ConsentTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.image = self.dir / "ref.png"
        self.image.write_bytes(b"x" * 200)
        self.agent = Agent(FakeRunner(self.dir / "ws"))
        env = mock.patch.dict(os.environ, {}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop(agent_module.PROVIDER_ENV, None)  # the default route must be Kaggle
        os.environ.pop(agent_module.TEXTURE_ENV, None)
        for target, kwargs in ((agent_module.kaggle_backend, {"is_configured": mock.DEFAULT}),
                               (agent_module, {"image_to_blend": mock.DEFAULT})):
            patcher = mock.patch.multiple(target, **kwargs)
            mocks = patcher.start()
            self.addCleanup(patcher.stop)
            self.__dict__.update(mocks)
        self.is_configured.return_value = True

        self.textured = False
        self.texture_error = None

        def convert(image, blend_out, **_):
            Path(blend_out).write_bytes(b"BLENDER-fake")
            glb = Path(blend_out).with_suffix(".glb")
            if self.texture_error:
                kb.texture_error_path(glb).write_text(self.texture_error, encoding="utf-8")
            return BlendResult(blend=Path(blend_out), glb=glb, polygons=99, textured=self.textured)

        self.image_to_blend.side_effect = convert

    def say(self, text):
        return self.agent.handle_chat("1", text, lambda _: None)

    def test_asks_before_uploading(self):
        reply = self.say(f'"{self.image}"')
        self.assertIn("private Kaggle account", reply["text"])
        self.image_to_blend.assert_not_called()

    def test_yes_runs_the_textured_kaggle_backend(self):
        self.assertIn("a textured 3D model", self.say(f'"{self.image}"')["text"])
        reply = self.say("yes")
        self.assertIn("99 polygons", reply["text"])
        self.assertIs(self.image_to_blend.call_args.kwargs["generate"], kb.generate_textured_glb)

    def test_shape_only_in_the_request_runs_the_shape_kernel(self):
        self.assertIn("an untextured 3D model", self.say(f'shape only "{self.image}"')["text"])
        self.say("yes")
        self.assertIs(self.image_to_blend.call_args.kwargs["generate"], kb.generate_glb)

    def test_texture_can_be_switched_off_by_environment(self):
        os.environ[agent_module.TEXTURE_ENV] = "0"
        self.say(f'"{self.image}"')
        self.say("yes")
        self.assertIs(self.image_to_blend.call_args.kwargs["generate"], kb.generate_glb)

    def test_a_file_name_does_not_choose_the_mode(self):
        self.assertTrue(agent_module.wants_texture('"C:/pics/untextured vase.png"'))
        self.assertFalse(agent_module.wants_texture('"C:/pics/vase.png" without texture'))

    def test_reply_says_textured_only_when_blender_found_a_texture(self):
        self.textured = True
        self.say(f'"{self.image}"')
        self.assertIn("It has UVs, a material and a texture.", self.say("yes")["text"])

    def test_reply_reports_a_texture_failure(self):
        self.texture_error = "Traceback (most recent call last):\nRuntimeError: CUDA out of memory"
        self.say(f'"{self.image}"')
        text = self.say("yes")["text"]
        self.assertIn("Texturing failed on Kaggle (RuntimeError: CUDA out of memory)", text)
        self.assertIn("untextured geometry", text)

    def test_no_uploads_nothing(self):
        self.say(f'"{self.image}"')
        self.assertIn("not uploaded", self.say("no")["text"])
        self.image_to_blend.assert_not_called()

    def test_another_request_drops_the_consent_question(self):
        self.say(f'"{self.image}"')
        self.say("make a red cube")
        self.say("yes")
        self.image_to_blend.assert_not_called()

    def test_kaggle_failure_does_not_fall_back_to_the_public_space(self):
        self.image_to_blend.side_effect = ImageToBlendError("the Kaggle run failed")
        self.say(f'"{self.image}"')
        self.assertIn("Kaggle run failed", self.say("yes")["text"])
        self.assertEqual(self.image_to_blend.call_count, 1)


if __name__ == "__main__":
    unittest.main()
