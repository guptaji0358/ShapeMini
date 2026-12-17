"""Live Blender control: client and chat flow against a fake socket server, then the real add-on
server inside a headless Blender (skipped when Blender or the add-on is not installed)."""

import glob
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fake_runner import FakeRunner  # noqa: E402
from studio_agent.agent import Agent  # noqa: E402
from studio_agent.blender_runner import BlenderError, find_blender  # noqa: E402
from studio_agent.live_blender import LiveBlenderRunner, LiveRouter, execute  # noqa: E402


class OneShotServer:
    """Answers each connection with the next canned bytes and keeps the requests it saw."""

    def __init__(self, *answers):
        self.sock = socket.create_server(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        self.requests = []
        self.thread = threading.Thread(target=self._serve, args=(answers,), daemon=True)
        self.thread.start()

    def _serve(self, answers):
        for answer in answers:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            with conn:
                buf = b""
                while b"\0" not in buf:
                    buf += conn.recv(4096)
                self.requests.append(json.loads(buf[:-1]))
                for i in range(0, len(answer), 7):  # split, so the client must reassemble
                    conn.sendall(answer[i:i + 7])

    def close(self):
        self.sock.close()


def ok(result):
    return json.dumps({"status": "ok", "result": result}).encode() + b"\0"


class ClientTests(unittest.TestCase):
    def serve(self, *answers):
        server = OneShotServer(*answers)
        self.addCleanup(server.close)
        return server

    def test_sends_the_addon_protocol_and_returns_the_result(self):
        server = self.serve(ok({"a": 1}))
        self.assertEqual(execute("result = {'a': 1}", "127.0.0.1", server.port, 5), {"a": 1})
        self.assertEqual(server.requests, [{"type": "execute", "code": "result = {'a': 1}", "strict_json": True}])

    def test_error_status_raises_with_the_last_traceback_line(self):
        answer = json.dumps({"status": "error", "message": "Traceback:\n  ...\nValueError: nope"}).encode() + b"\0"
        server = self.serve(answer)
        with self.assertRaisesRegex(BlenderError, "^ValueError: nope$"):
            execute("x", "127.0.0.1", server.port, 5)

    def test_truncated_answer_is_an_error(self):
        server = self.serve(b'{"status": "ok"')
        with self.assertRaisesRegex(BlenderError, "complete answer"):
            execute("x", "127.0.0.1", server.port, 5)

    def test_nothing_listening(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            with self.assertRaisesRegex(BlenderError, "Cannot reach Blender"):
                execute("x", "127.0.0.1", s.getsockname()[1], 1)

    def test_only_this_computer(self):
        with self.assertRaisesRegex(BlenderError, "Refusing"):
            execute("x", "example.com", 9876, 1)

    def test_unsupported_operation_is_refused_before_anything_is_sent(self):
        with tempfile.TemporaryDirectory() as tmp:
            runner = LiveBlenderRunner(Path(tmp), ("127.0.0.1", 1))
            runner.token = "t"
            with self.assertRaisesRegex(BlenderError, "'rig' is not supported"):
                runner.run([{"op": "rig"}])
            with self.assertRaisesRegex(BlenderError, "'animate' is not supported"):
                runner.run([], animate={"frames": 10})

    def test_no_changes_before_the_claim(self):
        with tempfile.TemporaryDirectory() as tmp:
            runner = LiveBlenderRunner(Path(tmp), ("127.0.0.1", 1))
            with self.assertRaisesRegex(BlenderError, "not been confirmed"):
                runner.run([{"op": "delete", "names": ["Cube"]}])


class StubLiveRunner(FakeRunner):
    def __init__(self, workspace):
        super().__init__(workspace)
        self.claimed = False

    def describe(self):
        return {"objects": [{"name": "Camera"}], "file": "C:/work/room.blend", "scene": "Scene", "version": "5.3.1"}

    def claim(self):
        self.claimed = True
        return self.describe()


class RouterTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.headless = FakeRunner(tmp.name)
        self.live = StubLiveRunner(tmp.name)
        self.agent = Agent(self.headless)
        self.router = LiveRouter(self.agent, make_runner=lambda ws: self.live)

    def say(self, text):
        return self.router.handle_chat("1", text, lambda e: None)["text"]

    def test_connect_asks_first_and_names_what_is_open(self):
        text = self.say("connect to Blender")
        self.assertIn("C:/work/room.blend", text)
        self.assertIn("Reply 'yes'", text)
        self.assertFalse(self.live.claimed)
        self.assertIs(self.agent.runner, self.headless)

    def test_yes_switches_the_agent_to_the_live_scene(self):
        self.say("connect to blender")
        self.assertIn("Connected", self.say("yes"))
        self.say("make a cube")
        self.assertEqual([o["name"] for o in self.live.objects], ["Cube"])
        self.assertEqual(self.headless.objects, [])

    def test_no_keeps_the_headless_scene(self):
        self.say("connect to blender")
        self.assertIn("Cancelled", self.say("no"))
        self.assertIs(self.agent.runner, self.headless)

    def test_another_request_withdraws_the_offer(self):
        self.say("connect to blender")
        self.say("make a cube")
        self.say("yes")
        self.assertFalse(self.live.claimed)
        self.assertEqual(self.live.objects, [])

    def test_disconnect_restores_the_runner_and_retries(self):
        iterations = self.agent.max_iterations
        self.say("connect to blender")
        self.say("yes")
        self.assertEqual(self.agent.max_iterations, 1)
        self.assertIn("Disconnected", self.say("disconnect blender"))
        self.assertIs(self.agent.runner, self.headless)
        self.assertEqual(self.agent.max_iterations, iterations)

    def test_pending_delete_does_not_cross_scenes(self):
        self.say("make a cube")
        self.say("delete the cube")
        self.assertIsNotNone(self.agent.pending)
        self.say("connect to blender")
        self.assertIsNone(self.agent.pending)

        self.say("yes")
        self.say("make a cube")
        self.say("delete the cube")
        self.say("disconnect blender")
        self.say("yes")
        self.assertEqual(len(self.headless.objects), 1)
        self.assertEqual(len(self.live.objects), 1)

    def test_unreachable_blender_is_explained(self):
        def fail():
            raise BlenderError("Cannot reach Blender at localhost:9876.")
        self.live.describe = fail
        self.assertIn("Cannot reach Blender", self.say("connect to blender"))


def _addon_dir():
    pattern = os.path.expandvars(r"%APPDATA%\Blender Foundation\Blender\*\extensions\lab_blender_org\mcp")
    found = sorted(glob.glob(pattern), reverse=True)
    return found[0] if found else None


BLENDER, ADDON = find_blender(), _addon_dir()

# Loads the add-on's own server modules (without registering the add-on) and serves until killed.
_SERVE = r'''
import sys, types
addon, port = sys.argv[sys.argv.index("--") + 1:]
pkg = types.ModuleType("ai3d_mcp_addon"); pkg.__path__ = [addon]; sys.modules["ai3d_mcp_addon"] = pkg
from ai3d_mcp_addon import mcp_to_blender_server as server
server.start("127.0.0.1", int(port))
print("AI3D_READY", flush=True)
while True:
    server.poll_blocking()
'''


@unittest.skipUnless(BLENDER and ADDON, "Blender or its MCP add-on is not installed")
class RealAddonTests(unittest.TestCase):
    """The real add-on protocol and real bpy, in a throwaway headless Blender on a free port."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        script = self.tmp / "serve.py"
        script.write_text(_SERVE, encoding="utf-8")
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        log = open(self.tmp / "blender.log", "w+", encoding="utf-8", errors="replace")
        proc = subprocess.Popen([BLENDER, "-b", "--factory-startup", "-noaudio", "--python", str(script),
                                 "--", ADDON, str(port)], stdout=log, stderr=subprocess.STDOUT)

        def stop():
            proc.kill()
            proc.wait()
            log.close()
        self.addCleanup(stop)
        deadline = time.monotonic() + 120
        while "AI3D_READY" not in (self.tmp / "blender.log").read_text(encoding="utf-8", errors="replace"):
            if proc.poll() is not None or time.monotonic() > deadline:
                tail = (self.tmp / "blender.log").read_text(encoding="utf-8", errors="replace")[-1500:]
                self.fail(f"the add-on server did not start (exit code {proc.poll()}):\n{tail}")
            time.sleep(0.2)
        self.address = ("127.0.0.1", port)
        workspace = self.tmp / "workspace"
        workspace.mkdir()
        self.agent = Agent(FakeRunner(workspace))
        self.router = LiveRouter(self.agent, make_runner=lambda ws: LiveBlenderRunner(ws, self.address, 60))

    def say(self, text):
        return self.router.handle_chat("1", text, lambda e: None)

    def bpy(self, code):
        return execute("import bpy\n" + code, *self.address, 60)

    def names(self):
        return set(self.bpy("result = {'n': [o.name for o in bpy.context.scene.objects]}")["n"])

    def test_chat_changes_the_open_scene(self):
        start = self.names()
        self.assertIn("Reply 'yes'", self.say("connect to blender")["text"])
        self.assertIn("Connected", self.say("yes")["text"])
        self.assertEqual(self.names(), start)

        reply = self.say("make a red sphere")
        self.assertIn("Verified 1 object(s)", reply["text"], reply["text"])
        self.assertEqual(self.names(), start | {"Sphere"})
        color = self.bpy("result = {'c': list(bpy.data.objects['Sphere'].active_material.diffuse_color)}")["c"]
        self.assertAlmostEqual(color[0], 0.8, places=3)
        meshes = json.loads(Path(reply["artifacts"]["scene_json"]).read_text(encoding="utf-8"))["meshes"]
        self.assertIn("Sphere", {m["name"] for m in meshes})

        out = self.say("export glb")
        self.assertTrue(Path(out["artifacts"]["exports"]["glb"]).read_bytes().startswith(b"glTF"), out["text"])

        self.assertIn("Reply 'yes'", self.say("delete the sphere")["text"])
        self.assertIn("Sphere", self.names())
        self.say("yes")
        self.assertEqual(self.names(), start)

    def test_edit_mode_is_left_alone(self):
        self.say("connect to blender")
        self.say("yes")
        start = self.names()
        self.bpy("bpy.context.view_layer.objects.active = bpy.data.objects['Cube']\n"
                 "bpy.ops.object.mode_set(mode='EDIT')")
        self.assertIn("Object Mode", self.say("make a cone")["text"])
        self.assertEqual(self.names(), start)

    def test_loading_another_file_revokes_the_confirmation(self):
        other = (self.tmp / "other.blend").as_posix()
        self.bpy(f"bpy.ops.wm.save_as_mainfile(filepath={other!r}, copy=True)")
        self.say("connect to blender")
        self.say("yes")
        self.bpy(f"bpy.ops.wm.open_mainfile(filepath={other!r}, load_ui=False)")
        start = self.names()
        self.assertIn("different file or scene", self.say("make a cone")["text"])
        self.assertEqual(self.names(), start)

    def test_name_used_by_another_scene_is_not_touched(self):
        self.say("connect to blender")
        self.say("yes")
        self.bpy("other = bpy.data.scenes.new('Other')\n"
                 "other.collection.objects.link(bpy.data.objects.new('Cone', None))")
        self.assertIn("already uses the name", self.say("make a cone")["text"])
        self.assertTrue(self.bpy("result = {'k': 'Cone' in bpy.data.objects}")["k"])


if __name__ == "__main__":
    unittest.main()
