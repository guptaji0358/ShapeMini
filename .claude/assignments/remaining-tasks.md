# Remaining tasks: assignments

Prepared 2026-12-17 from `.claude/memory/` (spec, roadmap, current state), the source tree, and the Meshy gap list agreed in chat.
Nothing here is complete because it is listed. Status changes only when a session reports and its work is checked.

## Rules for every assignment

- Read `.claude/CLAUDE.md` and `.claude/memory/MEMORY.md` first; current source overrides memory.
- Much of the current work is uncommitted or untracked, so sessions share this checkout (no worktree). Do not commit, push, stash, reset, clean or switch branch.
- Touch only the files the assignment owns. Do not revert or reformat other changes.
- Do not edit `.claude/memory/` while another session is running. Put the memory update text in your final report.
- Do not claim a test or real run passed unless you ran it.
- Python tests: from `python/`, `python -I -m unittest discover -s tests`. Baseline: 98 OK.
- C++ tests: `ctest --test-dir build --output-on-failure` (tools under `C:/Qt`). Baseline: 2/2 OK.
- No NVIDIA GPU here. Ask the user before any paid service or any upload of their files.

## Assignments

| ID | Original task | Model | Execution | Depends on | Owns |
|---|---|---|---|---|---|
| A1 | Export FBX, STL, USDZ | Haiku | Separate session | none | `python/studio_agent/{planner,blender_worker,agent}.py`, Python tests |
| A2 | Session playback UI | Sonnet | Separate session | none | `src/`, `CMakeLists.txt`, C++ tests |
| A3 | Remesh / lower polygon count | Sonnet | Separate session | A1 (same files) | Python agent + worker |
| A4 | Agent activity timeline and screenshot history | Sonnet | Separate session | A2 (same files) | `src/` |
| A5 | Textured image-to-3D | Opus | Separate session | A3; a working GPU service | backends, agent, worker, viewport materials |
| A6 | Generate from multiple reference images | Sonnet | Separate session | A5 (same files) | backends, agent |
| A7 | Combine images and text instructions | Sonnet | Separate session | A6 | agent, planner, backends |
| A8 | Real text-to-3D | Sonnet | Separate session | A5 | agent, planner, new backend |
| A9 | Auto rigging | Opus | Separate session | A3, A8 (same files) | worker, agent, planner |
| A10 | Animation | Opus | Separate session | A9 | worker, agent, viewport |
| A11 | Pause, resume, interrupt, manual takeover | Opus | Separate session | A4, A10 (crosses both lanes) | agent protocol, `AgentBridge`, QML |
| A12 | Provider reasoner behind `Reasoner` | Opus | Separate session | **User decision:** provider and key handling | `planner.py`, agent |
| A13 | Blender MCP control path | Sonnet | Separate session | **User action:** Blender open with MCP add-on on localhost:9876 | new runner, agent |
| A14 | Operate Blender by visual interaction | Opus | Separate session | A12, A13 | agent tools |

Subagents: each session may use read-only subagents (Haiku) for code search or docs lookup. No assignment is small enough to be a subagent only.

## Objective, deliverables, completion criteria

- **A1.** Chat requests `export fbx`, `export stl`, `export usdz` write those files to `workspace/exports/`, like the existing GLB/OBJ path. Deliver: code + tests. Done when each file is produced by real headless Blender, is non-empty, and all Python tests pass.
- **A2.** In-app UI for recordings already written to `workspace/sessions/<id>/`: list steps, select a step, load its `scene.json` into the live view. Deliver: QML/C++ + tests. Done when the build succeeds, ctest passes, and a recorded step is shown in the running app.
- **A3.** Reduce a heavy mesh from chat, saved as a new file, original kept. Test case: `workspace/exports/Claude Starburst Face-20261217-190343.blend` (774,744 polygons). Done when before/after polygon counts from a real run are reported.
- **A4.** Activity timeline and screenshot history in the app (spec: Visual feedback). Done when both show data from a real chat run.
- **A5.** Image-to-3D output with UVs, materials and texture, visible in the app viewer. Current output has none. Done when a real run yields a textured model verified in Blender.
- **A6.** Accept more than one reference image in one request. Done when a real multi-image run produces a valid .blend.
- **A7.** Use text instructions together with reference images in one request. Done when the text demonstrably reaches generation or refinement.
- **A8.** A free-form text prompt produces a generated model (not the primitive/table rules). Done when a real prompt produces a valid model.
- **A9.** Add a skeleton and skin weights to a suitable generated model. Done when posing a bone deforms the mesh in Blender.
- **A10.** Animate a rigged model and export with animation. Done when the exported file reimports with a playable action.
- **A11.** User can pause, resume, interrupt a running agent task and take over manually. Done when each is shown working in the app.
- **A12.** Cloud and/or local model reasoner behind the existing `Reasoner` protocol, rule reasoner kept as offline fallback. Done when a request outside the rule vocabulary completes end to end.
- **A13.** Agent controls a live Blender through MCP/add-on connection. Done when a chat request changes the open Blender scene.
- **A14.** Agent operates Blender's GUI with mouse, keyboard and screenshots, with verification. Done when a GUI-only task completes and is verified from a screenshot.

## Execution order

- Wave 1, parallel (disjoint files): **A1** and **A2**.
- Python lane, one at a time: A1 → A3 → A5 → A6 → A7 → A8 → A9 → A10.
- UI lane, one at a time: A2 → A4. It can run beside the Python lane until A5.
- A11 last, after both lanes.
- Held for the user: A12, A13, then A14.

## Queue (2026-12-17)

The user asked to complete the remaining assignments from A6 onward using the orchestrator skill.
When A5 has finished and its work is checked, start A6 → A7 → A8 → A9 → A10 → A11, each in its own session, one at a time.
None of A6–A11 has started. A12, A13 and A14 stay held for the user as above.

Opus assignments (A5, A9, A10, A11, A12, A14) need a session started on Opus from the app's model picker; this Sonnet session cannot start a higher model.
