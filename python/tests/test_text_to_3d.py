"""Text-to-3D route: prompt detection, kernel preparation, and the chat flow (no network, no GPU)."""

import base64
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fake_runner import FakeRunner  # noqa: E402
from studio_agent import kaggle_backend, text_to_3d  # noqa: E402
from studio_agent.agent import Agent, TEXTURE_ENV  # noqa: E402
from studio_agent.image_to_blend import ImageToBlendError  # noqa: E402


class PromptDetectionTests(unittest.TestCase):
    def test_explicit_forms(self):
        cases = {
            "generate a 3D model of a medieval treasure chest": "medieval treasure chest",
            "please make me a 3d mesh of an owl.": "owl",
            "text to 3d: red dragon sitting on a table": "red dragon sitting on a table",
            "Text-to-3D a teapot": "teapot",
        }
        for text, expected in cases.items():
            self.assertEqual(text_to_3d.explicit_prompt(text), expected, text)

    def test_rule_requests_are_not_explicit(self):
        for text in ("make a red cube", "make a table", "export glb", "delete the cube", "hello"):
            self.assertIsNone(text_to_3d.explicit_prompt(text), text)

    def test_implicit_needs_a_verb_and_a_subject(self):
        self.assertEqual(text_to_3d.implicit_prompt("create a wooden rocking horse"), "wooden rocking horse")
        for text in ("hello there", "what can you do", "make it", "create something", "make"):
            self.assertIsNone(text_to_3d.implicit_prompt(text), text)

    def test_prompt_is_bounded(self):
        prompt = text_to_3d.explicit_prompt("text to 3d: " + "very " * 500 + "long")
        self.assertLessEqual(len(prompt), text_to_3d.MAX_PROMPT_CHARS)


@mock.patch.dict(os.environ, {"KAGGLE_USERNAME": "tester"})
class KernelPreparationTests(unittest.TestCase):
    def prepare(self, textured, prompt='a "quoted" owl\\n with é'):
        with tempfile.TemporaryDirectory() as tmp:
            kernel = text_to_3d.prepare_kernel(prompt, Path(), Path(tmp), "run123", textured)
            script = (Path(tmp) / text_to_3d.SCRIPT_NAME).read_text(encoding="utf-8")
            meta = (Path(tmp) / "kernel-metadata.json").read_text(encoding="utf-8")
        values = dict(re.findall(r'^(RUN_ID|PROMPT_B64|IMAGE_KERNEL_B64) = "([^"]*)"', script, flags=re.M))
        return kernel, script, meta, values

    def test_script_carries_prompt_and_run_id(self):
        kernel, script, meta, values = self.prepare(textured=True)
        compile(script, "kernel", "exec")
        self.assertEqual(kernel, "tester/hunyuan3d-text")
        self.assertIn('"is_private": true', meta)
        self.assertEqual(values["RUN_ID"], "run123")
        self.assertEqual(base64.b64decode(values["PROMPT_B64"]).decode("utf-8"), 'a "quoted" owl\\n with é')

    def test_second_stage_follows_the_texture_choice(self):
        for textured, path in (
                (True, kaggle_backend.TEXTURED_KERNEL_DIR / kaggle_backend.TEXTURED_SCRIPT_NAME),
                (False, kaggle_backend.KERNEL_DIR / kaggle_backend.SCRIPT_NAME)):
            values = self.prepare(textured)[3]
            stage = base64.b64decode(values["IMAGE_KERNEL_B64"]).decode("utf-8")
            self.assertEqual(stage, path.read_text(encoding="utf-8"))
            # The lines the kernel substitutes at run time must exist exactly once.
            self.assertEqual(len(re.findall(r'^TEST_IMAGE_B64 = "[^"]*"', stage, flags=re.M)), 1)
            self.assertEqual(len(re.findall(r'^RUN_ID = "[^"]*"', stage, flags=re.M)), 1)


