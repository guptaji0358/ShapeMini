"""The planner dataset generator: example format, and that the Blender check rejects bad plans."""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "training"))

import build_dataset as ds  # noqa: E402
from studio_agent.blender_runner import find_blender  # noqa: E402
from studio_agent.llm_reasoner import build_messages, plan_from_answer  # noqa: E402


class ExampleTests(unittest.TestCase):
    def setUp(self):
        self.examples = ds.candidates(400, seed=7)

    def test_same_seed_gives_the_same_examples(self):
        self.assertEqual(self.examples, ds.candidates(400, seed=7))

    def test_inputs_are_distinct(self):
        self.assertEqual(len({e["messages"][1]["content"] for e in self.examples}), 400)

    def test_every_kind_of_answer_is_present(self):
        self.assertEqual({e["answer"]["action"] for e in self.examples}, {"build", "delete", "reply"})

    def test_prompt_is_exactly_what_the_app_sends(self):
        for ex in self.examples:
            self.assertEqual(ex["messages"][:2], build_messages(ex["text"], ex["scene"]))

    def test_every_answer_passes_the_apps_validator(self):
        for ex in self.examples:
            plan_from_answer(ex["messages"][2]["content"], ex["scene"], "test")


def case(ident, *parts):
    answer = {"action": "build", "objects": list(parts)}
    return {"id": ident, "category": "test", "scene": [], "on": None, "answer": answer,
            "messages": [{"role": "assistant", "content": json.dumps(answer)}]}


@unittest.skipUnless(find_blender(), "Blender not installed (set AI3D_BLENDER)")
class BlenderCheckTests(unittest.TestCase):
    def test_only_the_physically_right_plan_is_kept(self):
        seat = ds.part("cube", "Seat", (0, 0, .5), (1, 1, 1), [1, 0, 0])
        rejected = ds.verify([
            case("good", seat, ds.part("cube", "Back", (0, 0, 1.5), (1, 1, 1), [1, 0, 0])),
            case("floating", seat, ds.part("cube", "Back", (0, 0, 4), (1, 1, 1), [1, 0, 0])),
            case("sunk", ds.part("cube", "Seat", (0, 0, -1), (1, 1, 1), [1, 0, 0])),
        ], find_blender())
        self.assertEqual(rejected, {"floating": "a part is floating", "sunk": "below the ground"})


if __name__ == "__main__":
    unittest.main()
