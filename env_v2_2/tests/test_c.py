import json
import math
import unittest

from env_v2.score import (
    aggregate,
    board,
    cev,
    compare_feedback,
    compare_local,
    ranks,
    summarize,
)
from env_v2_2.engine import W, replay
from env_v2_2.law import ROOT, SPEC, policy
from env_v2_2.scenarios import FORK, LOCAL, brief, generate


class Scoring(unittest.TestCase):
    def setUp(self):
        self.f = json.loads((ROOT / "fixtures/scoring.json").read_text())
        self.answers = dict(x=self.f["paths"], y=self.f["other"], z=self.f["failed"])

    def test_hand(self):
        values = {name: aggregate(p) for name, p in self.answers.items()}
        self.assertEqual(values["x"], self.f["average"])
        self.assertAlmostEqual(cev(values["y"] - values["x"]), self.f["gap_pct"])
        self.assertEqual(ranks(values), self.f["ranks"])
        self.assertEqual(
            ranks(dict(x=1, y=1, z=None, w=None)), dict(x=1.5, y=1.5, z=4, w=4)
        )
        with self.assertRaises(ArithmeticError):
            aggregate([{"status": "FAULT"}] * 2)
        with self.assertRaises(ValueError):
            aggregate(self.f["paths"], (0.2, 0.3))

    def test_log_discount(self):
        case = generate("ordinary", 233)
        result = replay(case["worlds"][0], case["paths"][0][:2], policy(), detail=True)
        utility = []
        for row in result["rows"]:
            people = row["residents"]
            utility.append(
                sum(
                    math.log((p["consumption"] + p["settlement"]) / (100 * W))
                    + 0.08 * (1 - p["hours"] / 40)
                    - 0.15 * p["searching"]
                    - 0.06 * p["switched"]
                    for p in people
                )
                / 22
            )
        self.assertAlmostEqual(
            result["utility"], (utility[0] + 0.99 * utility[1]) / 1.99
        )
        self.assertEqual(SPEC["discount"], 0.99)

    def test_invariance_and_disputes(self):
        models = list(self.answers)
        plain = board({"a": self.answers}, models)
        extra = dict(self.answers, fixed=self.f["other"])
        self.assertEqual(plain, board({"a": extra}, models))
        swapped = dict(self.answers, x=extra["y"], y=extra["x"])
        b = board({"a": swapped}, models)
        self.assertEqual(b["summary"]["x"], plain["summary"]["y"])
        self.assertEqual(b["summary"]["y"], plain["summary"]["x"])
        self.assertEqual(
            plain, board({"a": extra, "b": swapped}, models, exclude=["b"])
        )

    def test_no_cherry_picking(self):
        scores = [dict(P=1, Q=0, other=2), dict(P=0, Q=1, other=2)]
        self.assertFalse(compare_local(scores, ["other"], 0.5)["passed"])
        self.assertFalse(compare_local(scores, [], 0.5)["passed"])
        self.assertTrue(compare_local(scores, ["P", "Q"], 0.5)["passed"])
        scores[1]["P"] = None
        self.assertFalse(compare_local(scores, ["Q"], 0.5)["passed"])
        rows = [
            compare_feedback(dict(auto=1, frozen=0, constant=c), 0.5)
            for c in [None, 0, 0.999, 0]
        ]
        self.assertFalse(summarize(rows, ["constant"])["majority"])
        self.assertEqual(summarize(rows, ["constant"])["n"], 4)

    def test_design(self):
        for kind in LOCAL:
            case = generate(kind, 200)
            a, b = case["worlds"]
            diff = [k for k in a if a[k] != b[k]]
            self.assertEqual(len(diff), 1)
            self.assertNotEqual(brief(a)[diff[0]], brief(b)[diff[0]])
            self.assertEqual(case["paths"][0][:FORK], case["paths"][1][:FORK])
        shock = case["paths"][1]
        off = replay(a, shock, policy(), technology=False)
        self.assertEqual(sum(r["machines"] for r in off["rows"]), 0)
        self.assertGreater(sum(r["failed"] for r in off["rows"]), 0)
        self.assertGreater(len({r["orders"] for r in off["rows"]}), 1)
