import json
import unittest
from copy import deepcopy

from env_v3.law import policy
from env_v5 import engine as old
from env_v5_1 import capital, engine
from env_v5_1.audit import audit
from env_v5_1.experiment import decompose, diagnose
from env_v5_1.protocol import conduct
from env_v5_1.scenarios import NEAR, SUPERINTELLIGENCE, configure, generate


def case(**options):
    return generate("technology", 5900100, pooled=0, ai_pooled=0, **options)


class Decisions(unittest.TestCase):
    def test_direction_and_recovery(self):
        w = case(**NEAR)["worlds"][0]
        ps = capital.initial(w)
        for p in ps:
            p.update(last_fee=20000, last_load=1)

        def offer(load):
            ps[0]["last_load"] = load
            return capital.terms(w, {"pace": 0}, ps, 2)["offers"][0]

        self.assertGreater(offer(1)["fee"], 20000)
        self.assertLess(offer(0)["fee"], 20000)
        self.assertLess(offer(0.25)["fee"], offer(0.75)["fee"])
        self.assertGreaterEqual(offer(0)["fee"], offer(0)["operating"])
        ps[1]["last_fee"] = 10000
        self.assertEqual(offer(1)["fee"], round((20000 + offer(1)["reference"]) / 2))
        self.assertLess(offer(0.5)["fee"], 20000)

    def test_counterfactual_controls(self):
        for cfg in ({"providers": 1}, {"pricing": "v5", "planning": "spot"}):
            c = case(**cfg)
            w, path = c["worlds"][0], c["paths"][0]
            law = policy(fund=".5")
            self.assertEqual(engine.replay(w, path, law), old.replay(w, path, law))

    def test_constraint_and_memory(self):
        c = case(energy_weeks=30, grid_factor=0.8, **NEAR)
        w = c["worlds"][0]
        result = engine.replay(w, c["paths"][0], policy())
        audit(w, result)
        for j, row in enumerate(result["rows"]):
            ai = row["ai"]
            self.assertLessEqual(sum(p["target"] for p in ai["providers"]), ai["grid"])
            for p in ai["providers"]:
                self.assertEqual(len(p["signals"]), min(4, j + 1))
        bad = deepcopy(result)
        bad["rows"][5]["ai"]["providers"][0]["signals"] = (0,)
        with self.assertRaises(ArithmeticError):
            audit(w, bad)

    def test_capital_limits(self):
        for options in (
            {"reinvest": False},
            {"expand": False},
            {"finance": 0},
            {"energy_weeks": 0},
            {"initial_weeks": 0},
        ):
            c = case(**options)
            w = c["worlds"][0]
            r = engine.replay(w, c["paths"][1], policy())
            audit(w, r)
            for row in r["rows"]:
                for a in row["ai"]["providers"]:
                    self.assertLessEqual(
                        a["investment"], a["depreciation"] if "expand" in options else 0
                    )
        self.assertEqual(capital.supported_weeks((1, 3, 5, 7), 100, 90), 1)
        self.assertEqual(capital.supported_weeks((1, 3, 5, 7), 100, 100), 0)

    def test_public_fund_and_switching(self):
        c = case(
            coverage=1, spare=0, build=4, heterogeneity=0.1, switch_cost=100, horizon=40
        )
        w = c["worlds"][0]
        r = engine.replay(w, c["paths"][0], policy(fund=".5"))
        audit(w, r)
        self.assertGreater(sum(x["ai"]["subscription"] for x in r["rows"]), 0)
        self.assertGreater(sum(x["ai"]["online"] for x in r["rows"]), 0)
        self.assertEqual(r["rows"][-1]["ai"]["closing"]["projects"], ())

    def test_replay_and_bridges(self):
        c = case(**SUPERINTELLIGENCE)
        w = c["worlds"][0]
        paths = engine.submission(policy().source, w, c["paths"])
        self.assertEqual(paths[0]["rows"][:5], paths[1]["rows"][:5])
        self.assertEqual(paths, engine.submission(policy().source, w, c["paths"]))
        for path, r in zip(c["paths"], paths, strict=True):
            audit(w, r)
            other = old.replay(w, path, policy())
            pieces = decompose(diagnose(w, r), diagnose(w, other))
            self.assertAlmostEqual(
                pieces["depreciation"] + pieces["stock"], pieces["investment"]
            )

    def test_policy_protocol(self):
        def respond(messages):
            text = messages[1]["content"]
            self.assertIn("最近4季", text)
            self.assertIn("售罄", text)
            for hidden in ("5900100", "signals", "closure", "threshold", "pace"):
                self.assertNotIn(hidden, text)
            return json.dumps({"law": json.loads(policy().source), "note": ""})

        result = conduct(case(), "legacy", "ai", respond, sequential=True)
        self.assertIsNotNone(result["score"])
        self.assertEqual(len(result["calls"]), 7)

    def test_bad_options(self):
        w = case()["worlds"][0]
        for k, v in (
            ("pricing", "bad"),
            ("planning", "bad"),
            ("memory", False),
            ("memory", 0),
        ):
            with self.assertRaises(ValueError):
                configure(w, **{k: v})
