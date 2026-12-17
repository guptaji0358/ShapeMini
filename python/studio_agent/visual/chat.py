"""Chat entry point for GUI control: "in the Blender window, select Sphere" or "gui: top view".

Built-in tasks (tasks.py) need no model. Anything else goes to the vision loop (vision.py) when a
provider is configured; screenshots leave the machine only after the user replies "yes".
"""

from __future__ import annotations

import re
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, Optional
from urllib.parse import urlsplit

from .. import llm_provider
from ..blender_runner import BlenderError
from . import tasks, vision
from .session import BlenderGui

TRIGGER = re.compile(r"^\s*(?:gui\s*:|(?:in|using|with)\s+(?:the\s+)?blender(?:'s)?\s+(?:gui|window|interface|ui)\b)"
                     r"[\s,:-]*(.*)$", re.I | re.S)
YES = {"yes", "y", "confirm", "ok", "do it", "go ahead"}
NO = {"no", "n", "cancel", "stop"}
HELP = ("In the Blender window I can select an object by clicking it ('gui: select Sphere'), switch the viewport "
        "to wireframe ('gui: wireframe') and show the top, front or right view ('gui: top view').")


def is_local(client) -> bool:
    host = urlsplit(getattr(client, "url", "")).hostname
    return host in ("localhost", "127.0.0.1", "::1")


class VisualControl:
    def __init__(self, runner, workspace: Path, gui_factory=BlenderGui, client_factory=llm_provider.client_from_env):
        self.runner = runner
        self.workspace = Path(workspace)
        self.gui_factory = gui_factory
        self.client_factory = client_factory
        self.pending: Optional[tuple] = None  # (task, client) waiting for consent to send screenshots

    def handle(self, text: str, emit: Callable[[Dict[str, Any]], None]) -> Optional[Dict[str, Any]]:
        """The reply to a GUI request, or None when the message is not one."""
        waiting, self.pending = self.pending, None  # any other message drops the question
        if waiting is not None:
            answer = " ".join(text.lower().split()).strip(" .!")
            if answer in YES:
                task, client = waiting
                return self._run(task, lambda gui: vision.run(gui, client, task, self._noter(emit)), emit)
            if answer in NO:
                return {"text": "Cancelled. No screenshots were sent."}

        found = TRIGGER.match(text)
        if not found:
            return None
        task = found.group(1).strip()
        if not task:
            return {"text": HELP}
        builtin = tasks.match(task)
        if builtin is not None:
            return self._run(builtin.label, lambda gui: builtin.run()(gui, builtin.arg), emit)
        client = self.client_factory()
        if client is None:
            return {"text": f"That GUI task needs a vision model, and none is configured (AI3D_LLM_PROVIDER). {HELP}"}
        if is_local(client):
            return self._run(task, lambda gui: vision.run(gui, client, task, self._noter(emit)), emit)
        self.pending = (task, client)
        return {"text": f"For this I will open a copy of the scene in Blender and send screenshots of that window "
                        f"(they show your model and object names) to {client.label}, up to {vision.MAX_TURNS + 2} "
                        "images. It may use your quota there. Reply 'yes' to continue or 'no' to cancel."}

    @staticmethod
    def _noter(emit):
        return lambda line: emit({"type": "progress", "phase": "ACT", "text": line})

    def _run(self, label: str, work, emit) -> Dict[str, Any]:
        scene = Path(self.runner.scene_path)
        if not scene.is_file():
            return {"text": "The scene is empty, so there is nothing to work on in the Blender window yet."}
        shots = self.workspace / "previews" / f"gui-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"

        def phase(name: str, line: str) -> None:
            emit({"type": "progress", "phase": name, "text": line})

        phase("OBSERVE", "Opening a copy of the scene in a Blender window")
        try:
            with self.gui_factory(scene, shots) as gui:
                phase("ACT", f"Using Blender's interface to {label}")
                verdict = work(gui)
                phase("VERIFY", "Checking the screenshot")
        except (tasks.TaskError, BlenderError, llm_provider.ProviderError, OSError) as exc:
            reply: Dict[str, Any] = {"text": f"I could not {label} in the Blender window: {exc}"}
            taken = sorted(shots.glob("shot-*.png"))
            if taken:
                reply["artifacts"] = {"render": str(taken[-1])}
            return reply
        status = "Done and verified from the screenshot" if verdict.ok else "I tried, but could not verify the result"
        return {"text": f"{status}: {label}. Evidence: {verdict.evidence}. "
                        "This ran on a copy, so your scene file was not changed.",
                "artifacts": {"render": str(verdict.after.screenshot)}}
