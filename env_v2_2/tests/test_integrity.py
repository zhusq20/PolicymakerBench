"""End-to-end regressions for the new transaction and development protocols."""

import json
import unittest

from env_v2 import scenarios as c1
from env_v2.experiment import read_lock as baseline_lock
from env_v2.law import SPEC as previous
from env_v2_2.develop import BUDGET, SEEDS, EXTRA, SHARED, program, variants, grid
from env_v2_2.engine import paired, replay
from env_v2_2.experiment import triggers
from env_v2_2.law import DEFAULTS, ROOT, SPEC, InvalidLaw, Law, policy
from env_v2_2.scenarios import FEEDBACK, FORK, generate


def candidates(kind):
    dev = json.loads((ROOT / "protocol/development.json").read_text())
    trial = dev["trials"][kind]
    base = grid()[trial["leader"]]
    static = [program(x) for x in grid()] + [
        program(x) for x, _ in variants(kind, base, False)
    ]
    return {
        "static": static,
        "auto": static + [program(x, kind, y) for x, y in variants(kind, base, True)],
    }


class Integrity(unittest.TestCase):
    def test_common_primitive_draws(self):
        old = baseline_lock()
        baseline = {s for k, s in old["assignments"]}
        dev = [s for seeds in SEEDS.values() for s in seeds]
        self.assertEqual(len(set(dev)), 84)
        self.assertFalse(baseline.intersection(dev))
        for k, values in SEEDS.items():
            a, b = c1.generate(k, values[0]), generate(k, values[0])
            self.assertEqual(a["paths"], b["paths"])
            for v, w in zip(a["worlds"], b["worlds"], strict=True):
                self.assertEqual(v["old"], w["old"])
                for f, g in zip(v["firms"], w["firms"], strict=True):
                    self.assertEqual(f, {name: g[name] for name in f})
        for field in previous.keys() - {"transactions", "published"}:
            self.assertEqual(SPEC[field], previous[field])
        self.assertEqual(SPEC["fork"], FORK)

    def test_candidate_budget(self):
        for kind in FEEDBACK:
            arms = candidates(kind)
            self.assertEqual(set(arms), {"static", "auto"})
            self.assertEqual(arms["static"], arms["auto"][:BUDGET])
            self.assertEqual(len(arms["static"]), BUDGET)
            self.assertEqual(len(arms["auto"]) - EXTRA, SHARED + EXTRA)
            for rules in arms.values():
                self.assertEqual(len({law.digest for law in rules}), len(rules))

    def test_privacy(self):
        for name in (
            "difficulty",
            "tuition",
            "robot_gain",
            "assist_gain",
            "tool_cost",
            "premium",
            "experience",
            "cash",
            "orders",
            "price",
            "skill",
            "course",
        ):
            with self.assertRaises(InvalidLaw):
                policy(person=name)
        self.assertEqual(
            policy(employer=".7*course").call("employer", DEFAULTS, 0, 0, 0, 0, 100, 0),
            70,
        )

    def test_no_cent_drift(self):
        # Reproduced in development, quarter 11. Never tolerate a cent of payroll drift.
        case = generate("ordinary", 31600)
        law = Law(baseline_lock()["policies"]["models"]["Sol"])
        result = paired(case["worlds"][0], case["paths"][1], law, detail=True)
        self.assertGreaterEqual(len(result["rows"]), 11)
        for r in result["rows"]:
            self.assertEqual(
                sum(p["wages"] for p in r["residents"]),
                sum(f["wages"] for f in r["firms"]),
            )

    def test_events_and_amounts(self):
        case = generate("technology", 31501)
        law = policy(
            ".5 if rent < 1 else 0",
            "0.2*invoice if rent < 1 else 0",
            "-.15*pay if rent < 1 else -.25*pay",
        )
        w = case["worlds"][0]
        shocks = case["paths"][1]
        rows = replay(w, shocks, law, detail=True)["rows"]
        effect = triggers(rows, "auto")
        self.assertEqual(effect["trigger_quarters"], list(range(7, 21)))
        self.assertTrue(effect["changed_quarters"])
        self.assertTrue(effect["beneficiaries"] > 0)
        self.assertTrue(all(not r["changes"] for r in rows[:6]))
        for row in rows[6:]:
            for name, i, delta in row["changes"]:
                if name == "person":
                    p = row["residents"][i]
                    self.assertAlmostEqual(delta, 0.1 * p["wages"], delta=1)
                if name == "purchase":
                    self.assertEqual(delta, -row["firms"][i]["levy"])
        fixed = replay(w, shocks, law, freeze=5)["rows"]
        self.assertEqual(triggers(fixed, "frozen")["direct_cost"], 0)

    def test_cohort_budget_and_paths(self):
        dev = json.loads((ROOT / "protocol/development.json").read_text())
        self.assertEqual(dev["budget"], BUDGET)
        self.assertEqual(dev["paths"], 76032)
        self.assertEqual(dev["seeds"], SEEDS)
        for k in FEEDBACK:
            arms = candidates(k)
            for arm, label, role in [
                ("static", "pooled", "constant"),
                ("auto", "auto", "auto"),
            ]:
                trial = dev["trials"][k][label]
                self.assertEqual(len(trial["scores"]), len(arms[arm]))
                self.assertEqual(
                    arms[arm][trial["best"]].source, dev["policies"][k][role]
                )
