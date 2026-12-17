"""In-memory stand-in for BlenderRunner so agent logic is tested without Blender."""

from pathlib import Path


class FakeRunner:
    def __init__(self, workspace, available=True, drop_names=()):
        self.workspace = Path(workspace)
        self.scene_path = self.workspace / "scene.blend"
        self._available = available
        self.objects = []  # {"name", "type", "location", "dimensions"}
        self.drop_names = set(drop_names)  # simulate an op that silently fails once
        self.calls = []

    def available(self):
        return self._available

    def observe(self):
        return [dict(o) for o in self.objects]

    def reduce(self, source, output, spec, render=None):
        self.calls.append(("reduce", Path(source), Path(output), dict(spec)))
        Path(output).write_bytes(b"BLENDER-reduced")
        if render:
            Path(render).write_bytes(b"png")
        self.scene_path.with_name("scene.json").write_text('{"meshes": []}', encoding="utf-8")
        before = 1000
        after = spec["polygons"] if "polygons" in spec else int(before * spec["ratio"])
        return {"ok": True, "before": before, "after": after, "skipped": []}

    def run(self, ops, render=None, exports=None):
        self.calls.append((ops, render, exports))
        for op in ops:
            if op["op"] == "add_primitive":
                if op["name"] in self.drop_names:
                    self.drop_names.discard(op["name"])
                    continue  # the op "ran" but nothing appeared; verification must catch it
                self.objects.append({"name": op["name"], "type": "MESH",
                                     "location": op["location"], "dimensions": [1.0, 1.0, 1.0]})
            elif op["op"] == "import_glb":
                self.objects.append({"name": Path(op["path"]).stem, "type": "MESH",
                                     "location": [0, 0, 0], "dimensions": [1.0, 1.0, 1.0]})
                self.workspace.mkdir(parents=True, exist_ok=True)
                self.scene_path.write_bytes(b"BLENDER-fake")
                self.scene_path.with_name("scene.json").write_text('{"meshes": []}', encoding="utf-8")
            elif op["op"] == "delete":
                self.objects = [o for o in self.objects if o["name"] not in op["names"]]
        if render:
            Path(render).parent.mkdir(parents=True, exist_ok=True)
            Path(render).write_bytes(b"png")
        for path in (exports or {}).values():
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            Path(path).write_bytes(b"data")
        return {"ok": True, "objects": self.observe()}
