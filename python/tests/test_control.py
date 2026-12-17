"""Pause, resume, interrupt and manual takeover (studio_agent.control)."""

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from studio_agent.control import Controller  # noqa: E402

WAIT = 15


class ScriptedAgent:
    """handle_chat runs the function registered for the request text."""

    def __init__(self, workspace):
        self.workspace = Path(workspace)
        self.pending = None
        self.pending_image = None
        self.scripts = {}
        self.runner = mock.Mock()
        self.runner.available.return_value = True
        self.runner.blender_exe = "blender"
        self.runner.scene_path = self.workspace / "scene.blend"
        self.runner.run.return_value = {"objects": [{"name": "Cube"}]}

    def handle_chat(self, request_id, text, emit):
        try:
            return self.scripts[text](emit)
        except Exception as exc:  # same contract as Agent.handle_chat
            return {"text": f"Could not complete the request: {exc}"}


class ControllerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.agent = ScriptedAgent(self.dir)
        self.messages = []
        self.changed = threading.Condition()
        self.ctl = Controller(self._write, lambda: self.agent)
        self.addCleanup(self.ctl.close)
        self.ctl.handle({"type": "control", "action": "status"})
        self.entered = threading.Event()
        self.gate = threading.Event()
        self.addCleanup(self.gate.set)

    def _write(self, message):
        with self.changed:
            self.messages.append(message)
            self.changed.notify_all()

    def wait_for(self, predicate):
        with self.changed:
            found = self.changed.wait_for(lambda: [m for m in self.messages if predicate(m)], WAIT)
        self.assertTrue(found, self.messages)
        return found[0]

    def wait_state(self, state):
        return self.wait_for(lambda m: m.get("state") == state)

    def wait_reply(self, request_id):
        return self.wait_for(lambda m: m["type"] == "reply" and m["id"] == request_id)

    def chat(self, request_id, text):
        def handler(msg):
            result = self.ctl.run_chat(self.agent, msg["id"], msg["text"],
                                       lambda e: self._write(dict(e, type="progress", id=msg["id"])))
            self._write({"type": "reply", "id": msg["id"], **result})
        self.ctl.submit(handler, {"type": "chat", "id": request_id, "text": text})

    def act(self, action, request_id=""):
        self.ctl.handle({"type": "control", "action": action, "id": request_id})

    def two_phase(self, emit):
        emit({"phase": "ACT", "text": "first"})
        self.entered.set()
        self.gate.wait(WAIT)
        emit({"phase": "VERIFY", "text": "second"})
        return {"text": "done"}

    def test_pause_holds_at_the_next_phase_until_resume(self):
        self.agent.scripts["go"] = self.two_phase
        self.chat("1", "go")
        self.assertTrue(self.entered.wait(WAIT))
        self.act("pause")
        self.wait_state("pausing")
        self.gate.set()
        self.wait_state("paused")
        time.sleep(0.3)
        self.assertFalse([m for m in self.messages if m.get("phase") == "VERIFY"])
        self.act("resume")
        self.assertEqual(self.wait_reply("1")["text"], "done")
        self.assertTrue([m for m in self.messages if m.get("phase") == "VERIFY"])

    def test_interrupt_while_paused_restores_the_scene(self):
        (self.dir / "scene.blend").write_bytes(b"before")

        def task(emit):
            (self.dir / "scene.blend").write_bytes(b"half done")
            (self.dir / "scene.json").write_text("{}")
            return self.two_phase(emit)

        self.agent.scripts["go"] = task
        self.agent.pending = object()
        self.chat("1", "go")
        self.assertTrue(self.entered.wait(WAIT))
        self.act("pause")
        self.gate.set()
        self.wait_state("paused")
        self.act("interrupt")
        self.assertIn("Interrupted", self.wait_reply("1")["text"])
        self.assertEqual((self.dir / "scene.blend").read_bytes(), b"before")
        self.assertFalse((self.dir / "scene.json").exists())
        self.assertIsNone(self.agent.pending)

    def test_interrupt_kills_the_running_subprocess(self):
        marker = self.dir / "started"

        def task(emit):
            emit({"phase": "ACT", "text": "slow"})
            subprocess.run([sys.executable, "-I", "-c",
                            "import sys, time, pathlib; pathlib.Path(sys.argv[1]).touch(); time.sleep(120)",
                            str(marker)], capture_output=True)
            raise RuntimeError("process ended without a result")

        self.agent.scripts["go"] = task
        self.chat("1", "go")
        deadline = time.monotonic() + WAIT
        while not marker.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertTrue(marker.exists())
        started = time.monotonic()
        self.act("interrupt")
        self.assertIn("Interrupted", self.wait_reply("1")["text"])
        self.assertLess(time.monotonic() - started, WAIT)

    def test_pause_holds_before_a_new_subprocess(self):
        marker = self.dir / "ran"

        def task(emit):
            self.entered.set()
            self.gate.wait(WAIT)
            subprocess.run([sys.executable, "-I", "-c", "import sys, pathlib; pathlib.Path(sys.argv[1]).touch()",
                            str(marker)], check=True)
            return {"text": "done"}

        self.agent.scripts["go"] = task
        self.chat("1", "go")
        self.assertTrue(self.entered.wait(WAIT))
        self.act("pause")
        self.gate.set()
        self.wait_state("paused")
        self.assertFalse(marker.exists())
        self.act("resume")
        self.wait_reply("1")
        self.assertTrue(marker.exists())

    def test_interrupt_drops_queued_requests_but_not_later_ones(self):
        ran = []
        self.agent.scripts["go"] = self.two_phase
        self.agent.scripts["queued"] = lambda emit: ran.append("queued") or {"text": "no"}
        self.agent.scripts["later"] = lambda emit: {"text": "later ran"}
        self.chat("1", "go")
        self.assertTrue(self.entered.wait(WAIT))
        self.chat("2", "queued")
        self.act("interrupt")
        self.gate.set()
        self.assertIn("before it started", self.wait_reply("2")["text"])
        self.assertEqual(ran, [])
        self.chat("3", "later")
        self.assertEqual(self.wait_reply("3")["text"], "later ran")

    def test_controls_while_idle_change_nothing(self):
        self.act("pause")
        self.act("interrupt")
        self.assertEqual(self.ctl.state, "idle")
        self.agent.scripts["go"] = lambda emit: {"text": "ok"}
        self.chat("1", "go")
        self.assertEqual(self.wait_reply("1")["text"], "ok")

    def test_popen_is_restored_after_a_task(self):
        original = subprocess.Popen
        self.agent.scripts["go"] = lambda emit: {"text": "ok"}
        self.chat("1", "go")
        self.wait_reply("1")
        self.assertIs(subprocess.Popen, original)

    def test_unknown_action_is_an_error(self):
        self.act("explode", "9")
        self.assertEqual(self.wait_for(lambda m: m["type"] == "error")["id"], "9")

    def test_no_state_messages_before_the_client_asks(self):
        messages = []
        ctl = Controller(messages.append, lambda: self.agent)
        self.agent.scripts["go"] = lambda emit: {"text": "ok"}
        ctl.submit(lambda msg: ctl.run_chat(self.agent, "1", "go", lambda e: None), {"type": "chat"})
        ctl.close()
        self.assertEqual(messages, [])

    def test_takeover_opens_the_scene_and_blocks_chat_until_handback(self):
        (self.dir / "scene.blend").write_bytes(b"scene")
        (self.dir / "scene.json").write_text("{}")
        editor = mock.Mock()
        editor.poll.return_value = None
        ran = []
        self.agent.scripts["go"] = lambda emit: ran.append(1) or {"text": "ran"}
        with mock.patch("studio_agent.control.subprocess.Popen", return_value=editor) as popen:
            self.act("takeover", "t1")
            self.assertIn("You have control", self.wait_reply("t1")["text"])
        self.assertEqual(popen.call_args[0][0], ["blender", str(self.dir / "scene.blend")])
        self.assertEqual(self.ctl.state, "manual")

        self.chat("1", "go")
        self.assertIn("manual control", self.wait_reply("1")["text"])
        self.assertEqual(ran, [])

        self.act("handback", "h1")
        self.assertIn("still open", self.wait_reply("h1")["text"])
        self.assertEqual(self.ctl.state, "manual")

        editor.poll.return_value = 0
        self.act("handback", "h2")
        done = self.wait_reply("h2")
        self.assertIn("1 object(s): Cube", done["text"])
        self.assertEqual(done["artifacts"]["scene_json"], str(self.dir / "scene.json"))
        self.chat("2", "go")
        self.assertEqual(self.wait_reply("2")["text"], "ran")

    def test_takeover_interrupts_a_running_task(self):
        (self.dir / "scene.blend").write_bytes(b"before")
        self.agent.scripts["go"] = self.two_phase
        self.chat("1", "go")
        self.assertTrue(self.entered.wait(WAIT))
        editor = mock.Mock()
        opened = threading.Event()
        self.ctl._open_editor = lambda msg: opened.set()
        self.act("takeover", "t1")
        self.gate.set()
        self.assertIn("Interrupted", self.wait_reply("1")["text"])
        self.assertTrue(opened.wait(WAIT))
        self.assertEqual(self.ctl.state, "manual")
        del editor

    def test_failed_takeover_gives_control_back(self):
        self.agent.runner.available.return_value = False
        self.act("takeover", "t1")
        self.assertIn("Could not hand the scene over", self.wait_reply("t1")["text"])
        self.assertEqual(self.ctl.state, "idle")


