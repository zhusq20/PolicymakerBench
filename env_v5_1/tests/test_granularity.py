import unittest
from types import SimpleNamespace

from env_v3.law import policy
from env_v5_1 import engine
from env_v5_1.granularity.model import Exchange, replay
from env_v5_1.scenarios import SUPERINTELLIGENCE, generate


class Contract(unittest.TestCase):
    @staticmethod
    def quote(d, cap=22100, block=1, **options):
        slot = SimpleNamespace(firm=0, order_cents=cap, ai_week_cents=10000, product=50)
        terms = {
            "ticks_per_week": d,
            "q": 1,
            "order_block": block,
            "offers": [{"fee": x} for x in (1142, 1001, 1027)],
        }
        return Exchange.best(slot, terms, 0.1, (), 0, **options)

    def test_minimum_and_window(self):
        for d, expected in ((1, 3), (5, 12), (40, 89)):
            order = self.quote(d)
            self.assertEqual(order["service_weeks"], expected)
            self.assertEqual(order["sales"], 22100)
            self.assertEqual(self.quote(d, cap=20000)["service_weeks"], 2 * d)
            self.assertEqual(
                self.quote(d, cap=150000, late=True)["service_weeks"], 10 * d
            )
            self.assertEqual(self.quote(d, cap=150000)["sales"], 130000)
            self.assertIsNone(self.quote(d, grid=expected - 1))
            self.assertIsNone(self.quote(d, left=[0, 0, expected - 1]))

    def test_invoice_and_supply_grid(self):
        order = self.quote(40, left=[100, 51, 100])
        self.assertEqual(order["mix"], (0, 51, 38))
        bill = round(1001 * 51 / 40) + round(1027 * 38 / 40)
        self.assertEqual(order["invoice"], bill)
        self.assertEqual(order["levy"], round(0.1 * bill))
        self.assertEqual(
            self.quote(40, block=40, left=[100, 51, 100])["mix"], (0, 51, 69)
        )
        self.assertEqual(self.quote(40, block=8)["service_weeks"], 96)


class Ledger(unittest.TestCase):
    def setUp(self):
        c = generate("technology", 5900100, pooled=0, ai_pooled=0, **SUPERINTELLIGENCE)
        self.w = c["worlds"][0]
        self.paths = c["paths"]

    def test_bridge_and_public_finance(self):
        w = dict(self.w, spare=0, build=4)
        law = policy(fund=".5", purchase=".1")
        original = engine.replay(w, self.paths[1], law)
        for row in original["rows"]:
            for a in row["ai"]["providers"]:
                del a["old_test"], a["old_need"]
        self.assertEqual(replay(w, self.paths[1], law, 1), original)
        for d in (5, 40):
            left, right = [replay(w, path, law, d) for path in self.paths]
            self.assertEqual(left["rows"][:5], right["rows"][:5])
            for x in right["rows"]:
                a = x["ai"]
                self.assertAlmostEqual(
                    a["used"], sum(j["weeks"] for j in x["order_book"])
                )
                self.assertAlmostEqual(a["energy_used"], a["per_week"] * a["used"])
                self.assertAlmostEqual(a["fee"] * a["used"], a["revenue"])
                self.assertLessEqual(
                    sum(p["target"] for p in a["providers"]), a["grid"] + 1e-8
                )
                self.assertTrue(
                    all(
                        abs(j["weeks"] * d - round(j["weeks"] * d)) < 1e-8
                        for j in x["order_book"]
                    )
                )

    def test_no_power_and_bad_parameters(self):
        path = self.paths[0]
        r = replay(dict(self.w, energy_weeks=0), path, policy(), 40)
        self.assertTrue(all(x["ai"]["used"] == 0 for x in r["rows"]))
        for d in (0, 0.2, True):
            with self.assertRaises(ValueError):
                replay(self.w, path, policy(), d)
        with self.assertRaises(ValueError):
            replay(self.w, path, policy(), 40, order_ticks=3)
        with self.assertRaises(ValueError):
            replay(dict(self.w, partial=True), path, policy(), 40)


if __name__ == "__main__":
    unittest.main()
