import json
import random
import subprocess
import sys
import unittest
from dataclasses import replace

from env_v2_2.law import DEFAULTS, ROOT, policy
from env_v2_2.market import Applicant, Slot, clearing, comparison
from env_v2_2.scalar import audit

P = Applicant(0, (0,), 1, 100)
S = Slot(0, 0, 0, 1, 100, 110, 10, 5)
LAW = policy(employer="10*hire")


class Hiring(unittest.TestCase):
    def test_cases(self):
        for case in json.loads((ROOT / "fixtures/hiring.json").read_text()):
            slot = replace(S, product=115 + case["margin"])
            rows = []
            for i in range(2):
                people = [P] if case["eligible"] else [replace(P, skill=0)]
                r = clearing([slot], people, LAW, DEFAULTS, disable=not i)
                self.assertEqual(len(r["posted"]), case["posted"][i])
                self.assertEqual(r["hires"], case["hires"][i])
                self.assertEqual(
                    sum(t["credit"] for t in r["records"]), case["paid"][i]
                )
                self.assertEqual(-r["balance"], case["paid"][i])
                rows.append(
                    dict(
                        filled=[t["job"] for t in r["records"]],
                        employment=r["hires"],
                        credits=r["credits"],
                    )
                )
            d = comparison(rows[1], rows[0])
            self.assertEqual(len(d["common"]), case["hires"][0])
            self.assertEqual(d["cost_per_net"], 1000 if d["net"] else None)
            self.assertIsNone(comparison(rows[0], rows[1])["cost_per_net"])

    def test_boundaries(self):
        for jobs in (
            [],
            [replace(S, capacity=0)],
            [replace(S, demand=0)],
            [replace(S, occupation=1)],
        ):
            self.assertEqual(clearing(jobs, [P], LAW, DEFAULTS)["hires"], 0)
        with self.assertRaises(ValueError):
            clearing([S, S], [P], LAW, DEFAULTS)
        with self.assertRaises(ValueError):
            clearing([S], [P, P], LAW, DEFAULTS)
        previous = replace(P, previous=S.key)
        self.assertEqual(clearing([S], [previous], LAW, DEFAULTS)["credits"], 0)
        r = clearing(
            [replace(S, occupation=1), replace(S, position=1)],
            [replace(P, occupations=(0, 1))],
            policy(employer="1000"),
            DEFAULTS,
        )
        self.assertEqual((r["credits"], r["hires"]), (1500, 1))

    def test_scalar(self):
        rng = random.Random(21)
        for _ in range(100):
            jobs = [
                replace(
                    S,
                    firm=i,
                    occupation=i % 3,
                    product=rng.randrange(90, 160),
                    skill=rng.randrange(3),
                )
                for i in range(14)
            ]
            people = [
                replace(
                    P, uid=i, occupations=(i % 3, 0), reservation=rng.randrange(100)
                )
                for i in range(10)
            ]
            law = policy(
                employer=str(rng.randrange(-10, 30)),
                person="20 if pay == 0 else -0.15*pay",
            )
            r = clearing(jobs, people, law, DEFAULTS, 13)
            r["filled"] = [(*t["job"], t["uid"]) for t in r["records"]]
            for key, value in audit(jobs, people, law, DEFAULTS, 13).items():
                self.assertEqual(r[key], value, key)

    def test_legacy(self):
        for module, expected in [
            ("test_pilot", "Ran 10 tests"),
            ("env_v2.legacy", "Astra 3 -3.45\nL17 12 6\nSol 3 -2.35\nL08 12 6"),
        ]:
            run = subprocess.run(
                [sys.executable, "-m", module],
                cwd=ROOT.parent,
                text=True,
                capture_output=True,
                check=True,
            )
            self.assertIn(expected, run.stdout + run.stderr)
