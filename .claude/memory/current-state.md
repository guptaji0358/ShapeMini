# Current State

Last updated: 2026-12-15 (M3–M6 gap-closing session). Verified against the repository and the runs listed below.

## Implemented (verified)

- M0 project memory; M2 Qt 6.12.1 / C++20 shell in `src/` (QML chat, viewport, status bar, Blender probe).
- M2 fix: `Theme` singleton flag is now set before `qt_add_qml_module`; before this, every `Theme.*` colour was undefined (white panels, invisible text).
- M3 agent loop, provider-independent: `python/studio_agent/agent.py` runs OBSERVE → REASON → PLAN → ACT → VERIFY → ITERATE
  and emits a `progress` message per phase. Reasoning sits behind the `Reasoner` protocol in `planner.py`;
  `RuleReasoner` is the offline implementation (keywords for primitives, `table`, `export`, `delete`, `clear`).
- M3 chat wiring: `AgentBridge` parses lines with `core/AgentProtocol.*` (unit-tested), emits `progressReceived`,
  `renderReady(url)`, `exportsReady(paths)`; status bar shows the current phase.
- M4 Blender control: `blender_worker.py` runs inside headless Blender 5.3 (`blender -b --factory-startup`).
  `blender_runner.py` launches one Blender process per job against `workspace/scene.blend`.
  Operations: `add_primitive` (cube, sphere, cylinder, cone, torus, plane; colour; unique names; placed clear of existing objects),
  `delete`, observe, framed PNG preview (Workbench), export GLB / OBJ / .blend copy.
  Destructive plans (`delete`, `clear the scene`) wait for `yes` / `no`.
- M5 first generation path: direct Blender modelling from text (no hosted text-to-3D). Only primitives and a table recipe.
- M6 live viewport (2026-12-15): `ViewportPanel.qml` shows a Qt Quick 3D view of `workspace/scene.json`
  (written by `blender_worker.export_scene_json` after every run; world-space triangles, flat normals).
  `viewport/SceneModel.*` loads it, centres and scales it to radius 100. Drag = orbit, wheel = zoom.
  The app loads the last scene at startup (`AgentBridge.workspaceScenePath`). The PNG preview is no longer shown.
- M6 session recording: `studio_agent/recorder.py` writes `workspace/sessions/<id>/steps.jsonl` plus `step-NNN/`
  copies of each step's artifacts. Playback: `python -I -c "import sys;sys.path.insert(0,'.');from studio_agent.playback import main;sys.exit(main(sys.argv[1:]))" <session-dir> [--step N]`
  (run from `python/`). The app has no playback UI yet.
- 125% scaling clip fixed: window is fitted to `Screen.desktopAvailableWidth/Height` (minus 40 px), minimum 640x420; chat column 340 px; header label hides below 620 px.

- GENERATE seam (2026-12-15): `studio_agent/generation.py` defines `ImageTo3DBackend` and `CommandBackend`
  (runs a local program from `AI3D_IMAGE3D_CMD` with `{input}`/`{output}`). Every output is validated as OBJ
  (finite vertices, valid face indices, non-zero size) and a stale output is deleted before each run.
  Not yet wired into the agent loop or Blender import. No model weights are installed.
- Hardware check (2026-12-15): `nvidia-smi` not found; no NVIDIA GPU detected on PATH. Local image-to-3D models are unverified here.
- REMOTE PROVIDER (2026-12-16): `studio_agent/generation_http.py` `HttpImageTo3DBackend` POSTs a PNG/JPEG to `AI3D_IMAGE3D_URL`
  (optional `AI3D_IMAGE3D_TOKEN`) and accepts only a valid OBJ reply. Tested against a local HTTP stub (7 tests in `tests/test_generation_http.py`).
  NOT tested against any real generation service: no GPU endpoint exists yet. Hunyuan3D-2 needs CUDA (official README: 6 GB VRAM shape-only, 16 GB shape+texture); this machine has only an Intel UHD iGPU, 15.7 GB RAM.
  Hunyuan3D-2 weights use the Tencent community licence (request needed for some uses): check the full text before use.

## Image-to-3D provider (2026-12-17)

