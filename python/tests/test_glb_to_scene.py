import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from studio_agent.glb_to_scene import GlbError, glb_to_scene, glb_to_scene_json, read_glb  # noqa: E402


def make_glb(path: Path, gltf: dict, binary: bytes) -> Path:
    """Write a GLB 2.0 file: 12-byte header, JSON chunk (space padded), BIN chunk (zero padded)."""
    js = json.dumps(gltf).encode("utf-8")
    js += b" " * (-len(js) % 4)
    binary += b"\0" * (-len(binary) % 4)
    body = struct.pack("<II", len(js), 0x4E4F534A) + js
    body += struct.pack("<II", len(binary), 0x004E4942) + binary
    path.write_bytes(struct.pack("<III", 0x46546C67, 2, 12 + len(body)) + body)
    return path


def triangle_bytes(points):
    return b"".join(struct.pack("<3f", *p) for p in points)


TRI = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)]


def single_triangle_gltf(**extra):
    gltf = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": "tri"}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
        "accessors": [{"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3"}],
        "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": 36}],
        "buffers": [{"byteLength": 36}],
    }
    gltf.update(extra)
    return gltf


class GlbToSceneTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_triangle_is_written_in_gltf_coordinates_without_change(self):
        glb = make_glb(self.dir / "tri.glb", single_triangle_gltf(), triangle_bytes(TRI))
        doc = glb_to_scene(glb)
        self.assertEqual(len(doc["meshes"]), 1)
        mesh = doc["meshes"][0]
        self.assertEqual(mesh["name"], "tri")
        self.assertEqual(mesh["color"], "#cccccc")
        self.assertEqual(mesh["positions"], [0, 0, 0, 1, 0, 0, 0, 1, 0])

    def test_node_translation_and_scale_are_applied_to_world_space(self):
        gltf = single_triangle_gltf(nodes=[{"mesh": 0, "name": "moved", "translation": [10, 0, -2],
                                           "scale": [2, 2, 2]}])
        glb = make_glb(self.dir / "moved.glb", gltf, triangle_bytes(TRI))
        positions = glb_to_scene(glb)["meshes"][0]["positions"]
        self.assertEqual(positions, [10, 0, -2, 12, 0, -2, 10, 2, -2])

    def test_parent_child_hierarchy_composes_transforms(self):
        gltf = single_triangle_gltf(
            scenes=[{"nodes": [0]}],
            nodes=[{"children": [1], "translation": [0, 5, 0]},
                   {"mesh": 0, "name": "child", "rotation": [0, 0, 0.7071068, 0.7071068]}],
        )
        glb = make_glb(self.dir / "tree.glb", gltf, triangle_bytes(TRI))
        pos = glb_to_scene(glb)["meshes"][0]["positions"]
        # 90 degrees about Z maps (1,0,0) to (0,1,0); then the parent lifts everything by 5 in Y.
        self.assertEqual(pos[:3], [0, 5, 0])
        self.assertEqual(pos[3:6], [0, 6, 0])

    def test_indexed_triangles_and_base_colour(self):
        quad = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (1.0, 1.0, 0.0), (0.0, 1.0, 0.0)]
        indices = struct.pack("<6H", 0, 1, 2, 0, 2, 3)
        binary = triangle_bytes(quad) + indices
        gltf = single_triangle_gltf(
            accessors=[{"bufferView": 0, "componentType": 5126, "count": 4, "type": "VEC3"},
                       {"bufferView": 1, "componentType": 5123, "count": 6, "type": "SCALAR"}],
            bufferViews=[{"buffer": 0, "byteOffset": 0, "byteLength": 48},
                         {"buffer": 0, "byteOffset": 48, "byteLength": 12}],
            buffers=[{"byteLength": 60}],
            meshes=[{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1, "material": 0}]}],
            materials=[{"pbrMetallicRoughness": {"baseColorFactor": [1.0, 0.0, 0.5, 1.0]}}],
        )
        glb = make_glb(self.dir / "quad.glb", gltf, binary)
        mesh = glb_to_scene(glb)["meshes"][0]
        self.assertEqual(mesh["color"], "#ff0080")
        self.assertEqual(len(mesh["positions"]), 2 * 9)  # two triangles

    def test_glb_to_scene_json_writes_file_and_counts_triangles(self):
        glb = make_glb(self.dir / "tri.glb", single_triangle_gltf(), triangle_bytes(TRI))
        out = self.dir / "ws" / "scene.json"
        counts = glb_to_scene_json(glb, out)
        self.assertEqual(counts, {"meshes": 1, "triangles": 1})
        written = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(written["meshes"][0]["positions"], [0, 0, 0, 1, 0, 0, 0, 1, 0])

    def test_rejects_non_glb_and_empty_files(self):
        bad = self.dir / "bad.glb"
        bad.write_bytes(b"glTF" + b"\0" * 40)
        with self.assertRaises(GlbError):
            read_glb(bad)
        tiny = self.dir / "tiny.glb"
        tiny.write_bytes(b"glTF")
        with self.assertRaises(GlbError):
            glb_to_scene(tiny)

    def test_glb_without_triangles_is_an_error(self):
        gltf = single_triangle_gltf(meshes=[{"primitives": [{"attributes": {"POSITION": 0}, "mode": 1}]}])
        glb = make_glb(self.dir / "lines.glb", gltf, triangle_bytes(TRI))
        with self.assertRaises(GlbError):
            glb_to_scene(glb)


if __name__ == "__main__":
    unittest.main()
