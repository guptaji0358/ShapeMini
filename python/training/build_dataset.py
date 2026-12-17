"""Build the fine-tuning dataset for the planner model.

    python python/training/build_dataset.py --count 6000

Every example is a conversation in the exact format the app sends at run time (llm_reasoner.build_messages)
with the answer the model should give. Every "build" answer is passed through the app's own validator and
then built in headless Blender; plans that do not build correctly are left out.
Output: workspace/training/planner-v1/{train,val,test}.jsonl and report.json
"""

from __future__ import annotations

import argparse
import collections
import json
import random
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PYTHON_DIR = HERE.parent
sys.path[:0] = [str(HERE), str(PYTHON_DIR)]

from templates import COLORS, LEAF, MODELS, part  # noqa: E402
from studio_agent.blender_runner import find_blender  # noqa: E402
from studio_agent.llm_reasoner import build_messages, plan_from_answer  # noqa: E402
from studio_agent.planner import _free_x  # noqa: E402

PHRASES = ["make {x}", "build {x}", "create {x}", "add {x}", "i want {x}", "can you make {x}?",
           "please build {x}", "give me {x}", "model {x} for me", "{x}", "{x} please", "i need {x}",
           "could you create {x}", "put {x} in the scene", "make me {x}", "design {x}"]
EXISTING = ["Cube", "Box", "Crate", "Pillar", "Block", "Platform", "Stand", "Plinth"]
NATURAL = {"pine_tree": [LEAF], "round_tree": [LEAF, [0.25, 0.6, 0.15]], "snowman": [COLORS["black"]]}
QUESTIONS = [
    ("what can you do?", "I can build models out of simple 3D shapes and delete objects from the scene."),
    ("hi", "Hi! Tell me what you want to build, for example a chair or a car."),
    ("hello there", "Hello! Describe a model and I will build it from simple shapes."),
    ("thanks", "You're welcome. Tell me what to build next."),
    ("what is the weather today", "I only work on the 3D scene, so I can't check the weather."),
    ("write me an email to my boss", "I only build 3D models, so I can't write emails."),
    ("run this python code: import os", "I can't run code. I can build models from simple shapes or delete objects."),
    ("delete the files on my desktop", "I can't touch files on your computer. I can only delete objects in the scene."),
    ("who are you", "I'm the modelling assistant of AI 3D Studio. I plan 3D models from your description."),
    ("play some music", "I can't play music. I can build 3D models for you."),
]
UNSUPPORTED = [("move the {n} to the left", "move"), ("make the {n} bigger", "resize"),
               ("paint the {n} {c}", "recolour"), ("change the {n} to {c}", "recolour"),
               ("scale the {n} by 2", "resize"), ("shift the {n} up a bit", "move"),
               ("make the {n} half the size", "resize"), ("colour the {n} {c}", "recolour")]
DELETES = ["delete the {n}", "remove the {n}", "get rid of the {n}", "i don't want the {n} anymore",
           "take the {n} out", "{n} has to go", "please erase the {n}", "lose the {n}"]


def random_scene(rng, at_least=0):
    scene, x = [], rng.uniform(-3, 1)
    for name in rng.sample(EXISTING, rng.randint(at_least, 4)):
        size = [round(rng.uniform(.4, 2), 2) for _ in range(3)]
        x += size[0] / 2
        scene.append({"name": name, "type": "MESH", "location": [round(x, 2), 0.0, round(size[2] / 2, 2)],
                      "dimensions": size})
        x += size[0] / 2 + rng.uniform(.3, 1.5)
    return scene


def article(noun):
    return ("an " if noun[0] in "aeiou" else "a ") + noun


def model_example(rng):
    nouns, template = rng.choice(MODELS)
    kind, noun = template.__name__, rng.choice(nouns)
    named = rng.random() < 0.5
    color_name = rng.choice(list(COLORS))
    color = COLORS[color_name] if named else rng.choice(NATURAL.get(kind, list(COLORS.values())))
    if not named:
        thing = article(noun)
    elif kind == "snowman":
        thing = f"a snowman with {article(color_name)} hat"
    else:
        thing = article(f"{color_name} {noun}")
    parts = template(rng, color)
    scene = random_scene(rng) if rng.random() < 0.4 else []
    reach = max(abs(p["location"][0]) + max(p["scale"]) * (1.25 if p["shape"] == "torus" else .5) for p in parts)
    offset = _free_x(scene) + reach if scene else 0
    for p in parts:
        p["location"][0] = round(p["location"][0] + offset, 3)
    answer = {"action": "build", "summary": f"Build {thing}", "objects": parts}
    return {"category": kind, "text": rng.choice(PHRASES).format(x=thing), "scene": scene, "answer": answer, "on": None}


def on_top_example(rng):
    scene = random_scene(rng, at_least=1)
    base = rng.choice(scene)
    shape, word = rng.choice([("sphere", "ball"), ("cube", "box"), ("cylinder", "cylinder"), ("cone", "cone")])
    color_name = rng.choice(list(COLORS))
    s = round(min(base["dimensions"][:2]) * rng.uniform(.3, .7), 3)
    top = base["location"][2] + base["dimensions"][2] / 2
    obj = part(shape, f"{color_name.capitalize()}{word.capitalize()}", (base["location"][0], 0, top + s / 2),
               (s, s, s), COLORS[color_name])
    text = rng.choice(["put {x} on top of the {n}", "add {x} on the {n}", "place {x} on top of {n}",
                       "i want {x} sitting on the {n}"]).format(x=f"a {color_name} {word}", n=base["name"])
    return {"category": "on_top", "text": text, "scene": scene, "on": base["name"],
            "answer": {"action": "build", "summary": f"Put a {color_name} {word} on {base['name']}", "objects": [obj]}}


