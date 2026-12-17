"""Parametric models for the planner dataset: each template returns (what it is, list of parts).

Parts are in local coordinates: centred on x = 0, y = 0, standing on the ground (z = 0), front facing -Y.
Scales follow the planner's prompt: a unit cube, sphere, cylinder and cone are 1 m; a torus is 2.5 x 0.5 m.
"""

from __future__ import annotations

import random
from typing import Callable, Dict, List, Tuple

COLORS = {
    "red": [0.8, 0.15, 0.1], "green": [0.1, 0.6, 0.2], "blue": [0.1, 0.3, 0.8], "yellow": [0.9, 0.8, 0.1],
    "white": [0.9, 0.9, 0.9], "black": [0.05, 0.05, 0.05], "orange": [0.9, 0.45, 0.1], "brown": [0.4, 0.25, 0.12],
    "grey": [0.5, 0.5, 0.5], "purple": [0.45, 0.15, 0.65], "pink": [0.95, 0.5, 0.7], "teal": [0.05, 0.55, 0.55],
}
DARK = [0.08, 0.08, 0.08]
METAL = [0.6, 0.62, 0.65]
LEAF = [0.12, 0.5, 0.15]
BARK = [0.35, 0.21, 0.09]

Part = Dict[str, object]


def part(shape, name, location, scale, color, rotation=None) -> Part:
    out: Part = {"shape": shape, "name": name, "location": [round(v, 3) for v in location],
                 "scale": [round(v, 3) for v in scale]}
    if rotation:
        out["rotation"] = list(rotation)
    out["color"] = list(color)
    return out


def _legs(w, d, height, thick, color, shape="cylinder") -> List[Part]:
    x, y = w / 2 - thick, d / 2 - thick
    spots = [("FrontLeft", -x, -y), ("FrontRight", x, -y), ("BackLeft", -x, y), ("BackRight", x, y)]
    return [part(shape, f"Leg{n}", (px, py, height / 2), (thick, thick, height), color) for n, px, py in spots]


def chair(r, c):
    w, d, h, t = r.uniform(.4, .55), r.uniform(.4, .5), r.uniform(.4, .5), r.uniform(.04, .06)
    back = r.uniform(.4, .6)
    return [part("cube", "Seat", (0, 0, h + .025), (w, d, .05), c), *_legs(w, d, h, t, c),
            part("cube", "Backrest", (0, d / 2 - .025, h + .05 + back / 2), (w, .05, back), c)]


def table(r, c):
    w, d, h, t = r.uniform(.9, 1.8), r.uniform(.6, 1), r.uniform(.68, .78), r.uniform(.05, .09)
    return [part("cube", "Top", (0, 0, h + .025), (w, d, .05), c), *_legs(w, d, h, t, c)]


def round_table(r, c):
    s, h = r.uniform(.7, 1.3), r.uniform(.65, .78)
    return [part("cylinder", "Base", (0, 0, .02), (s * .55, s * .55, .04), c),
            part("cylinder", "Post", (0, 0, h / 2), (.09, .09, h), c),
            part("cylinder", "Top", (0, 0, h + .02), (s, s, .04), c)]


def stool(r, c):
    s, h = r.uniform(.3, .42), r.uniform(.42, .75)
    return [part("cylinder", "Seat", (0, 0, h + .025), (s, s, .05), c), *_legs(s * .75, s * .75, h, .04, c)]


def bench(r, c):
    w, h = r.uniform(1.2, 2), r.uniform(.4, .5)
    return [part("cube", "Seat", (0, 0, h + .03), (w, .42, .06), c), *_legs(w, .42, h, .07, c, "cube"),
            part("cube", "Backrest", (0, .185, h + .06 + .2), (w, .05, .4), c)]


def bed(r, c):
    w, l, h = r.uniform(.95, 1.8), r.uniform(1.95, 2.2), r.uniform(.28, .4)
    return [part("cube", "Frame", (0, 0, h / 2), (w, l, h), BARK),
            part("cube", "Mattress", (0, 0, h + .1), (w * .96, l * .96, .2), c),
            part("cube", "Headboard", (0, l / 2 + .03, .5), (w, .06, 1), BARK),
            part("cube", "Pillow", (0, l * .36, h + .25), (w * .6, .35, .1), COLORS["white"])]


def bookshelf(r, c):
    w, d, n = r.uniform(.7, 1.2), r.uniform(.25, .4), r.randint(3, 6)
    gap = r.uniform(.3, .4)
    h = gap * n
    out = [part("cube", "SideLeft", (-w / 2, 0, h / 2), (.04, d, h), c),
           part("cube", "SideRight", (w / 2, 0, h / 2), (.04, d, h), c)]
    out += [part("cube", f"Shelf{i + 1}", (0, 0, .02 + i * (h - .04) / n), (w, d, .04), c) for i in range(n + 1)]
    return out


