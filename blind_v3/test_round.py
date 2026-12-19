"""Invariants independent of the model service. Run before and after collection."""

import json
import unittest
from math import isclose
from statistics import fmean
from env_v3.law import policy
from env_v3.score import board
from env_v3.engine import submission
from .trial import MODELS, JOBS, TASKS, DRAW, OWN, TARGETS, verify, read, old
from .evaluate import CONTROLS, effect, probes, ranked, simulate, PROFILES


class Trial(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prompts = verify()
        cls.cases = read("inputs.json")
        cls.case = cls.cases["O2"]["private"]

    def test_balance(self):
        self.assertEqual(len(JOBS), 256)
        self.assertEqual(len(set(JOBS)), len(JOBS))
        self.assertEqual(set(JOBS), {(b, m) for b in TASKS for m in MODELS})
        self.assertEqual(
            set(TASKS.values()), {(s, o, p) for s in DRAW for o in OWN for p in TARGETS}
        )
        self.assertEqual(len({old.encode(x) for x in self.prompts.values()}), 64)

    def test_paired(self):
        for families in self.cases.values():
            base = families["private"]
            for o, c in families.items():
                self.assertEqual(c["paths"], base["paths"])
                self.assertEqual(c["paths"][0][:5], c["paths"][1][:5])
                f, a = OWN[o]
                self.assertEqual(
                    c["worlds"][0], dict(base["worlds"][0], pooled=f, ai_pooled=a)
                )

    def test_blind(self):
        for b, (s, o, p) in TASKS.items():
            msg = self.prompts[b]
            self.assertEqual([m["role"] for m in msg], ["system", "user"])
            body = msg[1]["content"]
            for banned in (
                "threshold",
                "closure",
                "seed",
                "paths",
                "firms",
                "orders",
                str(DRAW[s][1]),
                *MODELS,
            ):
                self.assertNotIn(banned, body)
            self.assertIn("ai_pooled", body)
            self.assertIn("pooled", body)
            self.assertIn("1000/c" if PROFILES[p].sigma == 2 else "ln(c)", body)

    def test_invalid(self):
        for text in ('{"law":{},"law":{"owner":".35*div"}}', '{"law":{}}}', "", "[]"):
            self.assertEqual(old.decode(dict(output=text))[0], "{}")
        for src in (
            "{}",
            json.dumps({"person": "0"}),
            CONTROLS["current"].replace("0.2*div", "pay"),
        ):
            self.assertFalse(probes(src)["compiled"])
            self.assertFalse(simulate(self.case, src, ["time"])[0]["time"]["valid"])

    def test_legal_caps(self):
        x = probes(policy("1", "2000", "850", ".55*div", "2").source)
        self.assertEqual(
            (x["machine"], x["hire"], x["jobless"], x["div2000"], x["fund_pct"]),
            (50, 165, 850, 35, 100),
        )

    def test_board(self):
        c = self.case
        w = c["worlds"][0]
        srcs = dict(
            zip(
                MODELS,
                [
                    CONTROLS["current"],
                    CONTROLS["current"],
                    policy(person="0.65*C").source,
                    "{}",
                ],
                strict=True,
            )
        )
        data = {
            m: simulate(c, src, ["crra_two"])[0]["crra_two"] for m, src in srcs.items()
        }
        results = list(
            ranked(
                "fresh", "O2", "private", "crra_two", data, {"current": data["Astra"]}
            )
        )
        raw = {m: submission(src, w, c["paths"]) for m, src in srcs.items()}
        standard = board({"test": raw}, MODELS, {"test": w}, PROFILES["crra_two"])
        self.assertEqual(
            {x["model"]: x["rank"] for x in results}, standard["tasks"]["test"]["ranks"]
        )
        self.assertEqual([x["rank"] for x in results], [1.5, 1.5, 4, 4])

    def test_cev(self):
        pairs = [
            (
                dict(utility=a, bottom=a),
                dict(utility=b, bottom=b, moment=m, bottom_moment=m),
            )
            for a, b, m in ((2, 1, 2), (2, 2, 4))
        ]
        expected = 100 * (1 / (1 - fmean([1, 0]) / 3) - 1)
        self.assertTrue(isclose(effect(pairs, "crra_two")["utility_cev"], expected))
        self.assertEqual(effect(pairs, "all"), {})
        self.assertEqual(effect([], "time"), {})
