# Development Roadmap

Milestones are proposed. None has started. Dependencies flow top to bottom. Adjust when an accepted decision changes them.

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

## M3 — Agent runtime and Chat Mode loop

- Provider-independent Python runtime implementing OBSERVE→…→ITERATE.
- Depends on: M1, M2 (IPC between core and runtime).

## M4 — Blender control and visual verification

- Programmatic and GUI-driven control of Blender; screenshot history and timeline.
- Depends on: M3.

## M5 — Text-to-3D and image-to-3D generation

- Dedicated models plus direct Blender modelling plus hybrid pipeline.
- Depends on: M3, M4.

## M6 — Viewport, recording, and export

- Custom 3D viewport with live updates, session recording and playback, final renders, project save/export.
- Depends on: M4, M5.

## Notes

Rust performance components and C native integrations are introduced only when a concrete requirement appears in a milestone.
