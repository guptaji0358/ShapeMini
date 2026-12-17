"""Image -> GLB on the user's own Kaggle GPU, through the private kernels in python/kaggle/
(hunyuan3d_shape: geometry only; hunyuan3d_textured: geometry, UVs and a texture).

The image is embedded in a temporary copy of the kernel script and pushed as a new version of the
private kernel. No Kaggle dataset is created and nothing is made public. Pushing uploads the image
to the user's Kaggle account, so callers must get the user's consent first (see agent.py).

Configured when KAGGLE_USERNAME and KAGGLE_API_TOKEN are set and the `kaggle` CLI is on PATH.
The token is only read by the CLI from the environment; this module never reads or logs its value.
"""

from __future__ import annotations

import base64
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path
from typing import Callable, Dict, List

from .image_to_blend import MIN_GLB_BYTES, ImageToBlendError

KERNEL_DIR = Path(__file__).resolve().parents[1] / "kaggle" / "hunyuan3d_shape"
SCRIPT_NAME = "hunyuan3d_shape.py"
TEXTURED_KERNEL_DIR = KERNEL_DIR.with_name("hunyuan3d_textured")
TEXTURED_SCRIPT_NAME = "hunyuan3d_textured.py"
TEXTURE_ERROR_NAME = "texture_error.txt"
METADATA_NAME = "kernel-metadata.json"
MAX_IMAGE_SIDE = 768
POLL_SECONDS = 30
TIMEOUT_SECONDS = 45 * 60
TEXTURED_TIMEOUT_SECONDS = 90 * 60

Cli = Callable[[List[str]], str]


def is_configured() -> bool:
    return bool(os.environ.get("KAGGLE_USERNAME", "").strip()
                and os.environ.get("KAGGLE_API_TOKEN", "").strip()
                and shutil.which("kaggle")
                and (KERNEL_DIR / SCRIPT_NAME).is_file())


def cli_env() -> Dict[str, str]:
    """Environment for the CLI. A legacy API key (32 hex chars) only works as KAGGLE_KEY;
    left in KAGGLE_API_TOKEN, the CLI treats it as a new-style token and refuses to log in."""
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    token = env.get("KAGGLE_API_TOKEN", "").strip()
    if re.fullmatch(r"[0-9a-fA-F]{32}", token):
        del env["KAGGLE_API_TOKEN"]
        env["KAGGLE_KEY"] = token
    return env


def run_cli(args: List[str]) -> str:
    env = cli_env()
    try:
        done = subprocess.run([shutil.which("kaggle") or "kaggle", *args], capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=300,
                              stdin=subprocess.DEVNULL, env=env)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ImageToBlendError(f"the kaggle command could not run ({type(exc).__name__})") from None
    out = (done.stdout or "") + (done.stderr or "")
    if done.returncode != 0:
        raise ImageToBlendError(f"kaggle {' '.join(args[:2])} failed: {out.strip()[-400:]}")
    return out


def _encode_image(image: Path) -> str:
    """Downscaled PNG as base64. Re-encoding also drops EXIF data such as GPS position."""
    from PIL import Image

    with Image.open(image) as im:
        small = im.convert("RGBA")
    small.info.clear()
    small.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE))
    buf = io.BytesIO()
    small.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def texture_error_path(glb: Path) -> Path:
    """Where generate_textured_glb leaves the reason when only the texture stage failed."""
    return Path(glb).with_name(Path(glb).stem + ".texture-error.txt")


