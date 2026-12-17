"""The model reasoner against stubbed providers. Nothing here contacts a real service."""

import json
import math
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fake_runner import FakeRunner  # noqa: E402
from studio_agent.agent import Agent  # noqa: E402
from studio_agent.blender_runner import BlenderRunner, find_blender  # noqa: E402
from studio_agent.llm_provider import ChatClient, ProviderError, client_from_env  # noqa: E402
from studio_agent.llm_reasoner import ModelReasoner, build_reasoner, is_simple, plan_from_answer  # noqa: E402
from studio_agent.planner import RuleReasoner  # noqa: E402

SNOWMAN = {"action": "build", "summary": "Build a snowman", "objects": [
    {"shape": "sphere", "name": "Base", "location": [0, 0, 0.5], "scale": [1, 1, 1], "color": [1, 1, 1]},
    {"shape": "sphere", "name": "Head", "location": [0, 0, 1.3], "scale": [0.6, 0.6, 0.6], "color": [1, 1, 1]},
    {"shape": "cone", "name": "Nose", "location": [0, -0.4, 1.3], "scale": [0.1, 0.1, 0.3],
     "rotation": [90, 0, 0], "color": [1, 0.4, 0]},
]}


class StubClient:
    label = "stub (test)"

    def __init__(self, answer=None, error=None):
        self.answer, self.error, self.calls = answer, error, []

    def complete(self, messages):
        self.calls.append(messages)
        if self.error:
            raise ProviderError(self.error)
        return self.answer if isinstance(self.answer, str) else json.dumps(self.answer)


class AgentWithModelTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.runner = FakeRunner(tmp.name)

    def say(self, text, client):
        if not hasattr(self, "agent"):
            self.agent = Agent(self.runner, reasoner=ModelReasoner(client))
        return self.agent.handle_chat("1", text, lambda e: None)["text"]

    def test_request_outside_the_rules_is_built_and_verified(self):
        text = self.say("build me a snowman", StubClient(SNOWMAN))
        self.assertIn("Verified 3 object(s)", text)
        self.assertIn("planned by stub (test)", text)

    def test_a_shape_word_inside_a_richer_request_goes_to_the_model(self):
        client = StubClient(SNOWMAN)
        self.say("a snowman with a cone nose", client)
        self.assertEqual(len(client.calls), 1)
        self.assertEqual([o["name"] for o in self.runner.objects], ["Base", "Head", "Nose"])

    def test_requests_the_rules_understand_never_reach_the_model(self):
        client = StubClient(error="must not be called")
        for request in ("make a cube", "add 3 red spheres", "make a brown table", "export glb", "clear the scene"):
            self.say(request, client)
        self.assertEqual(client.calls, [])

    def test_model_delete_waits_for_confirmation(self):
        self.runner.objects = [{"name": "Base", "type": "MESH", "location": [0, 0, 0], "dimensions": [1, 1, 1]}]
        client = StubClient({"action": "delete", "names": ["Base", "NotThere"]})
        text = self.say("get rid of the bottom part", client)
        self.assertIn("Reply 'yes'", text)
        self.assertEqual(len(self.runner.objects), 1)
        self.assertIn("Verified", self.say("yes", client))
        self.assertEqual(self.runner.objects, [])

    def test_reply_action_changes_nothing(self):
        text = self.say("what can you do?", StubClient({"action": "reply", "text": "I build models."}))
        self.assertIn("I build models.", text)
        self.assertEqual(self.runner.calls, [])

    def test_provider_failure_on_an_unknown_request_changes_nothing(self):
        text = self.say("build me a snowman", StubClient(error="stub: could not connect"))
        self.assertIn("could not connect", text)
        self.assertIn("Nothing was changed", text)
        self.assertEqual(self.runner.calls, [])

    def test_provider_failure_falls_back_to_the_rules(self):
        text = self.say("make a really shiny cube", StubClient(error="stub: could not connect"))
        self.assertIn("Used the built-in rules", text)
        self.assertEqual([o["name"] for o in self.runner.objects], ["Cube"])

    def test_garbage_answer_changes_nothing(self):
        text = self.say("build me a snowman", StubClient("sure! here you go"))
        self.assertIn("not valid JSON", text)
        self.assertEqual(self.runner.calls, [])

    def test_only_request_and_object_summary_are_sent(self):
        self.runner.objects = [{"name": "Base", "type": "MESH", "location": [0, 0, 0],
                                "dimensions": [1, 1, 1], "private": "D:/secret"}]
        client = StubClient(SNOWMAN)
        self.say("build me a snowman", client)
        sent = json.loads(client.calls[0][1]["content"])
        self.assertEqual(set(sent), {"request", "free_x", "scene"})
        self.assertNotIn("secret", client.calls[0][1]["content"])


