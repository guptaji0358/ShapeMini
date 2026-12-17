"""Runs inside Blender: builds every candidate plan and reports which ones are physically right.

blender -b --factory-startup -noaudio --python verify_in_blender.py -- candidates.json result.json [render_dir]

Uses the app's own add_primitive from blender_worker.py, so a plan is checked against the code that
will execute it. Writes {"<id>": null} for a good plan and {"<id>": "<reason>"} for a rejected one.
With render_dir, also saves one PNG per category (first good plan of each) for a human look.
"""

import json
import os
import sys
from pathlib import Path

import bpy
from mathutils import Vector

WORKER = Path(__file__).resolve().parents[1] / "studio_agent" / "blender_worker.py"
worker = {"__name__": "ai3d_worker", "__file__": str(WORKER)}
source = WORKER.read_text(encoding="utf-8").rstrip()
assert source.endswith("main()"), "blender_worker.py no longer ends with main()"
exec(compile(source[: -len("main()")], str(WORKER), "exec"), worker)

TOUCH = 0.03   # metres two boxes may be apart and still count as attached
SINK = 0.02    # metres a part may go below the ground


def bounds(obj):
    corners = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    return [min(c[i] for c in corners) for i in range(3)], [max(c[i] for c in corners) for i in range(3)]


def near(a, b, gap):
    return all(a[0][i] <= b[1][i] + gap and b[0][i] <= a[1][i] + gap for i in range(3))


def connected(boxes):
    seen, todo = {0}, [0]
    while todo:
        i = todo.pop()
        for j in range(len(boxes)):
            if j not in seen and near(boxes[i], boxes[j], TOUCH):
                seen.add(j)
                todo.append(j)
    return len(seen) == len(boxes)


def check(case):
    existing = []
    for o in case["scene"]:
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=o["location"])
        obj = bpy.context.active_object
        obj.name, obj.scale = o["name"], o["dimensions"]
        existing.append(obj)
    made = []
    for op in case["ops"]:
        name = worker["add_primitive"](op)
        if name != op["name"]:
            return "name changed to %s" % name, made
        made.append(bpy.data.objects[name])
    bpy.context.view_layer.update()
    boxes = [bounds(o) for o in made]
    if min(b[0][2] for b in boxes) < -SINK:
        return "below the ground", made
    if case["on"]:
        base = bounds(bpy.data.objects[case["on"]])
        if abs(boxes[0][0][2] - base[1][2]) > TOUCH or not near(boxes[0], base, TOUCH):
            return "not resting on the named object", made
        return None, made
    if not connected(boxes):
        return "a part is floating", made
    if any(near(b, bounds(e), 0) for b in boxes for e in existing):
        return "overlaps an existing object", made
    return None, made


def clear():
    for coll in (bpy.data.objects, bpy.data.meshes, bpy.data.materials):
        bpy.data.batch_remove(list(coll))


def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    cases = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    render_dir = argv[2] if len(argv) > 2 else None
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.edit.use_global_undo = False
    out, rendered = {}, set()
    for n, case in enumerate(cases):
        clear()
        try:
            problem, _ = check(case)
        except Exception as exc:
            problem = "%s: %s" % (type(exc).__name__, exc)
        out[case["id"]] = problem
        if render_dir and problem is None and case["category"] not in rendered and not case["scene"]:
            rendered.add(case["category"])
            worker["render_preview"](os.path.join(render_dir, case["category"] + ".png"))
        if (n + 1) % 500 == 0:
            print("checked %d / %d" % (n + 1, len(cases)), flush=True)
    Path(argv[1]).write_text(json.dumps(out), encoding="utf-8")


main()
