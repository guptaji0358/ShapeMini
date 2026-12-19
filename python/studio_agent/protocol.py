"""JSON-lines message handling for the native <-> Python boundary.

Each message is one UTF-8 JSON object per line, in both directions, whatever the system locale. Unknown message types are
answered with an error instead of being ignored, so mismatches show up early.
"""

from __future__ import annotations

import json
from typing import Any, Callable, Dict


def encode(message: Dict[str, Any]) -> str:
    return json.dumps(message, ensure_ascii=False, separators=(",", ":")) + "\n"


def decode(line: str) -> Dict[str, Any]:
    obj = json.loads(line)
    if not isinstance(obj, dict):
        raise ValueError("message must be a JSON object")
    return obj


def status(text: str) -> Dict[str, Any]:
    return {"type": "status", "text": text}


def progress(request_id: str, phase: str, text: str) -> Dict[str, Any]:
    return {"type": "progress", "id": request_id, "phase": phase, "text": text}


def reply(request_id: str, text: str, artifacts: Dict[str, Any] | None = None) -> Dict[str, Any]:
    out: Dict[str, Any] = {"type": "reply", "id": request_id, "text": text}
    if artifacts:
        out["artifacts"] = artifacts
    return out


def error(message: str, request_id: str | None = None) -> Dict[str, Any]:
    out: Dict[str, Any] = {"type": "error", "message": message}
    if request_id is not None:
        out["id"] = request_id
    return out


Handler = Callable[[Dict[str, Any]], Dict[str, Any]]