class ValidationTests(unittest.TestCase):
    def plan(self, answer, scene=()):
        return plan_from_answer(json.dumps(answer), list(scene), "stub")

    def build(self, **fields):
        return self.plan({"action": "build", "objects": [{"shape": "cube", **fields}]}).ops[0]

    def test_only_known_operation_fields_survive(self):
        op = self.build(name="A", op="run_python", code="import os", path="C:/x")
        self.assertEqual(set(op), {"op", "shape", "name", "location", "scale", "color"})
        self.assertEqual(op["op"], "add_primitive")

    def test_numbers_are_clamped(self):
        op = self.build(location=[1e9, 0, 0], scale=[0, 1, 1], color=[5, -1, 0.5])
        self.assertEqual(op["location"][0], 1000)
        self.assertEqual(op["scale"][0], 0.001)
        self.assertEqual(op["color"], [1, 0, 0.5])

    def test_bad_vectors_are_refused(self):
        for bad in ([1, 2], ["1", 2, 3], [math.inf, 0, 0], [math.nan, 0, 0], [10 ** 400, 0, 0], "up"):
            with self.subTest(bad=str(bad)[:40]), self.assertRaises(ProviderError):
                self.build(location=bad)

    def test_bad_plans_are_refused(self):
        for bad in ({"action": "shell"}, {"action": "build", "objects": []},
                    {"action": "build", "objects": [{"shape": "teapot"}]},
                    {"action": "build", "objects": [{"shape": "cube"}] * 81},
                    {"action": "delete", "names": "Cube"}):
            with self.subTest(bad=str(bad)[:80]), self.assertRaises(ProviderError):
                self.plan(bad)

    def test_names_are_cleaned_and_unique(self):
        scene = [{"name": "Wheel", "location": [0, 0, 0], "dimensions": [1, 1, 1]}]
        plan = self.plan({"action": "build", "objects": [{"shape": "torus", "name": "Wheel"},
                          {"shape": "torus", "name": "Wheel"}, {"shape": "cube", "name": "../../evil"}]}, scene)
        self.assertEqual(plan.expect, ["Wheel.001", "Wheel.002", "evil"])

    def test_delete_of_unknown_names_is_a_message(self):
        plan = self.plan({"action": "delete", "names": ["Ghost"]})
        self.assertFalse(plan.ops)
        self.assertFalse(plan.destructive)

    def test_fenced_json_and_think_blocks_are_accepted(self):
        answer = "<think>hmm</think>\n```json\n" + json.dumps(SNOWMAN) + "\n```"
        self.assertEqual(len(plan_from_answer(answer, [], "stub").ops), 3)

    def test_simple_detection(self):
        self.assertTrue(is_simple("Please add 3 red cubes to the scene."))
        self.assertFalse(is_simple("a car with cylinder wheels"))
        self.assertFalse(is_simple("make a coffee table"))


