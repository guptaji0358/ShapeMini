"""Image -> GLB on fal.ai (model fal-ai/hunyuan3d/v2), using the official fal Python client.

Flow: upload the reference image to fal's CDN (kept 1 hour) -> submit to the queue -> poll the
request status by request id -> fetch the result -> download the mesh -> check it is a GLB.

Configuration: FAL_KEY environment variable (read by the fal client; never printed or logged here).
Paid service: each generation is billed by fal (textured meshes cost more than white meshes).

Privacy: the image is sent to fal.ai and stored on its CDN for the lifetime set below. Local
temporary files are deleted after each run. Deleting a local file does not delete the fal copy;
request-history and CDN retention are controlled by fal account settings (see the project docs).
"""

from __future__ import annotations

import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from .image_to_blend import MIN_GLB_BYTES, ImageToBlendError

MODEL_ID = "fal-ai/hunyuan3d/v2"
ENV_KEY = "FAL_KEY"
INPUT_LIFETIME = "1h"          # CDN retention for the uploaded reference image
POLL_SECONDS = 5.0
TIMEOUT_SECONDS = 20 * 60      # the whole job, queue time included
MAX_RETRIES = 3                # per network call (upload, submit, status, download)
MAX_MESH_BYTES = 200 * 1024 * 1024
MAX_ATTEMPTS_NOTE = f"{MAX_RETRIES} attempts"


def is_configured() -> bool:
    return bool(os.environ.get(ENV_KEY, "").strip())


def _client():
    try:
        import fal_client
    except ImportError:
        raise ImageToBlendError("fal-client is not installed (pip install fal-client)") from None
    return fal_client


def _retry(call: Callable[[], Any], what: str, sleep: Callable[[float], None] = time.sleep) -> Any:
    """Run call(); retry transient failures with growing pauses. Never retries a 4xx answer."""
    last: Optional[Exception] = None
    for attempt in range(MAX_RETRIES):
        try:
            return call()
        except Exception as exc:  # the fal client raises several types; classify by status below
            response = getattr(exc, "response", None)
            status = getattr(exc, "status_code", None) or getattr(response, "status_code", None)
            if status is not None and 400 <= status < 500 and status not in (408, 429):
                detail = "account has no balance; top up at fal.ai/dashboard/billing" if status == 403 else ""
                raise ImageToBlendError(f"fal.ai rejected the {what} (HTTP {status}){': ' + detail if detail else ''}") from None
            last = exc
            if attempt + 1 < MAX_RETRIES:
                sleep(2.0 ** attempt)
    raise ImageToBlendError(f"fal.ai {what} failed after {MAX_ATTEMPTS_NOTE}: {type(last).__name__}")


def build_arguments(image_url: str, textured: bool = False, seed: Optional[int] = None,
                    num_inference_steps: int = 50, guidance_scale: float = 7.5,
                    octree_resolution: int = 256) -> Dict[str, Any]:
    """Request body for fal-ai/hunyuan3d/v2 (parameter names from the official API page)."""
    if not 1 <= num_inference_steps <= 100:
        raise ImageToBlendError("num_inference_steps must be between 1 and 100")
    args: Dict[str, Any] = {
        "input_image_url": image_url,
        "textured_mesh": bool(textured),
        "num_inference_steps": int(num_inference_steps),
        "guidance_scale": float(guidance_scale),
        "octree_resolution": int(octree_resolution),
        "enable_safety_checker": True,
    }
    if seed is not None:
        args["seed"] = int(seed)
    return args


def _download(url: str, dest: Path, timeout: float = 300) -> None:
    if not url.startswith("https://"):
        raise ImageToBlendError("fal.ai returned a non-HTTPS mesh URL; refusing to download it")
    request = urllib.request.Request(url, headers={"User-Agent": "AI3DStudio"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = response.read(MAX_MESH_BYTES + 1)
    if len(body) > MAX_MESH_BYTES:
        raise ImageToBlendError("the returned mesh is larger than the 200 MB limit")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(body)


def generate_glb(image: Path, glb_out: Path, textured: bool = False, seed: Optional[int] = None,
                 client: Any = None, sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic,
                 download: Callable[[str, Path], None] = _download) -> Dict[str, Any]:
    """Generate a mesh for one image and save it as glb_out. Returns {"request_id": ..., "textured": ...}."""
    if client is None and not is_configured():
        raise ImageToBlendError(f"fal.ai is not configured ({ENV_KEY} is not set)")
    fal = client or _client()
    if not image.is_file():
        raise ImageToBlendError("the reference image is missing")

    url = _retry(lambda: fal.upload_file(image, lifecycle=fal.StorageSettings(expires_in=INPUT_LIFETIME)),
                 "image upload", sleep)
    args = build_arguments(url, textured=textured, seed=seed)
    handle = _retry(lambda: fal.submit(MODEL_ID, arguments=args), "job submission", sleep)
    request_id = handle.request_id

    deadline = clock() + TIMEOUT_SECONDS
    while True:
        if clock() > deadline:
            _try_cancel(fal, request_id)
            raise ImageToBlendError(f"the fal.ai job did not finish within {TIMEOUT_SECONDS // 60} minutes "
                                    f"(request {request_id})")
        status = _retry(lambda: handle.status(), "status check", sleep)
        name = type(status).__name__
        if name == "Completed":
            break
        if name not in ("Queued", "InProgress"):
            raise ImageToBlendError(f"the fal.ai job ended with status {name} (request {request_id})")
        sleep(POLL_SECONDS)

    result = _retry(lambda: handle.get(), "result fetch", sleep)
    mesh = (result or {}).get("model_mesh") or {}
    mesh_url = mesh.get("url") if isinstance(mesh, dict) else None
    if not mesh_url:
        raise ImageToBlendError(f"fal.ai returned no mesh file (request {request_id})")

    glb_out.parent.mkdir(parents=True, exist_ok=True)
    tmp = glb_out.with_suffix(".download")
    _retry(lambda: download(mesh_url, tmp), "mesh download", sleep)
    try:
        head = tmp.read_bytes()[:4]
        if head != b"glTF" or tmp.stat().st_size < MIN_GLB_BYTES:
            raise ImageToBlendError("fal.ai returned a file that is not a GLB mesh "
                                    f"(request {request_id}); the importer only reads GLB")
        glb_out.parent.mkdir(parents=True, exist_ok=True)
        tmp.replace(glb_out)
    finally:
        tmp.unlink(missing_ok=True)
    return {"request_id": request_id, "textured": bool(textured)}


def _try_cancel(fal: Any, request_id: str) -> None:
    try:
        fal.cancel(MODEL_ID, request_id)
    except Exception:
        pass  # best effort: the timeout error is what the user needs to see
