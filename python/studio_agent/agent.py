"""Chat Mode agent loop: OBSERVE -> REASON -> PLAN -> ACT -> VERIFY -> ITERATE.

The loop is provider-independent: it talks to a Reasoner (planner.py) and a runner
(blender_runner.py). Progress is reported through the emit callback as protocol
"progress" messages, so the native app can show each phase while it runs.

An image named in the chat is never uploaded on the message that names it: every route (Kaggle, fal.ai
and the public Hugging Face Space) asks first and uploads only after the user replies "yes".
"""

from __future__ import annotations

import os
import re
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import animation, fal_backend, image_instructions, kaggle_backend
from . import rigging
from .glb_to_scene import GlbError, glb_to_scene_json
from .image_to_blend import DEFAULT_SPACE, ENV_SPACE, ImageToBlendError, find_image_path, image_to_blend
from .planner import CAPABILITIES, Intent, Plan, Reasoner, RuleReasoner
from .text_to_3d import TextTo3D
from .visual.chat import VisualControl

MAX_ITERATIONS = 2
YES = {"yes", "y", "confirm", "ok", "do it", "go ahead"}
NO = {"no", "n", "cancel", "stop"}

Emit = Callable[[Dict[str, Any]], None]
PROVIDER_ENV = "AI3D_IMAGE3D_PROVIDER"  # kaggle (default) | fal | space
TEXTURE_ENV = "AI3D_IMAGE3D_TEXTURE"    # Kaggle route only: textured by default, "0" = geometry only
SHAPE_ONLY = re.compile(r"\b(shape only|geometry only|untextured|no textures?|without (a )?textures?)\b")


def wants_texture(text: str) -> bool:
    if os.environ.get(TEXTURE_ENV, "").strip() == "0":
        return False
    outside_paths = re.sub(r'"[^"]*"', " ", text).lower()  # a file name must not choose the mode
    return not SHAPE_ONLY.search(outside_paths)


