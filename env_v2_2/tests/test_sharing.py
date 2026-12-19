import unittest
from dataclasses import replace

from env_v2_1.engine import replay as previous
from env_v2_1.law import policy as old_policy
from env_v2_2.calibrate import fit
from env_v2_2.develop import grid, program, variants
from env_v2_2.engine import replay
from env_v2_2.law import DEFAULTS, InvalidLaw, policy
from env_v2_2.market import Applicant, clearing, quote
from env_v2_2.production import contract
from env_v2_2.scalar import audit
from env_v2_2.scenarios import generate, configure


class Sharing(unittest.TestCase):
    def test_wage_and_mode(self):
        params = dict(
            productivity=1.4,
            assist_gain=0.25,
            tool_cost=0.15,
            difficulty=1,
            skill=1,
            cost=0,
            software=1,
        )
        state = dict(capital=0, experience=0, premium=0.1)
        slot = contract(0, 1000, params, state, 1, True, True, 0.5)
        self.assertEqual((slot.pay, slot.bonus), (1100, 100))
        q = quote(slot, policy(), DEFAULTS, 1, 20, False)
        self.assertEqual((q["wages"], q["margin"]), (60000, 20000))
        self.assertEqual(contract(0, 1000, params, state, 3, True, True, 0.5).bonus, 0)
        self.assertFalse(
            quote(replace(slot, bonus=200), policy(), DEFAULTS, 1, 40, False)[
                "assisted"
            ]
        )
        a = Applicant(0, (0,), 1, 1100, 1020)
        self.assertFalse(
            clearing([replace(slot, bonus=0)], [a], policy(), DEFAULTS)["hires"]
        )
        m = clearing([slot], [a], policy(), DEFAULTS)
        self.assertEqual(m["wages"], 120000)
        self.assertEqual(audit([slot], [a], policy(), DEFAULTS)["wages"], 120000)

    def test_first_use(self):
        c = generate("technology", 880)
        law = policy(".5*(1-staff)", ".8*invoice*first")
        r = replay(c["worlds"][0], c["paths"][1], law, detail=True)
        seen = set()
        repeats = 0
        for q in r["rows"]:
            for p in q["residents"]:
                if p["assisted"]:
                    self.assertEqual(p["first"], p["job"] not in seen)
                    self.assertEqual(p["tool_aid"] > 0, p["first"])
                    repeats += not p["first"]
                    seen.add(p["job"])
        self.assertTrue(seen and repeats)
        with self.assertRaises(InvalidLaw):
            policy(person="first")

    def test_dividend(self):
        c = generate("technology", 881)
        w = c["worlds"][0]
        for pooled, profit in ((0, 0), (0, 1), (1, 0), (0.15, 0.25)):
            q = replay(
                configure(w, pooled=pooled, profit_share=profit),
                c["paths"][0][:1],
                policy(),
            )["rows"][0]
            people = q["households"]
            total = q["groups"]["firms"]["payout"]
            self.assertGreater(total, 0)
            self.assertEqual(
                sum(p["profit_share"] for p in people), round(total * profit)
            )
            self.assertEqual(sum(p["dividend"] for p in people), total)
            if profit == 1:
                self.assertFalse(sum(p["dividend"] for p in people[-2:]))
            if pooled == 0:
                self.assertFalse(sum(p["equity"] for p in people[:-2]))
        for key in ("profit_share", "pooled", "wage_share"):
            with self.assertRaises(ValueError):
                configure(w, **{key: 1.1})

    def test_backwards(self):
        for kind in ("pay_cycle", "technology", "ordinary"):
            c = generate(kind, 882, wage_share=0)
            for path in c["paths"]:
                args = (c["worlds"][0], path)
                a = previous(*args, old_policy())
                b = replay(*args, policy())
                for key in (
                    "status",
                    "utility",
                    "bottom",
                    "output",
                    "employment",
                    "debt",
                ):
                    self.assertEqual(a.get(key), b.get(key))
                for x, y in zip(a["rows"], b["rows"], strict=True):
                    for key in (
                        "published",
                        "groups",
                        "budget",
                        "filled",
                        "machines",
                        "assisted",
                    ):
                        self.assertEqual(x[key], y[key])

    def test_ablation(self):
        c = generate(
            "pay_cycle",
            883,
            raises=False,
            training=False,
            fallback=False,
            matching=False,
        )
        r = replay(c["worlds"][0], c["paths"][0], policy(employer=".8*course"))
        for q in r["rows"]:
            self.assertFalse(q["courses"] or q["raises"] or q["fallback"])

    def test_search(self):
        base = grid()[139]
        self.assertEqual(program(base).digest, program(base, "technology", base).digest)
        pairs = variants("technology", base, True)
        for j in range(9):
            for side in (0, 1):
                self.assertTrue(
                    any(
                        pair[1 - side] == base
                        and pair[side][j] != base
                        and sum(x != y for x, y in zip(*pair)) == 1
                        for pair in pairs
                    ),
                    (side, j),
                )

    def test_fit(self):
        row = dict(
            delta_output=300,
            tool_cost=100,
            base_pay=1000,
            premium=0.1,
            assist_pay=1180,
            weight=1,
        )
        self.assertAlmostEqual(fit([row])["wage_share"], 0.4)
        self.assertEqual(fit([dict(row, assist_pay=1450)])["wage_share"], 1)
        for key, x in (
            ("delta_output", 50),
            ("weight", 0),
            ("assist_pay", float("nan")),
        ):
            with self.assertRaises(ValueError):
                fit([dict(row, **{key: x})])
