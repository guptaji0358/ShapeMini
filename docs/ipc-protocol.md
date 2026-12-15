# Native ⇄ Python agent protocol (v0.2)

Transport: the native app starts `python -I -m studio_agent` with working directory `python/`
and talks over the child's stdin/stdout. One UTF-8 JSON object per line.

## Native → Python

| type | fields | meaning |
|---|---|---|
| `chat` | `id`, `text` | user message to the agent |

Chat examples: `make a red table`, `make 3 blue cylinders`, `delete the table legs` (asks first),
`yes` / `no` (answer a pending confirmation), `clear the scene` (asks first), `export glb`,
`export obj`, `save`.

## Python → native

| type | fields | meaning |
|---|---|---|
| `status` | `text` | runtime state (sent on startup: `runtime 0.2.0 ready`) |
| `progress` | `id`, `phase`, `text` | agent loop phase for a `chat` request: `OBSERVE`, `REASON`, `PLAN`, `ACT`, `VERIFY`, `ITERATE` (emitted in order, before the reply) |
| `reply` | `id`, `text`, optional `artifacts` | answer to a `chat` request with the same `id` |
| `error` | `message`, optional `id` | malformed input or unknown type |

`artifacts` (optional object, present when files were produced):
- `render`: absolute path of a PNG preview of the scene (the native viewport shows it).
- `exports`: object of format to absolute path, e.g. `{"glb": ".../exports/model.glb"}`.
- `scene`: absolute path of the working `.blend` scene file.

Paths are absolute Windows paths; the native side converts `render` to a `file://` URL.

Unknown request types get an `error`, never silence.

Implementation: `src/core/AgentBridge.*` (native), `python/studio_agent/protocol.py` and
`__main__.py` (Python). Version this contract before adding types that break old clients.

## Python interpreter selection

The native app chooses the interpreter that runs the agent:

1. `AI3D_PYTHON`, if set and not empty (for example `C:/Python313/python.exe` or a virtualenv `python.exe`).
2. Otherwise `python`, resolved through `PATH`.

The value is read once at startup in `src/app/main.cpp` and passed to QML as `pythonInterpreter`.
