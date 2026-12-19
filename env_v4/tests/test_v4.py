import copy
import json
import unittest
from dataclasses import replace

from env_v3.law import DEFAULTS, policy
from env_v3_1.score import PROFILES, evaluate
from env_v4 import capital
from env_v4.audit import audit
from env_v4.engine import replay, submission
from env_v4.production import Order, machine, quote
from env_v4.protocol import conduct, prompt
from env_v4.scenarios import NEAR, SUPERINTELLIGENCE, challenge, configure, generate


def example(**changes):
    return generate("technology", 87008, **changes)


class Production(unittest.TestCase):
    def setUp(self):
        self.slot = Order(
            0,
            0,
            1,
            1,
            100,
            200,
            0,
            assisted=300,
            tool=1,
            order_cents=260000,
            ai_week_cents=20000,
        )
        self.terms = {"fee": 2000}

    def test_fixed_orders(self):
        for late in [False, True]:

            def sale(x, late=late):
                return machine(
                    replace(self.slot, ai_week_cents=x),
                    self.terms,
                    policy(),
                    DEFAULTS,
                    late,
                )

            base, high = sale(20000), sale(100000)
            self.assertEqual(base["sales"], high["sales"])
            self.assertEqual(high["service_weeks"], 2 if late else 3)
            self.assertLess(high["invoice"], base["invoice"])
            self.assertEqual(sale(10000)["sales"], 100000 if late else 130000)

    def test_staff_cap(self):
        for hours in (20, 40):
            s = replace(self.slot, order_cents=90000)
            self.assertEqual(
                quote(s, policy(), DEFAULTS, 13, hours, True)["sales"], 90000
            )

    def test_software_and_hardware(self):
        w = example(energy_weeks=312)["worlds"][0]
        p = capital.initial(w)

        def offer(**kwargs):
            return capital.terms(configure(w, **kwargs), {"pace": 1}, p, 9)

        base = offer(chip_growth=0.0, software_growth=0.0)
        h = offer(chip_growth=0.49, software_growth=0.0)
        a = offer(chip_growth=0.0, software_growth=1.0)
        self.assertEqual(base["capacity"], h["capacity"])
        self.assertLess(h["fee"], base["fee"])
        self.assertEqual(a["capacity"], base["capacity"] * 2)
        self.assertAlmostEqual(a["per_week"], 0.5)

    def test_legacy_capacity_limit(self):
        # No new hardware trend, all capacity measured in standard units.
        w = example(
            wear=0.0,
            energy_weeks=42,
            grid_factor=1.0,
            software_growth=0.0,
            chip_growth=0.0,
        )["worlds"][0]
        p = capital.initial(w)
        for qty in [0, 3, 39, 78]:
            p.update(stock=qty * 100 * w["unit_cost"], compute=qty)
            self.assertEqual(
                capital.terms(w, {"pace": 1}, p, 9)["capacity"], min(42, qty)
            )

    def test_no_investment(self):
        c = example(reinvest=False, wear=0.0, software_growth=0.0, chip_growth=0.49)
        result = replay(c["worlds"][0], c["paths"][1], policy())
        audit(c["worlds"][0], result)
        self.assertTrue(
            all(
                r["ai"]["capacity"] == 39 and not r["ai"]["investment"]
                for r in result["rows"]
            )
        )

    def test_greenfield(self):
        c = example(spare=0, build=4, finance=1.0, coverage=1.0)
        w = c["worlds"][0]
        result = replay(w, c["paths"][1], policy(fund="1"))
        audit(w, result)
        rows = result["rows"]
        first = rows[0]["ai"]["closing"]["projects"][0]
        self.assertEqual(first[0], 5)
        self.assertTrue(all(r["ai"]["opening"]["room"] == 39 for r in rows[:4]))
        self.assertAlmostEqual(rows[4]["ai"]["opening"]["room"], 39 + first[2])
        self.assertFalse(rows[-1]["ai"]["closing"]["projects"])

    def test_no_grid_or_no_capital(self):
        for cond in ({"energy_weeks": 0}, {"initial_weeks": 0}, {"coverage": 0.0}):
            c = example(**cond)
            r = replay(c["worlds"][0], c["paths"][1], policy())
            audit(c["worlds"][0], r)
            self.assertFalse(any(x["machines"] for x in r["rows"]))

    def test_opex_and_price(self):
        w = example()["worlds"][0]

        def t(**kw):
            return capital.terms(configure(w, **kw), {"pace": 0}, capital.initial(w), 1)

        self.assertEqual(t()["operating"], 2192)
        self.assertGreater(t(energy_price=2)["operating"], t()["operating"])
        self.assertEqual(t(unit_cost=5200)["operating"], t()["operating"])
        self.assertGreater(t(unit_cost=5200)["fee"], t()["fee"])

    def test_configuration(self):
        for option in (
            {"coverage": 1.01},
            {"build": 0},
            {"energy_price": -0.3},
            {"software_growth": float("nan")},
            {"fee": 720},
        ):
            with self.assertRaises(ValueError):
                example(**option)


class Protocol(unittest.TestCase):
    def test_paired_histories_and_scores(self):
        for settings in (NEAR, SUPERINTELLIGENCE, {"horizon": 40}):
            c = example(**settings)
            w = c["worlds"][0]
            for profile in PROFILES:
                pair = submission(policy().source, w, c["paths"], profile=profile)
                self.assertEqual(pair[0]["rows"][:5], pair[1]["rows"][:5])
                for r in pair:
                    audit(w, r, profile)
                self.assertIsNotNone(evaluate(w, pair, profile))

    def test_no_future_leak(self):
        for shock in ("home", "orders"):
            c = challenge(87009, "energy_weeks", shock)[0]
            w = c["worlds"][0]
            msg = prompt(w, "legacy", shock)[1]["content"]
            for key in ("closure", "87009", "threshold", "seed", "pace"):
                self.assertNotIn(key, msg)
            a = json.dumps({"law": json.loads(policy().source), "note": ""})
            single, revision = [
                conduct(c, "legacy", shock, lambda _, a=a: a, sequential=k)
                for k in (False, True)
            ]
            self.assertEqual(len(revision["calls"]), 7)
            self.assertEqual(single["score"], revision["score"])
            self.assertEqual(
                revision["paths"][0]["rows"][:5], revision["paths"][1]["rows"][:5]
            )

    def test_illegal(self):
        c = example()
        self.assertEqual(
            submission("{}", c["worlds"][0], c["paths"])[0]["status"], "INVALID"
        )

    def test_corruption(self):
        c = example()
        w = c["worlds"][0]
        r = replay(w, c["paths"][1], policy())
        for field in ("energy_used", "cost", "revenue", "investment"):
            bad = copy.deepcopy(r)
            bad["rows"][0]["ai"][field] += 1
            with self.assertRaises(ArithmeticError):
                audit(w, bad)