def prepare_kernel(image: Path, workdir: Path, run_id: str, textured: bool = False) -> str:
    """Write the kernel files for one run into workdir and return the kernel id."""
    kernel_dir = TEXTURED_KERNEL_DIR if textured else KERNEL_DIR
    script_name = TEXTURED_SCRIPT_NAME if textured else SCRIPT_NAME
    script = (kernel_dir / script_name).read_text(encoding="utf-8")
    script, n_image = re.subn(r'^TEST_IMAGE_B64 = "[^"]*"',
                              lambda _: f'TEST_IMAGE_B64 = "{_encode_image(image)}"', script, flags=re.M)
    script, n_id = re.subn(r'^RUN_ID = "[^"]*"', lambda _: f'RUN_ID = "{run_id}"', script, flags=re.M)
    if n_image != 1 or n_id != 1:
        raise ImageToBlendError("the Kaggle kernel script is missing its TEST_IMAGE_B64 or RUN_ID line")
    (workdir / script_name).write_text(script, encoding="utf-8")

    meta = json.loads((kernel_dir / METADATA_NAME).read_text(encoding="utf-8"))
    meta["id"] = f"{os.environ['KAGGLE_USERNAME'].strip()}/{meta['id'].split('/', 1)[-1]}"
    meta["is_private"] = True
    meta["dataset_sources"] = []
    (workdir / METADATA_NAME).write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta["id"]


def generate_glb(image: Path, glb_out: Path, cli: Cli = run_cli,
                 sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic, textured: bool = False,
                 prepare: Callable[[Path, Path, str, bool], str] | None = None) -> None:
    """Push the kernel with this image, wait for the run, and copy its GLB to glb_out."""
    run_id = uuid.uuid4().hex
    timeout = TEXTURED_TIMEOUT_SECONDS if textured else TIMEOUT_SECONDS
    pattern = r"output\.glb|run_id\.txt" + (r"|texture_error\.txt" if textured else "")
    with tempfile.TemporaryDirectory() as tmp:
        job = Path(tmp) / "job"
        job.mkdir()
        kernel = (prepare or prepare_kernel)(image, job, run_id, textured)
        pushed = cli(["kernels", "push", "-p", str(job)])
        if "successfully pushed" not in pushed.lower():
            raise ImageToBlendError(f"Kaggle did not accept the job: {pushed.strip()[-400:]}")

        deadline = clock() + timeout
        attempt = 0
        status = "unknown"
        while clock() < deadline:
            sleep(POLL_SECONDS)
            try:
                status = cli(["kernels", "status", kernel])
            except ImageToBlendError:
                continue  # transient network failure; the deadline bounds this
            upper = status.upper()
            if "ERROR" in upper or "CANCEL" in upper:
                raise ImageToBlendError(f"the Kaggle run failed; see https://www.kaggle.com/code/{kernel}")
            if "COMPLETE" not in upper:
                continue
            attempt += 1
            out = Path(tmp) / f"out{attempt}"
            out.mkdir()
            cli(["kernels", "output", kernel, "-p", str(out),
                 "--file-pattern", f"^({pattern})$"])
            marker, glb = out / "run_id.txt", out / "output.glb"
            if not marker.is_file() or marker.read_text(encoding="utf-8").strip() != run_id:
                continue  # still the previous version's output
            if not glb.is_file() or glb.stat().st_size < MIN_GLB_BYTES or glb.read_bytes()[:4] != b"glTF":
                raise ImageToBlendError("the Kaggle run did not return a valid GLB mesh")
            glb_out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(glb, glb_out)
            note = texture_error_path(glb_out)
            note.unlink(missing_ok=True)
            if textured and (out / TEXTURE_ERROR_NAME).is_file():
                shutil.copyfile(out / TEXTURE_ERROR_NAME, note)
            return
        raise ImageToBlendError(f"the Kaggle run did not finish within {timeout // 60} minutes "
                                f"(last status: {status.strip()[-200:]})")


def generate_textured_glb(image: Path, glb_out: Path, cli: Cli = run_cli,
                          sleep: Callable[[float], None] = time.sleep,
                          clock: Callable[[], float] = time.monotonic) -> None:
    """Like generate_glb, but the GLB comes back with UVs, a material and a texture image.

    If only the texture stage fails, glb_out is the untextured shape and texture_error_path(glb_out)
    holds the error.
    """
    generate_glb(image, glb_out, cli=cli, sleep=sleep, clock=clock, textured=True)
