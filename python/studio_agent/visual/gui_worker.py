"""Runs inside a windowed Blender started with --enable-event-simulate (see session.py).

Mouse and keyboard input is injected with Window.event_simulate, into this Blender window only.
The operating system cursor and keyboard are never used. Commands arrive as cmd-N.json files in
the exchange folder and are answered with res-N.json.
"""
import json
import os
import sys
import time
import traceback

import bpy
from bpy_extras.view3d_utils import location_3d_to_region_2d

EXCHANGE = sys.argv[sys.argv.index("--") + 1]
POLL = 0.05
GAP = 0.06  # time given to Blender's event loop between two injected events
BUTTONS = {"left": "LEFTMOUSE", "middle": "MIDDLEMOUSE", "right": "RIGHTMOUSE"}
MODS = {"shift": "LEFT_SHIFT", "ctrl": "LEFT_CTRL", "alt": "LEFT_ALT"}
mouse = [0, 0]  # window coordinates, origin bottom-left, as Blender counts them


def window():
    return bpy.context.window_manager.windows[0]


def send(type_, value, mods=(), unicode_=None):
    kwargs = {"type": type_, "value": value, "x": mouse[0], "y": mouse[1]}
    for mod in mods:
        kwargs[mod] = True
    if unicode_:
        kwargs["unicode"] = unicode_
    window().event_simulate(**kwargs)


def move_to(x, y):
    mouse[0], mouse[1] = int(x), window().height - 1 - int(y)  # screenshots count from the top
    send("MOUSEMOVE", "NOTHING")


def perform(action):
    """Generator: injects one action, yielding between events so Blender can process them."""
    kind = action["type"]
    mods = tuple(action.get("mods") or ())
    if kind == "move":
        move_to(action["x"], action["y"])
    elif kind in ("click", "drag"):
        button = BUTTONS[action.get("button", "left")]
        move_to(action["x"], action["y"])
        yield GAP
        send(button, "PRESS", mods)
        yield GAP
        if kind == "drag":
            for i in range(1, 13):
                move_to(action["x"] + (action["to_x"] - action["x"]) * i / 12,
                        action["y"] + (action["to_y"] - action["y"]) * i / 12)
                yield GAP
        send(button, "RELEASE", mods)
    elif kind == "key":
        for mod in mods:
            send(MODS[mod], "PRESS")
        yield GAP
        send(action["key"], "PRESS", mods)
        yield GAP
        send(action["key"], "RELEASE", mods)
        for mod in reversed(mods):
            send(MODS[mod], "RELEASE")
    elif kind == "text":
        for char in action["text"]:
            key = "SPACE" if char == " " else "A"
            send(key, "PRESS", unicode_=char)
            yield GAP
            send(key, "RELEASE")
            yield GAP
    elif kind == "wait":
        yield min(float(action.get("seconds", 0.5)), 10.0)
    else:
        raise ValueError(f"unknown action type: {kind!r}")
    yield 0.4


def view3d():
    area = max((a for a in window().screen.areas if a.type == "VIEW_3D"),
               key=lambda a: a.width * a.height)
    return area, next(r for r in area.regions if r.type == "WINDOW")


def state():
    win = window()
    area, region = view3d()
    space = area.spaces.active
    rv3d = space.region_3d
    top = win.height - (region.y + region.height)
    objects = []
    for obj in bpy.context.view_layer.objects:
        if not obj.visible_get():
            continue
        entry = {"name": obj.name, "type": obj.type, "selected": obj.select_get(), "screen": None, "box": None}
        matrix = obj.matrix_world
        points = []
        for corner in obj.bound_box:
            p = location_3d_to_region_2d(region, rv3d, matrix @ type(matrix.translation)(corner))
            if p is not None:
                points.append((region.x + p.x, win.height - 1 - (region.y + p.y)))
        centre = sum((type(matrix.translation)(c) for c in obj.bound_box), type(matrix.translation)()) / 8
        p = location_3d_to_region_2d(region, rv3d, matrix @ centre)
        if p is not None:
            entry["screen"] = [int(region.x + p.x), int(win.height - 1 - (region.y + p.y))]
        if points:
            entry["box"] = [int(min(q[0] for q in points)), int(min(q[1] for q in points)),
                            int(max(q[0] for q in points)), int(max(q[1] for q in points))]
        objects.append(entry)
    active = bpy.context.view_layer.objects.active
    return {"size": [win.width, win.height], "viewport": [region.x, top, region.width, region.height],
            "shading": space.shading.type, "perspective": rv3d.view_perspective,
            "view_rotation": [round(v, 4) for v in rv3d.view_rotation],
            "active": active.name if active else None, "objects": objects}


def handle(cmd):
    """Generator: runs one command and returns (through StopIteration) the response dict."""
    kind = cmd["cmd"]
    if kind == "act":
        for action in cmd["actions"]:
            yield from perform(action)
        return {}
    if kind == "observe":
        yield 0.3
        with bpy.context.temp_override(window=window()):
            bpy.ops.screen.screenshot(filepath=cmd["screenshot"])
        return {"state": state()}
    if kind == "quit":
        return {"quit": True}
    raise ValueError(f"unknown command: {kind!r}")


def respond(number, payload):
    path = os.path.join(EXCHANGE, f"res-{number}.json")
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(payload, f)
    for _ in range(40):  # Windows (or a virus scanner) can hold a just-written file for a moment
        try:
            os.replace(path + ".tmp", path)
            return
        except PermissionError:
            time.sleep(0.05)
    os.replace(path + ".tmp", path)


def serve():
    yield 1.5  # let the first frames draw
    respond(0, {"ok": True, "version": bpy.app.version_string})
    number = 1
    while True:
        path = os.path.join(EXCHANGE, f"cmd-{number}.json")
        if not os.path.exists(path):
            if not os.path.isdir(EXCHANGE):
                os._exit(0)  # the agent is gone
            yield POLL
            continue
        try:
            with open(path, encoding="utf-8") as f:
                cmd = json.load(f)
        except PermissionError:
            yield POLL
            continue
        try:
            result = yield from handle(cmd)
        except Exception:
            respond(number, {"ok": False, "error": traceback.format_exc(limit=4)})
        else:
            respond(number, {"ok": True, **result})
            if result.get("quit"):
                os._exit(0)  # no save prompt: the file is a throwaway copy
        number += 1


bpy.context.preferences.view.show_splash = False
loop = serve()


def tick():
    return next(loop)


bpy.app.timers.register(tick, first_interval=0.5, persistent=True)
