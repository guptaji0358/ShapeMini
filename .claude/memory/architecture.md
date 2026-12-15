# Architecture

Status: **target architecture (planned)** for the application shell. No application components exist in the repository yet. Boundaries below are proposed and must be confirmed by an accepted decision before implementation. The Blender reuse analysis (second half of this file) is an investigation, not a decision; the governing decision is [D001](decisions/D001-blender-external-backend.md).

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
- Blender runs as an external backend process; the app does not fork it (see [D001](decisions/D001-blender-external-backend.md)).
- Filesystem and asset management, task orchestration, and session recording are cross-cutting and belong to the native core or orchestration layer. Placement is **to be decided**.

## Open architectural questions

- Exact IPC protocol between C++ core and Python runtime.
- Where session recording and video encoding live.
- Viewport rendering backend.

See also: [technology-decisions.md](technology-decisions.md), [development-roadmap.md](development-roadmap.md).

---

# Blender source investigation (local tree)

Investigated 2026-12-15 on `D:\blender\`. Read-only: nothing in that tree was modified, checked out, reset, or cleaned.

## Facts about the local tree (verified)

- Repository: `origin` = `https://github.com/blender/blender.git`.
- Branch: `main`. HEAD `6345991e227de4de46e210c8d094343d2b1e0456`, committed 2026-12-15 16:45:34 +0100 ("Fix: GPU: Broken parsing of shared shader files").
- Version: `source/blender/blenkernel/BKE_blender_version.h` → `BLENDER_VERSION 504`, cycle `alpha` (i.e. 5.4 development line).
- **Git status is abnormal:** `git status` reports ~21,190 entries staged as deleted (`D ` in the index column) and the whole source tree as untracked (`??`). The working-tree files are present on disk, so the **index is out of sync with HEAD**. Do not `git add`, `git commit`, or `git reset` in `D:\blender` until the user explains this state. Treat the on-disk files as the source of truth for reading; use `git show HEAD:<path>` if a committed version is needed.
- License: GPL v3-or-later for Blender as a whole (`COPYING`, `doc/license/GPL-license.txt`); individual files and bundled libraries carry compatible licenses (Apache-2.0, BSD, MIT, Zlib, MPL-2.0, LGPL-2.1, Boost, BL). Per-library licensing is listed under `extern/` and `intern/` (`README.blender` convention).

## Relevant subsystems (paths verified to exist)

| Need | Where in the tree | Notes |
|---|---|---|
| Mesh / geometry processing | `source/blender/blenkernel` (BKE_*), `source/blender/bmesh`, `source/blender/geometry`, `source/blender/modifiers` | `blenkernel` has ~247 entries; geometry kernels are mostly C/C++ with DNA data structures. |
| Scene and object management | `source/blender/blenkernel`, `source/blender/blenloader`, `source/blender/makesdna` | DNA defines the on-disk .blend structures; loader drives file I/O. |
| Materials and shader systems | `source/blender/nodes`, `source/blender/blenkernel`, `source/blender/gpu` (shader compile/pass), `source/blender/draw` | Node trees are shared by shading, compositing and geometry nodes. |
| Rendering | `intern/cycles` (path tracer, CPU/GPU), `source/blender/render`, `source/blender/compositor` | Cycles is the physically based engine; EEVEE lives under `source/blender/draw`. |
| Asset import / export | `source/blender/io/` (alembic, usd, fbx, obj `wavefront_obj`, ply, stl, gltf via `extern/tinygltf`, spz, otio, grease_pencil, csv) | Each format is a self-contained folder; importers/exporters are the most separable parts. |
| Dependency graph / evaluation | `source/blender/depsgraph`, `source/blender/animrig` | Depsgraph evaluates objects/modifiers; heavily coupled to Blender's data model. |
| Viewport rendering | `source/blender/draw`, `source/blender/gpu`, `intern/ghost` (windowing), `source/blender/editors` | Blender's viewport is tied to its editors and window manager; not a reusable widget. |
| GPU abstraction | `source/blender/gpu` (`GPU_*.hh` public API), backends selected by CMake | Usable only if we link Blender's core; it is not a standalone library. |
| Python integration | `source/blender/python` (bpy, mathutils, gpu bindings), `source/blender/makesrna` (RNA generation), `scripts/modules` (`bpy` helpers) | `WITH_PYTHON_MODULE` (CMake, default OFF) builds `bpy` as an importable module without UI. |

Build options relevant to us (from `CMakeLists.txt`): `WITH_PYTHON_MODULE` (headless bpy module), `WITH_HEADLESS` (no graphics, default OFF), `WITH_CYCLES` (default ON), `WITH_USD`, `WITH_MATERIALX`, `WITH_OPENVDB`, `WITH_OPENSUBDIV`, `WITH_GHOST_SDL` (advanced).

## Integration options evaluated

1. **Separate background process (recommended, matches D001).** Run Blender (GUI or `WITH_PYTHON_MODULE`/background mode) as a child process; drive it through Python (`bpy`) over a local socket. Pros: no GPL linking question for our own code, no Blender fork, Blender upgrades stay easy, clear crash isolation. Cons: serialisation cost for large meshes; viewport must be our own renderer fed with exported geometry.
2. **Link selected Blender C/C++ components into our process.** Technically possible for `blenlib`/`blenkernel` slices, but these depend on DNA, RNA, the depsgraph and the GPU/GHOST layers, so "selected components" in practice means most of Blender. Pulls in GPL obligations for the whole linked binary. Not recommended now.
3. **Maintain a customised Blender fork.** Only justified if a required hook cannot be done through Python or the process boundary. No such need is identified yet. Stays rejected until a documented gap exists (D001).

Preferred direction: option 1, with `bpy` as the engine API and export formats (glTF/USD/OBJ via `io/`) as the geometry interchange for our own viewport.

## Licensing

- Using Blender as a separate program and communicating with it via Python/IPC does not, by itself, make our application a derivative work; this must be confirmed by legal review before distribution.
- Any **modified Blender component** distributed (including a fork or patched `bpy` build) must be released under GPL-compatible terms with source. Bundled third-party libraries keep their own licenses; check `extern/` and `intern/` READMEs before shipping any of them.
- Blender's own `bpy` module build is GPL; shipping it alongside a proprietary app requires a licensing decision.

## Copy / worktree strategy (not executed)

- Do **not** copy the whole Blender repo into this project.
- If a customised Blender build is ever needed, use `git worktree add <path> -b <branch> <commit>` from `D:\blender` (or a fresh clone of the upstream URL) so the existing tree and its branch remain untouched. Resolve the broken index state first.
- Keep patches small, as a series of commits, and record the base commit hash in the decision record that approves the fork.

## Open items

- Resolve the `D:\blender` index state (staged deletions, untracked tree) before any Git operation there. Owner: user.
- Confirm the Blender version to target (5.4 alpha on `main` vs. a stable release) before pinning.
- Decide headless `bpy` vs. GUI-process Blender for the agent loop (affects screenshot-based verification in [current-state.md](current-state.md)).
- Legal review of the process-boundary licensing position.
