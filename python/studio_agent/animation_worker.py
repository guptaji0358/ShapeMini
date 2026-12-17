"""Procedural animation of a rigged model. Runs inside Blender; loaded by blender_worker.py.

animate(op) handles the worker operation {"op": "animate", "motion": str, "seconds": float, "target": str}:
it replaces the armature's action with a looping keyframed one and checks that the skinned mesh really moves.
Motions: sway, wave, nod, walk, jump, spin, and "none" (remove the animation).

add_frames(path, export) adds sampled vertex positions to a scene.json, for the app's live 3D view.

Nothing here depends on how the rig was made: bones are picked by name when the names say something
(head, arm, thigh, ...), otherwise by hierarchy, and rotations are given about armature-space axes so
bone roll does not matter. Models are assumed Z up and facing -Y, Blender's convention.
"""

import json
import math
import os
import re
import tempfile

import bpy
from mathutils import Matrix, Quaternion, Vector

FPS = 24
KEY_STEP = 2
MOTIONS = ("sway", "wave", "nod", "walk", "jump", "spin")
X, Y, Z = Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))


def _words(name):
    spaced = re.sub(r"([a-z])([A-Z])", r"\1 \2", name).lower()
    return set(re.findall(r"[a-z]+", spaced))


def _named(bones, *keywords, exclude=()):
    """Bones whose name contains one of the keywords, outermost (closest to the root) first."""
    found = [b for b in bones
             if any(k in b.name.lower() for k in keywords) and not any(k in b.name.lower() for k in exclude)]
    return sorted(found, key=lambda b: (len(b.parent_recursive), b.name))


def _side(bone):
    words = _words(bone.name)
    if words & {"r", "right"}:
        return "R"
    if words & {"l", "left"}:
        return "L"
    return "R" if bone.head_local.x < 0 else "L"  # facing -Y, the character's right is -X


def _longest_chain(bones):
    best = []
    for bone in bones:
        if bone.children:
            continue
        chain = list(reversed([bone] + bone.parent_recursive))
        if len(chain) > len(best):
            best = chain
    return best


def _arms(bones):
    return _named(bones, "upperarm", "upper_arm", "upper arm", "arm", "shoulder", exclude=("fore", "lower", "armature"))


def _legs(bones):
    return _named(bones, "thigh", "upleg", "up_leg", "upperleg", "upper_leg", "leg", exclude=("lower", "shin"))


def _one_per_side(bones):
    sides = {}
    for bone in bones:
        sides.setdefault(_side(bone), bone)
    return sides


