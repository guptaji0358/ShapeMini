"""Skeleton layout from a vertex cloud. Pure numpy, no bpy, so rig_worker.py can use it inside Blender.

Coordinates are Blender's: Z up, the model faces -Y, so its left side (".L") is +X.
A bone is (name, parent_name or None, head xyz, tail xyz).
"""

import numpy as np

TEMPLATES = ("humanoid", "chain")


def choose_template(points):
    """'humanoid' for an upright shape that stands on two separated legs, otherwise 'chain'."""
    lo, hi = points.min(0), points.max(0)
    size = hi - lo
    height = size[2]
    if height <= 0 or height < 0.8 * size[0] or height < size[1]:
        return "chain"
    z = (points[:, 2] - lo[2]) / height
    low = points[(z > 0.08) & (z < 0.25)]
    if len(low) < 20:
        return "chain"
    x = (low[:, 0] - (lo[0] + hi[0]) / 2) / max(size[0], 1e-9)
    middle = np.mean(np.abs(x) < 0.025)
    both_sides = min(np.mean(x < -0.025), np.mean(x > 0.025)) > 0.15
    return "humanoid" if both_sides and middle < 0.02 else "chain"


def humanoid_bones(points):
    lo, hi = points.min(0), points.max(0)
    size = hi - lo
    h, w = size[2], size[0]
    cx = (lo[0] + hi[0]) / 2
    z01 = (points[:, 2] - lo[2]) / h

    def depth_at(low, high):
        band = points[(z01 > low) & (z01 < high) & (np.abs(points[:, 0] - cx) < 0.2 * w)]
        return float(np.median(band[:, 1])) if len(band) else float((lo[1] + hi[1]) / 2)

    def at(x, y, frac):
        return (float(x), float(y), float(lo[2] + frac * h))

    cy = depth_at(0.45, 0.75)
    bones = [
        ("hips", None, at(cx, cy, 0.50), at(cx, cy, 0.58)),
        ("spine", "hips", at(cx, cy, 0.58), at(cx, cy, 0.68)),
        ("chest", "spine", at(cx, cy, 0.68), at(cx, cy, 0.80)),
        ("neck", "chest", at(cx, cy, 0.80), at(cx, cy, 0.86)),
        ("head", "neck", at(cx, cy, 0.86), at(cx, cy, 0.99)),
    ]
    for side, sign in ((".L", 1.0), (".R", -1.0)):
        offset = sign * (points[:, 0] - cx)
        reach = float(offset.max())
        if w > 0.6 * h:  # T or A pose: the outermost vertices are the hand
            tip = points[offset > reach - 0.03 * w]
            hand = np.median(tip, axis=0)
        else:  # arms along the body
            hand = np.array([cx + sign * 0.88 * reach, cy, lo[2] + 0.42 * h])
        shoulder = np.array([cx + sign * min(0.11 * h, 0.55 * reach), cy, lo[2] + 0.78 * h])
        arm = hand - shoulder
        elbow, wrist = shoulder + 0.45 * arm, shoulder + 0.82 * arm
        t = lambda v: tuple(float(c) for c in v)  # noqa: E731
        bones += [
            ("upper_arm" + side, "chest", t(shoulder), t(elbow)),
            ("forearm" + side, "upper_arm" + side, t(elbow), t(wrist)),
            ("hand" + side, "forearm" + side, t(wrist), t(hand)),
        ]
        leg = points[(offset > 0.02 * w) & (z01 > 0.10) & (z01 < 0.30)]
        if len(leg):
            lx, ly = float(np.median(leg[:, 0])), float(np.median(leg[:, 1]))
        else:
            lx, ly = float(cx + sign * 0.15 * w), cy
        bones += [
            ("thigh" + side, "hips", at(lx, ly, 0.50), at(lx, ly, 0.27)),
            ("shin" + side, "thigh" + side, at(lx, ly, 0.27), at(lx, ly, 0.06)),
            ("foot" + side, "shin" + side, at(lx, ly, 0.06), at(lx, ly - 0.10 * h, 0.01)),
        ]
    return bones


def chain_bones(points, count=4):
    """`count` connected bones along the longest axis, each joint at the centre of its cross-section."""
    lo, hi = points.min(0), points.max(0)
    size = hi - lo
    axis = 2 if size[2] >= 0.95 * size.max() else int(size.argmax())  # near-cubic shapes bend upward
    edges = np.linspace(lo[axis], hi[axis], count + 1)
    half = size[axis] / count / 2
    joints = []
    for edge in edges:
        band = points[np.abs(points[:, axis] - edge) <= half]
        joint = (band.min(0) + band.max(0)) / 2 if len(band) else (lo + hi) / 2
        joint[axis] = edge
        joints.append(tuple(float(c) for c in joint))
    names = [f"bone.{i + 1:02d}" for i in range(count)]
    return [(names[i], names[i - 1] if i else None, joints[i], joints[i + 1]) for i in range(count)]


def distance_weights(points, bones, max_influences=4):
    """(N, B) weights from each point's distance to the bone segments; rows sum to 1."""
    heads = np.array([b[2] for b in bones])
    vectors = np.array([b[3] for b in bones]) - heads
    lengths2 = np.maximum((vectors ** 2).sum(1), 1e-18)
    out = np.zeros((len(points), len(bones)), dtype=np.float32)
    keep = min(max_influences, len(bones))
    for start in range(0, len(points), 50_000):
        p = points[start:start + 50_000]
        rel = p[:, None, :] - heads[None]
        t = np.clip((rel * vectors[None]).sum(2) / lengths2, 0, 1)
        dist = np.linalg.norm(rel - t[..., None] * vectors[None], axis=2)
        nearest = dist.min(1, keepdims=True)
        w = ((nearest + 1e-9) / (dist + 1e-9)) ** 6
        drop = np.argsort(w, axis=1)[:, :len(bones) - keep]
        np.put_along_axis(w, drop, 0, axis=1)
        w[w < 0.01] = 0
        out[start:start + 50_000] = w / w.sum(1, keepdims=True)
    return out
