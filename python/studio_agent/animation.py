"""Chat requests that animate the rigged model in the working scene.

parse() recognises the request, handle() runs it through the agent's runner. The keyframing itself
happens inside Blender, in animation_worker.py.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from .blender_runner import BlenderError
from .planner import EXPORT_FORMATS, Plan

# Motion name -> words that ask for it. Checked in this order.
MOTIONS = {
    "walk": r"walk(s|ing)?|march(ing)?",
    "wave": r"wav(e|es|ing)",
    "nod": r"nod(s|ding)?",
    "jump": r"jump(s|ing)?|hop(s|ping)?|bounc(e|es|ing)",
    "spin": r"spin(s|ning)?|turn(s|ing)? around|rotat(e|es|ing)",
    "sway": r"sway(s|ing)?|idle|bend(s|ing)?|wiggl(e|es|ing)",
}
DEFAULT_MOTION = "sway"
ANIMATED_FORMATS = ("glb", "fbx", "usdz", "blend")

_REMOVE = re.compile(r"\b(remove|delete|clear|stop)\b.{0,20}\banimations?\b|\bstop animating\b")
_ANIMATE = re.compile(r"^(?:(?:please|now|then|can you|could you)[, ]+)*animate\b"
                      r"|^(?:(?:please|now|then|can you|could you)[, ]+)*(?:add|create|give it) an? .{0,20}animation\b")
_MAKE_IT = re.compile(r"^(?:(?:please|now|then|can you|could you)[, ]+)*make (?:it|him|her|them|the (?:model|character|rig))\s+"
                      r"(?:" + "|".join(MOTIONS.values()) + r")\b")
_SECONDS = re.compile(r"(\d+(?:\.\d+)?)\s*(?:s|secs?|seconds?)\b")


@dataclass
class AnimationRequest:
    motion: str  # a key of MOTIONS, or "none" to remove the animation
    seconds: float = 2.0
    exports: List[str] = field(default_factory=list)
    text: str = ""


def parse(text: str) -> Optional[AnimationRequest]:
    t = " ".join(text.lower().split()).strip(" .!?")
    if _REMOVE.search(t):
        return AnimationRequest(motion="none", text=t)
    if not (_ANIMATE.search(t) or _MAKE_IT.search(t)):
        return None
    motion = next((name for name, words in MOTIONS.items() if re.search(rf"\b(?:{words})\b", t)), DEFAULT_MOTION)
    request = AnimationRequest(motion=motion, text=t)
    seconds = _SECONDS.search(t)
    if seconds:
        request.seconds = min(30.0, max(0.5, float(seconds.group(1))))
    export = re.search(r"\b(export|save)\b(.*)", t)
    if export:
        request.exports = [f for f in EXPORT_FORMATS if re.search(rf"\b{f}\b", export.group(2))] or ["glb"]
    return request


def handle(agent, request: AnimationRequest, emit: Callable[[Dict[str, Any]], None]) -> Dict[str, Any]:
    runner = agent.runner
    agent._phase(emit, "OBSERVE", "Reading the scene")
    scene = runner.observe()
    if not scene:
        return {"text": "The scene is empty, so there is nothing to animate yet."}
    if request.motion != "none" and not any(o.get("type") == "ARMATURE" for o in scene):
        return {"text": "The model has no skeleton, so it cannot be animated yet. Add a rig to it first."}

    removing = request.motion == "none"
    agent._phase(emit, "PLAN", "Planning the animation")
    preview = agent._preview_path()
    agent._phase(emit, "ACT", "Removing the animation" if removing
                 else f"Animating the rig: {request.motion}, {request.seconds:g} s")
    op = {"op": "animate", "motion": request.motion, "seconds": request.seconds, "target": request.text}
    try:
        result = runner.run([op], render=str(preview))
    except BlenderError as exc:
        reason = re.sub(r"^\w+Error: ", "", str(exc))
        return {"text": f"Could not animate the model: {reason}. Nothing was changed."}

    agent._phase(emit, "VERIFY", "Checking that the model moves")
    info = result.get("animation") or {}
    artifacts = {"render": str(preview) if Path(preview).exists() else None,
                 "scene": str(runner.scene_path), "scene_json": agent._scene_json_path()}
    if removing:
        removed = info.get("removed") or []
        text = f"Removed the animation from {', '.join(removed)}." if removed else "There was no animation to remove."
        return {"text": text, "artifacts": artifacts}
    if not info.get("action") or not info.get("max_displacement"):
        return {"text": "Blender did not report a moving animation, so I cannot confirm that it worked.",
                "artifacts": artifacts}

    text = (f"Added a looping '{info['action']}' animation to {info['armature']}: {info['seconds']:g} s at "
            f"{info['fps']} fps. Verified that the mesh moves (up to {info['max_displacement']:g} m). "
            + info.get("note", ""))
    if not request.exports:
        return {"text": text + "Say 'export glb' or 'export fbx' to get a file with the animation.",
                "artifacts": artifacts}

    reply = agent._export(Plan(summary="Export", exports=list(request.exports)), scene, emit)
    still = [f for f in request.exports if f not in ANIMATED_FORMATS]
    note = f" {', '.join(f.upper() for f in still)} cannot hold animation, so that file is the still model." if still else ""
    merged = dict(artifacts, **{k: v for k, v in (reply.get("artifacts") or {}).items() if v})
    return {"text": text + reply["text"] + note, "artifacts": merged}
