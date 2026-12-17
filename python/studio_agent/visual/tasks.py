"""GUI-only tasks the agent can do without a vision model.

Each task acts through mouse or keyboard events and is verified from two screenshots, taken
before and after the input, plus the state Blender reports.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

from .pixels import changed_fraction, orange_pixels, read_png
from .session import Observation

MIN_CHANGED = 0.01  # share of viewport pixels that must differ for a display change to count
MIN_OUTLINE = 30    # new selection-orange pixels that must appear around a clicked object
VIEWS = {
    "top": ("NUMPAD_7", (1.0, 0.0, 0.0, 0.0)),
    "front": ("NUMPAD_1", (0.7071, 0.7071, 0.0, 0.0)),
    "right": ("NUMPAD_3", (0.5, 0.5, 0.5, 0.5)),
}


class TaskError(RuntimeError):
    pass


@dataclass
class Verdict:
    ok: bool
    evidence: str
    before: Observation
    after: Observation


def _key(key: str, *mods: str) -> Dict[str, Any]:
    return {"type": "key", "key": key, "mods": list(mods)}


def _viewport_box(state: Dict[str, Any]) -> List[int]:
    x, y, w, h = state["viewport"]
    return [x, y, x + w, y + h]


def _prepare(gui, clear_selection: bool) -> Observation:
    """Put the pointer over the 3D viewport and frame the scene, so shortcuts go to the viewport."""
    state = gui.observe().state
    x, y, w, h = state["viewport"]
    actions = [{"type": "move", "x": x + w // 2, "y": y + h // 2}, _key("HOME")]
    if clear_selection:
        actions.append(_key("A", "alt"))
    actions.append({"type": "wait", "seconds": 0.8})
    gui.act(actions)
    return gui.observe()


def wireframe(gui, _arg: str) -> Verdict:
    before = _prepare(gui, clear_selection=True)
    if before.state["shading"] == "WIREFRAME":
        raise TaskError("The viewport is already in wireframe.")
    gui.act([_key("Z", "shift"), {"type": "wait", "seconds": 0.8}])
    after = gui.observe()
    changed = changed_fraction(read_png(before.screenshot), read_png(after.screenshot), _viewport_box(after.state))
    ok = after.state["shading"] == "WIREFRAME" and changed >= MIN_CHANGED
    return Verdict(ok, f"{changed:.1%} of the viewport pixels changed between the screenshots; "
                       f"Blender reports {after.state['shading']} shading", before, after)


def view(gui, which: str) -> Verdict:
    key, expected = VIEWS[which]
    before = _prepare(gui, clear_selection=True)
    gui.act([_key(key), {"type": "wait", "seconds": 1.2}])
    after = gui.observe()
    rotation = after.state["view_rotation"]
    aligned = abs(sum(a * b for a, b in zip(rotation, expected))) > 0.999
    changed = changed_fraction(read_png(before.screenshot), read_png(after.screenshot), _viewport_box(after.state))
    ok = aligned and changed >= MIN_CHANGED
    return Verdict(ok, f"{changed:.1%} of the viewport pixels changed between the screenshots; "
                       f"Blender reports the camera {'is' if aligned else 'is not'} aligned to the {which} view",
                   before, after)


def select(gui, name: str) -> Verdict:
    before = _prepare(gui, clear_selection=True)
    matches = [o for o in before.state["objects"] if o["name"].lower() == name.lower()]
    if not matches:
        names = ", ".join(o["name"] for o in before.state["objects"]) or "none"
        raise TaskError(f"There is no visible object called {name}. Visible objects: {names}.")
    target = matches[0]
    vx0, vy0, vx1, vy1 = _viewport_box(before.state)
    point = target["screen"]
    if not point or not (vx0 <= point[0] < vx1 and vy0 <= point[1] < vy1):
        raise TaskError(f"{target['name']} is not inside the visible part of the viewport.")
    gui.act([{"type": "click", "x": point[0], "y": point[1]}, {"type": "wait", "seconds": 0.8}])
    after = gui.observe()
    bx0, by0, bx1, by1 = target["box"] or [point[0] - 40, point[1] - 40, point[0] + 40, point[1] + 40]
    box = [max(vx0, bx0 - 12), max(vy0, by0 - 12), min(vx1, bx1 + 12), min(vy1, by1 + 12)]
    was, now = orange_pixels(read_png(before.screenshot), box), orange_pixels(read_png(after.screenshot), box)
    ok = after.state["active"] == target["name"] and now - was >= MIN_OUTLINE
    return Verdict(ok, f"selection-outline pixels around {target['name']} went from {was} to {now} after clicking "
                       f"at {point[0]},{point[1]}; Blender reports the active object is {after.state['active']}",
                   before, after)


@dataclass
class Match:
    label: str
    run: Callable[[], Callable]
    arg: str


def match(request: str) -> Optional[Match]:
    """The built-in task a request asks for, or None."""
    t = " ".join(request.split()).strip(" .!")
    low = t.lower()
    if re.search(r"\b(wireframe|wire frame)\b", low):
        return Match("switch the viewport to wireframe", lambda: wireframe, "")
    for which in VIEWS:
        if re.search(rf"\b{which}\b(\s+\w+)?\s+view\b|\bfrom the {which}\b", low):
            return Match(f"show the {which} view", lambda: view, which)
    found = re.search(r"""\b(?:select|click(?:\s+on)?)\s+(?:the\s+)?(?:object\s+)?["']?([\w .\-]+?)["']?$""", t, re.I)
    if found:
        name = found.group(1).strip()
        return Match(f"select {name} by clicking it", lambda: select, name)
    return None
