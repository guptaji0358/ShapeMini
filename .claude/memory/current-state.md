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

## Latest verified results (2026-12-15, after the gap-closing session)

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
