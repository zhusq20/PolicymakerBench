import json
import unittest

from env_v2_2.engine import (
    W,
    check,
    firm_close,
    initial,
    liquidation,
    paired,
    quarter,
    replay,
    treasury,
)
from env_v2_2.law import DEFAULTS, InvalidLaw, Law, money, person, policy
from env_v2_2.market import preference
from env_v2_2.scenarios import FORK, generate


class Dynamics(unittest.TestCase):
    def setUp(self):
        case = generate("pay_cycle", 410)
        self.world = case["worlds"][0]
        self.a, self.b = case["paths"]
        self.law = policy(person="-(0.1 if wage < 900 else 0.35)*pay")

    def test_two_balance_sheets(self):
        a = firm_close(500, 1000, 250, True, 30, 1, 300)
        self.assertEqual(
            a,
            dict(
                profit=200,
                depreciation=50,
                payout=160,
                retained=40,
                cash=290,
                capital=1250,
                invest=300,
            ),
        )
        b = firm_close(a["cash"], a["capital"], 162, True, 30, 1, 300)
        self.assertEqual(
            b,
            dict(
                profit=100,
                depreciation=62,
                payout=80,
                retained=20,
                cash=72,
                capital=1488,
                invest=300,
            ),
        )
        for cash, orders, gain, finance, expected in [
            (500, True, 30, 0.5, 0),
            (1000, True, 30, 0.5, 300),
            (2000, True, 30, 0.5, 300),
            (500, False, 30, 1, 0),
            (500, True, 12, 1, 0),
        ]:
            self.assertEqual(
                firm_close(cash, 1000, 250, orders, gain, finance, 300)["invest"],
                expected,
            )
        a, b = [
            replay(self.world, self.a[:2], policy(owner=x), detail=True)["rows"][0]
            for x in ("0", "0.35*div")
        ]
        self.assertEqual(a["firms"], b["firms"])
        self.assertNotEqual(a["budget"], b["budget"])
        self.assertEqual(
            sum(f["payout"] for f in a["firms"]),
            sum(p["dividend"] for p in a["residents"]),
        )

    def test_duration_hours_and_demand(self):
        people, firms = initial(self.world)
        gov = dict(debt=0, assets=0)
        for q in (1, 2, 3):
            shock = dict(self.a[0], orders=0 if q < 3 else 1, closure=-1)
            r = quarter(
                self.world,
                shock,
                policy(),
                DEFAULTS,
                people,
                firms,
                gov,
                1,
                q,
                "duration",
            )
            for p in people[:-2]:
                self.assertEqual(p["duration"], q if p["job"] is None else 0)
            self.assertEqual(r["failed"], 20 if q < 3 else 20 - r["employment"])
        self.assertTrue(any(p["job"] is not None for p in people))
        self.assertEqual(
            preference(
                policy(person="500 if pay==500 else 0"), DEFAULTS, 1000, 1000, 1, W, 100
            ),
            20,
        )
        # Make only the 20-hour offer attractive, without a non-work payment.
        part = policy(person="0 if pay == 0 else (800 if pay < 700 else 0)")
        r = replay(self.world, self.a[:1], part, detail=True)["rows"][0]
        self.assertGreater(r["part_time"], 0)
        self.assertFalse(any(p["searching"] for p in r["residents"] if p["hours"]))
        paths = [replay(self.world, self.a, policy(person=x)) for x in ("0", "600")]
        self.assertNotEqual(*(r["rows"][0]["consumption"] for r in paths))
        self.assertNotEqual(*(r["rows"][1]["orders"] for r in paths))

    def test_terminal_and_debt(self):
        service = money(30, W) * 2
        self.assertEqual(treasury(1000, service, 0, 2)["debt"], 1005)
        for sale in (0, 10000):
            for defer in (0, 5000):
                gov = treasury(
                    0, service, 5000, 2, deferred=defer, sale=sale, assets=10000
                )
                self.assertEqual(
                    gov["assets"] - gov["debt"] - gov["due"] + gov["rebate"], 5000
                )
                self.assertEqual(
                    sum(liquidation(gov, [0, defer], [0, 0], [0, 0]))
                    + gov["rebate"]
                    + 5000
                    - defer,
                    10000,
                )
        gov = treasury(0, service, 5000, 2)
        self.assertEqual(liquidation(gov, [0, 0], [0, 0], [0, 0]), [-2500, -2500])
        self.assertEqual(
            replay(self.world, self.a, policy(person="9999"))["status"], "DEBT_LIMIT"
        )
        r = replay(
            dict(self.world, defer=0.5), self.a[:2], policy(person="100"), detail=True
        )
        first, last = r["rows"]
        self.assertGreater(first["budget"]["due"], 0)
        self.assertEqual(first["budget"]["due"], last["budget"]["paid_due"])

    def test_access_and_amounts(self):
        law = policy(person="0.1*pay if u > 0.2 else 0")
        for u, expected in [(0.19, 0), (0.2, 0), (0.21, 13000)]:
            for k in (1, 2):
                self.assertEqual(
                    person(law, dict(DEFAULTS, u=u), 100, k * 100, 1, W), k * expected
                )
        for field in [
            "future",
            "scenario",
            "cost",
            "profit",
            "q",
            "current_u",
            "invoice",
            "pay.real",
            "__import__('os')",
            "1 if u else shock",
            "1e999",
        ]:
            with self.assertRaises(InvalidLaw):
                policy(person=field)
        with self.assertRaises(InvalidLaw):
            Law('{"person":"0","person":"1"}')
        with self.assertRaises(AttributeError):
            self.law.source = "{}"
        self.assertEqual(
            replay(self.world, self.a, policy(person="1/0"))["status"], "INVALID"
        )

    def test_lags_and_replay(self):
        def run(shocks):
            return paired(self.world, shocks, self.law, detail=True)

        a, b = run(self.a), run(self.b)
        self.assertEqual((b, a), (run(self.b), run(self.a)))
        self.assertEqual(a["rows"][:FORK], b["rows"][:FORK])
        self.assertEqual(a["rows"][0]["read"], DEFAULTS)
        self.assertEqual(a["rows"][FORK]["read"], b["rows"][FORK]["read"])
        self.assertNotEqual(a["rows"][FORK + 1]["read"], b["rows"][FORK + 1]["read"])
        frozen = replay(self.world, self.a, self.law, freeze=FORK)
        for i, row in enumerate(a["rows"]):
            self.assertEqual(
                row["read"], DEFAULTS if i == 0 else a["rows"][i - 1]["published"]
            )
            self.assertEqual(row["counterfactual"]["net"], 0)
            if i >= FORK:
                self.assertEqual(frozen["rows"][i]["read"], a["rows"][FORK]["read"])
            for name, uid, trace, amount in row["events"]:
                if name == "person":
                    self.assertEqual(trace[0][1], i > FORK)
                    w = row["residents"][uid]["wages"]
                    self.assertAlmostEqual(
                        amount, -w * (0.1 if i > FORK else 0.35), delta=1
                    )
        self.assertNotEqual(frozen["utility"], a["utility"])
        self.assertEqual(json.loads(json.dumps(a))["law"], self.law.digest)

    def test_tolerance(self):
        check("test", 3, "float", 1.0, -1.000000001)
        for terms in ((1000000000, -999999999), (1.0, -1.01)):
            with self.assertRaisesRegex(ArithmeticError, "test.*3.*balance"):
                check("test", 3, "balance", *terms)

    def test_locked_submission(self):
        from env_v2_2.engine import submission

        paths = [self.a, self.b]
        answers = submission(self.law.source, self.world, paths)
        self.assertEqual({r["law"] for r in answers}, {self.law.digest})
        self.assertEqual(
            [r["status"] for r in submission("{}", self.world, paths)], ["INVALID"] * 2
        )

    def test_terminal_conservation(self):
        world = dict(self.world, assets=2200000)
        shocks = self.a[:2]
        last = dict(shocks[-1], sale=world["assets"])
        baseline = replay(world, shocks, policy(), detail=True)
        sale = replay(world, [shocks[0], last], policy(), detail=True)
        self.assertAlmostEqual(baseline["utility"], sale["utility"], delta=1e-8)
        self.assertEqual(sale["rows"][-1]["budget"]["assets"], 0)
        # A universal grant financed by final borrowing is paid back at liquidation.
        for x in [0, 1]:
            a = replay(
                dict(world, defer=x), shocks[:1], policy(person="300"), detail=True
            )
            self.assertEqual(a["status"], "FEASIBLE")
            self.assertGreater(a["debt"] + a["rows"][0]["budget"]["due"], 0)
            b = replay(world, shocks[:1], policy(), detail=True)
            self.assertAlmostEqual(a["utility"], b["utility"], delta=1e-6)