- Default route is now Kaggle: `Agent._image_route()` reads `AI3D_IMAGE3D_PROVIDER` (default `kaggle`; `fal` only when set explicitly; `space` = public Hugging Face Space). fal is no longer chosen just because `FAL_KEY` is set.
- Offline: `python -I -m unittest discover -s tests` from `python/`: 96 tests, OK (62 s). Kaggle CLI is stubbed in `tests/test_kaggle_backend.py`; the route rules are in `tests/test_agent_image.py`.
- REAL RUN FAILED at the Kaggle CLI auth step (2026-12-17): `Agent.handle_chat` with the embedded test image, `"yes"` reply, real `BlenderRunner`.
  Error: `kaggle kernels push failed:` the CLI printed "Authentication required". The push was rejected before any upload, so no kernel version was created.
  `kaggle kernels status robinlab/hunyuan3d-shape`: "Permission 'kernels.get' was denied" (the same kernel was COMPLETE in an earlier session).
  Not yet known: whether `KAGGLE_API_TOKEN` is expired or revoked, or whether the kernel is no longer under this account.
- Retry (2026-12-17, after the user said the token was fixed): the user-level `KAGGLE_API_TOKEN` is set and matches the process copy (32 chars), but the CLI still says "Authentication required" on push, and `kernels.get` is still denied. The token is most likely rejected.
- Not done: no real GPU run, no timing, no polygon count, no new files under `workspace/exports` from Kaggle.
- Fix (2026-12-17): "Save .blend" said the scene was empty after image-to-3D, because only `scene.json` was written. `Agent._add_to_scene` now imports the GLB into `scene.blend` (worker op `import_glb`); preview-only fallback if the import fails. Verified: 99 Python tests OK, plus a real headless Blender run (existing generated GLB → import → `save` → 17.7 MB `model.blend`; generation itself stubbed). Not clicked through in the Qt app.

## Latest verified results (2026-12-15, after the gap-closing session)

- Python discover run after the GENERATE seam: 42 tests, OK (17 s). New: `tests/test_generation.py` (13 tests, OBJ validation and command adapter).
  Run `python -I -m unittest discover -s tests` from `python/`; `-m unittest tests.test_generation` does not work because `tests` is not a package.

- C++ `ctest` in `build/`: `tst_chatmodel` PASS, `tst_agentprotocol` PASS (2/2). Re-run after the scene/bridge changes: still 2/2 PASS.
- Python `python -I -m unittest discover -s tests` from `python/`: 29 tests, OK (about 16 s). 25 earlier + 4 new in `tests/test_recorder.py`.
  The table, export and delete flows are covered by `test_blender_integration.py` (real Blender 5.3.1 run) and still pass.
  - `tests/test_agent.py`: agent phases, unique names, confirmation for delete/clear, ITERATE recovery, export, planner rules.
  - `tests/test_protocol.py`: protocol round trip and main loop (uses `tests/fake_runner.py`).
  - `tests/test_blender_integration.py`: real Blender 5.3 run (table → verify → export → delete after `yes`). Skipped if Blender is missing.
- Agent over stdin with the app's exact bridge command: status, progress OBSERVE..VERIFY, reply with artifacts, export file written.
- Gap-closing run (2026-12-15): app at 150% simulated scaling (`QT_SCALE_FACTOR=1.5`, 1280x720 logical screen):
  before the fix the viewport header buttons and status bar were clipped; after the fix all three buttons and the status bar are on screen (screenshot taken).
- Live 3D view run: agent wrote `workspace/scene.json` (16 meshes, colours from the materials). Screenshot shows the saved tables and cube at startup; a mouse drag changed the orbit angle (screenshot taken).
- Recording run: one real chat step ("make a red cube") recorded with 5 phases, reply and copied artifacts; playback printed it.
- Desktop app run (earlier, `build/ai3dstudio.exe`, `QT_SCALE_FACTOR=1`), typed into the chat: "make a green cube", "make a blue table", "export glb".
  Result: chat replies verified; viewport shows the Blender render; `workspace/exports/model.glb` exists (62,556 bytes).
  Screenshot evidence: `workspace/app-final.png` (generated, git-ignored).

## Not verified / not done

- Blender MCP tools (`mcp__blender__*`) were NOT used by the app: the app cannot call MCP tools, and the MCP server
  (localhost:9876) was not reachable during this session (no Blender GUI with the MCP add-on). The app's Blender path is headless `blender.exe`.
