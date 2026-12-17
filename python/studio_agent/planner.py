"""REASON and PLAN: turn a chat request into an intent and a list of Blender operations.

The agent depends only on the Reasoner protocol below, never on a model provider.
RuleReasoner is the built-in, offline implementation; a hosted-LLM reasoner can
implement the same method later without changing the agent loop.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Protocol

SHAPES = ("cube", "sphere", "cylinder", "cone", "torus", "plane")
SHAPE_WORDS = {"box": "cube", "ball": "sphere", "ring": "torus", "disc": "cylinder"}
CAPABILITIES = "cube, sphere, cylinder, cone, torus, plane, table"
# Export keywords the rule reasoner accepts, written to workspace/exports/model.<fmt>.
EXPORT_FORMATS = ("glb", "obj", "fbx", "stl", "usdz", "blend")
MAX_COUNT = 10
PALETTE = {
    "red": (0.8, 0.15, 0.1), "green": (0.1, 0.6, 0.2), "blue": (0.1, 0.3, 0.8),
    "yellow": (0.9, 0.8, 0.1), "white": (0.9, 0.9, 0.9), "black": (0.05, 0.05, 0.05),
    "orange": (0.9, 0.45, 0.1), "brown": (0.4, 0.25, 0.12), "grey": (0.5, 0.5, 0.5),
    "gray": (0.5, 0.5, 0.5),
}


@dataclass
class Intent:
    kind: str  # create | table | delete | clear | export | reduce | unknown
    shape: str | None = None
    count: int = 1
    color: tuple | None = None
    formats: List[str] = field(default_factory=list)
    names: List[str] = field(default_factory=list)
    source: str | None = None    # reduce: .blend path typed in the request; None = look in the text/scene
    polygons: int | None = None  # reduce: target polygon count
    ratio: float | None = None   # reduce: fraction of polygons to keep, used when polygons is None


@dataclass
class Plan:
    summary: str
    ops: List[Dict[str, Any]] = field(default_factory=list)
    expect: List[str] = field(default_factory=list)
    destructive: bool = False
    exports: List[str] = field(default_factory=list)  # formats: one of EXPORT_FORMATS


class Reasoner(Protocol):
    def reason(self, text: str, scene: List[Dict[str, Any]]) -> Intent: ...

    def plan(self, intent: Intent, scene: List[Dict[str, Any]]) -> Plan: ...


_NUMBER_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5}


class RuleReasoner:
    """Offline reasoner: keyword rules for primitives, a table recipe, delete, and export."""

    def reason(self, text: str, scene: List[Dict[str, Any]]) -> Intent:
        t = " ".join(text.lower().split())
        if not t:
            return Intent(kind="unknown")
        reduce = _reduce_intent(text)
        if reduce is not None:  # before export: "reduce the mesh and save it as a new file"
            return reduce
        if re.search(r"\b(export|save)\b", t):
            formats = [f for f in EXPORT_FORMATS if re.search(rf"\b{f}\b", t)]
            if "gltf" in t and "glb" not in formats:
                formats.append("glb")
            if not formats:
                formats = ["blend"] if t.startswith("save") else ["glb"]
            return Intent(kind="export", formats=formats)
        if re.search(r"\b(clear|reset|empty)\b.*\bscene\b|\bdelete everything\b|\bremove all\b", t):
            return Intent(kind="clear")
        if re.search(r"\b(delete|remove)\b", t):
            squeezed = re.sub(r"\s+", "", t)  # "table legs" must match "TableLeg1"
            names = [o["name"] for o in scene
                     if _stem(o["name"]) and _stem(o["name"]) in squeezed]
            return Intent(kind="delete", names=names, shape=self._shape(t))
        if "table" in t:
            return Intent(kind="table", color=self._color(t))
        shape = self._shape(t)
        if shape:
            return Intent(kind="create", shape=shape, count=self._count(t), color=self._color(t))
        return Intent(kind="unknown")

    def plan(self, intent: Intent, scene: List[Dict[str, Any]]) -> Plan:
        if intent.kind == "create":
            ops, expect = [], []
            x0 = _free_x(scene)
            for i in range(intent.count):
                name = _unique_name(f"{intent.shape.capitalize()}", scene, expect)
                ops.append({"op": "add_primitive", "shape": intent.shape, "name": name,
                            "location": [round(x0 + i * 1.5, 2), 0.0, 0.5], "scale": [1, 1, 1],
                            "color": list(intent.color) if intent.color else None})
                expect.append(name)
            return Plan(summary=f"Create {intent.count} {intent.shape}(s)", ops=ops, expect=expect)
        if intent.kind == "table":
            x0 = _free_x(scene)
            top = _unique_name("TableTop", scene, [])
            legs = [_unique_name(f"TableLeg{i}", scene, []) for i in range(1, 5)]
            color = list(intent.color) if intent.color else [0.4, 0.25, 0.12]
            ops = [{"op": "add_primitive", "shape": "cube", "name": top,
                    "location": [x0, 0, 0.75], "scale": [1.2, 0.6, 0.05], "color": color}]
            for name, (x, y) in zip(legs, [(0.55, 0.25), (-0.55, 0.25), (0.55, -0.25), (-0.55, -0.25)]):
                ops.append({"op": "add_primitive", "shape": "cylinder", "name": name,
                            "location": [round(x0 + x, 3), y, 0.3625], "scale": [0.05, 0.05, 0.725], "color": color})
            return Plan(summary="Create a table (top and four legs)", ops=ops, expect=[top] + legs)
        if intent.kind == "delete":
            if not intent.names:
                return Plan(summary="Nothing matched to delete")
            return Plan(summary=f"Delete {', '.join(intent.names)}", expect=list(intent.names),
                        ops=[{"op": "delete", "names": intent.names}], destructive=True)
        if intent.kind == "clear":
            names = [o["name"] for o in scene]
            return Plan(summary=f"Delete all {len(names)} objects in the scene", expect=names,
                        ops=[{"op": "delete", "names": names}] if names else [], destructive=True)
        if intent.kind == "export":
            return Plan(summary="Export " + ", ".join(intent.formats), exports=list(intent.formats))
        if intent.kind == "reduce":
            if intent.polygons is not None:
                if intent.polygons < 1:
                    return Plan(summary="The target polygon count must be at least 1.")
                op = {"op": "reduce", "polygons": intent.polygons}
                goal = f"about {intent.polygons:,} polygons"
            else:
                if not intent.ratio or not 0 < intent.ratio < 1:
                    return Plan(summary="To reduce a mesh, keep between 0% and 100% of its polygons.")
                op = {"op": "reduce", "ratio": intent.ratio}
                goal = f"about {intent.ratio * 100:g}% of its polygons"
            return Plan(summary=f"Reduce the mesh to {goal}", ops=[op])
        return Plan(summary="unknown")

    @staticmethod
    def _shape(t: str) -> str | None:
        for word in re.findall(r"[a-z]+", t):
            if word in SHAPES:  # "torus" ends in s without being a plural
                return word
            singular = word[:-1] if word.endswith("s") else word  # "cubes" -> "cube"
            if singular in SHAPES:
                return singular
            if singular in SHAPE_WORDS:
                return SHAPE_WORDS[singular]
        return None

    @staticmethod
    def _count(t: str) -> int:
        m = re.search(r"\b(\d+)\b", t)
        if m:
            return max(1, min(MAX_COUNT, int(m.group(1))))
        for word, n in _NUMBER_WORDS.items():
            if re.search(rf"\b{word}\b", t):
                return n
        return 1

    @staticmethod
    def _color(t: str) -> tuple | None:
        for word, rgb in PALETTE.items():
            if re.search(rf"\b{word}\b", t):
                return rgb
        return None


DEFAULT_REDUCE_RATIO = 0.25
_BLEND_PATH = re.compile(r"""["']([^"']+\.blend)["']|((?:[a-zA-Z]:[\\/]|\\\\).*?\.blend)\b|(\S+\.blend)\b""", re.I)
_REDUCE_VERB = re.compile(r"\b(reduce|lower|decrease|simplify|optimi[sz]e|lighten|cut)\b")
_REDUCE_OBJECT = re.compile(r"\b(poly|polys|polygons?|polycount|faces?|triangles?|tris|mesh|meshes)\b")


def _reduce_intent(text: str) -> Intent | None:
    """'decimate "a.blend" to 100k', 'reduce the polygons by 90%', 'lower the poly count in half'."""
    match = _BLEND_PATH.search(text)
    source = next((g for g in match.groups() if g), None) if match else None
    # File names contain words and digits of their own, so they are removed before reading the request.
    t = " ".join(_BLEND_PATH.sub(" ", text).lower().split())
    named = re.search(r"\b(decimate|remesh)\b", t)
    if not named and not (_REDUCE_VERB.search(t) and (_REDUCE_OBJECT.search(t) or source)):
        return None
    if re.search(r"\b(delete|remove|export)\b", t):
        return None
    intent = Intent(kind="reduce", source=source)
    percent = re.search(r"\b(to|by)\s+(\d+(?:\.\d+)?)\s*(?:%|percent\b)", t)
    count = re.search(r"\b(?:to|under|below)\s+(?:about\s+|around\s+)?(\d[\d,]*(?:\.\d+)?)\s*(k|m)?\b", t)
    if percent:
        value = float(percent.group(2)) / 100
        intent.ratio = value if percent.group(1) == "to" else round(1 - value, 6)
    elif count:
        scale = {"k": 1_000, "m": 1_000_000}.get(count.group(2), 1)
        intent.polygons = int(float(count.group(1).replace(",", "")) * scale)
    elif re.search(r"\bhalf\b", t):
        intent.ratio = 0.5
    else:
        intent.ratio = DEFAULT_REDUCE_RATIO
    return intent


def _free_x(scene: List[Dict[str, Any]]) -> float:
    """X position just right of every existing object, so new objects never overlap old ones."""
    if not scene:
        return 0.0
    right = max(o["location"][0] + o["dimensions"][0] / 2 for o in scene)
    return round(right + 1.0, 2)


def _stem(name: str) -> str:
    """'TableLeg1.002' -> 'tableleg' (lower case letters only, numbers dropped)."""
    return re.sub(r"[^a-z]", "", name.split(".")[0].lower())


def _unique_name(base: str, scene: List[Dict[str, Any]], taken: List[str]) -> str:
    existing = {o["name"] for o in scene} | set(taken)
    if base not in existing:
        return base
    n = 1
    while f"{base}.{n:03d}" in existing:
        n += 1
    return f"{base}.{n:03d}"
