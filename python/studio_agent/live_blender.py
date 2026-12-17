"""ACT engine for a live Blender: the scene the user has open, reached through the Blender MCP add-on.

The add-on (extension "mcp" from lab.blender.org) listens on localhost:9876 and executes Python
sent as null-terminated JSON: {"type": "execute", "code": str, "strict_json": bool}. This module
talks to that socket directly, so no MCP server process is needed.

LiveBlenderRunner has the same interface as BlenderRunner, so the agent loop is unchanged.
LiveRouter sits in front of the Agent and switches its runner on 'connect to blender' (only after
the user confirms, because the target is a scene they have open) and 'disconnect blender'.

The user's .blend file is never saved. After each request the meshes are mirrored into
<workspace>/live/scene.json for the app's 3D view.
"""

from __future__ import annotations

import json
import os
import re
import socket
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from .blender_runner import WORKER, BlenderError

HOST_ENV, PORT_ENV = "BLENDER_MCP_HOST", "BLENDER_MCP_PORT"  # same variables as the official MCP server
LOOPBACK = {"localhost", "127.0.0.1", "::1"}
TIMEOUT = 120.0
SUPPORTED_OPS = {"add_primitive", "delete", "import_glb"}


def default_address() -> tuple:
    host = os.environ.get(HOST_ENV, "").strip() or "localhost"
    return host, int(os.environ.get(PORT_ENV, "").strip() or 9876)


def execute(code: str, host: str, port: int, timeout: float = TIMEOUT) -> Dict[str, Any]:
    """Run `code` in the live Blender and return the dict it stored in `result`."""
    if host not in LOOPBACK:  # the add-on executes arbitrary Python; never talk to another machine
        raise BlenderError(f"Refusing to connect to {host}: only a Blender on this computer is supported.")
    request = json.dumps({"type": "execute", "code": code, "strict_json": True}).encode("utf-8") + b"\0"
    deadline = time.monotonic() + timeout
    buf = bytearray()
    unreachable = f"Cannot reach Blender at {host}:{port}. Open Blender with the MCP add-on enabled and its server started."
    try:
        connection = socket.create_connection((host, port), timeout=min(timeout, 5.0))
    except OSError as exc:
        raise BlenderError(f"{unreachable} ({exc})") from exc
    try:
        with connection as sock:
            sock.sendall(request)
            while b"\0" not in buf:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise socket.timeout()
                sock.settimeout(remaining)
                chunk = sock.recv(65536)
                if not chunk:
                    break
                buf.extend(chunk)
    except socket.timeout as exc:
        raise BlenderError(f"Blender at {host}:{port} did not answer in time. It may be busy or showing a dialog; "
                           "check the scene before repeating the request, because it may still run.") from exc
    except OSError as exc:
        raise BlenderError(f"The connection to Blender at {host}:{port} failed ({exc}).") from exc
    if b"\0" not in buf:
        raise BlenderError("Blender closed the connection before sending a complete answer.")
    try:
        response = json.loads(bytes(buf[:buf.index(b"\0")]).decode("utf-8"))
    except ValueError as exc:
        raise BlenderError(f"Blender sent an invalid answer: {exc}") from exc
    if response.get("status") != "ok":
        lines = str(response.get("message") or "unknown Blender error").strip().splitlines()
        raise BlenderError(lines[-1] if lines else "unknown Blender error")
    return response.get("result") or {}


