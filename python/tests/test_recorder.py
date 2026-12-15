"""Session recording and playback (M6). No Blender needed: artifacts are plain files here."""

import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from studio_agent.playback import main as playback_main  # noqa: E402
from studio_agent.recorder import SessionRecorder, load_steps  # noqa: E402


class RecorderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _artifact(self, name, text):
        path = self.ws / name
        path.write_text(text, encoding="utf-8")
        return str(path)

    def test_records_steps_with_copied_artifacts(self):
        rec = SessionRecorder(self.ws, session_id="s1")
        scene = self._artifact("scene.json", '{"meshes": []}')
        render = self._artifact("preview.png", "png-bytes")
        phases = [{"phase": "OBSERVE", "text": "Reading the scene"}]
        step = rec.record("1", "make a cube", phases, {"text": "Created a cube.", "artifacts": {"render": render, "scene_json": scene}})
        self.assertEqual(step["step"], 1)
        self.assertTrue(Path(step["artifacts"]["scene_json"]).exists())
        self.assertIn("step-001", step["artifacts"]["render"])

        # The copy survives after the working file changes.
        Path(scene).write_text("changed", encoding="utf-8")
        self.assertEqual(Path(step["artifacts"]["scene_json"]).read_text(encoding="utf-8"), '{"meshes": []}')

        steps = load_steps(rec.dir)
        self.assertEqual([s["request"] for s in steps], ["make a cube"])
        self.assertEqual(steps[0]["phases"], phases)

    def test_step_numbers_continue_after_reopen(self):
        SessionRecorder(self.ws, session_id="s2").record("1", "a", [], {"text": "x"})
        rec = SessionRecorder(self.ws, session_id="s2")
        step = rec.record("2", "b", [], {"text": "y"})
        self.assertEqual(step["step"], 2)
        self.assertEqual(len(load_steps(rec.dir)), 2)

    def test_missing_artifact_is_skipped_not_fatal(self):
        rec = SessionRecorder(self.ws, session_id="s3")
        step = rec.record("1", "a", [], {"text": "x", "artifacts": {"render": str(self.ws / "gone.png")}})
        self.assertEqual(step["artifacts"], {})

    def test_playback_lists_and_shows_one_step(self):
        rec = SessionRecorder(self.ws, session_id="s4")
        rec.record("1", "first", [{"phase": "ACT", "text": "Create 1 cube"}], {"text": "done one"})
        rec.record("2", "second", [], {"text": "done two"})
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(playback_main([str(rec.dir)]), 0)
        self.assertIn("request: first", out.getvalue())
        self.assertIn("request: second", out.getvalue())
        out = io.StringIO()
        with redirect_stdout(out):
            playback_main([str(rec.dir), "--step", "2"])
        self.assertIn("done two", out.getvalue())
        self.assertNotIn("done one", out.getvalue())


if __name__ == "__main__":
    unittest.main()
