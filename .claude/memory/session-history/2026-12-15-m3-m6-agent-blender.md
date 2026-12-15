# Session: M3–M6 agent, Blender control, preview viewport (2026-12-15)

- Built: Python agent loop (agent.py, planner.py, blender_runner.py, blender_worker.py), protocol v0.2 (progress, artifacts),
  C++ AgentProtocol parser, viewport preview, save/export buttons.
- Fixed: Theme singleton registration order in src/CMakeLists.txt; agent path lookup in AgentBridge.cpp.
- Verified: ctest 2/2, Python unittest 25/25 including real Blender, app run with chat, viewport render and GLB export.
- Not used: Blender MCP tools (MCP server not reachable this session).
- Not committed (no request).
- Model: all steps ran on Haiku 5.5 in one session; no sub-agents were started.
- Details and open items: [current-state.md](../current-state.md).
