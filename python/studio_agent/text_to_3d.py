"""Text prompt -> generated 3D model, on the user's own Kaggle GPU (free weekly quota).

The private kernel in python/kaggle/hunyuan3d_text/ draws a reference picture from the prompt with
SDXL and then runs the same Hunyuan3D-2 kernel that the image route uses (textured or shape only).
Only the prompt text is sent; no file of the user's is uploaded. The agent still asks first, because
a run uses GPU quota and leaves the prompt in the private notebook's version history.
"""

from __future__ import annotations

import base64
import functools
import json
import os
import re
import time
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from . import kaggle_backend
from .image_to_blend import BlendResult, ImageToBlendError, glb_to_blend

KERNEL_DIR = kaggle_backend.KERNEL_DIR.with_name("hunyuan3d_text")
SCRIPT_NAME = "hunyuan3d_text.py"
MAX_PROMPT_CHARS = 300

_LEAD = r"^\s*(?:please\s+|can you\s+|could you\s+)?"
_VERB = r"(?:generate|create|make|model|build|design|sculpt)"
# Says outright that a generated model is wanted: checked before the primitive/table rules.
_EXPLICIT = (
    re.compile(_LEAD + r"text[\s-]*(?:to|2)[\s-]*3d\s*[:\-]?\s*(.+)$", re.I | re.S),
    re.compile(_LEAD + _VERB + r"\s+(?:me\s+)?(?:an?\s+)?3d\s+(?:model|mesh)\s+(?:of\s+)?(.+)$", re.I | re.S),
)
# A creation request with no other hint: offered only after the rules did not understand it.
_IMPLICIT = re.compile(_LEAD + _VERB + r"\s+(?:me\s+)?(.+)$", re.I | re.S)
_NOT_A_SUBJECT = {"it", "this", "that", "them", "something", "anything", "one", "more", "sense", "sure"}


def explicit_prompt(text: str) -> Optional[str]:
    for pattern in _EXPLICIT:
        match = pattern.search(text)
        if match:
            return _clean(match.group(1))
    return None


def implicit_prompt(text: str) -> Optional[str]:
    match = _IMPLICIT.search(text)
    return _clean(match.group(1)) if match else None


def _clean(raw: str) -> Optional[str]:
    subject = " ".join(raw.split()).strip(" .!?\"'")
    subject = re.sub(r"^(?:an?|the)\s+", "", subject, flags=re.I)
    words = re.findall(r"\w+", subject.lower())
    if not words or all(w in _NOT_A_SUBJECT for w in words):
        return None
    return subject[:MAX_PROMPT_CHARS]


def is_configured() -> bool:
    return kaggle_backend.is_configured() and (KERNEL_DIR / SCRIPT_NAME).is_file()


def prepare_kernel(prompt: str, image: Path, workdir: Path, run_id: str, textured: bool) -> str:
    """Write the kernel files for one run into workdir and return the kernel id. `image` is unused."""
    if textured:
        stage = kaggle_backend.TEXTURED_KERNEL_DIR / kaggle_backend.TEXTURED_SCRIPT_NAME
    else:
        stage = kaggle_backend.KERNEL_DIR / kaggle_backend.SCRIPT_NAME
    script = (KERNEL_DIR / SCRIPT_NAME).read_text(encoding="utf-8")
    values = {
        "RUN_ID": run_id,
        "PROMPT_B64": base64.b64encode(prompt.encode("utf-8")).decode("ascii"),
        "IMAGE_KERNEL_B64": base64.b64encode(stage.read_text(encoding="utf-8").encode("utf-8")).decode("ascii"),
    }
    for name, value in values.items():
        script, n = re.subn(rf'^{name} = "[^"]*"', lambda _, k=name, v=value: f'{k} = "{v}"', script, flags=re.M)
        if n != 1:
            raise ImageToBlendError(f"the Kaggle kernel script is missing its {name} line")
    (workdir / SCRIPT_NAME).write_text(script, encoding="utf-8")

    meta = json.loads((KERNEL_DIR / kaggle_backend.METADATA_NAME).read_text(encoding="utf-8"))
    meta["id"] = f"{os.environ['KAGGLE_USERNAME'].strip()}/{meta['id'].split('/', 1)[-1]}"
    meta["is_private"] = True
    meta["dataset_sources"] = []
    (workdir / kaggle_backend.METADATA_NAME).write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta["id"]


