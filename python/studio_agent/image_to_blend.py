"""Any image in, editable .blend out, using the free Hunyuan3D-2 Space for geometry.

Pipeline:
  image (any format Pillow reads) -> PNG -> Space shape_generation -> GLB -> headless Blender -> .blend

Geometry only: the Space's texture endpoint (generation_all) fails on the server side at the
time of writing, so the output is an untextured white mesh.

Configuration (optional environment variables):
  AI3D_HUNYUAN_SPACE  Gradio Space id, default "tencent/Hunyuan3D-2" (a public third-party service;
                      it has free quota and can be slow or unavailable)
  AI3D_BLENDER        path to blender.exe (see blender_runner.find_blender)
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional, Tuple

from .blender_runner import find_blender

DEFAULT_SPACE = "tencent/Hunyuan3D-2"
ENV_SPACE = "AI3D_HUNYUAN_SPACE"
MIN_GLB_BYTES = 1024
_BLEND_SCRIPT = Path(__file__).with_name("glb_to_blend.py")


IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".bmp", ".webp")
_QUOTED = re.compile(r'"([^"]+)"')


def find_image_path(text: str) -> Optional[Path]:
    """Return the first existing image file named in the chat text, quoted or as a bare token."""
    candidates = _QUOTED.findall(text) + text.split()
    for raw in candidates:
        cleaned = raw.strip().strip('"').rstrip(".,;")
        if cleaned.lower().endswith(IMAGE_EXTENSIONS):
            path = Path(cleaned)
            if path.is_file():
                return path
    return None


class ImageToBlendError(RuntimeError):
    """Any failure in the image-to-.blend pipeline, with a message the user can read."""


@dataclass
class BlendResult:
    blend: Path
    glb: Path
    polygons: int
    textured: bool = False


def prepare_png(source: Path, workdir: Path) -> Path:
    """Convert any image Pillow can read to an RGB PNG the Space accepts."""
    from PIL import Image, UnidentifiedImageError  # imported here so the module loads without Pillow

    if not source.exists():
        raise ImageToBlendError(f"image not found: {source}")
    try:
        with Image.open(source) as im:
            rgb = im.convert("RGB")
    except (UnidentifiedImageError, OSError) as exc:
        raise ImageToBlendError(f"could not read the image ({exc})") from None
    if min(rgb.size) < 64:
        raise ImageToBlendError("the image is too small (minimum 64 px on each side)")
    out = workdir / "input.png"
    rgb.save(out, format="PNG")
    return out


def generate_glb(png: Path, glb_out: Path, space: Optional[str] = None) -> None:
    """Call the Space's shape-only endpoint and copy the returned GLB to glb_out."""
    try:
        from gradio_client import Client, handle_file
    except ImportError:
        raise ImageToBlendError("gradio_client is not installed (pip install gradio_client)") from None

    space = space or os.environ.get(ENV_SPACE, DEFAULT_SPACE)
    try:
        client = Client(space, verbose=False)
        result = client.predict(
            "", handle_file(str(png)),          # prompt (unused for image input), image
            None, None, None, None,             # optional front/back/left/right views
            30, 5.0, 1234, 256, True, 8000, True,
            api_name="/shape_generation",
        )
    except Exception as exc:  # gradio raises many types; all are user-facing failures here
        raise ImageToBlendError(f"the generation service failed: {exc}") from None

    source = result[0].get("value") if isinstance(result, (list, tuple)) and result and isinstance(result[0], dict) else None
    if not source or not Path(source).exists():
        raise ImageToBlendError("the service returned no mesh file")
    glb_out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, glb_out)
    data = glb_out.read_bytes()[:4]
    if data != b"glTF" or glb_out.stat().st_size < MIN_GLB_BYTES:
        glb_out.unlink(missing_ok=True)
        raise ImageToBlendError("the returned file is not a valid GLB mesh")


def glb_to_blend(glb: Path, blend_out: Path, blender_exe: Optional[str] = None,
                 timeout: int = 600) -> Tuple[int, bool]:
    """Import the GLB into headless Blender, save a .blend, return (polygon count, has UVs and texture)."""
    exe = blender_exe or find_blender()
    if not exe:
        raise ImageToBlendError("Blender not found. Set AI3D_BLENDER to blender.exe.")
    blend_out.parent.mkdir(parents=True, exist_ok=True)
    if blend_out.exists():
        blend_out.unlink()
    cmd = [exe, "-b", "--factory-startup", "-P", str(_BLEND_SCRIPT), "--",
           str(blend_out.resolve()), str(glb.resolve())]
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise ImageToBlendError("Blender did not finish in time") from None
    polygons = None
    textured = False
    for line in done.stdout.splitlines():
        if line.startswith("POLYGONS "):
            polygons = int(line.split()[1])
        elif line.startswith("TEXTURED "):
            textured = line.split()[1] == "1"
    if done.returncode != 0 or not blend_out.exists() or not polygons:
        tail = (done.stderr or done.stdout).strip().splitlines()[-3:]
        raise ImageToBlendError("Blender conversion failed: " + " | ".join(tail))
    return polygons, textured


def image_to_blend(image: Path, blend_out: Path, space: Optional[str] = None,
                   blender_exe: Optional[str] = None,
                   generate: Optional[Callable[[Path, Path], None]] = None) -> BlendResult:
    """Full pipeline. Raises ImageToBlendError with a readable message on any failure.

    generate(png, glb_out) replaces the default Space call, e.g. kaggle_backend.generate_glb.
    """
    blend_out = Path(blend_out)
    glb_out = blend_out.with_suffix(".glb")
    with tempfile.TemporaryDirectory() as tmp:
        png = prepare_png(Path(image), Path(tmp))
        if generate is not None:
            generate(png, glb_out)
        else:
            generate_glb(png, glb_out, space)
    polygons, textured = glb_to_blend(glb_out, blend_out, blender_exe)
    return BlendResult(blend=blend_out, glb=glb_out, polygons=polygons, textured=textured)