def floor_lamp(r, c):
    h, s = r.uniform(1.35, 1.75), r.uniform(.35, .5)
    return [part("cylinder", "Base", (0, 0, .025), (.32, .32, .05), DARK),
            part("cylinder", "Pole", (0, 0, h / 2), (.04, .04, h), METAL),
            part("cone", "Shade", (0, 0, h + .1), (s, s, .35), c)]


def snowman(r, c):
    a = r.uniform(.8, 1.2)
    b, h = a * .72, a * .5
    zb = a + b * .42
    zh = zb + b * .42 + h * .42
    white = COLORS["white"]
    return [part("sphere", "Base", (0, 0, a / 2), (a, a, a), white),
            part("sphere", "Body", (0, 0, zb), (b, b, b), white),
            part("sphere", "Head", (0, 0, zh), (h, h, h), white),
            part("cone", "Nose", (0, -h * .6, zh), (h * .16, h * .16, h * .45), COLORS["orange"], [90, 0, 0]),
            part("cylinder", "Hat", (0, 0, zh + h * .62), (h * .7, h * .7, h * .42), c)]


def pine_tree(r, c):
    trunk, s, n = r.uniform(.6, 1), r.uniform(1.3, 2), r.randint(2, 4)
    out = [part("cylinder", "Trunk", (0, 0, trunk / 2), (.22, .22, trunk), BARK)]
    z = trunk * .85
    for i in range(n):
        size = s * (1 - i * .2)
        out.append(part("cone", f"Branches{i + 1}", (0, 0, z + .5), (size, size, 1), c))
        z += .55
    return out


def round_tree(r, c):
    trunk, s = r.uniform(1.2, 2), r.uniform(1.4, 2.3)
    return [part("cylinder", "Trunk", (0, 0, trunk / 2), (.28, .28, trunk), BARK),
            part("sphere", "Crown", (0, 0, trunk + s * .38), (s, s, s * .9), c)]


def car(r, c):
    l, w = r.uniform(3.4, 4.6), r.uniform(1.6, 1.9)
    wheel = r.uniform(.55, .7)
    out = [part("cube", "Body", (0, 0, wheel / 2 + .3), (l, w, .6), c),
           part("cube", "Cabin", (l * .05, 0, wheel / 2 + .85), (l * .5, w * .9, .5), c)]
    for name, x, y in [("FrontLeft", -.33, -1), ("FrontRight", -.33, 1), ("RearLeft", .33, -1), ("RearRight", .33, 1)]:
        out.append(part("cylinder", f"Wheel{name}", (l * x, y * (w / 2 + .1), wheel / 2), (wheel, wheel, .25),
                        DARK, [90, 0, 0]))
    return out


def truck(r, c):
    l, w, wheel = r.uniform(5, 7), 2.2, .9
    out = [part("cube", "Chassis", (0, 0, wheel / 2 + .25), (l, w, .3), DARK),
           part("cube", "Cab", (-l * .36, 0, wheel / 2 + 1.2), (l * .28, w, 1.6), c),
           part("cube", "Cargo", (l * .15, 0, wheel / 2 + 1.45), (l * .7, w, 2.1), COLORS["white"])]
    for i, x in enumerate((-.35, .15, .38)):
        for side, y in (("Left", -1), ("Right", 1)):
            out.append(part("cylinder", f"Wheel{i + 1}{side}", (l * x, y * (w / 2 + .12), wheel / 2), (wheel, wheel, .3),
                            DARK, [90, 0, 0]))
    return out


def house(r, c):
    w, h = r.uniform(4, 7), r.uniform(2.6, 3.4)
    return [part("cube", "Walls", (0, 0, h / 2), (w, w, h), c),
            part("cone", "Roof", (0, 0, h + 1), (w * 1.5, w * 1.5, 2), COLORS["red"]),
            part("cube", "Door", (0, -w / 2 - .03, 1.05), (1, .1, 2.1), BARK)]


def rocket(r, c):
    h, s = r.uniform(3, 6), r.uniform(.7, 1.1)
    out = [part("cylinder", "Body", (0, 0, .5 + h / 2), (s, s, h), c),
           part("cone", "Nose", (0, 0, .5 + h + s * .6), (s, s, s * 1.2), COLORS["red"]),
           part("cone", "Engine", (0, 0, .28), (s * .8, s * .8, .56), DARK)]
    for name, x, y, size in [("Left", -1, 0, (.5, .08, 1.2)), ("Right", 1, 0, (.5, .08, 1.2)),
                             ("Front", 0, -1, (.08, .5, 1.2)), ("Back", 0, 1, (.08, .5, 1.2))]:
        out.append(part("cube", f"Fin{name}", (x * (s / 2 + .2), y * (s / 2 + .2), 1.05), size, COLORS["red"]))
    return out


