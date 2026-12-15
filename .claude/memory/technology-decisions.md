# Technology Decisions

Summary of the stack and the reasons for each part, as given in the product specification. Formal decision records live in [decisions/](decisions/).

| Technology | Responsibility | Rationale (from spec) |
|---|---|---|
| C++ | Native desktop application and core systems | Performance and native control of the application core |
| Qt + QML | Complete application UI | Native-quality UI with a declarative layer; keeps the app's own identity |
| Python | AI orchestration, Blender integration, generation workflows | Strongest ecosystem for AI models and the Blender Python API |
| Rust | Performance-critical infrastructure and concurrent processing | Safe, fast concurrency for heavy processing |
| C | Specialised native integrations | Direct binding to low-level libraries and interfaces |
| Blender | Underlying 3D engine | Mature modelling, rendering, and export; avoids building an engine |

## Principles

- Do not force every language into every component. Assign by technical requirement.
- Use Blender as an external backend first; forking is not assumed (see decisions).
- Provider-independent agent runtime: cloud and local models both supported.

## Status

Stack is accepted as a direction. Individual components have not been implemented, and their exact tooling (build system, package managers, Rust/C++ bridge) is not yet decided.
