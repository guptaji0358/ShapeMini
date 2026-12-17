import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from studio_agent import fal_backend  # noqa: E402
from studio_agent.image_to_blend import ImageToBlendError  # noqa: E402

GLB_BYTES = b"glTF" + b"\0" * 4096


class Completed:
    pass


class InProgress:
    pass


class HttpError(Exception):
    def __init__(self, status_code):
        super().__init__(f"HTTP {status_code}")
        self.status_code = status_code


class StorageSettings:
    def __init__(self, expires_in=None):
        self.expires_in = expires_in


class FakeHandle:
    def __init__(self, client, request_id="req-1"):
        self.client = client
        self.request_id = request_id

    def status(self):
        self.client.status_calls += 1
        return self.client.statuses.pop(0) if self.client.statuses else Completed()

    def get(self):
        return {"model_mesh": {"url": "https://v3b.fal.media/files/x/mesh.glb", "file_size": 4100}, "seed": 7}


class FakeFal:
    StorageSettings = StorageSettings

    def __init__(self, upload_failures=0, submit_error=None):
        self.upload_failures = upload_failures
        self.submit_error = submit_error
        self.uploads = []
        self.submits = []
        self.statuses = []
        self.status_calls = 0
        self.cancelled = []

    def upload_file(self, path, lifecycle=None):
        if self.upload_failures:
            self.upload_failures -= 1
            raise ConnectionError("reset")
        self.uploads.append((Path(path).name, lifecycle.expires_in))
        return "https://v3b.fal.media/files/in/ref.png"

    def submit(self, application, arguments):
        self.submits.append((application, arguments))
        if self.submit_error is not None:
            raise self.submit_error
        return FakeHandle(self)

    def cancel(self, application, request_id):
        self.cancelled.append(request_id)


def _download_glb(url, dest):
    Path(dest).write_bytes(GLB_BYTES)


class FalGenerateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.image = self.dir / "ref.png"
        self.image.write_bytes(b"x" * 200)
        self.out = self.dir / "out" / "model.glb"
        self.sleeps = []

    def tearDown(self):
        self.tmp.cleanup()

    def _run(self, fal, download=_download_glb, clock=None, **kwargs):
        return fal_backend.generate_glb(self.image, self.out, client=fal,
                                        sleep=self.sleeps.append, clock=clock or (lambda: 0.0),
                                        download=download, **kwargs)

    def test_success_uploads_submits_and_saves_a_glb(self):
        fal = FakeFal()
        fal.statuses = [InProgress(), InProgress()]
        result = self._run(fal)
        self.assertEqual(result, {"request_id": "req-1", "textured": False})
        self.assertEqual(fal.uploads, [("ref.png", "1h")], "input image kept for one hour only")
        app, args = fal.submits[0]
        self.assertEqual(app, "fal-ai/hunyuan3d/v2")
        self.assertEqual(args["input_image_url"], "https://v3b.fal.media/files/in/ref.png")
        self.assertIs(args["textured_mesh"], False)
        self.assertEqual(fal.status_calls, 3)
        self.assertEqual(self.out.read_bytes(), GLB_BYTES)
        self.assertFalse(self.out.with_suffix(".download").exists(), "temporary download is removed")

    def test_textured_flag_is_sent(self):
        fal = FakeFal()
        self._run(fal, textured=True)
        self.assertIs(fal.submits[0][1]["textured_mesh"], True)

    def test_transient_upload_error_is_retried(self):
        fal = FakeFal(upload_failures=2)
        self._run(fal)
        self.assertEqual(len(fal.uploads), 1)
        self.assertEqual(self.sleeps[:2], [1.0, 2.0])

    def test_client_error_is_not_retried(self):
        fal = FakeFal(submit_error=HttpError(422))
        with self.assertRaises(ImageToBlendError) as ctx:
            self._run(fal)
        self.assertIn("HTTP 422", str(ctx.exception))
        self.assertEqual(len(fal.submits), 1)

    def test_timeout_cancels_the_request(self):
        fal = FakeFal()
        fal.statuses = [InProgress()] * 1000
        ticks = iter([0.0, 0.0] + [fal_backend.TIMEOUT_SECONDS + 1] * 10)
        with self.assertRaises(ImageToBlendError) as ctx:
            self._run(fal, clock=lambda: next(ticks))
        self.assertIn("did not finish", str(ctx.exception))
        self.assertEqual(fal.cancelled, ["req-1"])

    def test_non_glb_result_is_rejected(self):
        fal = FakeFal()

        def obj_download(url, dest):
            Path(dest).write_bytes(b"v 0 0 0\n" * 500)

        with self.assertRaises(ImageToBlendError) as ctx:
            self._run(fal, download=obj_download)
        self.assertIn("not a GLB", str(ctx.exception))
        self.assertFalse(self.out.exists())

    def test_failed_job_status_is_reported(self):
        class Failed:
            pass

        fal = FakeFal()
        fal.statuses = [Failed()]
        with self.assertRaises(ImageToBlendError) as ctx:
            self._run(fal)
        self.assertIn("Failed", str(ctx.exception))

    def test_download_must_be_https(self):
        with self.assertRaises(ImageToBlendError):
            fal_backend._download("http://insecure.example/mesh.glb", self.dir / "m.glb")

    def test_missing_key_is_a_readable_error(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertFalse(fal_backend.is_configured())
            with self.assertRaises(ImageToBlendError) as ctx:
                fal_backend.generate_glb(self.image, self.out, client=None)
        self.assertIn("FAL_KEY", str(ctx.exception))

    def test_arguments_are_range_checked(self):
        with self.assertRaises(ImageToBlendError):
            fal_backend.build_arguments("https://x/y.png", num_inference_steps=0)
        args = fal_backend.build_arguments("https://x/y.png", seed=3)
        self.assertEqual(args["seed"], 3)
        self.assertEqual(args["octree_resolution"], 256)


if __name__ == "__main__":
    unittest.main()
