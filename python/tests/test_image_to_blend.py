import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image  # noqa: E402

from studio_agent.image_to_blend import ImageToBlendError, prepare_png  # noqa: E402


class PrepareImageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_any_format_becomes_rgb_png(self):
        for ext, mode in ((".jpg", "RGB"), (".bmp", "RGB"), (".png", "RGBA"), (".webp", "RGB")):
            src = self.dir / f"in{ext}"
            Image.new(mode, (128, 96), (10, 200, 30) if mode == "RGB" else (10, 200, 30, 128)).save(src)
            out = prepare_png(src, self.dir)
            with Image.open(out) as im:
                self.assertEqual(im.format, "PNG")
                self.assertEqual(im.mode, "RGB")
                self.assertEqual(im.size, (128, 96))

    def test_missing_file_is_a_readable_error(self):
        with self.assertRaisesRegex(ImageToBlendError, "not found"):
            prepare_png(self.dir / "nope.png", self.dir)

    def test_unreadable_file_is_a_readable_error(self):
        bad = self.dir / "bad.jpg"
        bad.write_bytes(b"not an image at all")
        with self.assertRaisesRegex(ImageToBlendError, "could not read"):
            prepare_png(bad, self.dir)

    def test_tiny_image_is_rejected(self):
        src = self.dir / "tiny.png"
        Image.new("RGB", (16, 16)).save(src)
        with self.assertRaisesRegex(ImageToBlendError, "too small"):
            prepare_png(src, self.dir)


if __name__ == "__main__":
    unittest.main()
