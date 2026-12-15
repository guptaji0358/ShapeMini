"""Chat Mode agent loop: OBSERVE -> REASON -> PLAN -> ACT -> VERIFY -> ITERATE.

The loop is provider-independent: it talks to a Reasoner (planner.py) and a runner
(blender_runner.py). Progress is reported through the emit callback as protocol
"progress" messages, so the native app can show each phase while it runs.
"""

from __future__ import annotations

import time
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from .planner import CAPABILITIES, Intent, Plan, Reasoner, RuleReasoner

MAX_ITERATIONS = 2
YES = {"yes", "y", "confirm", "ok", "do it", "go ahead"}
NO = {"no", "n", "cancel", "stop"}

Emit = Callable[[Dict[str, Any]], None]


class Agent:
    def __init__(self, runner, reasoner: Optional[Reasoner] = None, max_iterations: int = MAX_ITERATIONS):
        self.runner = runner
        self.reasoner: Reasoner = reasoner or RuleReasoner()
        self.max_iterations = max_iterations
        self.pending: Optional[Plan] = None  # destructive plan awaiting confirmation
        self.workspace: Path = Path(runner.workspace)
        self.exports_dir = self.workspace / "exports"
        self.previews_dir = self.workspace / "previews"

    # ---- entry point -------------------------------------------------------------

    def handle_chat(self, msg_id: str, text: str, emit: Emit) -> Dict[str, Any]:
        """Returns the reply dict: {"text": str, "artifacts": {...}} (optional artifacts)."""
        try:
            return self._handle(text, emit)
        except Exception as exc:  # any failure becomes a reply, never a silent loss
            return {"text": f"Could not complete the request: {exc}"}

    def _handle(self, text: str, emit: Emit) -> Dict[str, Any]:
        t = " ".join(text.lower().split()).strip(" .!")
        if self.pending is not None:
            if t in YES:
                plan, self.pending = self.pending, None
                return self._act_verify(plan, emit, label="Confirmed.")
            if t in NO:
                self.pending = None
                return {"text": "Cancelled. Nothing was changed."}
            self.pending = None  # a new request replaces an unanswered confirmation

        if not self.runner.available():
            return {"text": "Blender is not available. Set AI3D_BLENDER to blender.exe."}
        self._phase(emit, "OBSERVE", "Reading the scene")
        scene = self.runner.observe()

        self._phase(emit, "REASON", "Understanding the request")
        intent: Intent = self.reasoner.reason(text, scene)
        if intent.kind == "unknown":
            return {"text": f"I can create: {CAPABILITIES}. You can also say 'export glb', "
                            f"'export obj', 'save', or 'delete <name>'."}

        self._phase(emit, "PLAN", "Planning Blender operations")
        plan: Plan = self.reasoner.plan(intent, scene)
        if intent.kind == "export":
            return self._export(plan, scene, emit)
        if not plan.ops and not plan.destructive:
            return {"text": plan.summary}
        if plan.destructive:
            if not plan.expect:
                return {"text": "No matching objects, so nothing to delete."}
            self.pending = plan
            return {"text": f"This will delete {len(plan.expect)} object(s): "
                            f"{', '.join(plan.expect)}. Reply 'yes' to confirm or 'no' to cancel."}
        return self._act_verify(plan, emit)

    # ---- ACT / VERIFY / ITERATE ---------------------------------------------------

    def _act_verify(self, plan: Plan, emit: Emit, label: str = "") -> Dict[str, Any]:
        if not plan.ops:
            return {"text": "Nothing to do."}
        preview = self._preview_path()
        self._phase(emit, "ACT", plan.summary)
        result = self.runner.run(plan.ops, render=str(preview))
        objects = result["objects"]

        for attempt in range(self.max_iterations):
            problems = self._verify(plan, objects)
            if not problems:
                break
            if attempt + 1 >= self.max_iterations or plan.destructive:
                return self._finish(plan, objects, problems, label, preview)
            self._phase(emit, "ITERATE", f"Retrying: {', '.join(problems)}")
            bad = [op for op in plan.ops if op.get("name") in problems]
            self.runner.run([{"op": "delete", "names": [op["name"] for op in bad]}])
            result = self.runner.run(bad, render=str(preview))
            objects = result["objects"]

        self._phase(emit, "VERIFY", "Checking the result")
        return self._finish(plan, objects, self._verify(plan, objects), label, preview)

    @staticmethod
    def _verify(plan: Plan, objects: List[Dict[str, Any]]) -> List[str]:
        """Names that are missing or have no geometry size. Empty list means verified."""
        if plan.destructive:  # delete plans: the names must be gone now
            present = {o["name"] for o in objects}
            return [n for n in plan.expect if n in present]
        by_name = {o["name"]: o for o in objects}
        problems = []
        for name in plan.expect:
            obj = by_name.get(name)
            if obj is None or max(obj["dimensions"]) <= 0:
                problems.append(name)
        return problems

    def _finish(self, plan: Plan, objects, problems, label, preview) -> Dict[str, Any]:
        if problems:
            text = f"{label} {plan.summary}: could not verify {', '.join(problems)}."
        else:
            text = f"{label} {plan.summary}. Verified {len(plan.expect) or 'the'} object(s); " \
                   f"the scene now has {len(objects)} object(s)."
        return {"text": text.strip(), "artifacts": {"render": str(preview) if preview.exists() else None,
                                                    "scene": str(self.runner.scene_path),
                                                    "scene_json": self._scene_json_path()}}

    def _scene_json_path(self):
        path = self.runner.scene_path.with_name("scene.json")
        return str(path) if path.exists() else None

    # ---- export ------------------------------------------------------------------

    def _export(self, plan: Plan, scene: List[Dict[str, Any]], emit: Emit) -> Dict[str, Any]:
        if not scene:
            return {"text": "The scene is empty, so there is nothing to export yet."}
        self._phase(emit, "ACT", "Exporting " + ", ".join(plan.exports))
        self.exports_dir.mkdir(parents=True, exist_ok=True)
        paths = {fmt: str(self.exports_dir / f"model.{fmt}") for fmt in plan.exports}
        self.runner.run([], exports=paths)
        self._phase(emit, "VERIFY", "Checking exported files")
        missing = [fmt for fmt, p in paths.items() if not Path(p).exists()]
        if missing:
            return {"text": f"Export failed for: {', '.join(missing)}."}
        return {"text": "Exported " + ", ".join(paths.values()) + " (overwrites the previous export).",
                "artifacts": {"exports": paths, "scene": str(self.runner.scene_path),
                              "scene_json": self._scene_json_path()}}

    # ---- helpers -----------------------------------------------------------------

    def _preview_path(self) -> Path:
        self.previews_dir.mkdir(parents=True, exist_ok=True)
        # Unique name: the viewport caches images by path, so a repeated name would show a stale render.
        return self.previews_dir / f"preview-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}.png"

    @staticmethod
    def _phase(emit: Emit, phase: str, text: str) -> None:
        emit({"type": "progress", "phase": phase, "text": text})
