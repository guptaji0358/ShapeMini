"""GUI control (studio_agent/visual): pixels, task matching, action validation, chat routing, real Blender."""

import os
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from studio_agent.blender_runner import BlenderRunner, find_blender  # noqa: E402
from studio_agent.visual import chat, pixels, tasks, vision  # noqa: E402
from studio_agent.visual.session import Observation  # noqa: E402


def write_png(path, rows, filter_type=0):
    """rows: list of lists of (r, g, b). Encodes with PNG filter 0 (none) or 2 (up)."""
    out, prev = bytearray(), bytes(len(rows[0]) * 3)
    for row in rows:
        flat = bytes(v for px in row for v in px)
        out.append(filter_type)
        out += flat if filter_type == 0 else bytes((a - b) & 255 for a, b in zip(flat, prev))
        prev = flat

    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    header = struct.pack(">IIBBBBB", len(rows[0]), len(rows), 8, 2, 0, 0, 0)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
                     + chunk(b"IDAT", zlib.compress(bytes(out))) + chunk(b"IEND", b""))
    return path


GREY, ORANGE = (60, 60, 60), (255, 160, 40)


def flat(colour, size=20):
    return [[colour] * size for _ in range(size)]


class FakeGui:
    """Stands in for BlenderGui: returns prepared observations in order and records the input."""

    def __init__(self, observations):
        self.observations = list(observations)
        self.actions = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def act(self, actions):
        self.actions.extend(actions)

    def observe(self):
        return self.observations.pop(0)


class FakeClient:
    label = "fake (model)"

    def __init__(self, answers, url="https://example.invalid/v1"):
        self.answers, self.url, self.calls = list(answers), url, []

    def complete(self, messages):
        self.calls.append(messages)
        return self.answers.pop(0)


def state(**changes):
    base = {"size": [200, 200], "viewport": [0, 0, 20, 20], "shading": "SOLID", "perspective": "PERSP",
            "view_rotation": [1, 0, 0, 0], "active": None,
            "objects": [{"name": "Sphere", "type": "MESH", "selected": False, "screen": [10, 10], "box": [5, 5, 15, 15]}]}
    return {**base, **changes}


class PixelTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def test_reads_filtered_rows(self):
        rows = [[(y, 2 * y, 3 * y)] * 4 for y in range(6)]
        image = pixels.read_png(write_png(self.dir / "a.png", rows, filter_type=2))
        self.assertEqual((image.width, image.height), (4, 6))
        self.assertEqual(image.pixel(3, 5), (5, 10, 15))

    def test_changed_fraction(self):
        before = flat(GREY)
        after = [[(200, 200, 200) if y < 5 else GREY for _ in range(20)] for y in range(20)]
        a = pixels.read_png(write_png(self.dir / "a.png", before))
        b = pixels.read_png(write_png(self.dir / "b.png", after))
        self.assertAlmostEqual(pixels.changed_fraction(a, b, [0, 0, 20, 20]), 0.25)

    def test_orange_is_counted_only_inside_the_box(self):
        image = pixels.read_png(write_png(self.dir / "o.png", flat(ORANGE)))
        self.assertEqual(pixels.orange_pixels(image, [0, 0, 5, 4]), 20)
        self.assertFalse(pixels.is_selection_orange(GREY))
        self.assertFalse(pixels.is_selection_orange((61, 99, 160)))


class TaskTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.grey = write_png(Path(tmp.name) / "grey.png", flat(GREY))
        self.orange = write_png(Path(tmp.name) / "orange.png", flat(ORANGE))

    def gui(self, after_png, **after_state):
        before = Observation(self.grey, state())
        return FakeGui([before, before, Observation(after_png, state(**after_state))])

    def test_match(self):
        self.assertEqual(tasks.match("select Sphere").arg, "Sphere")
        self.assertEqual(tasks.match("click on the Cube.001").arg, "Cube.001")
        self.assertEqual(tasks.match("show the top view").arg, "top")
        self.assertIs(tasks.match("switch to wireframe").run(), tasks.wireframe)
        self.assertIsNone(tasks.match("sculpt a nose on the head"))

    def test_select_needs_an_outline_on_screen(self):
        self.assertTrue(tasks.select(self.gui(self.orange, active="Sphere"), "sphere").ok)
        # Blender saying "selected" is not enough when the screenshot shows no outline.
        self.assertFalse(tasks.select(self.gui(self.grey, active="Sphere"), "sphere").ok)

    def test_select_unknown_object(self):
        with self.assertRaisesRegex(tasks.TaskError, "no visible object called Teapot"):
            tasks.select(self.gui(self.grey), "Teapot")

    def test_wireframe_needs_both_state_and_pixels(self):
        self.assertTrue(tasks.wireframe(self.gui(self.orange, shading="WIREFRAME"), "").ok)
        self.assertFalse(tasks.wireframe(self.gui(self.grey, shading="WIREFRAME"), "").ok)
        self.assertFalse(tasks.wireframe(self.gui(self.orange), "").ok)

    def test_view_checks_the_direction(self):
        front = [0.7071, 0.7071, 0, 0]
        self.assertTrue(tasks.view(self.gui(self.orange, view_rotation=front), "front").ok)
        self.assertFalse(tasks.view(self.gui(self.orange, view_rotation=front), "right").ok)


