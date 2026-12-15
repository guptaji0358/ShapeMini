"""AI 3D Studio agent runtime (Python).

Runs as a child process of the native app and speaks the JSON-lines protocol
described in docs/ipc-protocol.md. Chat requests run the OBSERVE -> REASON -> PLAN ->
ACT -> VERIFY -> ITERATE loop (agent.py) against headless Blender (blender_runner.py).
"""

__version__ = "0.2.0"
