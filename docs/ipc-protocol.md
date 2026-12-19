# Native ⇄ Python agent protocol (v0.2)

Transport: the native app starts `python -I -m studio_agent` with working directory `python/`
and talks over the child's stdin/stdout. One UTF-8 JSON object per line.

Both directions are UTF-8 (no BOM) whatever the Windows locale or code page. The agent sets this itself, because `-I`
ignores `PYTHONUTF8` and `PYTHONIOENCODING`. A malformed byte sequence from the client is read as U+FFFD; if the line
is then not valid JSON it gets an `error`, and the agent carries on with the next line.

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

## Task control: pause, resume, interrupt, manual takeover

Native → Python: `{"type":"control","id":"<n>","action":"<action>"}`. Control messages are handled
while a `chat` request is running; `chat` requests themselves run one at a time, in order.

| action | effect |
|---|---|
| `status` | subscribes to state messages and returns the current state |
| `pause` | the running task stops at its next progress phase or subprocess start; a step already running finishes first |
| `resume` | the paused task continues |
| `interrupt` | kills the task's subprocesses, restores `scene.blend` and `scene.json` to their state before the task, and drops queued requests (each still gets a `reply`) |
| `takeover` | interrupts any task, opens the working scene in Blender's window, and refuses `chat` requests until `handback`; answered with a `reply` carrying the message's `id` |
| `handback` | once that Blender window is closed, re-reads the scene; answered with a `reply` (with `scene_json`) carrying the message's `id` |

Python → native: `{"type":"control","state":"idle|running|pausing|paused|interrupting|manual"}`, sent on
every state change, but only after the client has sent a control message.

## Python interpreter selection

The native app chooses the interpreter that runs the agent:

1. `AI3D_PYTHON`, if set and not empty (for example `C:/Python313/python.exe` or a virtualenv `python.exe`).
2. Otherwise `python`, resolved through `PATH`.

The value is read once at startup in `src/app/main.cpp` and passed to QML as `pythonInterpreter`.
