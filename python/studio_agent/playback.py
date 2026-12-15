"""Playback of a recorded session: python -I -m studio_agent.playback <session-dir> [--step N]

Lists every recorded step with its request, phases, reply and artifact files. With --step N
it prints that step in full. The app loads a step's scene.json into the live 3D view.
"""

from __future__ import annotations

import sys
from pathlib import Path

from .recorder import load_steps


def describe(steps, only: int | None = None) -> str:
    lines = []
    for step in steps:
        if only is not None and step["step"] != only:
            continue
        lines.append(f"[{step['step']:03d}] {step['time']}  request: {step['request']}")
        for ph in step.get("phases", []):
            lines.append(f"      {ph.get('phase', '')}: {ph.get('text', '')}")
        lines.append(f"      reply: {step.get('reply', '')}")
        for key, value in step.get("artifacts", {}).items():
            lines.append(f"      artifact {key}: {value}")
    return "\n".join(lines)


def main(argv) -> int:
    if not argv:
        print("usage: python -I -m studio_agent.playback <session-dir> [--step N]", file=sys.stderr)
        return 2
    session_dir = Path(argv[0])
    only = int(argv[argv.index("--step") + 1]) if "--step" in argv else None
    steps = load_steps(session_dir)
    if not steps:
        print(f"no recorded steps in {session_dir}", file=sys.stderr)
        return 1
    print(describe(steps, only))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
