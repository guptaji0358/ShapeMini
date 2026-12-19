"""Entry point: python -I -m studio_agent (started by the native app)."""

from __future__ import annotations

import sys
import threading

from . import __version__
from .agent import Agent
from .blender_runner import BlenderRunner, default_workspace
from .control import Controller, protocol_stdin
from .live_blender import LiveRouter
from .llm_reasoner import build_reasoner
from .protocol import decode, encode, error, progress, reply, status
from .recorder import SessionRecorder

_agent: Agent | None = None
_recorder: SessionRecorder | None = None
_controller: Controller | None = None
_write_lock = threading.Lock()  # replies come from the task thread, errors also from the reading thread


def get_agent() -> Agent:
    global _agent
    if _agent is None:
        _agent = Agent(BlenderRunner(default_workspace()), reasoner=build_reasoner())
    return _agent


_router: LiveRouter | None = None


def get_router() -> LiveRouter:
    """The agent behind the 'connect to blender' switch (live_blender.py)."""
    global _router
    if _router is None:
        _router = LiveRouter(get_agent())
    return _router


def write(message: dict) -> None:
    with _write_lock:
        sys.stdout.write(encode(message))
        sys.stdout.flush()


def handle_chat(msg: dict) -> None:
    request_id = str(msg.get("id", ""))
    text = str(msg.get("text", ""))

    phases = []

    def emit(event: dict) -> None:
        phases.append({"phase": event["phase"], "text": event["text"]})
        write(progress(request_id, event["phase"], event["text"]))

    result = _controller.run_chat(get_router(), request_id, text, emit)
    write(reply(request_id, result["text"], result.get("artifacts")))
    # Recording must never break the chat: a failure is reported, the reply already went out.
    try:
        global _recorder
        if _recorder is None:
            _recorder = SessionRecorder(get_agent().workspace)
        _recorder.record(request_id, text, phases, result)
    except OSError as exc:
        write(error(f"session recording failed: {exc}", request_id))


HANDLERS = {"chat": handle_chat}


def use_utf8_output() -> None:
    """Write the protocol as UTF-8 whatever the locale says (stdin: control.protocol_stdin).

    A lone surrogate (from a "\\udxxx" escape or an odd file name) cannot be encoded; backslashreplace
    writes it as that same JSON escape.
    """
    if hasattr(sys.stdout, "reconfigure"):  # a replaced stream (tests) may only hold str
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")


def main() -> int:
    global _controller
    use_utf8_output()
    _controller = Controller(write, lambda: get_agent())
    write(status(f"runtime {__version__} ready"))
    try:
        _serve(protocol_stdin())
    finally:
        _controller.close()
    return 0


def _serve(lines) -> None:
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        try:
            msg = decode(line)
        except ValueError as exc:
            write(error(f"bad json: {exc}"))
            continue
        if msg.get("type") == "control":
            _controller.handle(msg)
            continue
        handler = HANDLERS.get(msg.get("type", ""))
        if handler is None:
            write(error(f"unknown message type: {msg.get('type')!r}", msg.get("id")))
            continue
        _controller.submit(handler, msg)


if __name__ == "__main__":
    raise SystemExit(main())
