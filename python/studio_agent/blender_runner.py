"""ACT engine: runs Blender headless with blender_worker.py for one job at a time.

Every call is a fresh Blender process that opens the working scene (workspace/scene.blend),
applies operations, saves, and writes a JSON result. The scene file is the state between calls.
"""

from __future__ import annotations

import glob
import json
import os
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

WORKER = Path(__file__).resolve().parent / "blender_worker.py"
DEFAULT_TIMEOUT = 300
REDUCE_TIMEOUT = 900  # decimating ~775k polygons took over 3 minutes on a CPU-only laptop


class BlenderError(RuntimeError):
    pass


def find_blender() -> Optional[str]:
    """AI3D_BLENDER or BLENDER_EXE if set, else the newest default Windows install."""
    for var in ("AI3D_BLENDER", "BLENDER_EXE"):
        value = os.environ.get(var, "").strip()
        if value and os.path.isfile(value):
            return value
    candidates = sorted(glob.glob("C:/Program Files/Blender Foundation/Blender */blender.exe"), reverse=True)
    return candidates[0] if candidates else None


def default_workspace() -> Path:
    """AI3D_WORKSPACE if set, else <repo>/workspace (python/ is one level below the repo root)."""
    env = os.environ.get("AI3D_WORKSPACE", "").strip()
    if env:
        return Path(env).resolve()
    return Path(__file__).resolve().parents[2] / "workspace"


class BlenderRunner:
    def __init__(self, workspace: Path, blender_exe: Optional[str] = None, timeout: int = DEFAULT_TIMEOUT):
        self.workspace = Path(workspace)
        self.blender_exe = blender_exe or find_blender()
        self.timeout = timeout
        self.jobs_dir = self.workspace / ".jobs"
        self.scene_path = self.workspace / "scene.blend"
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.jobs_dir.mkdir(parents=True, exist_ok=True)

    def available(self) -> bool:
        return bool(self.blender_exe)

    def reduce(self, source: Path, output: Path, spec: Dict[str, Any],
               render: Optional[str] = None) -> Dict[str, Any]:
        """Decimate `source` into the new file `output`. spec has "polygons" or "ratio"."""
        reduce = {k: spec[k] for k in ("polygons", "ratio") if k in spec}
        reduce.update(source=str(Path(source).resolve()), output=str(Path(output).resolve()))
        return self.run([], render=render, reduce=reduce)

    def run(self, ops: List[Dict[str, Any]], render: Optional[str] = None,
            exports: Optional[Dict[str, str]] = None,
            reduce: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if not self.blender_exe:
            raise BlenderError("Blender not found. Set AI3D_BLENDER to blender.exe.")
        job_id = f"{time.strftime('%H%M%S')}-{uuid.uuid4().hex[:8]}"
        result_path = self.jobs_dir / f"{job_id}.result.json"
        job = {
            "scene": str(self.scene_path.resolve()),
            "result": str(result_path.resolve()),
            "ops": ops,
            "render": str(Path(render).resolve()) if render else None,
            "exports": {k: str(Path(v).resolve()) for k, v in (exports or {}).items()},
        }
        timeout = self.timeout
        if reduce:
            job["reduce"] = reduce
            timeout = max(timeout, REDUCE_TIMEOUT)
        job_path = self.jobs_dir / f"{job_id}.job.json"
        job_path.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
        try:
            proc = subprocess.run(
                [self.blender_exe, "-b", "--factory-startup", "-noaudio",
                 "--python", str(WORKER), "--", str(job_path.resolve())],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=timeout,
            )
        except subprocess.TimeoutExpired as exc:
            raise BlenderError(f"Blender timed out after {timeout}s") from exc
        if not result_path.exists():
            tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-5:]
            raise BlenderError("Blender produced no result: " + " | ".join(tail))
        result = json.loads(result_path.read_text(encoding="utf-8"))
        if not result.get("ok"):
            raise BlenderError(result.get("error") or "unknown Blender error")
        return result

    def observe(self) -> List[Dict[str, Any]]:
        """OBSERVE: list objects in the working scene without changing it."""
        if not self.scene_path.exists():
            return []
        return self.run([])["objects"]