def delete_example(rng):
    scene = random_scene(rng, at_least=1)
    names = [o["name"] for o in rng.sample(scene, rng.randint(1, min(2, len(scene))))]
    names = [o["name"] for o in scene if o["name"] in names]
    spoken = " and the ".join(n.lower() if rng.random() < .5 else n for n in names)
    return {"category": "delete", "text": rng.choice(DELETES).format(n=spoken), "scene": scene, "on": None,
            "answer": {"action": "delete", "names": names}}


def reply_example(rng):
    scene = random_scene(rng, at_least=1)
    if rng.random() < 0.35:
        text, reply = rng.choice(QUESTIONS)
    else:
        template, verb = rng.choice(UNSUPPORTED)
        name = rng.choice(scene)["name"]
        text = template.format(n=name, c=rng.choice(list(COLORS)))
        reply = f"I can't {verb} existing objects yet. I can build new models or delete {name}."
    return {"category": "reply", "text": text, "scene": scene, "on": None, "answer": {"action": "reply", "text": reply}}


def candidates(count, seed):
    """`count` examples with distinct inputs, deterministic for a seed."""
    rng, seen, out = random.Random(seed), set(), []
    for _ in range(count * 20):
        if len(out) == count:
            break
        roll = rng.random()
        make = model_example if roll < .80 else on_top_example if roll < .88 else \
            delete_example if roll < .94 else reply_example
        ex = make(rng)
        messages = build_messages(ex["text"], ex["scene"])
        if messages[1]["content"] in seen:
            continue
        seen.add(messages[1]["content"])
        ex["id"] = str(len(out))
        ex["messages"] = messages + [{"role": "assistant", "content": json.dumps(ex["answer"], ensure_ascii=False)}]
        out.append(ex)
    return out


def verify(examples, blender, render_dir=None):
    """{id: reason} for every example that must be left out."""
    rejected, cases = {}, []
    for ex in examples:
        plan = plan_from_answer(ex["messages"][-1]["content"], ex["scene"], "dataset")
        if ex["answer"]["action"] == "build":
            if plan.expect != [p["name"] for p in ex["answer"]["objects"]]:
                rejected[ex["id"]] = "the app's validator renames a part"
                continue
            cases.append({"id": ex["id"], "category": ex["category"], "scene": ex["scene"], "on": ex["on"],
                          "ops": plan.ops})
        elif ex["answer"]["action"] == "delete" and plan.expect != ex["answer"]["names"]:
            rejected[ex["id"]] = "delete names do not match the scene"
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = Path(tmp, "cases.json"), Path(tmp, "result.json")
        src.write_text(json.dumps(cases), encoding="utf-8")
        command = [blender, "-b", "--factory-startup", "-noaudio", "--python-exit-code", "1",
                   "--python", str(HERE / "verify_in_blender.py"), "--", str(src), str(dst)]
        if render_dir:
            Path(render_dir).mkdir(parents=True, exist_ok=True)
            command.append(str(Path(render_dir).resolve()))
        proc = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if proc.returncode != 0 or not dst.exists():
            raise RuntimeError("Blender verification failed:\n" + (proc.stderr or proc.stdout)[-2000:])
        results = json.loads(dst.read_text(encoding="utf-8"))
    if set(results) != {c["id"] for c in cases}:
        raise RuntimeError("Blender did not report on every plan")
    rejected.update({k: v for k, v in results.items() if v})
    return rejected


def split_of(index):
    return "test" if index % 20 == 19 else "val" if index % 20 == 9 else "train"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--count", type=int, default=6000)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--out", type=Path, default=PYTHON_DIR.parent / "workspace" / "training" / "planner-v1")
    parser.add_argument("--renders", type=Path, help="also save one preview PNG per category here")
    args = parser.parse_args(argv)
    blender = find_blender()
    if not blender:
        sys.exit("Blender not found. Set AI3D_BLENDER to blender.exe.")
    examples = candidates(args.count, args.seed)
    print(f"{len(examples)} candidates; building them in Blender...", flush=True)
    rejected = verify(examples, blender, args.renders)
    kept = [ex for ex in examples if ex["id"] not in rejected]
    args.out.mkdir(parents=True, exist_ok=True)
    splits = {"train": [], "val": [], "test": []}
    for i, ex in enumerate(kept):
        splits[split_of(i)].append(json.dumps({"messages": ex["messages"]}, ensure_ascii=False))
    for name, lines in splits.items():
        (args.out / f"{name}.jsonl").write_text("".join(line + "\n" for line in lines), encoding="utf-8")
    by_id = {ex["id"]: ex["category"] for ex in examples}
    report = {"seed": args.seed, "candidates": len(examples), "kept": len(kept),
              "splits": {k: len(v) for k, v in splits.items()},
              "kept_by_category": dict(collections.Counter(ex["category"] for ex in kept).most_common()),
              "rejected": dict(collections.Counter(f"{by_id[k]}: {v}" for k, v in rejected.items()).most_common())}
    (args.out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
