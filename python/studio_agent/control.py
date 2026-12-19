"""Pause, resume, interrupt and manual takeover of agent tasks.

Chat requests run on one worker thread, in order, while the main thread keeps reading stdin so
control messages take effect during a task. See docs/ipc-protocol.md ("control").

- pause:     the task stops at its next safe point (a progress phase or the start of a subprocess,
             such as a Blender run). A step that is already running finishes first.
- resume:    the task continues from that point.
- interrupt: subprocesses of the task are killed, queued requests are dropped, and the working
             scene (scene.blend, scene.json) is put back as it was before the task started.
- takeover:  interrupts any task, then opens the working scene in Blender's own window. Chat
             requests are refused until handback.
- handback:  after the user has closed that Blender window, re-reads the scene for the agent and
             the viewport.

State messages are sent only after the client has sent a control message, so a client that does
not know this message type never receives one.
"""

from __future__ import annotations

import os
import queue
import shutil
import subprocess
import sys
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, TextIO

from .protocol import error, reply


class Cancelled(BaseException):
    """The task was interrupted. A BaseException, so `except Exception` in task code cannot swallow it."""


def kill_tree(proc: "subprocess.Popen") -> None:
    if proc.poll() is not None:
        return
    if os.name == "nt":
        # /T: the kaggle CLI and Blender can have children of their own.
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    if proc.poll() is None:
        proc.kill()


def protocol_stdin() -> TextIO:
    """The stream to read requests from.

    The real stdin is read as UTF-8 whatever the locale says: the app runs Python with -I, which
    ignores PYTHONUTF8 and PYTHONIOENCODING. A malformed byte sequence becomes U+FFFD.

    For the real stdin, the pipe is moved to a private descriptor and fd 0 becomes the null device.
    On Windows a child process that inherits a pipe on which another thread is blocked in a read
    can hang at startup, and here the main thread is always blocked reading.
    """
    if sys.stdin is not sys.__stdin__:
        return sys.stdin
    stream = os.fdopen(os.dup(0), "r", encoding="utf-8", errors="replace")
    null = os.open(os.devnull, os.O_RDONLY)
    os.dup2(null, 0)
    os.close(null)
    if os.name == "nt":
        import ctypes
        import msvcrt
        kernel32 = ctypes.windll.kernel32
        kernel32.SetStdHandle.argtypes = [ctypes.c_uint32, ctypes.c_void_p]
        kernel32.SetStdHandle(ctypes.c_uint32(-10).value, msvcrt.get_osfhandle(0))
    return stream


class SceneSnapshot:
    """Copies of the working scene files, to undo what an interrupted task did to them."""

    NAMES = ("scene.blend", "scene.json")

    def __init__(self, workspace: Path):
        self.workspace = Path(workspace)
        self.dir = self.workspace / ".jobs" / "before-task"
        shutil.rmtree(self.dir, ignore_errors=True)
        self.dir.mkdir(parents=True, exist_ok=True)
        for name in self.NAMES:
            if (self.workspace / name).is_file():
                shutil.copy2(self.workspace / name, self.dir / name)

    def restore(self) -> None:
        for name in self.NAMES:
            saved, live = self.dir / name, self.workspace / name
            if saved.is_file():
                shutil.copy2(saved, live)
            else:
                live.unlink(missing_ok=True)

    def discard(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)


