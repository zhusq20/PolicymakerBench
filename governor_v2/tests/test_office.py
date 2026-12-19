import unittest

from governor import office as old
from governor.adapt import STARTS, constant_law
from governor_v2.office import Market, endowments, govern, scenario
from long_horizon.agents import fixed, law

SEED = 6550101
HEAVY = constant_law(STARTS[4], 0.5)  # purchase tax 15


class Entry(unittest.TestCase):
    def test_nobody_enters_when_nobody_left(self):
        c = scenario(SEED)
        self.assertEqual(govern(c, fixed(law())), old.govern(c, fixed(law())))

    def test_same_path_until_arrival_and_entrants_build(self):
        c = scenario(SEED)
        t = c["arrival"]
        seen = []

        def watch(obs):
            seen.append(obs)
            return HEAVY if not obs["history"] else None

        new, was = govern(c, watch), old.govern(c, fixed(HEAVY))
        self.assertEqual(new[: t - 1], was[: t - 1])
        history = seen[-1]["history"]
        self.assertTrue(all(p["closed"] for p in history[t - 2]["providers"]))
        self.assertFalse(any(p["closed"] for p in history[t - 1]["providers"]))
        self.assertEqual(history[t - 2]["capacity"], 0)
        self.assertGreater(history[t + 6]["capacity"], 0)
        self.assertLess(sum(r["employment"] for r in new[t + 6 :]), sum(r["employment"] for r in was[t + 6 :]))

    def test_the_ledger_accepts_entry_only_in_the_arrival_quarter(self):
        c = scenario(SEED)
        rows = []
        audit = Market.audit

        class Keep(Market):
            def audit(self, w, r):
                rows.append((w, r))
                audit(self, w, r)

        import governor_v2.office as module

        saved, module.Market = module.Market, Keep
        try:
            govern(c, fixed(HEAVY))
        finally:
            module.Market = saved
        (w, r), t = rows[0], c["arrival"]
        with self.assertRaises(ArithmeticError):
            audit(Market(arrival=0), w, r)
        with self.assertRaises(ArithmeticError):
            audit(Market(arrival=t - 1), w, r)
        opening = r["rows"][t - 1]["ai"]["providers"][0]["opening"]
        self.assertEqual(opening["cash"], endowments(w)[0])
        opening["cash"] += 1
        with self.assertRaises(ArithmeticError):
            audit(Market(arrival=t), w, r)


if __name__ == "__main__":
    unittest.main()