class ConfigTests(unittest.TestCase):
    def test_rules_only_by_default(self):
        self.assertIsInstance(build_reasoner({}), RuleReasoner)
        self.assertIsInstance(build_reasoner({"AI3D_LLM_PROVIDER": "none"}), RuleReasoner)

    def test_a_key_alone_does_not_enable_a_provider(self):
        self.assertIsNone(client_from_env({"GEMINI_API_KEY": "x", "GROQ_API_KEY": "y"}))

    def test_missing_key_or_model_is_explained(self):
        for env, expected in (({"AI3D_LLM_PROVIDER": "gemini"}, "GEMINI_API_KEY is not set"),
                              ({"AI3D_LLM_PROVIDER": "groq"}, "GROQ_API_KEY is not set"),
                              ({"AI3D_LLM_PROVIDER": "ollama"}, "AI3D_LLM_MODEL is not set"),
                              ({"AI3D_LLM_PROVIDER": "typo"}, "use one of")):
            with self.subTest(env=env), self.assertRaisesRegex(ProviderError, expected):
                client_from_env(env).complete([])

    def test_base_url_override_cannot_redirect_a_hosted_key(self):
        client = client_from_env({"AI3D_LLM_PROVIDER": "groq", "GROQ_API_KEY": "k",
                                  "AI3D_LLM_BASE_URL": "http://127.0.0.1:9/v1"})
        self.assertEqual(client.url, "https://api.groq.com/openai/v1/chat/completions")


class StubServer:
    """A local OpenAI-compatible endpoint that returns one canned response."""

    def __init__(self, status=200, content="", headers=()):
        self.requests = requests = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                requests.append((self.path, dict(self.headers), json.loads(body)))
                out = json.dumps({"choices": [{"message": {"role": "assistant", "content": content}}]}).encode()
                self.send_response(status)
                for key, value in headers:
                    self.send_header(key, value)
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/v1"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class HttpClientTests(unittest.TestCase):
    def serve(self, **kwargs):
        server = StubServer(**kwargs)
        self.addCleanup(server.close)
        return server

    def test_request_shape_and_answer(self):
        server = self.serve(content='{"ok": 1}')
        client = ChatClient("groq", server.url, "m1", "secret-key", 10)
        self.assertEqual(client.complete([{"role": "user", "content": "hi"}]), '{"ok": 1}')
        path, headers, body = server.requests[0]
        self.assertEqual(path, "/v1/chat/completions")
        self.assertEqual(headers["Authorization"], "Bearer secret-key")
        self.assertEqual(body["model"], "m1")
        self.assertEqual(body["response_format"], {"type": "json_object"})

    def test_http_errors_are_explained_without_the_key(self):
        for status, expected in ((401, "key was rejected"), (429, "rate limit"), (500, "request failed")):
            server = self.serve(status=status)
            with self.subTest(status=status), self.assertRaisesRegex(ProviderError, expected) as caught:
                ChatClient("groq", server.url, "m1", "secret-key", 10).complete([])
            self.assertNotIn("secret-key", str(caught.exception))

    def test_redirects_are_not_followed(self):
        other = self.serve(content="stolen")
        server = self.serve(status=307, headers=[("Location", other.url + "/chat/completions")])
        with self.assertRaises(ProviderError):
            ChatClient("groq", server.url, "m1", "secret-key", 10).complete([])
        self.assertEqual(other.requests, [])


@unittest.skipUnless(find_blender(), "Blender not installed (set AI3D_BLENDER)")
class EndToEndTests(unittest.TestCase):
    """Chat text -> HTTP to a stub provider -> validated plan -> real headless Blender."""

    def test_a_snowman_is_built_in_blender(self):
        server = StubServer(content=json.dumps(SNOWMAN))
        self.addCleanup(server.close)
        reasoner = build_reasoner({"AI3D_LLM_PROVIDER": "ollama", "AI3D_LLM_MODEL": "stub",
                                   "AI3D_LLM_BASE_URL": server.url})
        with tempfile.TemporaryDirectory() as tmp:
            runner = BlenderRunner(Path(tmp), timeout=180)
            agent = Agent(runner, reasoner=reasoner)
            reply = agent.handle_chat("1", "build me a snowman", lambda e: None)
            self.assertIn("Verified 3 object(s)", reply["text"], reply["text"])
            objects = {o["name"]: o for o in runner.observe()}
            self.assertEqual(set(objects), {"Base", "Head", "Nose"})
            # The cone is 0.3 long along Z before rotation; turned 90 degrees about X it stays a valid object.
            self.assertGreater(max(objects["Nose"]["dimensions"]), 0)
            self.assertTrue(Path(reply["artifacts"]["render"]).stat().st_size > 1000)
            self.assertTrue(Path(reply["artifacts"]["scene_json"]).is_file())


if __name__ == "__main__":
    unittest.main()