class Controller:
    ACTIONS = ("status", "pause", "resume", "interrupt", "takeover", "handback")

    def __init__(self, write: Callable[[Dict[str, Any]], None], get_agent: Callable[[], Any]):
        self._write_raw = write
        self._write_lock = threading.Lock()
        self.get_agent = get_agent
        self._cond = threading.Condition()
        self._queue: "queue.Queue[Optional[tuple]]" = queue.Queue()
        self._thread: Optional[threading.Thread] = None
        self._generation = 0           # bumped by interrupt: older queued requests are dropped
        self._running = False
        self._pause = False
        self._blocked = False
        self._cancel = False
        self._manual = False
        self._subscribed = False
        self._procs: List["subprocess.Popen"] = []
        self._last_state: Optional[str] = None
        self.editor: Optional["subprocess.Popen"] = None  # Blender window opened by takeover

    # ---- output ------------------------------------------------------------------

    def write(self, message: Dict[str, Any]) -> None:
        with self._write_lock:
            self._write_raw(message)

    @property
    def state(self) -> str:
        if self._running and self._cancel:
            return "interrupting"
        if self._manual:
            return "manual"
        if self._running:
            if self._blocked:
                return "paused"
            return "pausing" if self._pause else "running"
        return "idle"

    def _announce(self, force: bool = False) -> None:
        with self._cond:
            state = self.state
            if not self._subscribed or (state == self._last_state and not force):
                return
            self._last_state = state
            self.write({"type": "control", "state": state})

    # ---- called from the reading thread --------------------------------------------

    def submit(self, handler: Callable[[Dict[str, Any]], None], msg: Dict[str, Any]) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._work, name="agent-tasks", daemon=True)
            self._thread.start()
        with self._cond:
            self._queue.put((self._generation, handler, msg))

    def handle(self, msg: Dict[str, Any]) -> None:
        action = msg.get("action")
        request_id = str(msg.get("id", ""))
        if action not in self.ACTIONS:
            self.write(error(f"unknown control action: {action!r}", request_id or None))
            return
        with self._cond:
            self._subscribed = True
            if action == "pause" and self._running and not self._cancel:
                self._pause = True
            elif action == "resume":
                self._pause = False
                self._cond.notify_all()
            elif action == "interrupt":
                self._interrupt()
            elif action == "takeover" and not self._manual:
                self._interrupt()
                self._manual = True
        if action == "takeover":
            self.submit(self._open_editor, msg)
        elif action == "handback":
            self.submit(self._hand_back, msg)
        self._announce(force=action == "status")

    def _interrupt(self) -> None:
        with self._cond:
            self._generation += 1
            self._pause = False
            if not self._running:
                return
            self._cancel = True
            self._cond.notify_all()
            procs = list(self._procs)
        for proc in procs:
            kill_tree(proc)

    def close(self) -> None:
        """End of input. Accepted requests still finish; a paused one cannot, so it is interrupted."""
        if self._thread is None:
            return
        with self._cond:
            paused = self._pause
        if paused:
            self._interrupt()
        self._queue.put(None)
        self._thread.join()
        self._thread = None

    # ---- called from the worker thread ----------------------------------------------

    def _work(self) -> None:
        while True:
            item = self._queue.get()
            if item is None:
                return
            generation, handler, msg = item
            try:
                if msg.get("type") == "control":
                    handler(msg)
                elif self._manual:
                    self.write(reply(str(msg.get("id", "")),
                                     "You have manual control of the scene, so I did not run this. "
                                     "Press 'Hand back' when you are done and send it again."))
                elif generation != self._generation:
                    self.write(reply(str(msg.get("id", "")), "Interrupted before it started. Nothing was changed."))
                else:
                    handler(msg)
            except Exception as exc:  # the worker must survive, or later requests would hang
                self.write(error(f"request failed: {exc}", str(msg.get("id", "")) or None))

    def checkpoint(self) -> None:
        """Block while paused; raise Cancelled once interrupted."""
        with self._cond:
            while self._pause and not self._cancel:
                if not self._blocked:
                    self._blocked = True
                    self._announce()
                self._cond.wait()
            was_blocked, self._blocked = self._blocked, False
            if self._cancel:
                raise Cancelled()
            if was_blocked:
                self._announce()

    def run_chat(self, agent: Any, request_id: str, text: str,
                 emit: Callable[[Dict[str, Any]], None]) -> Dict[str, Any]:
        """Agent.handle_chat under pause and interrupt control. Returns the reply dict."""
        if threading.current_thread() is not self._thread:
            return agent.handle_chat(request_id, text, emit)

        def controlled_emit(event: Dict[str, Any]) -> None:
            self.checkpoint()
            emit(event)

        snapshot = SceneSnapshot(agent.workspace)
        with self._cond:
            self._running, self._cancel, self._pause, self._blocked = True, False, False, False
        self._announce()
        result: Dict[str, Any] = {}
        cancelled = False
        try:
            with self._tracked_subprocesses():
                result = agent.handle_chat(request_id, text, controlled_emit)
        except Cancelled:
            cancelled = True
        finally:
            with self._cond:
                # A killed subprocess surfaces as an ordinary failure reply, so check the flag too.
                cancelled = cancelled or self._cancel
            try:
                if cancelled:
                    agent.pending = None
                    agent.pending_image = None
                    result = self._interrupted_reply(agent, snapshot, text)
                snapshot.discard()
            finally:
                with self._cond:
                    self._running, self._cancel, self._pause, self._blocked = False, False, False, False
                self._announce()
        return result

    @staticmethod
    def _interrupted_reply(agent: Any, snapshot: SceneSnapshot, text: str) -> Dict[str, Any]:
        try:
            snapshot.restore()
        except OSError as exc:
            return {"text": f"Interrupted, but the scene could not be put back as it was ({exc})."}
        message = f"Interrupted \"{text}\". The scene is as it was before this request."
        scene_json = snapshot.workspace / "scene.json"
        if scene_json.is_file():
            return {"text": message, "artifacts": {"scene_json": str(scene_json)}}
        return {"text": message}

    @contextmanager
    def _tracked_subprocesses(self) -> Iterator[None]:
        """Make every process the task starts a pause point, and killable by interrupt."""
        controller, worker, original = self, threading.current_thread(), subprocess.Popen

        class TrackedPopen(original):  # type: ignore[misc, valid-type]
            def __init__(self, *args: Any, **kwargs: Any):
                mine = threading.current_thread() is worker
                if mine:
                    controller.checkpoint()
                super().__init__(*args, **kwargs)
                if mine:
                    with controller._cond:
                        controller._procs.append(self)
                        late = controller._cancel
                    if late:  # interrupted while the process was being created
                        kill_tree(self)

        subprocess.Popen = TrackedPopen  # type: ignore[misc]
        try:
            yield
        finally:
            subprocess.Popen = original  # type: ignore[misc]
            with self._cond:
                self._procs.clear()

    # ---- manual takeover -----------------------------------------------------------

    def _open_editor(self, msg: Dict[str, Any]) -> None:
        request_id = str(msg.get("id", ""))
        if not self._manual:
            return
        try:
            runner = self.get_agent().runner
            if not runner.available():
                raise RuntimeError("Blender is not available. Set AI3D_BLENDER to blender.exe.")
            if self.editor is None or self.editor.poll() is not None:
                if not Path(runner.scene_path).is_file():
                    runner.run([])  # an empty working scene, so there is a file to open and save
                self.editor = subprocess.Popen([runner.blender_exe, str(runner.scene_path)],
                                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                               stderr=subprocess.DEVNULL)
        except Exception as exc:
            with self._cond:
                self._manual = False
            self._announce()
            self.write(reply(request_id, f"Could not hand the scene over: {exc}"))
            return
        self.write(reply(request_id, "You have control. The scene is open in Blender: edit it, save with Ctrl+S, "
                                     "close Blender, then press 'Hand back'. I will not change anything until then."))

    def _hand_back(self, msg: Dict[str, Any]) -> None:
        request_id = str(msg.get("id", ""))
        if not self._manual:
            self.write(reply(request_id, "I already have control."))
            return
        if self.editor is not None and self.editor.poll() is None:
            self.write(reply(request_id, "Blender is still open. Save with Ctrl+S, close it, then press 'Hand back' "
                                         "again; otherwise a later save there would overwrite my work."))
            return
        try:
            result = self.get_agent().runner.run([])  # re-reads scene.blend and rewrites scene.json
        except Exception as exc:
            self.write(reply(request_id, f"I could not read the scene back ({exc}). You still have control."))
            return
        self.editor = None
        with self._cond:
            self._manual = False
        self._announce()
        names = [o["name"] for o in result.get("objects", [])]
        listed = ", ".join(names[:8]) + (" …" if len(names) > 8 else "")
        text = f"I have control again. The scene has {len(names)} object(s)" + (f": {listed}." if names else ".")
        scene_json = Path(self.get_agent().workspace) / "scene.json"
        self.write(reply(request_id, text, {"scene_json": str(scene_json)} if scene_json.is_file() else None))
