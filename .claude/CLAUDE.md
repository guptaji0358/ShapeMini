# AI 3D Studio — Project Instructions

An AI-native 3D modelling desktop application with its own native UI (not a modified Blender). Blender is the underlying 3D engine. Initial focus: Chat Mode.

## Project memory (read first)

- Memory index: [.claude/memory/MEMORY.md](memory/MEMORY.md)
- Start every new conversation by reading `MEMORY.md`, then only the detailed memory files it links to that are relevant to the task.
- Before relying on memory for implementation details, inspect the relevant source code. Current repository state overrides stale memory.
- After a meaningful change (structure, interfaces, architecture, dependencies, build/test workflow, decisions, known issues), update the affected memory files and `MEMORY.md` if navigation changed.
- Every Markdown file in `.claude/memory/` must stay at or under 200 lines. Split by topic when a file grows.
- Do not record unverified assumptions as facts. Do not duplicate information across memory files.

## Conventions

- Keep product requirements, architecture, and decisions in `.claude/memory/`, not here.
- Assign each language to the component it fits (see `technology-decisions.md`); do not force one language everywhere.
- Do not fork Blender without an accepted decision; evaluate the external backend approach first.
- Do not commit or push unless the user explicitly asks.

## Testing

- Do not claim tests passed unless they were actually run; record real results in `current-state.md`.
- Each implemented component must have tests appropriate to its language before it is marked complete.
