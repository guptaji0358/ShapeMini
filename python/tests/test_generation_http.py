import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from studio_agent.generation import GenerationError, generate_mesh  # noqa: E402
from studio_agent.generation_http import HttpImageTo3DBackend  # noqa: E402

CUBE_OBJ = b"""v 0 0 0
v 1 0 0
v 1 1 0
v 0 1 0
f 1 2 3 4
"""

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"0" * 128


class _Handler(BaseHTTPRequestHandler):
    # Behaviour is chosen by the request path so one server covers every case.
    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length)
        self.server.seen.append({
            "path": self.path,
            "type": self.headers.get("Content-Type"),
            "auth": self.headers.get("Authorization"),
            "size": len(body),
        })
        if self.path == "/ok":
            self._reply(200, CUBE_OBJ)
        elif self.path == "/not-obj":
            self._reply(200, b"<html>not a mesh</html>")
        elif self.path == "/fail":
            self._reply(500, b"boom")
        elif self.path == "/huge":
            self._reply(200, b"v 0 0 0\n" * 10)
        else:
            self._reply(404, b"")

    def _reply(self, status, body):
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):  # keep test output quiet
        pass


class HttpBackendTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), _Handler)
        cls.server.seen = []
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.image = self.dir / "ref.png"
        self.image.write_bytes(PNG_BYTES)
        self.server.seen.clear()

    def tearDown(self):
        self.tmp.cleanup()

    def test_not_available_without_url(self):
        self.assertFalse(HttpImageTo3DBackend(url="", token="").available())
        with self.assertRaises(GenerationError):
            generate_mesh(HttpImageTo3DBackend(url="", token=""), self.image, self.dir / "out.obj")

    def test_valid_mesh_is_returned_and_validated(self):
        backend = HttpImageTo3DBackend(url=self.base + "/ok", token="")
        stats = generate_mesh(backend, self.image, self.dir / "out.obj")
        self.assertEqual(stats.vertices, 4)
        self.assertEqual(stats.triangles, 2)
        request = self.server.seen[-1]
        self.assertEqual(request["type"], "image/png")
        self.assertEqual(request["size"], len(PNG_BYTES))
        self.assertIsNone(request["auth"])

    def test_bearer_token_is_sent_when_set(self):
        backend = HttpImageTo3DBackend(url=self.base + "/ok", token="secret-test-token")
        generate_mesh(backend, self.image, self.dir / "out.obj")
        self.assertEqual(self.server.seen[-1]["auth"], "Bearer secret-test-token")

    def test_non_obj_body_is_rejected_and_removed(self):
        out = self.dir / "out.obj"
        backend = HttpImageTo3DBackend(url=self.base + "/not-obj", token="")
        with self.assertRaises(GenerationError):
            generate_mesh(backend, self.image, out)
        self.assertFalse(out.exists())

    def test_http_error_is_reported(self):
        backend = HttpImageTo3DBackend(url=self.base + "/fail", token="")
        with self.assertRaisesRegex(GenerationError, "HTTP 500"):
            generate_mesh(backend, self.image, self.dir / "out.obj")

    def test_unreachable_service_is_reported(self):
        backend = HttpImageTo3DBackend(url="http://127.0.0.1:9/ok", token="", timeout_s=5)
        with self.assertRaisesRegex(GenerationError, "could not reach"):
            generate_mesh(backend, self.image, self.dir / "out.obj")

    def test_unsupported_image_type_is_rejected_before_sending(self):
        bmp = self.dir / "ref.bmp"
        bmp.write_bytes(b"BM" + b"0" * 128)
        backend = HttpImageTo3DBackend(url=self.base + "/ok", token="")
        n = len(self.server.seen)
        with self.assertRaisesRegex(GenerationError, "PNG or JPEG"):
            backend.generate(bmp, self.dir / "out.obj")
        self.assertEqual(len(self.server.seen), n)


if __name__ == "__main__":
    unittest.main()
