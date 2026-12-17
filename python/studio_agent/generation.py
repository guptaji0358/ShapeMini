"""GENERATE: turn an image into a 3D mesh with a local model, behind one interface.

The app never depends on a particular model. A backend implements `ImageTo3DBackend`.
The first concrete backend, `CommandBackend`, runs any local program you configure
(for example a wrapper around TripoSR, Stable Fast 3D or Hunyuan3D). The command gets
the input image path and an output path, and must write an OBJ file there.

Configuration (environment variable):
  AI3D_IMAGE3D_CMD  command line with {input} and {output} placeholders, e.g.
                    "python C:/models/triposr/run.py {input} {output}"

Every result is checked before it is accepted: the file must parse as OBJ with
real triangles and a non-zero size. Nothing is trusted just because the model exited 0.
"""

from __future__ import annotations

import os
import shlex
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Protocol, Tuple

ENV_COMMAND = "AI3D_IMAGE3D_CMD"
DEFAULT_TIMEOUT_S = 900
MIN_IMAGE_BYTES = 64


class GenerationError(RuntimeError):
    """Raised when a backend is missing, fails, or produces a mesh that fails validation."""


@dataclass
class MeshStats:
    vertices: int
    triangles: int
    size: Tuple[float, float, float]


class ImageTo3DBackend(Protocol):
    name: str

    def available(self) -> bool: ...

    def generate(self, image: Path, output: Path) -> None:
        """Write an OBJ mesh to `output`. Raise GenerationError on failure."""
        ...


def validate_obj(path: Path) -> MeshStats:
    """Parse a Wavefront OBJ file and reject empty, degenerate or non-finite meshes."""
    if not path.exists():
        raise GenerationError(f"no mesh was written to {path}")
    vertices: List[Tuple[float, float, float]] = []
    triangles = 0
    with path.open("r", encoding="utf-8", errors="replace") as fh:
        for line_no, raw in enumerate(fh, 1):
            parts = raw.split()
            if not parts or parts[0].startswith("#"):
                continue
            if parts[0] == "v":
                if len(parts) < 4:
                    raise GenerationError(f"line {line_no}: vertex needs three coordinates")
                try:
                    xyz = tuple(float(p) for p in parts[1:4])
                except ValueError as exc:
                    raise GenerationError(f"line {line_no}: bad vertex ({exc})") from None
                if any(c != c or c in (float("inf"), float("-inf")) for c in xyz):
                    raise GenerationError(f"line {line_no}: non-finite vertex")
                vertices.append(xyz)
            elif parts[0] == "f":
                if len(parts) < 4:
                    raise GenerationError(f"line {line_no}: face needs three vertices")
                refs = [int(p.split("/")[0]) for p in parts[1:]]
                count = len(vertices)
                for r in refs:
                    idx = r - 1 if r > 0 else count + r  # OBJ indices are 1-based; negatives count back
                    if not (0 <= idx < count):
                        raise GenerationError(f"line {line_no}: face refers to a missing vertex")
                triangles += len(refs) - 2  # fan triangulation for polygons
    if not vertices or triangles <= 0:
        raise GenerationError("the mesh has no triangles")
    size = tuple(max(v[i] for v in vertices) - min(v[i] for v in vertices) for i in range(3))
    if max(size) <= 0:
        raise GenerationError("the mesh has zero size")
    return MeshStats(vertices=len(vertices), triangles=triangles, size=size)


class CommandBackend:
    """Runs a local command. {input} and {output} are replaced with quoted file paths."""

    name = "local-command"

    def __init__(self, command: Optional[str] = None, timeout_s: int = DEFAULT_TIMEOUT_S):
        self.command = command if command is not None else os.environ.get(ENV_COMMAND, "")
        self.timeout_s = timeout_s

    def available(self) -> bool:
        return bool(self.command.strip())

    def generate(self, image: Path, output: Path) -> None:
        if not self.available():
            raise GenerationError(f"no image-to-3D command configured ({ENV_COMMAND} is not set)")
        if not image.exists() or image.stat().st_size < MIN_IMAGE_BYTES:
            raise GenerationError("the input image is missing or too small")
        output.parent.mkdir(parents=True, exist_ok=True)
        if output.exists():
            output.unlink()  # never validate a stale mesh from an earlier run
        # Split the template first, then fill placeholders, so paths with spaces stay one argument.
        argv = [_unquote(part).replace("{input}", str(image)).replace("{output}", str(output))
                for part in shlex.split(self.command, posix=False)]
        try:
            done = subprocess.run(argv, capture_output=True, text=True, timeout=self.timeout_s)
        except subprocess.TimeoutExpired:
            raise GenerationError(f"the generator did not finish within {self.timeout_s} s") from None
        except OSError as exc:
            raise GenerationError(f"could not start the generator: {exc}") from None
        if done.returncode != 0:
            tail = (done.stderr or done.stdout or "").strip().splitlines()[-3:]
            raise GenerationError("the generator failed: " + " | ".join(tail))


def _unquote(part: str) -> str:
    """posix=False keeps quotes inside tokens; strip one matching pair so Windows paths work."""
    if len(part) >= 2 and part[0] == part[-1] and part[0] in "\"'":
        return part[1:-1]
    return part


def generate_mesh(backend: ImageTo3DBackend, image: Path, output: Path) -> MeshStats:
    """Run a backend and return validated mesh statistics, or raise GenerationError."""
    if not backend.available():
        raise GenerationError(f"image-to-3D backend '{backend.name}' is not available")
    backend.generate(image, output)
    return validate_obj(output)