@mock.patch.dict(os.environ, {"KAGGLE_USERNAME": "tester"})
class KaggleRunTests(unittest.TestCase):
    def cli(self, status):
        state = {}

        def call(args):
            if args[1] == "push":
                script = (Path(args[3]) / text_to_3d.SCRIPT_NAME).read_text(encoding="utf-8")
                state["run_id"] = re.search(r'^RUN_ID = "([^"]*)"', script, flags=re.M).group(1)
                return "Kernel version 1 successfully pushed."
            if args[1] == "status":
                self.assertEqual(args[2], "tester/hunyuan3d-text")
                return status
            out = Path(args[args.index("-p") + 1])
            (out / "run_id.txt").write_text(state["run_id"], encoding="utf-8")
            (out / "output.glb").write_bytes(b"glTF" + bytes(4096))
            return ""
        return call

    def test_glb_is_copied_from_the_text_kernel(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "owl.glb"
            text_to_3d.generate_glb("owl", out, textured=True, cli=self.cli("COMPLETE"), sleep=lambda _: None)
            self.assertEqual(out.read_bytes()[:4], b"glTF")

    def test_failed_run_is_an_error_and_leaves_no_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "owl.glb"
            with self.assertRaises(ImageToBlendError):
                text_to_3d.generate_glb("owl", out, cli=self.cli("ERROR"), sleep=lambda _: None)
            self.assertFalse(out.exists())


class ChatFlowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.runner = FakeRunner(tmp.name)
        self.agent = Agent(self.runner)
        self.runs = []
        self.imported = []

        def generate(prompt, glb_out, textured=True):
            self.runs.append((prompt, textured))
            glb_out.write_bytes(b"glTF" + bytes(4096))

        def convert(glb, blend):
            blend.write_bytes(b"BLENDER")
            return 1234, True

        def add(glb):
            self.imported.append(glb)
            return None, "It was added to the scene."

        self.agent._add_to_scene = add
        for patcher in (mock.patch.object(text_to_3d, "generate_glb", generate),
                        mock.patch.object(text_to_3d, "glb_to_blend", convert),
                        mock.patch.object(text_to_3d, "is_configured", return_value=True),
                        mock.patch.dict(os.environ, {TEXTURE_ENV: ""})):
            patcher.start()
            self.addCleanup(patcher.stop)

    def say(self, text):
        return self.agent.handle_chat("1", text, lambda _: None)

    def test_nothing_is_sent_before_yes(self):
        reply = self.say("generate a 3D model of a treasure chest")
        self.assertIn("Reply 'yes'", reply["text"])
        self.assertEqual(self.runs, [])

    def test_yes_generates_saves_and_imports(self):
        self.say("generate a 3D model of a treasure chest")
        reply = self.say("yes")
        self.assertEqual(self.runs, [("treasure chest", True)])
        self.assertIn("1234 polygons", reply["text"])
        self.assertTrue(Path(reply["artifacts"]["exports"]["blend"]).is_file())
        self.assertEqual(len(self.imported), 1)

    def test_no_cancels(self):
        self.say("text to 3d: owl")
        self.assertIn("Nothing was sent", self.say("no")["text"])
        self.assertEqual(self.runs, [])

    def test_another_request_drops_the_offer(self):
        self.say("text to 3d: owl")
        self.say("make a cube")
        self.say("yes")
        self.assertEqual(self.runs, [])

    def test_subject_with_a_rule_word_is_generated_not_built_from_primitives(self):
        reply = self.say("generate a 3d model of a dragon on a table")
        self.assertIn("dragon on a table", reply["text"])
        self.assertEqual(self.runner.objects, [])

    def test_free_form_create_is_offered_after_the_rules(self):
        self.assertIn('"wooden rocking horse"', self.say("create a wooden rocking horse")["text"])

    def test_primitives_still_use_the_rules(self):
        self.assertIn("Verified 1 object(s)", self.say("make a red cube")["text"])
        self.assertIsNone(self.agent.text3d.pending)

    def test_torus_is_a_primitive_not_a_generation_request(self):
        self.assertIn("Verified 1 object(s)", self.say("make a torus")["text"])
        self.assertIsNone(self.agent.text3d.pending)

    def test_shape_only(self):
        self.say("text to 3d: owl, shape only")
        self.say("yes")
        self.assertFalse(self.runs[0][1])

    def test_unconfigured_explains_or_falls_back(self):
        with mock.patch.object(text_to_3d, "is_configured", return_value=False):
            self.assertIn("not set up", self.say("text to 3d: owl")["text"])
            self.assertIn("I can create", self.say("create a rocking horse")["text"])
        self.assertIsNone(self.agent.text3d.pending)

    def test_backend_failure_is_reported(self):
        def fail(prompt, glb_out, textured=True):
            raise ImageToBlendError("quota exhausted")

        with mock.patch.object(text_to_3d, "generate_glb", fail):
            self.say("text to 3d: owl")
            self.assertIn("quota exhausted", self.say("yes")["text"])


if __name__ == "__main__":
    unittest.main()
