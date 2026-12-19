import json
import unittest
from copy import deepcopy

from env_v3.law import policy
from env_v3_1.score import PROFILES, evaluate
from env_v4 import engine as old
from env_v4.production import Order
from env_v4.scenarios import generate as old_generate
from env_v5 import capital
from env_v5.audit import audit
from env_v5.engine import replay, submission
from env_v5.orders import best
from env_v5.protocol import compare_policies, conduct, prompt
from env_v5.scenarios import NEAR, SUPERINTELLIGENCE, configure, generate


def case(**spec):
    return generate("technology", 5900117, **spec)


def run(c, law=None, **options):
    w = c["worlds"][0]
    result = replay(w, c["paths"][1], law or policy(), **options)
    audit(w, result)
    return result["rows"]


class Orders(unittest.TestCase):
    def setUp(self):
        self.slot = Order(
            0, 0, 0, 1, 100, 200, 0, order_cents=60000, ai_week_cents=10000
        )
        self.market = {
            "offers": [{"fee": p, "task": (1,)} for p in (900, 1000, 1100)],
            "partial": False,
            "q": 1,
        }

    def test_split_and_combined_tax(self):
        t = best(self.slot, self.market, 0.25, (), 0, [2, 3, 5], 6)
        self.assertEqual(t["mix"], (2, 3, 1))
        self.assertEqual((t["invoice"], t["levy"], t["margin"]), (5900, 1475, 52625))
        self.assertIsNone(best(self.slot, self.market, 0, (), 0, [2, 3, 5], 5))
        self.market["partial"] = True
        t = best(self.slot, self.market, 0, (), 0, [2, 3, 5], 5)
        self.assertEqual(t["mix"], (2, 3, 0))
        self.assertEqual(t["sales"], 50000)

    def test_productivity_and_switching(self):
        self.market["offers"][2]["task"] = (2,)
        t = best(self.slot, self.market, 0, (), 0)
        self.assertEqual(t["mix"], (0, 0, 3))
        stay = best(self.slot, self.market, 0, (0,), 3000)
        self.assertEqual(stay["mix"], (6, 0, 0))
        switch = best(self.slot, self.market, 0, (0,), 100)
        self.assertEqual(switch["imports"], 100)
        self.assertEqual(switch["margin"], 56600)
        late = best(self.slot, self.market, 0, (), 0, late=True)
        self.assertEqual(late["sales"], round(60000 * 10 / 13))

    def test_rival_pressure(self):
        w = case()["worlds"][0]
        providers = capital.initial(w)
        for p in providers:
            p.update(last_load=1, last_fee=10000)

        def first():
            return capital.terms(w, {"pace": 0}, providers, 2)["offers"][0]

        high = first()
        self.assertEqual(high["fee"], high["reference"])
        providers[1]["last_load"] = 0.1
        low = first()
        self.assertLess(low["fee"], high["fee"])
        self.assertGreaterEqual(low["fee"], low["operating"])
        w["response"] = 0
        self.assertEqual(first()["fee"], high["fee"])