def _tracks(motion, rig):
    """{bone name: function(t in [0,1)) -> ("rotate", axis, radians) or ("move", offset)}, and a note."""
    bones = list(rig.data.bones)
    chain = _longest_chain(bones)
    roots = [b for b in bones if b.parent is None]
    wave = lambda t, cycles=1, phase=0.0: math.sin(2 * math.pi * (cycles * t + phase))
    height = max((max(b.head_local.z, b.tail_local.z) for b in bones)) - \
        min((min(b.head_local.z, b.tail_local.z) for b in bones))
    height = height or max(b.length for b in bones)

    if motion == "sway":
        moving = chain[1:] or chain
        amount = math.radians(40) / len(moving)
        axis = Y if abs((chain[-1].tail_local - chain[0].head_local).normalized().z) > 0.5 else Z
        return {b.name: (lambda t, i=i: ("rotate", axis, amount * wave(t, phase=-0.08 * i)))
                for i, b in enumerate(moving)}, ""
    if motion == "nod":
        heads = _named(bones, "head", exclude=("headtop",)) or _named(bones, "neck") or chain[-1:]
        note = "" if _named(bones, "head", "neck") else f"The rig has no head bone, so {heads[0].name} nods. "
        return {heads[0].name: lambda t: ("rotate", X, math.radians(18) * wave(t, 2))}, note
    if motion == "wave":
        arms = _one_per_side(_arms(bones))
        arm = arms.get("R") or arms.get("L")
        if arm is None:
            tip = chain[-1]
            return {tip.name: lambda t: ("rotate", Y, math.radians(35) * wave(t, 2))}, \
                f"The rig has no arm bone, so {tip.name} waves. "
        direction = arm.tail_local - arm.head_local
        outward = 1.0 if direction.x >= 0 else -1.0
        elevation = math.atan2(direction.z, abs(direction.x))
        lift = max(0.0, math.radians(50) - elevation)
        ease = lambda t: min(1.0, t / 0.2, (1 - t) / 0.2)
        # Rotating about -Y raises a bone that points along +X; the sign flips for the other side.
        tracks = {arm.name: lambda t: ("rotate", -Y * outward, lift * (0.5 - 0.5 * math.cos(math.pi * ease(t))))}
        fore = next((c for c in arm.children_recursive
                     if any(k in c.name.lower() for k in ("fore", "lowerarm", "lower_arm", "elbow", "arm"))), None)
        if fore is None and arm.children:
            fore = arm.children[0]
        if fore is not None:
            tracks[fore.name] = lambda t: ("rotate", -Y * outward, math.radians(35) * ease(t) * wave(t, 3))
        return tracks, ""
    if motion == "walk":
        legs = _one_per_side(_legs(bones))
        if len(legs) < 2:
            raise ValueError("walking needs a left and a right leg bone, and this rig has none that I can "
                             "recognise. Try 'animate it swaying'")
        tracks = {}
        for side, leg in legs.items():
            phase = 0.0 if side == "L" else 0.5
            tracks[leg.name] = lambda t, p=phase: ("rotate", X, math.radians(28) * wave(t, phase=p))
            knee = leg.children[0] if leg.children else None
            if knee is not None:
                tracks[knee.name] = lambda t, p=phase: ("rotate", X, math.radians(35) * max(0.0, wave(t, phase=p + 0.25)))
        for side, arm in _one_per_side(_arms(bones)).items():
            phase = 0.5 if side == "L" else 0.0
            tracks.setdefault(arm.name, lambda t, p=phase: ("rotate", X, math.radians(20) * wave(t, phase=p)))
        return tracks, ""
    if motion == "jump":
        lift = lambda t: ("move", Z * (0.35 * height * math.sin(math.pi * t) ** 2))
        return {b.name: lift for b in roots}, ""
    if motion == "spin":
        turn = lambda t: ("rotate", Z, 2 * math.pi * t)
        pivot = roots[0]
        note = "" if len(roots) == 1 else f"The rig has several root bones; only {pivot.name} turns. "
        return {pivot.name: turn}, note
    raise ValueError(f"unknown motion: {motion!r}")


def _skinned(rig):
    out = []
    for obj in bpy.context.scene.objects:
        if obj.type != "MESH":
            continue
        if any(m.type == "ARMATURE" and m.object == rig for m in obj.modifiers) or \
                (obj.parent == rig and obj.parent_type == "BONE"):
            out.append(obj)
    return out


def _find_rig(target):
    rigs = [o for o in bpy.context.scene.objects if o.type == "ARMATURE" and o.data.bones]
    if not rigs:
        raise ValueError("there is no rigged model in the scene. Add a skeleton to the model first")
    bound = [r for r in rigs if _skinned(r)]
    if not bound:
        raise ValueError(f"the skeleton {rigs[0].name} is not attached to any mesh, so animating it would show nothing")
    text = (target or "").lower()
    named = [r for r in bound if r.name.lower() in text or any(m.name.lower() in text for m in _skinned(r))]
    return (named or bound)[0]


def _positions(objects):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    out = []
    for obj in objects:
        evaluated = obj.evaluated_get(depsgraph)
        mesh = evaluated.to_mesh()
        matrix = evaluated.matrix_world
        out.extend(matrix @ v.co for v in mesh.vertices)
        evaluated.to_mesh_clear()
    return out


def _clear(rig):
    data = rig.animation_data
    if data is None:
        return False
    had = data.action is not None or len(data.nla_tracks) > 0
    old = {strip.action for track in data.nla_tracks for strip in track.strips if strip.action}
    if data.action is not None:
        old.add(data.action)
    rig.animation_data_clear()
    for action in old:  # otherwise the FBX exporter would still write it
        action.use_fake_user = False
        if action.users == 0:
            bpy.data.actions.remove(action)
    for bone in rig.pose.bones:
        bone.matrix_basis = Matrix.Identity(4)
    return had


