import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

# Make the studio_agent package importable when run from the python/ folder.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fake_runner import FakeRunner  # noqa: E402
from studio_agent import __main__ as agent_main  # noqa: E402
from studio_agent.agent import Agent  # noqa: E402
from studio_agent.protocol import decode, encode, error, status  # noqa: E402


class ProtocolTests(unittest.TestCase):
    def test_round_trip_keeps_unicode(self):
        msg = {"id": "1", "type": "chat", "text": "cube – 3D ✓"}
        self.assertEqual(decode(encode(msg).strip()), msg)

    def test_encode_is_single_line(self):
        self.assertEqual(encode({"a": "x\ny"}).count("\n"), 1)

    def test_decode_rejects_non_object(self):
        with self.assertRaises(ValueError):
            decode("[1, 2]")

    def test_error_includes_request_id_when_given(self):
        self.assertEqual(error("bad", "7"), {"type": "error", "message": "bad", "id": "7"})
        self.assertNotIn("id", error("bad"))

    def test_status_shape(self):
        self.assertEqual(status("ok"), {"type": "status", "text": "ok"})


class MainLoopTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.fake_agent = Agent(FakeRunner(self.tmp.name))
        patcher = mock.patch.object(agent_main, "get_agent", return_value=self.fake_agent)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def run_main(self, lines):
        out = io.StringIO()
        with mock.patch.object(sys, "stdin", io.StringIO("".join(lines))), redirect_stdout(out):
            code = agent_main.main()
        self.assertEqual(code, 0)
        return [json.loads(x) for x in out.getvalue().splitlines()]

    def test_startup_status_then_progress_then_reply(self):
        msgs = self.run_main(['{"id":"1","type":"chat","text":"make a cube"}\n'])
        self.assertEqual(msgs[0]["type"], "status")
        progress = [m for m in msgs if m["type"] == "progress"]
        self.assertEqual([m["phase"] for m in progress][:2], ["OBSERVE", "REASON"])
        self.assertTrue(all(m["id"] == "1" for m in progress))
        reply = msgs[-1]
        self.assertEqual(reply["type"], "reply")
        self.assertEqual(reply["id"], "1")
        self.assertIn("Verified", reply["text"])

    def test_bad_json_and_unknown_type_are_errors(self):
        msgs = self.run_main(["not json\n", '{"id":"9","type":"nope"}\n'])
        self.assertEqual(msgs[1]["type"], "error")
        self.assertEqual(msgs[2]["type"], "error")
        self.assertEqual(msgs[2]["id"], "9")


if __name__ == "__main__":
    unittest.main()
