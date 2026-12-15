# D003 — Python for agent runtime and Blender integration

- Status: accepted (stated in the product specification)
- Decision: AI orchestration, Blender integration, and generation workflows are implemented in Python.
- Context: The agent must use AI model APIs (cloud and local) and the Blender Python API.
- Alternatives considered: implementing the runtime in C++ or Rust.
- Reason for selection: The strongest ecosystem for AI models and Blender scripting. Performance-critical parts can move to Rust later.
- Consequences: Requires a process boundary with the C++ core. The IPC mechanism is still open (see [architecture.md](../architecture.md)).
