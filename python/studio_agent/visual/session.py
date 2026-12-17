"""A windowed Blender that the agent sees through screenshots and drives with mouse and keyboard events.

Blender is started with --enable-event-simulate, so input goes into that one window and the user's
real mouse and keyboard stay free (Blender ignores real input in that window). It opens a copy of
the .blend file in a temporary folder: nothing it does reaches the workspace scene.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..blender_runner import BlenderError, find_blender

WORKER = Path(__file__).resolve().parent / "gui_worker.py"
GEOMETRY = ("100", "100", "1100", "750")


def _retry(operation, attempts: int = 40):
    """Windows (or a virus scanner) can hold a just-written file for a moment."""
    for _ in range(attempts - 1):
        try:
            return operation()
        except PermissionError:
            time.sleep(0.05)
    return operation()


@dataclass
class Observation:
    screenshot: Path
    state: Dict[str, Any]


class BlenderGui:
    def __init__(self, blend: Optional[Path], shots_dir: Path, blender_exe: Optional[str] = None,
                 timeout: float = 120.0, start_timeout: float = 240.0):
        self.blend = Path(blend) if blend else None
        self.shots_dir = Path(shots_dir)
        self.exe = blender_exe or find_blender()
        self.timeout = timeout
        self.start_timeout = start_timeout  # a cold Blender window on a busy machine can take minutes
        self.proc: Optional[subprocess.Popen] = None
        self.tmp: Optional[Path] = None
        self._number = 0
        self._shots = 0

    def __enter__(self) -> "BlenderGui":
        if not self.exe:
            raise BlenderError("Blender not found. Set AI3D_BLENDER to blender.exe.")
        self.shots_dir.mkdir(parents=True, exist_ok=True)
        self.tmp = Path(tempfile.mkdtemp(prefix="ai3d-gui-"))
        args = [self.exe, "--factory-startup", "-noaudio", "--no-window-focus",
                "--window-geometry", *GEOMETRY, "--enable-event-simulate"]
        if self.blend and self.blend.is_file():
            copy = self.tmp / "scene-copy.blend"
            shutil.copy2(self.blend, copy)
            args.append(str(copy))
        args += ["--python", str(WORKER), "--", str(self.tmp)]
        try:
            self.proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL)
            self._wait(0, self.start_timeout, "start")
        except BaseException:
            self.close()
            raise
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _wait(self, number: int, timeout: float, step: str) -> Dict[str, Any]:
        path = self.tmp / f"res-{number}.json"
        deadline = time.monotonic() + timeout
        while not path.exists():
            if self.proc.poll() is not None and not path.exists():
                raise BlenderError(f"The Blender window closed unexpectedly (exit code {self.proc.returncode}).")
            if time.monotonic() > deadline:
                raise BlenderError(f"The Blender window did not answer within {timeout:.0f}s (step: {step}).")
            time.sleep(0.05)
        result = json.loads(_retry(lambda: path.read_text(encoding="utf-8")))
        if not result.get("ok"):
            raise BlenderError(result.get("error") or "unknown error in the Blender window")
        return result

    def _call(self, cmd: Dict[str, Any]) -> Dict[str, Any]:
        self._number += 1
        path = self.tmp / f"cmd-{self._number}.json"
        partial = path.with_suffix(".tmp")
        partial.write_text(json.dumps(cmd), encoding="utf-8")
        _retry(lambda: partial.replace(path))
        return self._wait(self._number, self.timeout, f"{cmd['cmd']} #{self._number}")

    def act(self, actions: List[Dict[str, Any]]) -> None:
        self._call({"cmd": "act", "actions": actions})

    def observe(self) -> Observation:
        self._shots += 1
        shot = (self.shots_dir / f"shot-{self._shots:02d}.png").resolve()
        shot.unlink(missing_ok=True)
        result = self._call({"cmd": "observe", "screenshot": str(shot)})
        if not shot.is_file():
            raise BlenderError("Blender did not write the screenshot.")
        return Observation(shot, result["state"])

    def close(self) -> None:
        proc, self.proc = self.proc, None
        if proc is not None and proc.poll() is None:
            proc.kill()  # our own process, on a throwaway copy
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass
        tmp, self.tmp = self.tmp, None
        if tmp is not None:
            shutil.rmtree(tmp, ignore_errors=True)
