# D001 — Use Blender as an external backend, not a fork

- Status: proposed (evaluation scheduled in M1)
- Decision: Run Blender as an external process controlled through its Python API, its MCP/add-on connection, and screenshot capture. Do not fork Blender.
- Context: The product must not look like Blender, but needs a mature 3D engine. The specification asks to evaluate the external approach first.
- Alternatives considered: (a) fork Blender and modify its UI; (b) build a custom modelling engine; (c) external backend (this option).
- Reason for selection: Keeps the app's own UI and identity, avoids maintaining a fork, and reuses the engine's Python API and rendering.
- Consequences: Depends on Blender being installed and reachable. Requires IPC and screenshot capture. Risks: limited control of Blender's internal UI state; must be verified in M1.