class Agent:
    def __init__(self, runner, reasoner: Optional[Reasoner] = None, max_iterations: int = MAX_ITERATIONS):
        self.runner = runner
        self.reasoner: Reasoner = reasoner or RuleReasoner()
        self.max_iterations = max_iterations
        self.pending: Optional[Plan] = None  # destructive plan awaiting confirmation
        self.pending_image: Optional[Path] = None  # image awaiting consent to upload
        self.pending_route: Optional[str] = None   # "fal", "kaggle" or None (public Space) for pending_image
        self.pending_texture = False               # Kaggle only: also generate UVs and a texture
        self.image_text = image_instructions.Instructions()  # text sent with the current/pending image
        self.workspace: Path = Path(runner.workspace)
        self.exports_dir = self.workspace / "exports"
        self.previews_dir = self.workspace / "previews"

        self.text3d = TextTo3D(self)
        self.visual = VisualControl(runner, self.workspace)

    # ---- entry point -------------------------------------------------------------

    def handle_chat(self, msg_id: str, text: str, emit: Emit) -> Dict[str, Any]:
        """Returns the reply dict: {"text": str, "artifacts": {...}} (optional artifacts)."""
        try:
            return self._handle(text, emit)
        except Exception as exc:  # any failure becomes a reply, never a silent loss
            return {"text": f"Could not complete the request: {exc}"}

    def _handle(self, text: str, emit: Emit) -> Dict[str, Any]:
        t = " ".join(text.lower().split()).strip(" .!")
        in_gui = self.visual.handle(text, emit)  # "gui: ..." requests and their consent answer
        if in_gui is not None:
            self.pending_image = None  # any other request drops the unanswered upload question
            return in_gui
        answered = self.text3d.resolve(t, emit, YES, NO)
        if answered is not None:
            return answered
        if self.pending is not None:
            if t in YES:
                plan, self.pending = self.pending, None
                return self._act_verify(plan, emit, label="Confirmed.")
            if t in NO:
                self.pending = None
                return {"text": "Cancelled. Nothing was changed."}
            self.pending = None  # a new request replaces an unanswered confirmation

        if self.pending_image is not None:
            waiting, self.pending_image = self.pending_image, None  # any other request drops it
            if t in YES:
                return self._image_request(waiting, emit, route=self.pending_route)
            if t in NO:
                return {"text": "Cancelled. The image was not uploaded."}

        image = find_image_path(text)
        if image is not None:  # only ask here; the upload happens on "yes" above
            route = self._image_route()
            self.image_text = image_instructions.parse(text)
            if route == "fal":
                self.pending_image, self.pending_route = image, "fal"
                return {"text": f"To build a 3D model from {image.name} I will upload the image to fal.ai, a paid "
                                "cloud GPU service, and run Hunyuan3D there. fal keeps the uploaded image for one "
                                "hour; request history follows your fal account settings." + self.image_text.plan_note()
                                + " Reply 'yes' to upload or 'no' to cancel."}
            if route == "kaggle":
                self.pending_image, self.pending_route = image, "kaggle"
                # A colour from the text replaces the texture, so there is no point generating one.
                self.pending_texture = wants_texture(text) and not self.image_text.color
                kind = "a textured 3D model" if self.pending_texture else "an untextured 3D model"
                return {"text": f"To build {kind} from {image.name} I will upload the image to your private "
                                "Kaggle account and run it there on a GPU (uses your weekly GPU quota, usually "
                                "several minutes" + ("; say 'shape only' with the image to skip the texture"
                                                     if self.pending_texture else "") + "). Kaggle keeps the image in that private notebook's version "
                                "history until you delete it." + self.image_text.plan_note() + " Reply 'yes' to upload or 'no' to cancel."}
            self.pending_image, self.pending_route = image, None
            return {"text": self._space_consent(image)}

        offer = self.text3d.offer(text, explicit=True)  # "generate a 3D model of ...", before the rules
        if offer is not None:
            return offer

        if not self.runner.available():
            return {"text": "Blender is not available. Set AI3D_BLENDER to blender.exe."}
        animate = animation.parse(text)
        if animate is not None:
            return animation.handle(self, animate, emit)
        self._phase(emit, "OBSERVE", "Reading the scene")
        scene = self.runner.observe()
        if rigging.is_rig_request(text):
            return rigging.handle_rig(self, text, scene, emit)

        self._phase(emit, "REASON", "Understanding the request")
        intent: Intent = self.reasoner.reason(text, scene)
        if intent.kind == "unknown":
            offer = self.text3d.offer(text, explicit=False)
            if offer is not None:
                return offer
            return {"text": f"I can create: {CAPABILITIES}. You can also say 'export glb', "
                            f"'export obj', 'export fbx', 'export stl', 'export usdz', 'save', 'delete <name>', "
                            "or 'reduce the polygons to 100k'."}

        self._phase(emit, "PLAN", "Planning Blender operations")
        plan: Plan = self.reasoner.plan(intent, scene)
        if intent.kind == "reduce":
            return self._reduce(plan, intent, text, scene, emit)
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

    # ---- image to .blend -----------------------------------------------------------

    @staticmethod
    def _image_route() -> Optional[str]:
        """Route for images, chosen by AI3D_IMAGE3D_PROVIDER (default "kaggle").

        None means the public Hugging Face Space. Every route, None included, needs consent before uploading.

        "kaggle": the user's Kaggle GPU when configured; otherwise None (the public Space fallback).
        "fal":    fal.ai only when explicitly selected and FAL_KEY is set (never the default).
        "space":  always the public Hugging Face Space (explicit fallback).
        "fal" without FAL_KEY also gives None.
        """
        choice = os.environ.get(PROVIDER_ENV, "").strip().lower() or "kaggle"
        if choice == "fal":
            return "fal" if fal_backend.is_configured() else None
        if choice == "space":
            return None
        return "kaggle" if kaggle_backend.is_configured() else None

    def _space_consent(self, image: Path) -> str:
        """The question asked before an image goes to the public Space, naming why that route is used."""
        choice = os.environ.get(PROVIDER_ENV, "").strip().lower() or "kaggle"
        if choice == "space":
            reason = ""
        elif choice == "fal":
            reason = "fal.ai is selected but not set up (FAL_KEY is missing), so the public Space would be used. "
        else:
            reason = ("Your Kaggle GPU is not set up (it needs KAGGLE_USERNAME, KAGGLE_API_TOKEN and the kaggle "
                      "command), so the public Space would be used. ")
        space = os.environ.get(ENV_SPACE, DEFAULT_SPACE)  # the same value the upload uses
        return (f"{reason}To build an untextured 3D model from {image.name} I will upload the image to {space}, a "
                "public third-party Hugging Face Space. It is not your private account, and I do not control what "
                "that service keeps or for how long." + self.image_text.plan_note()
                + " Reply 'yes' to upload or 'no' to cancel.")

    def _image_request(self, image: Path, emit: Emit, route: Optional[str] = None) -> Dict[str, Any]:
        """A reference image becomes a .blend in exports/ and is added to the working scene."""
        self._phase(emit, "REASON", f"Reading the reference image {image.name}")
        self.exports_dir.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        blend = self.exports_dir / f"{image.stem}-{stamp}.blend"
        if route == "fal":
            self._phase(emit, "ACT", "Generating 3D geometry on fal.ai (queued; this can take a few minutes)")
            options = {"generate": fal_backend.generate_glb}
        elif route == "kaggle" and self.pending_texture:
            self._phase(emit, "ACT", "Generating 3D geometry and texture on your Kaggle GPU (this takes several minutes)")
            options = {"generate": kaggle_backend.generate_textured_glb}
        elif route == "kaggle":
            self._phase(emit, "ACT", "Generating 3D geometry on your Kaggle GPU (this takes several minutes)")
            options = {"generate": kaggle_backend.generate_glb}
        else:
            self._phase(emit, "ACT", "Generating 3D geometry with the Hunyuan3D-2 service (this can take a minute)")
            options = {}
        try:
            result = image_to_blend(image, blend, **options)
        except ImageToBlendError as exc:
            return {"text": f"Could not generate a model from {image.name}: {exc}"}
        self._phase(emit, "VERIFY", "Checking the .blend file and loading the model into the viewport")
        if not blend.exists() or result.polygons <= 0:
            return {"text": f"The model from {image.name} did not pass the check, so no file was kept."}
        text_note = self._apply_image_text(blend, result.glb, emit)
        scene_json, view_note = self._add_to_scene(result.glb)
        return {"text": f"Created {blend.name} from {image.name} with {result.polygons} polygons. "
                        + self._texture_note(result) + text_note + " " + view_note,
                "artifacts": {"exports": {"blend": str(blend), "glb": str(result.glb)},
                              "scene": str(self.runner.scene_path), "scene_json": scene_json}}

    def _apply_image_text(self, blend: Path, glb: Path, emit: Emit) -> str:
        """Refine the generated .blend and GLB with the text that came with the image."""
        instructions, self.image_text = self.image_text, image_instructions.Instructions()
        if instructions.steps():
            self._phase(emit, "ACT", "Applying your text: " + "; ".join(instructions.steps()))
        try:
            return image_instructions.apply(instructions, blend, glb)
        except (image_instructions.RefineError, OSError) as exc:
            return (f" I could not apply your text instructions ({exc}), so the model is as generated."
                    + instructions.unsupported_note())

    @staticmethod
    def _texture_note(result) -> str:
        if result.textured:
            return "It has UVs, a material and a texture."
        error_file = kaggle_backend.texture_error_path(result.glb)
        if error_file.is_file():
            lines = error_file.read_text(encoding="utf-8", errors="replace").strip().splitlines()
            reason = lines[-1][:300] if lines else "no details"
            return f"Texturing failed on Kaggle ({reason}), so it is untextured geometry. Details: {error_file.name}."
        return "It is untextured geometry."

    def _add_to_scene(self, glb: Path) -> Tuple[Optional[str], str]:
        """Import the generated model into scene.blend, so Save and Export act on what the viewport shows.

        The Blender run also rewrites scene.json. If the import is not possible, the model is
        shown as a preview only and the reply says so.
        """
        reason = "Blender is not available"
        if self.runner.available():
            try:
                self.runner.run([{"op": "import_glb", "path": str(Path(glb).resolve())}])
            except Exception as exc:
                reason = str(exc)
            else:
                return self._scene_json_path(), "It was added to the scene, so Save and Export include it."
        scene_json, note = self._show_in_viewport(glb)
        return scene_json, (f"It could not be added to the scene ({reason}), so Save and Export will not "
                            f"include it; use the .blend file in exports. {note}")

    def _show_in_viewport(self, glb: Path) -> Tuple[Optional[str], str]:
        """Write workspace/scene.json from the GLB so the live viewport shows the generated model.

        This replaces the viewport's meshes (the saved scene.blend is not changed); the next
        Blender-based request rebuilds scene.json from scene.blend again.
        """
        target = self.workspace / "scene.json"
        try:
            counts = glb_to_scene_json(glb, target)
        except (GlbError, OSError) as exc:
            return None, f"The viewport was not updated ({exc})."
        return str(target), f"The viewport now shows the model ({counts['triangles']} triangles)."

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

    # ---- reduce polygons ---------------------------------------------------------

    def _reduce(self, plan: Plan, intent: Intent, text: str, scene: List[Dict[str, Any]],
                emit: Emit) -> Dict[str, Any]:
        """Decimate a .blend (named in the request, else the working scene) into a new file in exports/."""
        if not plan.ops:
            return {"text": plan.summary}
        source = self._reduce_source(intent.source, text)
        if source is None:
            if intent.source:
                return {"text": f"I could not find {intent.source}. Give the full path, or the name of a "
                                f".blend file in {self.exports_dir}."}
            if not scene:
                return {"text": "The scene is empty, so there is nothing to reduce. Name a .blend file to reduce."}
            source = Path(self.runner.scene_path)

        self.exports_dir.mkdir(parents=True, exist_ok=True)
        stem = f"{source.stem}-reduced-{time.strftime('%Y%m%d-%H%M%S')}"
        output, n = self.exports_dir / f"{stem}.blend", 1
        while output.exists():
            output, n = self.exports_dir / f"{stem}-{n}.blend", n + 1
        preview = self._preview_path()
        self._phase(emit, "ACT", f"{plan.summary} ({source.name})")
        result = self.runner.reduce(source, output, plan.ops[0], render=str(preview))

        self._phase(emit, "VERIFY", "Checking the new file and its polygon count")
        before, after = result["before"], result["after"]
        if not output.exists() or not 0 < after < before:
            return {"text": f"The reduced model did not pass the check ({before:,} polygons before, {after:,} after). "
                            f"{source.name} was not changed."}
        note = ""
        if result.get("skipped"):
            note = f" Left as they were (shape keys or linked data): {', '.join(result['skipped'])}."
        return {"text": f"Reduced {source.name} from {before:,} to {after:,} polygons "
                        f"({(1 - after / before) * 100:.1f}% fewer). Saved as {output}. The original file is kept "
                        f"unchanged, and the viewport shows the reduced model.{note}",
                "artifacts": {"render": str(preview) if preview.exists() else None,
                              "exports": {"blend": str(output)},
                              "scene_json": self._scene_json_path()}}

    def _reduce_source(self, typed: Optional[str], text: str) -> Optional[Path]:
        if typed:
            path = Path(typed)
            for candidate in ([path] if path.is_absolute() else [self.exports_dir / path, self.workspace / path]):
                if candidate.is_file():
                    return candidate.resolve()
        # An unquoted file name may contain spaces, so look for a known export named in the request.
        low = text.lower()
        named = [p for p in self.exports_dir.glob("*.blend") if p.name.lower() in low]
        return max(named, key=lambda p: len(p.name)).resolve() if named else None

    # ---- helpers -----------------------------------------------------------------

    def _preview_path(self) -> Path:
        self.previews_dir.mkdir(parents=True, exist_ok=True)
        # Unique name: the viewport caches images by path, so a repeated name would show a stale render.
        return self.previews_dir / f"preview-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}.png"

    @staticmethod
    def _phase(emit: Emit, phase: str, text: str) -> None:
        emit({"type": "progress", "phase": phase, "text": text})
