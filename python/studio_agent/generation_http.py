"""Remote image-to-3D provider: sends a reference image to an HTTP service and receives an OBJ mesh.

This is the provider path for GPU models that do not run on this machine (for example
Hunyuan3D-2 on a cloud GPU). The app talks only to this contract, never to a vendor SDK.

Contract (any service that follows it can be plugged in):
  POST <url>
    Content-Type: image/png or image/jpeg (from the file extension)
    Authorization: Bearer <token>   (only if AI3D_IMAGE3D_TOKEN is set)
    Body: raw image bytes
  Response 200: body is a Wavefront OBJ mesh (text).
  Any other status, a timeout, or a body that is not a valid OBJ is a GenerationError.

Configuration (environment variables):
  AI3D_IMAGE3D_URL      e.g. https://my-gpu-service.example/generate
  AI3D_IMAGE3D_TOKEN    optional bearer token; never printed or logged
  AI3D_IMAGE3D_TIMEOUT  optional seconds, default 900
"""

from __future__ import annotations

import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Optional

from .generation import DEFAULT_TIMEOUT_S, MIN_IMAGE_BYTES, GenerationError, validate_obj

ENV_URL = "AI3D_IMAGE3D_URL"
ENV_TOKEN = "AI3D_IMAGE3D_TOKEN"
ENV_TIMEOUT = "AI3D_IMAGE3D_TIMEOUT"
MAX_RESPONSE_BYTES = 200 * 1024 * 1024  # 200 MB cap on a returned mesh

_CONTENT_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}


class HttpImageTo3DBackend:
    """Calls a remote image-to-3D service. Implements the ImageTo3DBackend protocol."""

    name = "http-service"

    def __init__(self, url: Optional[str] = None, token: Optional[str] = None,
                 timeout_s: Optional[int] = None):
        self.url = (url if url is not None else os.environ.get(ENV_URL, "")).strip()
        self.token = token if token is not None else os.environ.get(ENV_TOKEN, "")
        if timeout_s is None:
            raw = os.environ.get(ENV_TIMEOUT, "")
            timeout_s = int(raw) if raw.strip().isdigit() else DEFAULT_TIMEOUT_S
        self.timeout_s = timeout_s

    def available(self) -> bool:
        return self.url.startswith("https://") or self.url.startswith("http://")

    def generate(self, image: Path, output: Path) -> None:
        if not self.available():
            raise GenerationError(f"no image-to-3D service configured ({ENV_URL} is not set)")
        if not image.exists() or image.stat().st_size < MIN_IMAGE_BYTES:
            raise GenerationError("the input image is missing or too small")
        content_type = _CONTENT_TYPES.get(image.suffix.lower())
        if content_type is None:
            raise GenerationError("the input image must be PNG or JPEG")

        headers = {"Content-Type": content_type}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        request = urllib.request.Request(self.url, data=image.read_bytes(), headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_s) as response:
                if response.status != 200:
                    raise GenerationError(f"the service answered HTTP {response.status}")
                body = response.read(MAX_RESPONSE_BYTES + 1)
        except urllib.error.HTTPError as exc:
            raise GenerationError(f"the service answered HTTP {exc.code}") from None
        except urllib.error.URLError as exc:
            raise GenerationError(f"could not reach the service: {exc.reason}") from None
        except TimeoutError:
            raise GenerationError(f"the service did not answer within {self.timeout_s} s") from None
        if len(body) > MAX_RESPONSE_BYTES:
            raise GenerationError("the returned mesh is larger than the 200 MB limit")

        output.parent.mkdir(parents=True, exist_ok=True)
        if output.exists():
            output.unlink()  # never validate a stale mesh from an earlier run
        output.write_bytes(body)
        # Validate before the caller can trust it. A body that is not OBJ is rejected here.
        try:
            validate_obj(output)
        except GenerationError:
            output.unlink(missing_ok=True)
            raise


def backend_from_env() -> HttpImageTo3DBackend:
    """Build the HTTP backend from environment variables. Check `available()` before use."""
    return HttpImageTo3DBackend()