def generate_glb(prompt: str, glb_out: Path, textured: bool = True, **options: Any) -> None:
    kaggle_backend.generate_glb(Path(), glb_out, textured=textured,
                                prepare=functools.partial(prepare_kernel, prompt), **options)


def text_to_blend(prompt: str, blend_out: Path, textured: bool = True,
                  generate: Optional[Callable[..., None]] = None) -> BlendResult:
    blend_out = Path(blend_out)
    glb_out = blend_out.with_suffix(".glb")
    (generate or generate_glb)(prompt, glb_out, textured=textured)
    polygons, has_texture = glb_to_blend(glb_out, blend_out)
    return BlendResult(blend=blend_out, glb=glb_out, polygons=polygons, textured=has_texture)


class TextTo3D:
    """Chat side of the route: recognises the request, asks for consent, then runs it for the agent."""

    def __init__(self, agent: Any):
        self.agent = agent
        self.pending: Optional[str] = None
        self.textured = True

    def resolve(self, t: str, emit, yes, no) -> Optional[Dict[str, Any]]:
        """Answer to a waiting offer. Any other request drops the offer and returns None."""
        prompt, self.pending = self.pending, None
        if prompt is None:
            return None
        if t in yes:
            return self._run(prompt, emit)
        if t in no:
            return {"text": "Cancelled. Nothing was sent to Kaggle."}
        return None

    def offer(self, text: str, explicit: bool) -> Optional[Dict[str, Any]]:
        prompt = explicit_prompt(text) if explicit else implicit_prompt(text)
        if prompt is None:
            return None
        if not is_configured():
            if not explicit:
                return None
            return {"text": "Text-to-3D runs on your Kaggle GPU, which is not set up. Set KAGGLE_USERNAME and "
                            "KAGGLE_API_TOKEN, install the kaggle command, and start the app again."}
        from .agent import wants_texture

        self.pending, self.textured = prompt, wants_texture(text)
        kind = "a textured 3D model" if self.textured else "an untextured 3D model"
        hint = "; add 'shape only' to skip the texture" if self.textured else ""
        return {"text": f'I can generate {kind} of "{prompt}" on your private Kaggle account: it draws a reference '
                        "picture from your words and builds the model from it (uses your weekly GPU quota, usually "
                        f"10 minutes or more{hint}). Only the text is sent, and Kaggle keeps it in that private "
                        "notebook's version history until you delete it. Reply 'yes' to generate or 'no' to cancel."}

    def _run(self, prompt: str, emit) -> Dict[str, Any]:
        agent = self.agent
        agent._phase(emit, "REASON", f"Text-to-3D: {prompt}")
        agent.exports_dir.mkdir(parents=True, exist_ok=True)
        slug = re.sub(r"[^a-z0-9]+", "-", prompt.lower()).strip("-")[:40] or "model"
        stem = f"{slug}-{time.strftime('%Y%m%d-%H%M%S')}"
        blend, n = agent.exports_dir / f"{stem}.blend", 1
        while blend.exists() or blend.with_suffix(".glb").exists():
            blend, n = agent.exports_dir / f"{stem}-{n}.blend", n + 1
        agent._phase(emit, "ACT", "Generating the model from your text on your Kaggle GPU (this takes several minutes)")
        try:
            result = text_to_blend(prompt, blend, textured=self.textured)
        except ImageToBlendError as exc:
            return {"text": f'Could not generate a model of "{prompt}": {exc}'}
        agent._phase(emit, "VERIFY", "Checking the .blend file and loading the model into the viewport")
        if not blend.exists() or result.polygons <= 0:
            return {"text": f'The model of "{prompt}" did not pass the check.'}
        scene_json, view_note = agent._add_to_scene(result.glb)
        return {"text": f'Created {blend.name} from "{prompt}" with {result.polygons} polygons. '
                        + agent._texture_note(result) + " " + view_note,
                "artifacts": {"exports": {"blend": str(blend), "glb": str(result.glb)},
                              "scene": str(agent.runner.scene_path), "scene_json": scene_json}}
