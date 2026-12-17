import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from studio_agent.generation import (  # noqa: E402
    CommandBackend, GenerationError, generate_mesh, validate_obj,
)

CUBE_OBJ = """# unit cube
v 0 0 0
v 1 0 0
v 1 1 0
v 0 1 0
v 0 0 1
v 1 0 1
v 1 1 1
v 0 1 1
f 1 2 3 4
f 5 8 7 6
f 1 5 6 2
f 2 6 7 3
f 3 7 8 4
f 4 8 5 1
"""

# A fake generator: copies a cube to the output path. It stands in for a real model.
FAKE_GENERATOR = '''
import sys, pathlib
src, dst = sys.argv[1], sys.argv[2]
pathlib.Path(dst).write_text(pathlib.Path(sys.argv[3]).read_text())
'''


class ValidateObjTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, text, name="mesh.obj"):
        path = self.dir / name
        path.write_text(text)
        return path

    def test_cube_is_accepted(self):
        stats = validate_obj(self.write(CUBE_OBJ))
        self.assertEqual(stats.vertices, 8)
        self.assertEqual(stats.triangles, 12)  # six quads, two triangles each
        self.assertEqual(stats.size, (1.0, 1.0, 1.0))

    def test_missing_file_is_rejected(self):
        with self.assertRaises(GenerationError):
            validate_obj(self.dir / "nope.obj")

    def test_empty_mesh_is_rejected(self):
        with self.assertRaises(GenerationError):
            validate_obj(self.write("# nothing here\n"))

    def test_face_with_missing_vertex_is_rejected(self):
        with self.assertRaises(GenerationError):
            validate_obj(self.write("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 9\n"))

    def test_nan_vertex_is_rejected(self):
        with self.assertRaises(GenerationError):
            validate_obj(self.write("v nan 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n"))

    def test_zero_size_mesh_is_rejected(self):
        with self.assertRaises(GenerationError):
            validate_obj(self.write("v 1 1 1\nv 1 1 1\nv 1 1 1\nf 1 2 3\n"))

    def test_negative_indices_are_resolved(self):
        stats = validate_obj(self.write("v 0 0 0\nv 1 0 0\nv 0 1 0\nf -3 -2 -1\n"))
        self.assertEqual(stats.triangles, 1)


class CommandBackendTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.image = self.dir / "input.png"
        self.image.write_bytes(b"\x89PNG" + b"0" * 200)
        self.cube = self.dir / "cube.obj"
        self.cube.write_text(CUBE_OBJ)
        self.script = self.dir / "fake_gen.py"
        self.script.write_text(FAKE_GENERATOR)

    def tearDown(self):
        self.tmp.cleanup()

    def command(self, script=None):
        # The command copies the cube to {output}; the cube path is passed as a third argument.
        return f'"{sys.executable}" "{script or self.script}" {{input}} {{output}} "{self.cube}"'

    def test_unconfigured_backend_is_unavailable(self):
        backend = CommandBackend(command="")
        self.assertFalse(backend.available())
        with self.assertRaises(GenerationError):
            generate_mesh(backend, self.image, self.dir / "out.obj")

    def test_successful_command_produces_validated_mesh(self):
        out = self.dir / "out" / "mesh.obj"
        stats = generate_mesh(CommandBackend(command=self.command()), self.image, out)
        self.assertTrue(out.exists())
        self.assertEqual(stats.triangles, 12)

    def test_failing_command_reports_stderr(self):
        bad = self.dir / "bad.py"
        bad.write_text("import sys\nprint('boom', file=sys.stderr)\nsys.exit(3)\n")
        with self.assertRaises(GenerationError) as ctx:
            generate_mesh(CommandBackend(command=f'"{sys.executable}" "{bad}" {{input}} {{output}}'),
                          self.image, self.dir / "out.obj")
        self.assertIn("boom", str(ctx.exception))

    def test_command_that_writes_nothing_is_rejected(self):
        lazy = self.dir / "lazy.py"
        lazy.write_text("pass\n")
        with self.assertRaises(GenerationError):
            generate_mesh(CommandBackend(command=f'"{sys.executable}" "{lazy}" {{input}} {{output}}'),
                          self.image, self.dir / "out.obj")

    def test_stale_output_is_not_accepted(self):
        out = self.dir / "out.obj"
        out.write_text(CUBE_OBJ)  # an old mesh from an earlier run
        lazy = self.dir / "lazy.py"
        lazy.write_text("pass\n")
        with self.assertRaises(GenerationError):
            generate_mesh(CommandBackend(command=f'"{sys.executable}" "{lazy}" {{input}} {{output}}'),
                          self.image, out)

    def test_tiny_image_is_rejected_before_running(self):
        tiny = self.dir / "tiny.png"
        tiny.write_bytes(b"x")
        with self.assertRaises(GenerationError):
            CommandBackend(command=self.command()).generate(tiny, self.dir / "out.obj")


if __name__ == "__main__":
    unittest.main()
