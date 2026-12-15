# Architecture

Status: **target architecture (planned)**. No components exist in the repository yet. Boundaries below are proposed and must be confirmed by an accepted decision before implementation.

## Components (proposed)

| Component | Responsibility | Language |
|---|---|---|
| Native desktop app shell | Application lifecycle, windowing, process hosting | C++ |
| UI | Complete application interface, chat panel, timeline, viewport host | Qt + QML |
| Custom 3D viewport | Renders the live model independent of Blender's UI | C++ (Qt/graphics backend) — to confirm |
| Agent runtime | OBSERVE→REASON→PLAN→ACT→VERIFY→ITERATE loop, provider-independent model access | Python |
| Blender integration | Drives the external Blender backend (Python API, screenshots, GUI interaction) | Python |
| Generation workflows | Image-to-3D model calls, hybrid pipelines | Python |
| Performance / concurrency infrastructure | Heavy parallel processing, high-throughput helpers | Rust |
| Specialised native integrations | Low-level OS or library bindings where required | C |
| 3D engine | Modelling, rendering, export | Blender (external process) |

## Boundaries and communication

- The UI (QML) talks to native C++ core systems.
- The C++ core and the Python agent/orchestration layer communicate across a process boundary. The mechanism (IPC, sockets, or pipes) is **not yet decided**.
- Blender runs as an external backend process; the app does not fork it (see [decisions/](decisions/)).
- Filesystem and asset management, task orchestration, and session recording are cross-cutting and belong to the native core or orchestration layer. Placement is **to be decided**.

## Open architectural questions

- Exact IPC protocol between C++ core and Python runtime.
- Where session recording and video encoding live.
- Viewport rendering backend.

See also: [technology-decisions.md](technology-decisions.md), [development-roadmap.md](development-roadmap.md).
