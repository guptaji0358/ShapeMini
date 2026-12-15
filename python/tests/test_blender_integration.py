"""End-to-end: the real agent loop against headless Blender. Skipped when Blender is not installed."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from studio_agent.agent import Agent  # noqa: E402
from studio_agent.blender_runner import BlenderRunner, find_blender  # noqa: E402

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


if __name__ == "__main__":
    unittest.main()
