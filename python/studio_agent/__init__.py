"""AI 3D Studio agent runtime (Python).

Runs as a child process of the native app and speaks the JSON-lines protocol
described in docs/ipc-protocol.md. Milestone M2: stub responses only; the
OBSERVE -> REASON -> PLAN -> ACT -> VERIFY -> ITERATE loop is not implemented yet.
"""

__version__ = "0.1.0"