class ProcessTests(unittest.TestCase):
    """The real entry point over a real pipe: control messages must get through while stdin is being read."""

    def test_control_round_trip_over_pipes(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            code = ("import sys, subprocess; sys.path.insert(0, sys.argv[1]);"
                    "from studio_agent import __main__ as m\n"
                    "class A:\n"
                    "    from pathlib import Path as P\n"
                    "    workspace = P(sys.argv[2]); pending = None; pending_image = None\n"
                    "    def handle_chat(self, i, t, emit):\n"
                    "        emit({'phase': 'ACT', 'text': 'sleeping'})\n"
                    "        subprocess.run([sys.executable, '-I', '-c', t], capture_output=True)\n"
                    "        return {'text': 'finished'}\n"
                    "m.get_agent = lambda: A()\n"
                    "raise SystemExit(m.main())\n")
            proc = subprocess.Popen([sys.executable, "-I", "-c", code, str(root), tmp], text=True,
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            watchdog = threading.Timer(60, proc.kill)
            watchdog.start()
            try:
                def send(message):
                    proc.stdin.write(json.dumps(message) + "\n")
                    proc.stdin.flush()

                def read_until(predicate):
                    for line in proc.stdout:
                        message = json.loads(line)
                        if predicate(message):
                            return message
                    self.fail("the agent process ended first")

                send({"type": "control", "action": "status"})
                read_until(lambda m: m.get("state") == "idle")
                send({"type": "chat", "id": "1", "text": "import time; time.sleep(120)"})
                read_until(lambda m: m["type"] == "progress")
                time.sleep(1.0)
                send({"type": "control", "action": "interrupt"})
                done = read_until(lambda m: m["type"] == "reply")
                self.assertIn("Interrupted", done["text"])
                proc.stdin.close()
                proc.stdout.read()
                self.assertEqual(proc.wait(WAIT), 0)
            finally:
                watchdog.cancel()
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
                proc.stdout.close()


if __name__ == "__main__":
    unittest.main()