def animate(op):
    motion = op.get("motion", "sway")
    scene = bpy.context.scene
    if motion == "none":
        removed = [o.name for o in scene.objects if o.type == "ARMATURE" and _clear(o)]
        scene.frame_set(scene.frame_start)
        return {"motion": "none", "removed": removed}

    rig = _find_rig(op.get("target"))
    tracks, note = _tracks(motion, rig)  # before clearing: an impossible motion changes nothing
    _clear(rig)
    skinned = _skinned(rig)

    seconds = min(30.0, max(0.5, float(op.get("seconds") or 2.0)))
    frames = max(4, round(seconds * FPS))
    scene.render.fps, scene.render.fps_base = FPS, 1.0
    scene.frame_start, scene.frame_end = 1, frames + 1

    keys = sorted(set(range(0, frames + 1, KEY_STEP)) | {frames})
    for name, track in tracks.items():
        pose = rig.pose.bones[name]
        rest = pose.bone.matrix_local.to_quaternion()
        pose.rotation_mode = "QUATERNION"
        previous = None
        for k in keys:
            t = k / frames
            kind, *value = track(t)
            if kind == "rotate":
                axis, angle = value
                q = rest.inverted() @ Quaternion(axis, angle) @ rest
                if previous is not None and previous.dot(q) < 0:
                    q.negate()  # keep interpolation on the short way round
                previous = q.copy()
                pose.rotation_quaternion = q
                pose.keyframe_insert("rotation_quaternion", frame=k + 1)
            else:
                pose.location = rest.inverted() @ value[0]
                pose.keyframe_insert("location", frame=k + 1)

    action = rig.animation_data.action
    action.name = motion.capitalize()

    scene.frame_set(1)
    base = _positions(skinned)
    moved = 0.0
    for fraction in (0.125, 0.25, 0.375, 0.5, 0.625, 0.75, 0.875):
        scene.frame_set(1 + round(frames * fraction))
        moved = max([moved] + [(a - b).length for a, b in zip(base, _positions(skinned))])
    scene.frame_set(1)
    size = max((max(p[i] for p in base) - min(p[i] for p in base)) for i in range(3)) if base else 0.0
    if moved <= max(size, 1e-6) * 1e-3:
        raise ValueError(f"the keyframes were created but the mesh does not move when {', '.join(tracks)} "
                         "animate(s); check the model's skin weights")
    return {"motion": motion, "action": action.name, "armature": rig.name, "bones": sorted(tracks),
            "frames": frames, "fps": FPS, "seconds": round(frames / FPS, 2),
            "max_displacement": round(moved, 4), "note": note}


# ---- live view frames ----------------------------------------------------------------

MAX_FRAMES = 24
MAX_FLOATS = 2_500_000  # all sampled frames together; keeps scene.json loadable


def has_animation():
    return any(o.type == "ARMATURE" and o.animation_data is not None and o.animation_data.action is not None
               for o in bpy.context.scene.objects)


def add_frames(path, export):
    """Add "frames" (positions per sampled frame) to the moving entries of the scene.json at `path`.

    `export` is blender_worker.export_scene_json: each sample is that same export at another frame,
    so entries line up with the ones already in the file. The document gets "fps", the playback rate
    of the samples.
    """
    with open(path, encoding="utf-8") as fh:
        document = json.load(fh)
    scene = bpy.context.scene
    span = scene.frame_end - scene.frame_start  # the last frame repeats the first one
    per_frame = sum(len(m["positions"]) for m in document["meshes"])
    if span < 2 or per_frame == 0:
        return
    count = min(MAX_FRAMES, span, MAX_FLOATS // per_frame)
    if count < 4:
        return  # too heavy to preview in motion; the still model is shown
    current = scene.frame_current
    samples = []
    with tempfile.TemporaryDirectory() as tmp:
        target = os.path.join(tmp, "frame.json")
        try:
            for i in range(count):
                scene.frame_set(scene.frame_start + round(i * span / count))
                export(target, animate_frames=False)
                with open(target, encoding="utf-8") as fh:
                    samples.append(json.load(fh)["meshes"])
        finally:
            scene.frame_set(current)
    for index, entry in enumerate(document["meshes"]):
        frames = [s[index]["positions"] for s in samples]
        if any(len(f) != len(entry["positions"]) for f in frames):
            continue
        if any(f != frames[0] for f in frames[1:]):
            entry["frames"] = frames
    if any("frames" in m for m in document["meshes"]):
        document["fps"] = count * scene.render.fps / span
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(document, fh)