def dumbbell(r, c):
    l, s = r.uniform(.3, .45), r.uniform(.14, .22)
    out = [part("cylinder", "Handle", (0, 0, s / 2), (.035, .035, l), METAL, [0, 90, 0])]
    out += [part("cylinder", f"Weight{n}", (x * l / 2, 0, s / 2), (s, s, .07), c, [0, 90, 0])
            for n, x in (("Left", -1), ("Right", 1))]
    return out


def mushroom(r, c):
    h, s = r.uniform(.25, .6), r.uniform(.4, .8)
    return [part("cylinder", "Stem", (0, 0, h / 2), (s * .3, s * .3, h), COLORS["white"]),
            part("sphere", "Cap", (0, 0, h + s * .15), (s, s, s * .5), c)]


def well(r, c):
    s = r.uniform(1.2, 1.8)
    return [part("cylinder", "Wall", (0, 0, .45), (s, s, .9), c),
            part("cube", "PostLeft", (-s * .42, 0, 1.45), (.12, .12, 1.3), BARK),
            part("cube", "PostRight", (s * .42, 0, 1.45), (.12, .12, 1.3), BARK),
            part("cone", "Roof", (0, 0, 2.45), (s * 1.35, s * 1.35, .8), COLORS["red"])]


def fence(r, c):
    n, gap, h = r.randint(3, 8), r.uniform(.8, 1.2), r.uniform(.9, 1.4)
    start = -(n - 1) * gap / 2
    out = [part("cube", f"Post{i + 1}", (start + i * gap, 0, h / 2), (.12, .12, h), c) for i in range(n)]
    out += [part("cube", f"Rail{k}", (0, 0, h * f), ((n - 1) * gap, .06, .1), c) for k, f in (("Low", .4), ("High", .8))]
    return out


def stairs(r, c):
    n, w, run, rise = r.randint(3, 10), r.uniform(.9, 1.6), r.uniform(.25, .32), r.uniform(.16, .2)
    return [part("cube", f"Step{i + 1}", (0, i * run, (i + 1) * rise / 2), (w, run, (i + 1) * rise), c)
            for i in range(n)]


def robot(r, c):
    k = r.uniform(.8, 1.3)
    out = [part("cube", "Torso", (0, 0, 1.2 * k), (.6 * k, .35 * k, .8 * k), c),
           part("cube", "Head", (0, 0, 1.8 * k), (.4 * k, .35 * k, .4 * k), METAL)]
    for name, x in (("Left", -1), ("Right", 1)):
        out.append(part("cylinder", f"Leg{name}", (x * .17 * k, 0, .4 * k), (.2 * k, .2 * k, .8 * k), DARK))
        out.append(part("cylinder", f"Arm{name}", (x * .39 * k, 0, 1.2 * k), (.18 * k, .18 * k, .75 * k), METAL))
    return out


def mug(r, c):
    s, h = r.uniform(.08, .1), r.uniform(.09, .13)
    return [part("cylinder", "Cup", (0, 0, h / 2), (s, s, h), c),
            part("torus", "Handle", (s * .72, 0, h / 2), (h * .27, h * .27, h * .27), c, [90, 0, 0])]


# noun phrases a user might type -> template
MODELS: List[Tuple[Tuple[str, ...], Callable[[random.Random, list], List[Part]]]] = [
    (("chair", "dining chair", "simple chair"), chair),
    (("table", "dining table", "rectangular table"), table),
    (("round table", "cafe table", "pedestal table"), round_table),
    (("stool", "bar stool"), stool),
    (("bench", "park bench"), bench),
    (("bed", "bed with a pillow"), bed),
    (("bookshelf", "bookcase", "shelf unit"), bookshelf),
    (("floor lamp", "standing lamp", "lamp"), floor_lamp),
    (("snowman", "snowman with a hat"), snowman),
    (("pine tree", "christmas tree", "fir tree"), pine_tree),
    (("tree", "oak tree", "leafy tree"), round_tree),
    (("car", "small car", "toy-style car"), car),
    (("truck", "delivery truck", "lorry"), truck),
    (("house", "little house", "cottage"), house),
    (("rocket", "space rocket", "rocket ship"), rocket),
    (("dumbbell", "gym dumbbell"), dumbbell),
    (("mushroom", "toadstool"), mushroom),
    (("well", "water well", "wishing well"), well),
    (("fence", "garden fence"), fence),
    (("staircase", "set of stairs", "stairs"), stairs),
    (("robot", "simple robot"), robot),
    (("mug", "coffee mug", "cup with a handle"), mug),
]
