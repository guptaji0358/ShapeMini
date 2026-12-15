# Skill Linker (project registry)

This file is the registry of project-level skills for AI 3D Studio. It only links to skills and summarizes when to use them. The original `SKILL.md` files are the authoritative sources; do not copy their instructions here.

## How to use this registry

- Before choosing skills for a task, read this file and match the task against the "When to activate" column.
- Open the linked `SKILL.md` only when that skill is relevant, then follow it.
- All paths are relative to the project root (`D:\Apps\MyApps\Pendiing\projects\desktop-app\3D-App`).

## Discovery and registration

- Project skills live in `.claude/Skills/<skill-name>/SKILL.md`.
- To find skills, list `.claude/Skills/*/SKILL.md`. Each folder is one skill; its `name:` and `description:` frontmatter are the source for the entry below.
- A new skill is integrated by adding one entry to the table, with its relative `SKILL.md` path, purpose, and activation conditions. Nothing else needs to change.
- Keep entries sorted by skill name. If a skill folder has no `SKILL.md`, it is not a skill and is not registered.

## Registered skills

| Skill name | Path to SKILL.md | Purpose and description | When Claude should activate it |
|---|---|---|---|
| `project-memory` | [.claude/Skills/project-memory/SKILL.md](Skills/project-memory/SKILL.md) | Initialize, audit, and incrementally maintain project memory for any codebase. | Onboarding to the repository, refreshing stale memory in `.claude/memory/`, or updating memory after an implementation change. |
| `sub-agent-creator` | [.claude/Skills/sub-agent-creator/SKILL.md](Skills/sub-agent-creator/SKILL.md) | Turn a goal into a small team of sub-agents, one clear task each, and orchestrate plan, brief, run, verify, and report on local project files. | The user asks to create, spawn, or coordinate sub-agents or a multi-agent team. Do not spawn agents unless the user asks. |

## Verification status

- Registered: 2 of 2 discovered skills.
- Every path in the table above was checked to exist.
