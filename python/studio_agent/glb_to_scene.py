"""Convert a GLB mesh into the live-view scene.json the app's viewport loads.

Same file format as blender_worker.export_scene_json: {"meshes": [{"name", "color", "positions"}]},
positions are world-space triangles (9 floats per triangle), colour is "#rrggbb".

Coordinates: glTF is Y-up, and the viewport (Qt Quick 3D) is Y-up too. export_scene_json maps
Blender (x, y, z) to Qt (x, z, -y), and Blender's glTF exporter maps Blender to glTF the same way,
so glTF coordinates are already in the viewport's frame and are written unchanged.

Pure Python (stdlib only): no Blender needed. Supports triangle primitives (mode 4, the default),
float/integer accessors, node TRS or matrix transforms, and baseColorFactor materials.
Textures and sparse accessors are not supported (the Hunyuan3D shape output has neither).
"""

from __future__ import annotations

import json
import struct
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

GLB_MAGIC = 0x46546C67   # "glTF"
JSON_CHUNK = 0x4E4F534A  # "JSON"
BIN_CHUNK = 0x004E4942   # "BIN\0"
DEFAULT_COLOR = "#cccccc"
TRIANGLES_MODE = 4

_COMPONENTS = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
_TYPE_COUNTS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}
_IDENTITY = (1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0)


class GlbError(ValueError):
    """The GLB file cannot be read or has nothing to show."""