class Economy(unittest.TestCase):
    def test_paired_endowments(self):
        for preset in (NEAR, SUPERINTELLIGENCE):
            ref = old_generate("technology", 5900117, **preset)
            c = case(**preset)
            self.assertEqual(c["paths"], ref["paths"])
            w = c["worlds"][0]
            self.assertEqual({k: w[k] for k in ref["worlds"][0]}, ref["worlds"][0])
            p = capital.initial(w)
            self.assertEqual(len({id(x) for x in p}), 3)
            self.assertEqual(
                sum(x["stock"] for x in p), 100 * w["initial_weeks"] * w["unit_cost"]
            )
            self.assertEqual(sum(x["room"] for x in p), w["initial_weeks"] + w["spare"])

    def test_single_provider_reproduces_v4(self):
        law = policy(fund=".5", purchase=".2", owner=".3*div")
        for preset in (NEAR, SUPERINTELLIGENCE):
            c = case(providers=1, **preset)
            ref = old_generate("technology", 5900117, **preset)
            old_rows = old.replay(ref["worlds"][0], ref["paths"][1], law)["rows"]
            for r, v4 in zip(run(c, law), old_rows, strict=True):
                for k in ("households", "budget", "net_output", "published", "events"):
                    self.assertEqual(r[k], v4[k])
                for k in (
                    "used",
                    "requested",
                    "investment",
                    "profit",
                    "revenue",
                ):
                    self.assertEqual(r["ai"][k], v4["ai"][k])
                closing = r["ai"]["providers"][0]["closing"]
                for key, value in v4["ai"]["closing"].items():
                    self.assertEqual(closing[key], value)

    def test_shared_grid_and_replay(self):
        c = case(
            **SUPERINTELLIGENCE, energy_weeks=17, heterogeneity=0.1, switch_cost=100
        )
        rows = run(c)
        self.assertEqual(rows, run(c))
        self.assertTrue(any(j["switching"] for r in rows for j in r["order_book"]))
        for r in rows:
            ai = r["ai"]
            self.assertLessEqual(sum(p["used"] for p in ai["providers"]), ai["grid"])
            self.assertLessEqual(
                sum(p["energy_used"] for p in ai["providers"]), ai["electricity"] + 1e-8
            )
            self.assertTrue(1 / 3 - 1e-9 <= ai["hhi"] <= 1)

    def test_public_capital(self):
        rows = run(case(coverage=1, spare=0, build=4, horizon=40), policy(fund="1"))
        ai = rows[0]["ai"]
        self.assertGreater(ai["subscription"], 0)
        self.assertEqual(ai["public_payout"], 0)
        for a in ai["providers"]:
            self.assertEqual(a["closing"]["public"], a["subscription"])
        self.assertTrue(all(r["ai"]["opening"]["room"] == 39 for r in rows[:4]))
        self.assertGreater(rows[4]["ai"]["opening"]["room"], 39)
        self.assertGreater(sum(r["ai"]["public_payout"] for r in rows), 0)
        self.assertFalse(rows[-1]["ai"]["closing"]["projects"])
        self.assertEqual(capital.apportion(5, [2, 0, 4]), [2, 0, 3])

    def test_no_sales(self):
        for spec in ({"energy_weeks": 0}, {"initial_weeks": 0}, {"coverage": 0}):
            for r in run(case(**spec)):
                self.assertEqual(r["machines"], 0)
                for k in ("hhi", "margin", "fee"):
                    self.assertIsNone(r["ai"][k])
        self.assertFalse(any(r["machines"] for r in run(case(), technology=False)))

    def test_audit_catches_corruption(self):
        c = case()
        w = c["worlds"][0]
        r = replay(w, c["paths"][1], policy())
        for field in ("revenue", "cost", "used", "subscription", "energy_used"):
            bad = deepcopy(r)
            bad["rows"][0]["ai"]["providers"][0][field] += 1
            with self.assertRaises(ArithmeticError):
                audit(w, bad)
        j = next(b for b in r["rows"][0]["order_book"] if b["machine"])
        j["mix"] = (0, 0, 0)
        with self.assertRaises(ArithmeticError):
            audit(w, r)

    def test_invalid_configuration(self):
        w = case()["worlds"][0]
        for k, v in (
            ("providers", 2),
            ("response", 2),
            ("switch_cost", -1),
            ("heterogeneity", 1),
            ("heterogeneity", float("nan")),
            ("partial", 1),
            ("unknown", 0),
        ):
            with self.assertRaises(ValueError):
                configure(w, **{k: v})


class Protocol(unittest.TestCase):
    def test_revisions_and_isolation(self):
        c = case()
        w = c["worlds"][0]

        def respond(messages):
            self.assertEqual(len(messages), 2)
            for k in ("5900117", "threshold", "closure", "pace", "households"):
                self.assertNotIn(k, messages[1]["content"])
            return json.dumps({"law": json.loads(policy().source), "note": ""})

        self.assertIn("3家独立", prompt(w, "legacy")[1]["content"])
        trial = conduct(c, "legacy", "ai", respond, sequential=True)
        self.assertEqual(len(trial["calls"]), 7)
        self.assertIn('"price_cv"', trial["calls"][1]["messages"][1]["content"])
        self.assertIn('"hhi"', trial["calls"][1]["messages"][1]["content"])
        comparison = compare_policies(c, "legacy", "ai", respond)
        self.assertEqual(len(comparison["calls"]), 2)
        self.assertEqual(comparison["local_cev"], {1: 0, 3: 0})
        self.assertEqual(comparison["scores"][3][3], trial["score"])

    def test_profiles(self):
        c = case(**SUPERINTELLIGENCE)
        w = c["worlds"][0]
        for profile in PROFILES:
            pair = submission(policy().source, w, c["paths"], profile=profile)
            self.assertEqual(pair[0]["rows"][:5], pair[1]["rows"][:5])
            for r in pair:
                audit(w, r, profile)
            self.assertIsNotNone(evaluate(w, pair, profile))
        self.assertIsNone(evaluate(w, submission("{}", w, c["paths"])))