# Executed inside the live Blender. The operations themselves are blender_worker.py's functions,
# loaded without its trailing main() call, so headless and live runs behave the same.
_REMOTE = r'''
import ast, contextlib, json, os, bpy

def _ai3d(job):
    ns = {"__name__": "ai3d_live_worker", "__file__": job["worker"]}
    with open(job["worker"], encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    tree.body = [n for n in tree.body
                 if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Call)
                         and getattr(n.value.func, "id", None) == "main")]
    exec(compile(tree, job["worker"], "exec"), ns)

    wm = bpy.context.window_manager
    window = bpy.context.window or (wm.windows[0] if wm.windows else None)
    with bpy.context.temp_override(window=window) if window else contextlib.nullcontext():
        scene = bpy.context.scene
        state = bpy.app.driver_namespace  # Blender clears this when another file is loaded
        if job.get("claim"):
            state["ai3d_live_token"] = job["claim"]
            state["ai3d_live_scene"] = scene.name
        elif job.get("token") and (state.get("ai3d_live_token") != job["token"]
                                   or state.get("ai3d_live_scene") != scene.name):
            return {"refused": "Blender now has a different file or scene open than the one you connected to. "
                               "Say 'connect to blender' to review and confirm it."}
        ops, exports = job.get("ops", []), job.get("exports") or {}
        if ops and bpy.context.mode != "OBJECT":
            return {"refused": "Blender is in %s mode. Switch it to Object Mode, then ask again."
                               % bpy.context.mode.replace("_", " ").title()}
        adding = [op["name"] for op in ops if op["op"] == "add_primitive"]
        taken = [n for n in adding if n in bpy.data.objects]
        if taken:
            return {"refused": "The open file already uses the name(s) %s, so nothing was changed." % ", ".join(taken)}
        try:
            for op in ops:
                kind = op["op"]
                if kind == "add_primitive":
                    ns["add_primitive"](op)
                elif kind == "import_glb":
                    ns["import_glb"](op["path"])
                elif kind == "delete":  # only objects of the open scene, not same-named ones elsewhere
                    ns["delete_objects"]([n for n in op.get("names", []) if n in scene.objects])
        finally:
            if ops:
                bpy.context.view_layer.update()
                try:
                    bpy.ops.ed.undo_push(message="AI 3D Studio")
                except RuntimeError:
                    pass
        if exports:
            ns["export_files"](exports)
        ns["export_scene_json"](job["scene_json"])
        return {"objects": ns["summarize"](), "file": bpy.data.filepath, "scene": scene.name,
                "mode": bpy.context.mode, "version": bpy.app.version_string}

result = _ai3d(json.loads(__JOB__))
'''


class LiveBlenderRunner:
    def __init__(self, workspace: Path, address: Optional[tuple] = None, timeout: float = TIMEOUT):
        self.workspace = Path(workspace)
        self.host, self.port = address or default_address()
        self.timeout = timeout
        live_dir = self.workspace / "live"
        live_dir.mkdir(parents=True, exist_ok=True)
        # Never written. The agent derives the scene.json location for the viewport from this path.
        self.scene_path = live_dir / "scene.blend"
        self.token: Optional[str] = None

    def _call(self, **job: Any) -> Dict[str, Any]:
        job.update(worker=str(WORKER), token=self.token,
                   scene_json=str(self.scene_path.with_name("scene.json").resolve()))
        result = execute(_REMOTE.replace("__JOB__", repr(json.dumps(job))), self.host, self.port, self.timeout)
        if result.get("refused"):
            raise BlenderError(result["refused"])
        return result

    def describe(self) -> Dict[str, Any]:
        """What is open in Blender right now. Changes nothing in it."""
        return self._call()

    def claim(self) -> Dict[str, Any]:
        """Bind this runner to the file and scene that are open now. Call only after the user agreed."""
        token = uuid.uuid4().hex
        result = self._call(claim=token)
        self.token = token
        return result

    @property
    def blender_exe(self) -> str:
        raise BlenderError("You are connected to your own Blender window, so you can edit the scene there directly.")

    def available(self) -> bool:
        return True  # an unreachable Blender is reported by the call itself, with a better message

    def observe(self) -> List[Dict[str, Any]]:
        return self._call()["objects"]

    def run(self, ops: List[Dict[str, Any]], render: Optional[str] = None,
            exports: Optional[Dict[str, str]] = None, **other: Any) -> Dict[str, Any]:
        unsupported = sorted({str(op.get("op")) for op in ops} - SUPPORTED_OPS) + sorted(k for k, v in other.items() if v)
        if unsupported:
            raise BlenderError(f"'{', '.join(unsupported)}' is not supported on the live Blender scene yet. "
                               "Say 'disconnect blender' and ask again.")
        if not self.token:
            raise BlenderError("Changes to the open Blender scene have not been confirmed.")
        # No preview render: rendering would change the render settings of the user's scene.
        paths = {k: str(Path(v).resolve()) for k, v in (exports or {}).items()}
        result = self._call(ops=ops, exports=paths)
        return {"ok": True, "objects": result["objects"], "exports": paths}

    def reduce(self, *args: Any, **kwargs: Any) -> Dict[str, Any]:
        raise BlenderError("Reducing polygons is not supported on the live Blender scene yet. "
                           "Say 'disconnect blender' and ask again.")


_CONNECT = re.compile(r"^(please )?(connect|attach)( to)?( the| my)?( live| open)? blender( scene)?( please)?$"
                      r"|^(please )?use( the| my)? (live|open) blender( scene)?$")