def read_glb(path: Path) -> Tuple[Dict[str, Any], bytes]:
    """Return (glTF JSON document, binary chunk) of a GLB 2.0 file."""
    data = Path(path).read_bytes()
    if len(data) < 20:
        raise GlbError("file is too small to be a GLB")
    magic, version, length = struct.unpack_from("<III", data, 0)
    if magic != GLB_MAGIC or version != 2:
        raise GlbError("file is not a glTF 2.0 binary (GLB)")
    gltf: Optional[Dict[str, Any]] = None
    binary = b""
    offset = 12
    end = min(length, len(data))
    while offset + 8 <= end:
        chunk_len, chunk_type = struct.unpack_from("<II", data, offset)
        offset += 8
        chunk = data[offset:offset + chunk_len]
        if len(chunk) != chunk_len:
            raise GlbError("GLB chunk is truncated")
        offset += chunk_len
        if chunk_type == JSON_CHUNK and gltf is None:
            try:
                gltf = json.loads(chunk.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise GlbError(f"GLB JSON chunk is invalid ({exc})") from None
        elif chunk_type == BIN_CHUNK and not binary:
            binary = chunk
    if gltf is None:
        raise GlbError("GLB has no JSON chunk")
    return gltf, binary


def _read_accessor(gltf: Dict[str, Any], binary: bytes, index: int) -> List[float]:
    """Flat list of every component of an accessor, as Python numbers."""
    try:
        acc = gltf["accessors"][index]
        view = gltf["bufferViews"][acc["bufferView"]]
    except (KeyError, IndexError, TypeError):
        raise GlbError("accessor refers to a missing buffer view (sparse or empty accessors are not supported)") from None
    if view.get("buffer", 0) != 0:
        raise GlbError("only the GLB binary buffer is supported")
    fmt, size = _COMPONENTS.get(acc.get("componentType"), (None, 0))
    width = _TYPE_COUNTS.get(acc.get("type"), 0)
    if fmt is None or width == 0:
        raise GlbError("unsupported accessor type")
    count = acc["count"]
    stride = view.get("byteStride") or size * width
    base = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    if count and base + (count - 1) * stride + size * width > len(binary):
        raise GlbError("accessor reads past the end of the binary chunk")
    unpack = struct.Struct("<" + fmt * width).unpack_from
    out: List[float] = []
    for i in range(count):
        out.extend(unpack(binary, base + i * stride))
    return out


def _mat_mul(a: Tuple[float, ...], b: Tuple[float, ...]) -> Tuple[float, ...]:
    """Column-major 4x4 product a * b."""
    out = [0.0] * 16
    for col in range(4):
        for row in range(4):
            out[col * 4 + row] = sum(a[k * 4 + row] * b[col * 4 + k] for k in range(4))
    return tuple(out)


def _node_matrix(node: Dict[str, Any]) -> Tuple[float, ...]:
    if "matrix" in node:
        return tuple(float(v) for v in node["matrix"])
    tx, ty, tz = node.get("translation", (0.0, 0.0, 0.0))
    qx, qy, qz, qw = node.get("rotation", (0.0, 0.0, 0.0, 1.0))
    sx, sy, sz = node.get("scale", (1.0, 1.0, 1.0))
    # Rotation matrix from a unit quaternion (column-major).
    xx, yy, zz = qx * qx, qy * qy, qz * qz
    xy, xz, yz = qx * qy, qx * qz, qy * qz
    wx, wy, wz = qw * qx, qw * qy, qw * qz
    return (
        (1 - 2 * (yy + zz)) * sx, 2 * (xy + wz) * sx, 2 * (xz - wy) * sx, 0.0,
        2 * (xy - wz) * sy, (1 - 2 * (xx + zz)) * sy, 2 * (yz + wx) * sy, 0.0,
        2 * (xz + wy) * sz, 2 * (yz - wx) * sz, (1 - 2 * (xx + yy)) * sz, 0.0,
        tx, ty, tz, 1.0,
    )


def _transform_points(flat: List[float], m: Tuple[float, ...]) -> List[float]:
    out = [0.0] * len(flat)
    for i in range(0, len(flat) - 2, 3):
        x, y, z = flat[i], flat[i + 1], flat[i + 2]
        out[i] = m[0] * x + m[4] * y + m[8] * z + m[12]
        out[i + 1] = m[1] * x + m[5] * y + m[9] * z + m[13]
        out[i + 2] = m[2] * x + m[6] * y + m[10] * z + m[14]
    return out


def _colour(gltf: Dict[str, Any], material_index: Optional[int]) -> str:
    if material_index is None:
        return DEFAULT_COLOR
    try:
        factor = gltf["materials"][material_index]["pbrMetallicRoughness"]["baseColorFactor"]
    except (KeyError, IndexError, TypeError):
        return DEFAULT_COLOR
    return "#%02x%02x%02x" % tuple(max(0, min(255, round(float(c) * 255))) for c in factor[:3])


def _root_nodes(gltf: Dict[str, Any]) -> List[int]:
    nodes = gltf.get("nodes", [])
    scenes = gltf.get("scenes")
    if scenes:
        return list(scenes[gltf.get("scene", 0)].get("nodes", []))
    children = {c for node in nodes for c in node.get("children", [])}
    return [i for i in range(len(nodes)) if i not in children]


def glb_to_scene(path: Path, round_digits: int = 5) -> Dict[str, Any]:
    """Return the scene.json document for a GLB file. Raises GlbError if it has no triangles."""
    gltf, binary = read_glb(path)
    nodes = gltf.get("nodes", [])
    meshes_out: List[Dict[str, Any]] = []
    stack: List[Tuple[int, Tuple[float, ...]]] = [(i, _IDENTITY) for i in _root_nodes(gltf)]
    seen = 0
    while stack:
        index, parent = stack.pop()
        seen += 1
        if seen > 10 * max(1, len(nodes)):
            raise GlbError("node hierarchy is cyclic")
        node = nodes[index]
        world = _mat_mul(parent, _node_matrix(node))
        for child in node.get("children", []):
            stack.append((child, world))
        if "mesh" not in node:
            continue
        mesh = gltf["meshes"][node["mesh"]]
        for prim in mesh.get("primitives", []):
            if prim.get("mode", TRIANGLES_MODE) != TRIANGLES_MODE:
                continue  # lines and points are not shown
            positions = _transform_points(_read_accessor(gltf, binary, prim["attributes"]["POSITION"]), world)
            if "indices" in prim:
                idx = [int(v) for v in _read_accessor(gltf, binary, prim["indices"])]
            else:
                idx = list(range(len(positions) // 3))
            flat: List[float] = []
            for t in range(0, len(idx) - 2, 3):
                for v in idx[t:t + 3]:
                    flat.extend(positions[v * 3:v * 3 + 3])
            if not flat:
                continue
            flat = [round(v, round_digits) for v in flat]
            name = node.get("name") or mesh.get("name") or f"mesh{len(meshes_out)}"
            meshes_out.append({"name": name, "color": _colour(gltf, prim.get("material")), "positions": flat})
    if not meshes_out:
        raise GlbError("the GLB has no triangle geometry")
    return {"meshes": meshes_out}


def glb_to_scene_json(glb: Path, out: Path) -> Dict[str, int]:
    """Write scene.json for the GLB. Returns counts: {"meshes": n, "triangles": t}."""
    doc = glb_to_scene(glb)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(doc, separators=(",", ":")), encoding="utf-8")
    tmp.replace(out)  # replace in one step so the app never reads a half-written file
    triangles = sum(len(m["positions"]) for m in doc["meshes"]) // 9
    return {"meshes": len(doc["meshes"]), "triangles": triangles}
