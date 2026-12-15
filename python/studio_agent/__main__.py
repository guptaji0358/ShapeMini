"""Entry point: python -I -m studio_agent (started by the native app)."""

from __future__ import annotations

import sys

from . import __version__
from .protocol import decode, encode, error, status


def handle_chat(msg: dict) -> dict:
    # Stub: the real agent loop replaces this. It proves the round trip works.
    text = str(msg.get("text", ""))
    return {
        "id": str(msg.get("id", "")),
        "type": "reply",
        "text": f"[agent stub v{__version__}] received: {text}",
    }


HANDLERS = {"chat": handle_chat}


def write(message: dict) -> None:
    sys.stdout.write(encode(message))
    sys.stdout.flush()


def main() -> int:
    write(status(f"runtime {__version__} ready"))
    for raw in sys.stdin:
        line = raw.strip()
        if not line:
            continue
        try:
            msg = decode(line)
        except ValueError as exc:
            write(error(f"bad json: {exc}"))
            continue
        handler = HANDLERS.get(msg.get("type", ""))
        if handler is None:
            write(error(f"unknown message type: {msg.get('type')!r}", msg.get("id")))
            continue
        write(handler(msg))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
