import unittest

from env_v4.scenarios import technical
from governor.adapt import STARTS, constant_law, piece_agent
from governor.office import govern, scenario
from long_horizon import office as old
from long_horizon.agents import fixed, law

SEED = 6550100


class Office(unittest.TestCase):
    def test_without_arrival_it_is_the_long_horizon_path(self):
        new = govern(scenario(SEED, arrives=False), fixed(law()))
        world, path, _ = old.scenario(SEED, "R")
        self.assertEqual([r["utility"] for r in new], [r["utility"] for r in old.govern(world, path, fixed(law()))])

    def test_indices_are_continuous_and_the_stage_changes(self):
        c = scenario(SEED)
        t = c["arrival"]
        before, at, after = (technical(c["worlds"][q - 1], c["path"][q - 1], q) for q in (t - 1, t, t + 1))
        self.assertEqual((before["coverage"], at["coverage"]), (0.6, 1.0))
        self.assertEqual(c["worlds"][t - 1]["productivity"], c["speed"])
        for k in ("hardware", "algorithm", "electricity"):
            # one quarter of growth at the new rate, never a jump
            self.assertLess(at[k] / before[k], 1.07)
            self.assertAlmostEqual(after[k] / at[k], at[k] / before[k], delta=0.01)
        self.assertEqual(c["worlds"][: t - 1], [c["world"]] * (t - 1))

    def test_same_path_until_arrival(self):
        c = scenario(SEED)
        a = govern(c, fixed(law()))
        b = govern(scenario(SEED, arrives=False), fixed(law()))
        t = c["arrival"]
        self.assertEqual([r["utility"] for r in a[: t - 1]], [r["utility"] for r in b[: t - 1]])
        self.assertNotEqual(a[t - 1]["utility"], b[t - 1]["utility"])

    def test_amendment_on_the_arrival_date_passes_the_ledger(self):
        c = scenario(SEED)
        record = govern(c, piece_agent(dict(before=STARTS[2], after=STARTS[4]), 0.5, c["arrival"]))
        self.assertEqual((record[-1]["amended"], record[-1]["in_office"]), (1, 1))
        self.assertEqual({r["status"] for r in record}, {"FEASIBLE"})

    def test_dates_and_speeds_differ_by_seed(self):
        cases = [scenario(s) for s in range(SEED, SEED + 12)]
        self.assertGreater(len({c["arrival"] for c in cases}), 6)
        self.assertGreater(len({c["speed"] for c in cases}), 2)
        self.assertNotEqual(constant_law(STARTS[0], 0.5), constant_law(STARTS[2], 0.5))


if __name__ == "__main__":
    unittest.main()
