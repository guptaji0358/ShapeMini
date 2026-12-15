# Development Roadmap

Milestones are proposed; status lines below reflect the 2026-12-15 session. Dependencies flow top to bottom.

## M0 — Foundation (complete, 2026-12-15)

- Project memory and `CLAUDE.md` established and verified (links and 200-line limit checked; see [session history](session-history/2026-12-15-project-initialization.md)).
- Next: M1.

## M1 — Blender backend evaluation

- Evaluate the external Blender backend approach (MCP/add-on connection, Python API, screenshot capture).
- Depends on: M0.
- Output: decision record in `decisions/`.

## M2 — Application shell and UI skeleton

- C++ Qt application with QML chat panel and placeholder viewport area.
- Depends on: M0. Toolchain choice needed first (see [current-state.md](current-state.md)).

## M3 — Agent runtime and Chat Mode loop (done, rule reasoner; 2026-12-15)

- Status: OBSERVE→ITERATE in `python/studio_agent/agent.py`; chat wired through `AgentBridge`. See [current-state.md](current-state.md).

- Provider-independent Python runtime implementing OBSERVE→…→ITERATE.
- Depends on: M1, M2 (IPC between core and runtime).

## M4 — Blender control and visual verification (headless done; MCP path not used)

- Status: headless Blender 5.3 worker, scene file, verify, PNG preview. Live MCP control not connected.

- Programmatic and GUI-driven control of Blender; screenshot history and timeline.
- Depends on: M3.

## M5 — Text-to-3D and image-to-3D generation (direct modelling only, partial)

- Status: primitives and a table from text. Hosted text-to-3D not started.

- Dedicated models plus direct Blender modelling plus hybrid pipeline.
- Depends on: M3, M4.

## M6 — Viewport, recording, and export (partial)

- Status: preview-image viewport, save .blend, export .glb/.obj. Live view, recording not done.

- Custom 3D viewport with live updates, session recording and playback, final renders, project save/export.
- Depends on: M4, M5.

## Notes

Rust performance components and C native integrations are introduced only when a concrete requirement appears in a milestone.
