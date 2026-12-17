"""Auto rigging from chat: add a skeleton and skin weights to a model.

Interface for the rest of the agent (animation included):
  is_rig_request(text)                      -> True when the message asks for a rig
  handle_rig(agent, text, scene, emit)      -> the chat reply dict
  rig_file(blender_exe, jobs_dir, source, output, ...) -> result dict; raises BlenderError

A rigged .blend contains one armature object named RIG_NAME. Its custom property RIG_PROPERTY is a JSON
string {"version": 1, "template": "humanoid" | "chain", "bones": [names, parents first]}. Skinned meshes
are children of the armature, with an Armature modifier and one vertex group per bone.
Bone names: chain = bone.01 .. bone.NN from one end to the other; humanoid = hips, spine, chest, neck,
head, and upper_arm / forearm / hand / thigh / shin / foot with .L and .R.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from .blender_runner import BlenderError

RIG_NAME = "AI3D_Rig"
RIG_PROPERTY = "ai3d_rig"
WORKER = Path(__file__).resolve().parent / "rig_worker.py"
TIMEOUT = 900
DEFAULT_BONES = 4
MAX_BONES = 32

_EXT = r"\.(?:blend|glb|gltf)"
_PATH = re.compile(rf"""["']([^"']+{_EXT})["']|((?:[a-zA-Z]:[\\/]|\\\\).*?{_EXT})\b|(\S+{_EXT})\b""", re.I)
_LEAD = r"(?:(?:please|now|ok|okay|then|can you|could you|would you)[ ,]+)*"
_ASK = re.compile(
    rf"^{_LEAD}(?:auto[- ]?)?rig\b"
    r"|\b(?:add|give)\b.{0,50}\b(?:skeleton|armature|bones|rig)\b"
    r"|\bauto[- ]?rig\b")


def _words(text: str) -> str:
    """The request without file names, which have words of their own."""
    return " ".join(_PATH.sub(" ", text).lower().split())


def is_rig_request(text: str) -> bool:
    t = _words(text)
    if re.search(r"\b(export|save|delete|remove|animate|animation)\b", t):
        return False
    return bool(_ASK.search(t))


def options(text: str) -> Dict[str, Any]:
    t = _words(text)
    bones = re.search(r"\b(\d+)[ -]bones?\b", t)
    template = "auto"
    if re.search(r"\b(humanoid|human|biped)\b", t):
        template = "humanoid"
    elif bones or re.search(r"\b(chain|simple|spine)\b", t):
        template = "chain"
    count = max(2, min(MAX_BONES, int(bones.group(1)))) if bones else DEFAULT_BONES
    return {"template": template, "bones": count}


def rig_file(blender_exe: str, jobs_dir: Path, source: Path, output: Path, template: str = "auto",
             bones: int = DEFAULT_BONES, render: Optional[Path] = None) -> Dict[str, Any]:
    """Rig `source` (.blend/.glb/.gltf) into the new file `output` in a headless Blender process."""
    jobs_dir = Path(jobs_dir)
    jobs_dir.mkdir(parents=True, exist_ok=True)
    job_id = f"{time.strftime('%H%M%S')}-{uuid.uuid4().hex[:8]}"
    result_path = (jobs_dir / f"{job_id}.rig-result.json").resolve()
    job_path = (jobs_dir / f"{job_id}.rig-job.json").resolve()
    job_path.write_text(json.dumps({
        "source": str(Path(source).resolve()), "output": str(Path(output).resolve()),
        "result": str(result_path), "template": template, "bones": bones,
        "render": str(Path(render).resolve()) if render else None,
    }, ensure_ascii=False), encoding="utf-8")
    try:
        proc = subprocess.run([blender_exe, "-b", "--factory-startup", "-noaudio",
                               "--python", str(WORKER), "--", str(job_path)],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=TIMEOUT)
    except subprocess.TimeoutExpired as exc:
        raise BlenderError(f"Blender timed out after {TIMEOUT}s while rigging") from exc
    if not result_path.exists():
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-5:]
        raise BlenderError("Blender produced no rigging result: " + " | ".join(tail))
    result = json.loads(result_path.read_text(encoding="utf-8"))
    if not result.get("ok"):
        raise BlenderError(result.get("error") or "unknown rigging error")
    return result


def find_source(typed_in: str, exports_dir: Path, workspace: Path) -> Optional[Path]:
    """The .blend/.glb named in the request, or None."""
    match = _PATH.search(typed_in)
    if match:
        path = Path(next(g for g in match.groups() if g))
        for candidate in ([path] if path.is_absolute() else [exports_dir / path, workspace / path]):
            if candidate.is_file():
                return candidate.resolve()
    # An unquoted file name may contain spaces, so look for a known export named in the request.
    low = typed_in.lower()
    named = [p for p in exports_dir.glob("*") if p.suffix.lower() in (".blend", ".glb", ".gltf")
             and p.name.lower() in low]
    return max(named, key=lambda p: len(p.name)).resolve() if named else None


def handle_rig(agent, text: str, scene: List[Dict[str, Any]], emit: Callable[[Dict[str, Any]], None],
               rig: Callable[..., Dict[str, Any]] = rig_file) -> Dict[str, Any]:
    def phase(name: str, message: str) -> None:
        emit({"type": "progress", "phase": name, "text": message})

    phase("REASON", "Understanding the rigging request")
    scene_path = Path(agent.runner.scene_path)
    source = find_source(text, agent.exports_dir, agent.workspace)
    working = source is None
    if working:
        if _PATH.search(text):
            return {"text": f"I could not find that file. Give the full path, or the name of a .blend or .glb "
                            f"file in {agent.exports_dir}."}
        if any(o.get("type") == "ARMATURE" for o in scene):
            return {"text": "The model in the scene already has a skeleton."}
        if not any(o.get("type") == "MESH" for o in scene):
            return {"text": "There is no model in the scene to rig. Generate one first, or name a .blend or .glb file."}
        source = scene_path

    opts = options(text)
    kind = {"auto": "a skeleton fitted to the shape", "humanoid": "a humanoid skeleton",
            "chain": f"a {opts['bones']}-bone skeleton"}[opts["template"]]
    phase("PLAN", f"Add {kind} and skin weights, then test that a bone deforms the mesh")
    agent.exports_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{source.stem}-rigged-{time.strftime('%Y%m%d-%H%M%S')}"
    output, n = agent.exports_dir / f"{stem}.blend", 1
    while output.exists():
        output, n = agent.exports_dir / f"{stem}-{n}.blend", n + 1

    phase("ACT", f"Rigging {'the model in the scene' if working else source.name} in Blender")
    try:
        result = rig(agent.runner.blender_exe, agent.runner.jobs_dir, source, output,
                     render=agent._preview_path(), **opts)
    except BlenderError as exc:
        reason = re.sub(r"^\w+Error: ", "", str(exc))
        return {"text": f"I could not rig the model: {reason}. Nothing was changed."}

    phase("VERIFY", "Checking that posing a bone deforms the mesh")
    if not output.exists():
        return {"text": "Rigging did not produce a file. Nothing was changed."}
    where = "The original file is unchanged, and the working scene was not touched."
    if working:  # the rigged model becomes the working scene, so Export and animation act on it
        staged = scene_path.with_name(scene_path.name + ".rigged")
        shutil.copyfile(output, staged)
        os.replace(staged, scene_path)
        where = "The model in the scene is now rigged, so Export GLB or FBX includes the skeleton."
    pose = result["pose"]
    percent = pose["max_displacement"] / pose["size"] * 100 if pose["size"] else 0
    render = result.get("render")
    artifacts: Dict[str, Any] = {"render": render, "exports": {"blend": str(output)}}
    if working:
        artifacts["scene"] = str(scene_path)
        scene_json = scene_path.with_name("scene.json")
        artifacts["scene_json"] = str(scene_json) if scene_json.exists() else None
    fit = "" if result["template"] == "humanoid" else " It is a chain of bones along the model's main axis."
    return {"text": f"Rigged {'the model' if working else source.name} with {len(result['bones'])} bones "
                    f"({result['template']}, {result['weighting']} weights).{fit} Test: bending {pose['bone']} by "
                    f"{pose['degrees']:g}° moved {pose['moved']:.0%} of the vertices, up to {percent:.0f}% of the "
                    f"model's size" + (" (the preview shows that pose)" if render else "") +
                    f". Saved as {output}. {where} Joint placement is automatic, so check it before final use.",
            "artifacts": artifacts}
