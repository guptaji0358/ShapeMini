# Native ⇄ Python agent protocol (v0)

Transport: the native app starts `python -I -m studio_agent` with working directory `python/`
and talks over the child's stdin/stdout. One UTF-8 JSON object per line.

## Native → Python

| type | fields | meaning |
|---|---|---|
| `chat` | `id`, `text` | user message to the agent |

## Python → native

| type | fields | meaning |
|---|---|---|
| `status` | `text` | runtime state (sent on startup: `runtime 0.1.0 ready`) |
| `reply` | `id`, `text` | answer to a `chat` request with the same `id` |
| `error` | `message`, optional `id` | malformed input or unknown type |

Unknown request types get an `error`, never silence.

Implementation: `src/core/AgentBridge.*` (native), `python/studio_agent/protocol.py` and
`__main__.py` (Python). Version this contract before adding types that break old clients.