_DISCONNECT = re.compile(r"^(please )?(disconnect|detach)( from)?( the| my)?( live| open)?( blender)?( scene)?( please)?$"
                         r"|^(please )?use headless( blender)?$")
_YES = {"yes", "y", "confirm", "ok", "do it", "go ahead"}
_NO = {"no", "n", "cancel", "stop"}


class LiveRouter:
    """Chat front for an Agent: owns the connect/confirm/disconnect commands, passes the rest through."""

    def __init__(self, agent, make_runner: Callable[[Path], LiveBlenderRunner] = LiveBlenderRunner):
        self.agent = agent
        self.make_runner = make_runner
        self.offered: Optional[LiveBlenderRunner] = None  # described to the user, awaiting their yes
        self.headless = None                              # the agent's own runner while connected
        self.saved_iterations = None

    # The rest of what control.Controller.run_chat uses from an Agent.
    @property
    def workspace(self) -> Path:
        return self.agent.workspace

    @property
    def pending(self):
        return self.agent.pending

    @pending.setter
    def pending(self, value) -> None:
        self.agent.pending = value

    @property
    def pending_image(self):
        return self.agent.pending_image

    @pending_image.setter
    def pending_image(self, value) -> None:
        self.agent.pending_image = value

    @property
    def connected(self) -> bool:
        return self.headless is not None

    def handle_chat(self, msg_id: str, text: str, emit) -> Dict[str, Any]:
        t = " ".join(text.lower().split()).strip(" .!")
        offered, self.offered = self.offered, None  # any other message withdraws the offer
        if _CONNECT.match(t):
            return self._offer(emit)
        if _DISCONNECT.match(t):
            return self._disconnect()
        if offered is not None:
            if t in _YES:
                return self._connect(offered, emit)
            if t in _NO:
                return {"text": "Cancelled. I am not connected to your Blender scene."}
        return self.agent.handle_chat(msg_id, text, emit)

    def _drop_pending(self) -> None:
        # A confirmation asked about one scene must not be answered against the other.
        self.agent.pending = None
        self.agent.pending_image = None

    def _offer(self, emit) -> Dict[str, Any]:
        self._drop_pending()
        runner = self.make_runner(self.agent.workspace)
        emit({"type": "progress", "phase": "OBSERVE", "text": "Looking for an open Blender"})
        try:
            info = runner.describe()
        except BlenderError as exc:
            return {"text": str(exc)}
        self.offered = runner
        names = [o["name"] for o in info["objects"]]
        listed = ", ".join(names[:12]) + (f" and {len(names) - 12} more" if len(names) > 12 else "")
        what = f"{len(names)} object(s): {listed}" if names else "no objects"
        file = info.get("file") or "an unsaved file"
        return {"text": f"I found Blender {info.get('version', '')} with {file} open, scene '{info.get('scene')}', "
                        f"{what}. If I connect, your requests will change this open scene. I will not save the file, "
                        "and deleting still asks first. Reply 'yes' to connect or 'no' to cancel."}

    def _connect(self, runner: LiveBlenderRunner, emit) -> Dict[str, Any]:
        emit({"type": "progress", "phase": "OBSERVE", "text": "Connecting to the open Blender scene"})
        try:
            info = runner.claim()
        except BlenderError as exc:
            return {"text": str(exc)}
        self._drop_pending()
        if not self.connected:
            self.headless = self.agent.runner
            self.saved_iterations = self.agent.max_iterations
        self.agent.runner = runner
        self.agent.max_iterations = 1  # the automatic retry deletes by name, too risky in a user's file
        return {"text": f"Connected. Requests now change the scene '{info.get('scene')}' in your open Blender "
                        f"({len(info['objects'])} object(s)). Say 'disconnect blender' to go back to the app's own scene.",
                "artifacts": {"scene_json": str(runner.scene_path.with_name("scene.json"))}}

    def _disconnect(self) -> Dict[str, Any]:
        if not self.connected:
            return {"text": "I am not connected to a live Blender."}
        self._drop_pending()
        self.agent.runner, self.headless = self.headless, None
        self.agent.max_iterations = self.saved_iterations
        scene_json = Path(self.agent.runner.scene_path).with_name("scene.json")
        return {"text": "Disconnected. Requests use the app's own scene again; your Blender is as you left it.",
                "artifacts": {"scene_json": str(scene_json)} if scene_json.exists() else {}}
