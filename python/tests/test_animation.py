"""Animation: request parsing, agent flow with a stub runner, and end to end against headless Blender."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from studio_agent import animation  # noqa: E402
from studio_agent.agent import Agent  # noqa: E402
from studio_agent.blender_runner import BlenderError, BlenderRunner, find_blender  # noqa: E402


class ParseTests(unittest.TestCase):
    def test_motions(self):
        for text, motion in [("animate it", "sway"), ("Animate the character walking", "walk"),
                             ("make it wave", "wave"), ("please animate a nod", "nod"),
                             ("animate it jumping", "jump"), ("can you animate the model spinning", "spin"),
                             ("add a waving animation", "wave")]:
            with self.subTest(text=text):
                self.assertEqual(animation.parse(text).motion, motion)

    def test_remove(self):
        for text in ("remove the animation", "delete the animation", "stop animating"):
            self.assertEqual(animation.parse(text).motion, "none", text)

    def test_duration_and_exports(self):
        request = animation.parse("animate it walking for 3.5 seconds and export glb and fbx")
        self.assertEqual(request.seconds, 3.5)
        self.assertEqual(request.exports, ["glb", "fbx"])
        self.assertEqual(animation.parse("animate it and export it").exports, ["glb"])
        self.assertEqual(animation.parse("animate it").exports, [])

    def test_other_requests_are_left_alone(self):
        for text in ("make a red cube", "export glb", "export the animation as fbx", "delete the table legs",
                     "make a table", "generate a model of a waving robot", "reduce the polygons by 90%",
                     "rig the model", "make it red"):
            self.assertIsNone(animation.parse(text), text)


class StubRunner:
    def __init__(self, workspace, objects, error=None):
        self.workspace = Path(workspace)
        self.scene_path = self.workspace / "scene.blend"
        self.objects, self.error, self.calls = objects, error, []

    def available(self):
        return True

    def observe(self):
        return self.objects

    def run(self, ops, render=None, exports=None):
        self.calls.append((ops, exports))
        if self.error:
            raise BlenderError(self.error)
        for path in (exports or {}).values():
            Path(path).write_bytes(b"data")
        return {"ok": True, "animation": {"motion": "wave", "action": "Wave", "armature": "Rig",
                                          "seconds": 2.0, "fps": 24, "max_displacement": 0.4, "note": ""}}


RIGGED = [{"name": "Rig", "type": "ARMATURE"}, {"name": "Body", "type": "MESH"}]


class AgentTests(unittest.TestCase):
    def say(self, text, objects=RIGGED, error=None):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.runner = StubRunner(tmp.name, objects, error)
        events = []
        reply = Agent(self.runner).handle_chat("1", text, events.append)
        self.phases = [e["phase"] for e in events]
        return reply

    def test_animate_sends_one_op_and_reports_the_check(self):
        reply = self.say("make it wave")
        self.assertIn("Verified that the mesh moves", reply["text"])
        self.assertEqual(len(self.runner.calls), 1)
        self.assertEqual(self.runner.calls[0][0][0]["motion"], "wave")
        self.assertEqual(self.phases, ["OBSERVE", "PLAN", "ACT", "VERIFY"])

    def test_no_rig(self):
        reply = self.say("animate it", objects=[{"name": "Cube", "type": "MESH"}])
        self.assertIn("no skeleton", reply["text"])
        self.assertEqual(self.runner.calls, [])

    def test_empty_scene(self):
        self.assertIn("nothing to animate", self.say("animate it", objects=[])["text"])

    def test_blender_refusal_is_reported(self):
        reply = self.say("animate it walking", error="ValueError: walking needs a left and a right leg bone")
        self.assertEqual(reply["text"], "Could not animate the model: walking needs a left and a right leg bone. "
                                        "Nothing was changed.")

    def test_animate_then_export(self):
        reply = self.say("animate it waving and export glb and stl")
        self.assertEqual(set(reply["artifacts"]["exports"]), {"glb", "stl"})
        self.assertIn("STL cannot hold animation", reply["text"])


# A tube along Z skinned to a three-bone chain: the smallest rig on which a bend is visible.
MAKE_RIG = '''
import bpy, sys
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_cylinder_add(vertices=12, radius=0.2, depth=3, location=(0, 0, 1.5))
body = bpy.context.active_object
body.name = "Body"
bpy.ops.object.transform_apply(location=True)
bpy.ops.object.mode_set(mode="EDIT")
import bmesh
bm = bmesh.from_edit_mesh(body.data)
sides = [e for e in bm.edges if abs(e.verts[0].co.z - e.verts[1].co.z) > 1]
bmesh.ops.subdivide_edges(bm, edges=sides, cuts=11, use_grid_fill=True)
bmesh.update_edit_mesh(body.data)
bpy.ops.object.mode_set(mode="OBJECT")
bpy.ops.object.armature_add(location=(0, 0, 0))
rig = bpy.context.active_object
rig.name = "Rig"
bpy.ops.object.mode_set(mode="EDIT")
bones = rig.data.edit_bones
first = bones[0]
first.name, first.head, first.tail = "spine", (0, 0, 0), (0, 0, 1)
parent = first
for i, name in ((1, "chest"), (2, "head")):
    b = bones.new(name)
    b.head, b.tail, b.parent, b.use_connect = (0, 0, i), (0, 0, i + 1), parent, True
    parent = b
bpy.ops.object.mode_set(mode="OBJECT")
groups = [body.vertex_groups.new(name=n) for n in ("spine", "chest", "head")]
for v in body.data.vertices:
    groups[min(2, max(0, int(v.co.z)))].add([v.index], 1.0, "REPLACE")
body.modifiers.new("Armature", "ARMATURE").object = rig
body.parent = rig
bpy.ops.wm.save_as_mainfile(filepath=sys.argv[sys.argv.index("--") + 1])
'''

# Imports an exported file into an empty Blender and measures how far the mesh moves while the action plays.
PROBE = '''
import bpy, json, sys
path, out = sys.argv[sys.argv.index("--") + 1:]
bpy.ops.wm.read_factory_settings(use_empty=True)
if path.endswith(".glb"):
    bpy.context.scene.render.fps = 24
    bpy.ops.import_scene.gltf(filepath=path)
else:
    bpy.ops.import_scene.fbx(filepath=path)
scene = bpy.context.scene
ranges = [a.frame_range for a in bpy.data.actions]
start, end = (int(min(r[0] for r in ranges)), int(max(r[1] for r in ranges))) if ranges else (1, 1)
def positions():
    dg = bpy.context.evaluated_depsgraph_get()
    result = []
    for o in scene.objects:
        if o.type == "MESH" and any(m.type == "ARMATURE" for m in o.modifiers):
            e = o.evaluated_get(dg)
            m = e.to_mesh()
            result += [e.matrix_world @ v.co for v in m.vertices]
            e.to_mesh_clear()
    return result
scene.frame_set(start)
base, moved = positions(), 0.0
for f in range(start, end + 1):
    scene.frame_set(f)
    moved = max([moved] + [(a - b).length for a, b in zip(base, positions())])
with open(out, "w") as fh:
    json.dump({"actions": [a.name for a in bpy.data.actions], "range": [start, end],
               "vertices": len(base), "moved": moved}, fh)
'''


@unittest.skipUnless(find_blender(), "Blender not installed (set AI3D_BLENDER)")
class BlenderAnimationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.blender("make.py", MAKE_RIG, self.dir / "scene.blend")
        self.agent = Agent(BlenderRunner(self.dir, timeout=180))

    def blender(self, name, code, *args):
        script = self.dir / name
        script.write_text(code, encoding="utf-8")
        subprocess.run([find_blender(), "-b", "--factory-startup", "-noaudio", "--python-exit-code", "1",
                        "--python", str(script), "--", *map(str, args)],
                       check=True, capture_output=True, timeout=180)

    def say(self, text):
        return self.agent.handle_chat("1", text, lambda e: None)

    def probe(self, path):
        out = self.dir / "probe.json"
        out.unlink(missing_ok=True)
        self.blender("probe.py", PROBE, path, out)
        return json.loads(out.read_text(encoding="utf-8"))

    def scene_json(self):
        return json.loads((self.dir / "scene.json").read_text(encoding="utf-8"))

    def test_glb_and_fbx_reimport_with_a_playable_action(self):
        reply = self.say("animate it swaying for 2 seconds and export glb and fbx")
        self.assertIn("Verified that the mesh moves", reply["text"], reply["text"])
        for fmt in ("glb", "fbx"):
            found = self.probe(Path(reply["artifacts"]["exports"][fmt]))
            self.assertTrue(found["actions"], (fmt, found))
            self.assertGreater(found["vertices"], 0, (fmt, found))
            self.assertGreaterEqual(found["range"][1] - found["range"][0], 40, (fmt, found))
            self.assertGreater(found["moved"], 0.3, (fmt, found))

        document = self.scene_json()
        entry = next(m for m in document["meshes"] if m["name"] == "Body")
        self.assertEqual(len(entry["frames"]), 24)
        self.assertTrue(all(len(f) == len(entry["positions"]) for f in entry["frames"]))
        self.assertAlmostEqual(document["fps"], 12.0)

        reply = self.say("remove the animation")
        self.assertIn("Removed the animation from Rig", reply["text"], reply["text"])
        document = self.scene_json()
        self.assertNotIn("fps", document)
        self.assertFalse(any("frames" in m for m in document["meshes"]))

    def test_an_impossible_motion_leaves_the_scene_untouched(self):
        self.say("make it nod")
        reply = self.say("animate it walking")
        self.assertIn("walking needs a left and a right leg bone", reply["text"], reply["text"])
        self.assertIn("frames", next(m for m in self.scene_json()["meshes"] if m["name"] == "Body"))
        reply = self.say("remove the animation")
        self.assertIn("Removed the animation from Rig", reply["text"], reply["text"])


if __name__ == "__main__":
    unittest.main()
