# Current State

Last updated: 2026-12-15 (project initialization session). Verified against the repository.

## Repository facts (verified)

- Git repository on branch `master`, 3 commits (latest `a132da5`). Uncommitted change at the time of this update: `.claude/memory/current-state.md` only (this file).
- No application source code, build files, or dependencies exist.
- `.claude/CLAUDE.md` holds the project instructions and memory linker (committed).
- `.claude/memory/MEMORY.md` is the memory index (the project's established name; the project-memory skill's generic `index.md` name is intentionally not used, to avoid two indexes).
- `.claude/Skills/` holds 2 skills, both registered in [LINKER_SKILL.md](../LINKER_SKILL.md): `project-memory`, `sub-agent-creator`.
- Blender tree `D:\blender` (not this repo), re-checked 2026-12-15: HEAD `6345991e227`, `BLENDER_VERSION 504` alpha, index holds 21,190 staged deletions, 18 untracked top-level entries. Not modified. See [architecture.md](architecture.md) and [known-issues](known-issues/README.md).

## Implemented

- Project memory system under `.claude/memory/` (index, specification, architecture, technology decisions, roadmap, decision records, session history).
- Project instructions and skill linker in `.claude/CLAUDE.md` and `.claude/LINKER_SKILL.md`.
- M2 foundation (2026-12-15): C++20 + Qt 6.12.1 (MinGW 15.1 kit) app in `src/`; QML dark shell (`src/qml/`) with frameless title bar, chat panel, custom placeholder viewport (`src/viewport/ViewportItem`), status bar; `AgentBridge` (JSON lines over QProcess to Python, see `docs/ipc-protocol.md`); `BlenderBackend` (locates Blender, probes version); Python stub agent `python/studio_agent/`.
- Build: `cmake -S . -B build -G Ninja -DCMAKE_PREFIX_PATH=C:/Qt/6.12.1/mingw_64` (tools in `C:/Qt/Tools`). Build succeeds.

- Blender probe runs on a worker thread (`QtConcurrent`); `AI3D_PYTHON` selects the agent interpreter (default `python`).
- Agent launch uses `python -I -c <bootstrap> <python dir>` so `-I` still finds the `studio_agent` package.

## Latest verified test results (2026-12-15)

- C++ `tst_chatmodel`: 4 test functions, 6 checks, PASS (ctest 1/1).
- Python `python -I -m unittest discover -s tests` from `python/`: 7 tests, OK.
- Agent over stdin with the exact bridge command: sends `runtime 0.1.0 ready`, then replies to a chat message.
- Blender: `blender.exe -b` at `C:/Program Files/Blender Foundation/Blender 5.3` reports `5.3.1`.
- Not verified: visual layout (a prior screenshot showed white panels and clipped text; cause not diagnosed); Blender probe timing at startup; a real `AI3D_PYTHON` override.

## Not implemented

- Everything in [development-roadmap.md](development-roadmap.md) from M1 onward.
- No build, test, or run workflow exists. No tests exist.

## Milestone status

- M0 (foundation / project memory): complete, verified against files as of 2026-12-15. See [session history](session-history/2026-12-15-project-initialization.md).

## Latest verified test results

- None. No tests exist and none were run.

## Remaining tasks

1. Decide the C++/Qt toolchain for the shell (M2).
2. Decide the IPC mechanism between C++ core and Python runtime (see [architecture.md](architecture.md)).
3. Start M1: evaluate the Blender backend and settle D001 (proposed).
4. Resolve the `D:\blender` index state before any Git operation there (owner: user).

## Current blockers

- Toolchain and IPC choices are undecided.
- The `D:\blender` index state is unexplained (owner: user).
- No commit has been requested for the memory files; they remain uncommitted until the user asks.

See [known-issues/](known-issues/README.md) and [session-history/](session-history/README.md).