- GLB is written but not loaded in the viewport: Qt Quick 3D has no runtime glTF loader here; the live view uses scene.json instead.
- Torus and plane are drawn as their real triangles (no built-in primitive approximations).
- Live view does not show materials other than the base colour; no lights beyond one directional light.
- Blender MCP (`mcp__blender__*`, localhost:9876): NOT reachable on 2026-12-15 (connection refused; `get_objects_summary` returned "Cannot connect"). Blender GUI with the MCP add-on is not running. The app still uses headless Blender. Not done.
- No hosted text-to-3D or image-to-3D (M5 hybrid pipeline not started).
- The reasoner is rule-based; free-form requests outside the primitive/table/export/delete vocabulary get a capability reply.
- Model split (requested): not done as a delegated split. All steps in this session ran on Haiku 5.5; no Sonnet or Opus subagent was spawned.
- `observe` re-saves `scene.blend` on every call (about 7 s per Blender start). Cheap enough for now; a read-only mode would avoid the save.
- No commit made (not requested).

## Milestone status

- M0 complete. M1 (backend evaluation) is folded into D001 and the live probe; M2 complete.
- M3 complete for the offline rule reasoner. M4 complete for headless Blender control, not for MCP-driven control.
- M5 partial (direct modelling of primitives and a table). M6 partial (preview viewport, save/export). See [development-roadmap.md](development-roadmap.md).

## Assignments completed (2026-12-17)

Task list and lanes: [../assignments/remaining-tasks.md](../assignments/remaining-tasks.md). Both uncommitted.

- A1 export: chat `export fbx`, `export stl`, `export usdz` write `workspace/exports/model.<fmt>` (overwrites, like GLB/OBJ).
  The A1 session re-imported each file in real headless Blender 5.3.1. Python tests re-run afterwards: 102 OK.
- A2 playback UI: History button in the viewport header opens `qml/HistoryPanel.qml`, backed by `viewport/SessionPlayback.{h,cpp}`.
  Read-only; loads `step-NNN/scene.json` and returns to the current scene. ctest re-run: 3/3 PASS.
  Seen working in a scratch build by the A2 session. Not verified with a live agent reply; `build/ai3dstudio.exe` was running and not rebuilt.
- This supersedes "no playback UI yet" and next step 1 in this file.
- A3 mesh reduction: chat `reduce <name>.blend to 100k polygons` (also `decimate to 50k`, `reduce polygons by 90%`) collapse-decimates into a new
  `exports/<stem>-reduced-<stamp>.blend`; 900 s Blender timeout. Reported real run: 774,744 -> 100,000 polygons in 3 min 22 s, source unchanged.
  Not tried in the Qt app; UV/texture quality unchecked. The reduced file does not replace `scene.blend`, so Save/Export still use the unreduced scene.
- A4 activity timeline + screenshot history: History panel tabs Steps / Activity / Screenshots; live phases from `core/LiveActivity.*`.
  Seen with a real chat run by the A4 session; tab clicks not exercised by hand. Recorder gaps: no per-phase timestamps,
  no render for image-to-3D/export steps, a retry overwrites the failed attempt's render, a crashed run records nothing.
- Kaggle auth works (checked 2026-12-17, read-only `kernels list --mine`) when the 32-hex key is passed as `KAGGLE_KEY`, as `kaggle_backend.py` does.
  The "token rejected" notes above came from failures that do not prove the key is bad. A5 brief: [../assignments/A5-textured-image-to-3d.md](../assignments/A5-textured-image-to-3d.md).
- Combined re-run after A1-A4: Python 116 OK; fresh scratch build succeeded, ctest 4/4 PASS. `build/` itself not rebuilt.

## Parallel assignments A5-A14 (2026-12-17, uncommitted)

Combined re-run by the orchestrating session: Python 262 tests OK (1 skipped); fresh scratch build succeeded, ctest 5/5 PASS. `build/` not rebuilt.
Feature results below are as reported by each session, not re-run by hand in the app.

- A5 textures: code in `python/kaggle/hunyuan3d_textured/`. Textured output is proven through the A8 text route (below); the image route has no separate verified run. Session gone.
- A6 multiple images: no code found. Session gone.
- A7 text + image: `image_instructions.py`, `refine_model.py`; real run on the Hunyuan3D-2 Space.
- A8 text-to-3D: `text_to_3d.py`, SDXL + Hunyuan3D-2 on Kaggle. One real run (17 min); output checked in Blender: 40,000 polygons, 1 UV layer, 1 material, 2048x2048 texture. Not run through the Qt UI.
- A9 rigging: `rigging.py`; A10 animation: `animation.py`.
- A11 pause/resume/interrupt/takeover: `control.py`, contract in `docs/ipc-protocol.md`.
- A12 LLM reasoner: `llm_provider.py`, `llm_reasoner.py`; not tried with a real model. Fine-tuning dataset for Qwen3 4B built (`python/training/`, 6,000 examples); Kaggle training waits for the user's yes.
- Table legs fixed (were half height): the worker's cylinder is 1 m tall, so legs use z 0.3625 and z scale 0.725. Regression test in `test_agent.py`.
- A13 live Blender over MCP socket: `live_blender.py`. A14 GUI control with simulated events: `visual/`.

