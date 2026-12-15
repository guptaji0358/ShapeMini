"""Session recording (M6): every chat step, its progress phases and its artifacts.

Layout under <workspace>/sessions/<session-id>/:
  steps.jsonl           one JSON object per step (request, phases, reply, artifact paths)
  step-NNN/             copies of the step's artifacts (render PNG, scene.json, exports)
Artifacts are copied so playback still works after the working scene changes.
"""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

ARTIFACT_KEYS = ("render", "scene_json")


class SessionRecorder:
    def __init__(self, workspace: Path, session_id: Optional[str] = None):
        self.session_id = session_id or time.strftime("%Y%m%d-%H%M%S")
        self.dir = Path(workspace) / "sessions" / self.session_id
        self.steps_file = self.dir / "steps.jsonl"
        self.count = 0
        if self.steps_file.exists():
            self.count = sum(1 for line in self.steps_file.read_text(encoding="utf-8").splitlines() if line.strip())

    def record(self, request_id: str, request: str, phases: List[Dict[str, str]], result: Dict[str, Any]) -> Dict[str, Any]:
        """Append one step. Returns the stored step record."""
        self.dir.mkdir(parents=True, exist_ok=True)
        self.count += 1
        step_dir = self.dir / f"step-{self.count:03d}"
        step_dir.mkdir(exist_ok=True)
        artifacts: Dict[str, Any] = {}
        for key, value in (result.get("artifacts") or {}).items():
            if key in ARTIFACT_KEYS and value:
                copied = self._copy(value, step_dir)
                if copied:
                    artifacts[key] = copied
            elif key == "exports" and isinstance(value, dict):
                artifacts["exports"] = {fmt: self._copy(p, step_dir) for fmt, p in value.items() if p}
        step = {
            "step": self.count,
            "request_id": request_id,
            "time": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "request": request,
            "phases": phases,
            "reply": result.get("text", ""),
            "artifacts": artifacts,
        }
        with self.steps_file.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(step, ensure_ascii=False) + "\n")
        return step

    @staticmethod
    def _copy(src: str, step_dir: Path) -> Optional[str]:
        source = Path(src)
        if not source.exists():
            return None
        target = step_dir / source.name
        shutil.copyfile(source, target)
        return str(target)


def load_steps(session_dir: Path) -> List[Dict[str, Any]]:
    """Read the recorded steps of one session, in order."""
    steps_file = Path(session_dir) / "steps.jsonl"
    if not steps_file.exists():
        return []
    return [json.loads(line) for line in steps_file.read_text(encoding="utf-8").splitlines() if line.strip()]
