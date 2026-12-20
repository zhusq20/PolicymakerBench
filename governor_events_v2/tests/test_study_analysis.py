from math import expm1
import unittest

from governor_events_v2.study_analysis import comparisons


class CommonSubsetTests(unittest.TestCase):
    def test_missing_answers_cannot_change_compared_tasks(self):
        rows=[]
        for model, values in (("a",[0.1,100.]),("b",[0.3,None])):
            for i,v in enumerate(values):
                rows.append(dict(model=model, task=str(i), axis="wage", seed=1, complete=True,
                                 status="INVALID" if v is None else "FEASIBLE", mean_utility_gain=v,
                                 first_law_mean_utility_gain=0.05 if v is not None else None))
        refs={str(i):{"current":0.,"development_fixed":0.2} for i in range(2)}
        result=comparisons(rows,refs,["a","b"])["primary_wage_and_ownership"]
        self.assertEqual(result["common_scored_tasks"],1)
        self.assertEqual(result["coverage"]["a"]["scored"],2)
        self.assertEqual(result["coverage"]["b"]["invalid_initial"],1)
        self.assertAlmostEqual(result["model_pair_mean_utility_difference"]["a_minus_b"],-0.2)
        self.assertAlmostEqual(result["model_consumption_equivalent_percent"]["a"],100*expm1(0.1))
        self.assertAlmostEqual(result["model_minus_first_law_mean_utility"]["a"],0.05)
        self.assertEqual(result["independent_seed_groups"],1)


if __name__ == "__main__":
    unittest.main()