class ValidateTests(unittest.TestCase):
    def check(self, action):
        return vision.validate(action, 1100, 750)

    def test_accepts_plain_actions(self):
        self.assertEqual(self.check({"type": "click", "x": 50, "y": 60})["button"], "left")
        self.assertEqual(self.check({"type": "key", "key": "z", "mods": ["shift"]})["key"], "Z")

    def test_rejects_unsafe_or_malformed_actions(self):
        for action in ({"type": "click", "x": 50, "y": 10}, {"type": "click", "x": 5000, "y": 100},
                       {"type": "drag", "x": 50, "y": 60, "to_x": 50, "to_y": 5},
                       {"type": "key", "key": "S", "mods": ["ctrl"]}, {"type": "key", "key": "F4", "mods": ["shift"]},
                       {"type": "key", "key": "F3"}, {"type": "key", "key": "Q", "mods": ["ctrl", "shift"]},
                       {"type": "text", "text": "a\nb"}, {"type": "python", "code": "1"}, "click"):
            with self.subTest(action=action), self.assertRaises(tasks.TaskError):
                self.check(action)


class ChatTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ws = Path(tmp.name)
        self.shot = write_png(self.ws / "shot.png", flat(GREY))
        (self.ws / "scene.blend").write_bytes(b"stub")
        self.runner = type("R", (), {"scene_path": self.ws / "scene.blend"})()
        self.opened = 0
        self.events = []

    def control(self, client):
        def factory(scene, shots):
            self.opened += 1
            return FakeGui([Observation(self.shot, state()) for _ in range(5)])
        return chat.VisualControl(self.runner, self.ws, gui_factory=factory, client_factory=lambda: client)

    def answers(self, verified="true"):
        return ['{"actions": [{"type": "key", "key": "TAB"}]}', '{"done": true}',
                '{"verified": %s, "evidence": "edit mode is shown"}' % verified]

    def test_ordinary_messages_are_left_alone(self):
        for text in ("make a red cube", "select Sphere", "export glb", "yes", "use blender to make a window"):
            self.assertIsNone(self.control(None).handle(text, self.events.append), text)

    def test_no_model_configured(self):
        reply = self.control(None).handle("gui: enter edit mode", self.events.append)
        self.assertIn("needs a vision model", reply["text"])
        self.assertEqual(self.opened, 0)

    def test_cloud_model_waits_for_consent(self):
        client = FakeClient(self.answers())
        control = self.control(client)
        self.assertIn("Reply 'yes'", control.handle("gui: enter edit mode", self.events.append)["text"])
        self.assertEqual((self.opened, client.calls), (0, []))
        reply = control.handle("yes", self.events.append)
        self.assertIn("Done and verified", reply["text"])
        self.assertEqual(len(client.calls), 3)

    def test_declined_or_replaced_request_sends_nothing(self):
        client = FakeClient(self.answers())
        control = self.control(client)
        control.handle("gui: enter edit mode", self.events.append)
        self.assertIn("No screenshots were sent", control.handle("no", self.events.append)["text"])
        control.handle("gui: enter edit mode", self.events.append)
        self.assertIsNone(control.handle("make a cube", self.events.append))
        self.assertIsNone(control.handle("yes", self.events.append))
        self.assertEqual(client.calls, [])

    def test_local_model_needs_no_consent(self):
        client = FakeClient(self.answers(), url="http://127.0.0.1:11434/v1/chat/completions")
        reply = self.control(client).handle("In the Blender window, enter edit mode", self.events.append)
        self.assertIn("Done and verified", reply["text"])
        self.assertIn("render", reply["artifacts"])

    def test_model_can_refuse_to_verify(self):
        client = FakeClient(self.answers(verified="false"), url="http://localhost:11434/v1")
        reply = self.control(client).handle("gui: enter edit mode", self.events.append)
        self.assertIn("could not verify", reply["text"])

    def test_blocked_action_stops_the_task(self):
        client = FakeClient(['{"actions": [{"type": "key", "key": "S", "mods": ["ctrl"]}]}'], url="http://localhost/v1")
        reply = self.control(client).handle("gui: save the file", self.events.append)
        self.assertIn("blocked shortcut", reply["text"])

    def test_empty_scene(self):
        (self.ws / "scene.blend").unlink()
        self.assertIn("scene is empty", self.control(None).handle("gui: wireframe", self.events.append)["text"])
        self.assertEqual(self.opened, 0)


# Opens real Blender windows, so it is opt-in: set AI3D_GUI_TESTS=1.
@unittest.skipUnless(os.environ.get("AI3D_GUI_TESTS") == "1" and find_blender(), "set AI3D_GUI_TESTS=1 (opens Blender windows)")
class RealBlenderGuiTests(unittest.TestCase):
    def test_tasks_through_the_chat_entry(self):
        with tempfile.TemporaryDirectory() as tmp:
            runner = BlenderRunner(Path(tmp))
            runner.run([{"op": "add_primitive", "shape": "cube", "name": "Cube", "location": [0, 0, 0.5], "scale": [1, 1, 1]},
                        {"op": "add_primitive", "shape": "sphere", "name": "Sphere", "location": [2.5, 0, 0.5], "scale": [1, 1, 1]}])
            original = runner.scene_path.read_bytes()
            control = chat.VisualControl(runner, Path(tmp), client_factory=lambda: None)
            for text in ("gui: select Sphere", "gui: wireframe", "gui: top view"):
                with self.subTest(text=text):
                    reply = control.handle(text, lambda event: None)
                    self.assertIn("Done and verified", reply["text"])
                    self.assertTrue(Path(reply["artifacts"]["render"]).is_file())
            self.assertEqual(runner.scene_path.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
