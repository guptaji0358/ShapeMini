# AI 3D Studio — Memory Index

Read this file first, then only the linked files relevant to the task. Verify against source code before relying on details.

## Identity

AI-native 3D modelling desktop app with its own native UI. Blender is the external 3D engine, not the UI. Initial focus: Chat Mode.

## Vision (summary)

One conversational agent generates, modifies, observes, and corrects 3D models from text and images, and saves editable projects. The agent loop is OBSERVE → REASON → PLAN → ACT → VERIFY → ITERATE, not a script-generating chatbot. Full requirements: [product-specification.md](product-specification.md).

## Current phase

M3–M6 partly done: agent loop, headless Blender control, direct primitive/table modelling, preview viewport with save/export. See [current-state.md](current-state.md).

## Stack (accepted direction)

C++ (native core) · Qt + QML (UI) · Python (agent, Blender integration) · Rust (performance infrastructure) · C (specialised native) · Blender (external engine).

## Key decisions

- [D001](decisions/D001-blender-external-backend.md) — External Blender backend, no fork (proposed).
- [D002](decisions/D002-native-ui-qt-qml.md) — Native UI with Qt/QML (accepted).
- [D003](decisions/D003-python-agent-runtime.md) — Python agent runtime (accepted).

## Detailed memory

- [project-overview.md](project-overview.md) — what it is, who it is for.
- [product-specification.md](product-specification.md) — agreed Chat Mode requirements.
- [architecture.md](architecture.md) — components and boundaries (planned); Blender source investigation (`D:\blender`, read-only).
- [technology-decisions.md](technology-decisions.md) — why each technology.
- [development-roadmap.md](development-roadmap.md) — milestones M0–M6 and dependencies.
- [current-state.md](current-state.md) — implemented, not implemented, blockers.
- [decisions/](decisions/README.md) — decision records.
- [implementation/](implementation/README.md) — module notes (empty).
- [known-issues/](known-issues/README.md) — issues and open questions.
- [session-history/](session-history/README.md) — concise session records.

## Critical constraints

- Must not look like a modified Blender.
- Not a script-generating chatbot; Blender Python is one tool.
- Autonomous execution plus manual takeover, pause, resume, interrupt.
- No commits or pushes without an explicit user request.
- Do not claim tests ran unless they did.

## Context recovery procedure

1. Read `CLAUDE.md` in `.claude/`, then this file.
2. Read the linked files relevant to the task.
3. Check `git status` and `git log` in the repository.
4. Compare `current-state.md` with the actual files; trust the source code where they differ.
5. Continue from the next task in `current-state.md`.
