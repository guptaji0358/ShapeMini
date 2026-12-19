"""The protocol is UTF-8 both ways in the real agent process, whatever the Windows locale.

On a machine whose locale encoding is already UTF-8 these tests pass with or without the fix.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PYTHON_DIR = Path(__file__).resolve().parents[1]
# The command line of src/core/AgentBridge.cpp. -I ignores PYTHONUTF8 and PYTHONIOENCODING.
BOOTSTRAP = ("import sys, runpy; sys.path.insert(0, sys.argv[1]); "
             "runpy.run_module('studio_agent', run_name='__main__', alter_sys=True)")
SAMPLE = "café – नमस्ते दुनिया – 中文 日本語 ✓ 🧊"


def line(message):
    return (json.dumps(message, ensure_ascii=False) + "\n").encode("utf-8")


class Utf8ProcessTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.workspace = Path(tmp.name)

    def run_agent(self, data):
        env = dict(os.environ, AI3D_WORKSPACE=str(self.workspace))
        env.pop("AI3D_LLM_PROVIDER", None)
        done = subprocess.run([sys.executable, "-I", "-c", BOOTSTRAP, str(PYTHON_DIR)], input=data,
                              capture_output=True, cwd=PYTHON_DIR, env=env, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        # Strict decoding: the output must be valid UTF-8.
        return [json.loads(x) for x in done.stdout.decode("utf-8").splitlines()]

    def test_error_messages_and_ids_are_echoed_exactly(self):
        msgs = self.run_agent(line({"id": SAMPLE, "type": SAMPLE}))
        self.assertEqual(msgs[1], {"type": "error", "id": SAMPLE, "message": f"unknown message type: '{SAMPLE}'"})

    def test_chat_reply_and_recorded_session_keep_the_text(self):
        # "gui: <unknown task>" without a model provider is answered without Blender, Kaggle or an LLM.
        text = f"gui: {SAMPLE} C:\\मेरी फ़ाइलें\\café.txt"
        msgs = self.run_agent(line({"id": SAMPLE, "type": "chat", "text": text}))
        self.assertEqual([m for m in msgs if m["type"] == "error"], [])
        self.assertEqual(msgs[-1]["type"], "reply")
        self.assertEqual(msgs[-1]["id"], SAMPLE)
        steps = list(self.workspace.glob("sessions/*/steps.jsonl"))
        self.assertEqual(len(steps), 1)
        step = json.loads(steps[0].read_bytes().decode("utf-8"))
        self.assertEqual(step["request"], text)
        self.assertEqual(step["request_id"], SAMPLE)
        self.assertEqual(step["reply"], msgs[-1]["text"])

    def test_malformed_bytes_do_not_stop_the_loop(self):
        bad = (b'\xff\xfe\x80 not json\n'
               b'{"id":"1","type":"bad\xc3"}\n')  # truncated two-byte sequence
        msgs = self.run_agent(bad + line({"id": "2", "type": "café"}))
        self.assertEqual([m["type"] for m in msgs], ["status", "error", "error", "error"])
        self.assertEqual(msgs[2]["message"], "unknown message type: 'bad\ufffd'")
        self.assertEqual(msgs[3]["message"], "unknown message type: 'café'")

    def test_lone_surrogate_escape_is_written_back_as_an_escape(self):
        msgs = self.run_agent(b'{"id":"\\udc80","type":"nope"}\n' + line({"id": "2", "type": "nope"}))
        self.assertEqual([m.get("id") for m in msgs[1:]], ["\udc80", "2"])


if __name__ == "__main__":
    unittest.main()
