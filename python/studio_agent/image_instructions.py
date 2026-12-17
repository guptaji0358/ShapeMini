"""Text instructions that come with a reference image in the same chat request.

The image-to-3D models used here are conditioned on the image only, so the text is applied as a
refinement: it is parsed by rules, then run on the generated model in headless Blender
(refine_model.py) before the model is added to the scene. Text that no rule understands is
reported back to the user instead of being dropped silently.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from .blender_runner import find_blender
from .image_to_blend import IMAGE_EXTENSIONS
from .planner import PALETTE, _reduce_intent

_SCRIPT = Path(__file__).with_name("refine_model.py")
TIMEOUT_SECONDS = 900
# GLB and .blend are always produced by the image pipeline; these are the extra ones.
EXTRA_FORMATS = ("obj", "fbx", "stl", "usdz")


class RefineError(RuntimeError):
    """The instructions could not be applied. The generated files are left as they were."""


@dataclass
class Instructions:
    color: Optional[str] = None        # a PALETTE name
    height_m: Optional[float] = None
    rotate_deg: Optional[float] = None
    axis: str = "z"
    polygons: Optional[int] = None
    ratio: Optional[float] = None
    formats: List[str] = field(default_factory=list)
    unsupported: List[str] = field(default_factory=list)

    def steps(self) -> List[str]:
        out = []
        if self.color:
            out.append(f"colour it {self.color}")
        if self.polygons is not None:
            out.append(f"reduce it to about {self.polygons:,} polygons")
        elif self.ratio is not None:
            out.append(f"reduce it to about {self.ratio * 100:g}% of its polygons")
        if self.rotate_deg is not None:
            out.append(f"rotate it {self.rotate_deg:g} degrees around {self.axis.upper()}")
        if self.height_m is not None:
            out.append(f"make it {self.height_m:g} m tall")
        if self.formats:
            out.append("also export " + ", ".join(f.upper() for f in self.formats))
        return out

    def plan_note(self) -> str:
        """Said before generation starts (in the upload consent question)."""
        note = ""
        if self.steps():
            note += " From your text, after generation I will: " + "; ".join(self.steps()) + "."
        return note + self.unsupported_note()

    def unsupported_note(self) -> str:
        if not self.unsupported:
            return ""
        quoted = "; ".join(f"'{c}'" for c in self.unsupported)
        return (f" I cannot apply this part of your text: {quoted}. The shape comes from the image; from text "
                "I can set a colour, height, rotation, polygon count and extra export formats.")


_COLORS = "|".join(PALETTE)
_IT = r"(?:it|this|that|the (?:model|object|result|mesh))"
_COLOR = re.compile(rf"\b(?:(?:make|turn) {_IT}|(?:paint|colou?r)(?: {_IT})?(?: in)?|colou?r\s*[:=]|in)\s+({_COLORS})\b")
_UNIT = r"(mm|millimet(?:er|re)s?|cm|centimet(?:er|re)s?|m|met(?:er|re)s?)"
_NUM = r"(\d+(?:\.\d+)?)"
_HEIGHT = re.compile(rf"\b{_NUM}\s*{_UNIT}\s+(?:tall|high|in height)\b|\bheight\s*(?:of|to|:|=)?\s*{_NUM}\s*{_UNIT}\b")
_ROTATE = re.compile(r"\b(?:rotate|turn)\b.*?(-?\d+(?:\.\d+)?)\s*(?:degrees?\b|deg\b|°)(?:.*?\b([xyz])\b)?")
_FORMAT = re.compile(r"\b(obj|fbx|stl|usdz)\b")
_FILLER = set("""a an the this that it its from of to as into with using use based on in for me my please can you
    could i want make create generate build turn convert model 3d object mesh image images photo picture pic
    reference references file files attached here these those is and then also save export glb gltf blend
    shape only geometry untextured no without texture textures textured""".split())


def _metres(value: str, unit: str) -> float:
    scale = 0.001 if unit.startswith(("mm", "milli")) else 0.01 if unit.startswith(("cm", "centi")) else 1.0
    return float(value) * scale


def parse(text: str) -> Instructions:
    """Read the instructions out of a chat request that also names one or more image files."""
    ext = "|".join(re.escape(e) for e in IMAGE_EXTENSIONS)
    bare = re.sub(rf'"[^"]*(?:{ext})"', " ", text, flags=re.I)
    bare = re.sub(rf"\S+(?:{ext})(?=$|[\s.,;:!?])", " ", bare, flags=re.I)
    out = Instructions()
    # A comma or full stop between digits belongs to a number ("20,000", "1.5 m").
    for raw in re.split(r"[;\n!?]|[,.](?!\d)|\b(?:and|then)\b", bare.lower()):
        clause = " ".join(raw.split()).strip(" :-")
        if not clause:
            continue
        understood = False
        color = _COLOR.search(clause)
        if color:
            out.color, understood = color.group(1), True
        height = _HEIGHT.search(clause)
        if height:
            value = _metres(*(height.group(1, 2) if height.group(1) else height.group(3, 4)))
            if value > 0:
                out.height_m, understood = value, True
        rotate = _ROTATE.search(clause)
        if rotate:
            out.rotate_deg, out.axis, understood = float(rotate.group(1)), rotate.group(2) or "z", True
        reduce = _reduce_intent(clause)
        if reduce is not None:
            valid = reduce.polygons >= 1 if reduce.polygons is not None else 0 < (reduce.ratio or 0) < 1
            if valid:
                out.polygons, out.ratio, understood = reduce.polygons, reduce.ratio, True
        else:
            for fmt in _FORMAT.findall(clause):
                understood = True
                if fmt not in out.formats:
                    out.formats.append(fmt)
        if not understood and set(re.findall(r"[^\W_]+", clause)) - _FILLER:
            out.unsupported.append(clause)
    return out


def apply(instructions: Instructions, blend: Path, glb: Path,
          blender_exe: Optional[str] = None) -> str:
    """Apply the instructions to the generated .blend and GLB in place; return text for the chat reply.

    Blender writes to a temporary folder first, so a failure leaves the generated files unchanged.
    """
    if not instructions.steps():
        return instructions.unsupported_note()
    exe = blender_exe or find_blender()
    if not exe:
        raise RefineError("Blender not found. Set AI3D_BLENDER to blender.exe.")
    blend, glb = Path(blend).resolve(), Path(glb).resolve()
    with tempfile.TemporaryDirectory(dir=blend.parent, prefix=".refine-") as tmp:
        outputs = {"blend": str(Path(tmp) / blend.name), "glb": str(Path(tmp) / glb.name)}
        for fmt in instructions.formats:
            outputs[fmt] = str(Path(tmp) / f"{blend.stem}.{fmt}")
        job: Dict[str, Any] = {
            "source": str(blend), "outputs": outputs, "result": str(Path(tmp) / "result.json"),
            "color": list(PALETTE[instructions.color]) if instructions.color else None,
            "height": instructions.height_m, "rotate": instructions.rotate_deg, "axis": instructions.axis,
            "polygons": instructions.polygons, "ratio": instructions.ratio,
        }
        job_path = Path(tmp) / "job.json"
        job_path.write_text(json.dumps(job), encoding="utf-8")
        try:
            done = subprocess.run([exe, "-b", "--factory-startup", "-noaudio", "--python", str(_SCRIPT),
                                   "--", str(job_path)], capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", timeout=TIMEOUT_SECONDS)
        except (subprocess.TimeoutExpired, OSError) as exc:
            raise RefineError(f"Blender could not finish ({type(exc).__name__})") from None
        result_path = Path(job["result"])
        if not result_path.exists():
            tail = (done.stderr or done.stdout or "").strip().splitlines()[-3:]
            raise RefineError("Blender produced no result: " + " | ".join(tail))
        result = json.loads(result_path.read_text(encoding="utf-8"))
        if not result.get("ok"):
            raise RefineError(result.get("error") or "unknown Blender error")
        missing = [k for k, p in outputs.items() if not Path(p).is_file() or not Path(p).stat().st_size]
        if missing:
            raise RefineError("Blender did not write: " + ", ".join(missing))
        for key, path in outputs.items():
            target = blend if key == "blend" else glb if key == "glb" else blend.with_suffix(f".{key}")
            os.replace(path, target)

    parts = []
    if instructions.color:
        parts.append(f"coloured it {instructions.color}")
    if instructions.polygons is not None or instructions.ratio is not None:
        parts.append(f"reduced it from {result['before']:,} to {result['after']:,} polygons")
    if instructions.rotate_deg is not None:
        parts.append(f"rotated it {instructions.rotate_deg:g} degrees around {instructions.axis.upper()}")
    if instructions.height_m is not None:
        parts.append(f"scaled it to {result['dimensions'][2]:.3g} m tall")
    if instructions.formats:
        parts.append("exported " + ", ".join(f"{blend.stem}.{f}" for f in instructions.formats))
    return " From your text I " + "; ".join(parts) + "." + instructions.unsupported_note()
