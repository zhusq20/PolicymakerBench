import unittest
from statistics import fmean

from env_v6.law import policy
from env_v7.protocol import submission as v7
from env_v8.market import Market
from env_v8.protocol import submission
from mechanism_panel.scenarios import tasks

META, CASES = tasks([6550200])  # an ownership pair, R01 concentrated and R02 pooled


def utility(paths):
    return [p["utility"] for p in paths]


class V8(unittest.TestCase):
    def replay(self, task, law, **options):
        case = CASES[task]
        return submission(law.source, case["worlds"][0], case["paths"], **options)

    def old(self, task, law):
        case = CASES[task]
        return v7(law.source, case["worlds"][0], case["paths"])

    def test_current_law_is_unchanged(self):
        for task in ("R01", "F02"):
            new = self.replay(task, policy())
            self.assertEqual(utility(new), utility(self.old(task, policy())))
            self.assertTrue(all(row["payout"]["burden"] == 0.3 for p in new for row in p["rows"]))

    def test_zero_elasticity_is_v7(self):
        law = policy(owner="0.35*div", purchase="3 if staff == 0 else 0")
        new = self.replay("R01", law, market=Market(elasticity=0))
        self.assertEqual(utility(new), utility(self.old("R01", law)))

    def test_higher_tax_lowers_payout(self):
        paths = self.replay("R01", policy(owner="0.35*div"))
        self.assertEqual({p["status"] for p in paths}, {"FEASIBLE"})
        for row in paths[0]["rows"]:
            self.assertAlmostEqual(row["payout"]["burden"], 0.45, places=5)
            self.assertLess(row["payout"]["firms"], 0.8)

    def test_cap_no_longer_best_where_ownership_is_pooled(self):
        low, cap = (fmean(utility(self.replay("R02", policy(owner=f"{r}*div")))) for r in (0.05, 0.35))
        self.assertGreater(low, cap)


if __name__ == "__main__":
    unittest.main()