## ShapeMini training finished (checked 2026-12-18)

- Trained on Colab; supersedes "Kaggle training waits" above. Private repos under `robinlabdev`: `shapemini-1` (merged 16-bit, 2 safetensors), `shapemini-1-GGUF` (`Qwen3-4B-Instruct-2507.Q4_K_M.gguf`, 2.5 GB, with `Modelfile`), `shapemini-1-checkpoints`.
- `trainer_state.json`: step 390/390, epoch 1.0, training loss 1.04 (step 10) to 0.08 (step 390). No `eval_loss` in that file; the notebook's 25-sample test score is only in the Colab cell output (not seen).
- NOT run: the model has never answered a request on this PC (Ollama not found). Re-run today: `test_llm_reasoner.py` 25 OK, `test_training_dataset.py` 6 OK.
- To use it: install Ollama, load the GGUF, set `AI3D_LLM_PROVIDER=ollama` and `AI3D_LLM_MODEL`.
- Local test (later the same day; supersedes "NOT run" above): Ollama 0.40.23 installed, model `shapemini-1` created from `workspace/models/shapemini-1/Modelfile.local`. CPU only: about 8 tok/s out, 37 tok/s prompt.
- **The exported GGUF does not work for planning.** Raw ChatML with the planner system prompt, including an exact `train.jsonl` example, returns repeated `<tool_call>` instead of JSON; a short system prompt returned an empty answer. Plain completion, simple chat and a long prompt without a system message work.
- Cause unknown (training, 16-bit merge or GGUF export). Next: compare with the notebook's 25-sample score, then test the merged weights or adapter on a GPU. Do not point the app at this model until fixed.
- The Colab score is lost (tab closed). `python/training/colab/test_shapemini.ipynb` (not yet run) scores the adapter and the merged model on a T4. Adapter bad = training; only merged bad = merge; both good = GGUF export or llama.cpp.
- **Resolved (supersedes "does not work" above): training was fine.** The model expects `<think>\n\n</think>\n\n` before every answer. Ollama uses the chat template stored in the GGUF, not the Modelfile `TEMPLATE`, so the local fix is a patched copy `workspace/models/shapemini-1/shapemini-1-think.gguf` (template edited in place), loaded as `shapemini-1`. The HF repos are unpatched.
- Verified through `Agent.handle_chat` with real headless Blender, 18-65 s per request: house (3 objects), chair (6), weather (refused), castle (6), delete chair (asked to confirm). Not tried in the Qt app. The test notebook's prompt fix is pushed (aff8456).

## Critical fixes after the status audit (2026-12-19)

- Image upload: every route, including the public Hugging Face Space fallback, now asks and uploads only after `yes`.
- Startup: the working scene is kept by default; only `"keep_models_on_close": false` in `workspace/settings.json` clears it.
- Protocol: the agent reads and writes UTF-8 whatever the Windows locale (`tests/test_protocol_utf8.py`).
- Verified: Python 278 OK (1 skipped), fresh scratch build, ctest 5/5. Not clicked through in the app; `build/` not rebuilt.

## Run commands

- Build (Qt tools on PATH: `C:/Qt/Tools/CMake_64/bin`, `C:/Qt/Tools/Ninja`, `C:/Qt/6.12.1/mingw_64/bin`): `cmake --build build`
- C++ tests: `ctest --test-dir build --output-on-failure` (or from `build/`: `ctest`)
- Python tests: from `python/`: `python -I -m unittest discover -s tests`
- Blender path: `AI3D_BLENDER` (or `BLENDER_EXE`); default is the newest `C:/Program Files/Blender Foundation/Blender */blender.exe`.
- Workspace: `AI3D_WORKSPACE` or `<repo>/workspace` (git-ignored).

## Current blockers / next steps

1. Playback UI in the app (step list, load a step's scene.json into the live view).
2. Connect a real provider reasoner behind `Reasoner` (not started; needs a decision on provider and key handling).
3. Blender MCP path, if the add-on server is started on localhost:9876 later.
4. Delegated model split (Haiku mechanical, Sonnet implementation, Opus on design stalls), if the user wants it.
