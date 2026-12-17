from pathlib import Path
import unittest

import numpy as np
import pandas as pd

import prepare
import replay
import score

BASE = Path(__file__).resolve().parent


class TestRobots(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c, cls.o = replay.load(BASE / "data")
        cls.pred = pd.read_csv(BASE / "results/predictions.csv")
        cls.main = score.evaluate(BASE / "data", BASE / "results").query(
            "run=='main' and model=='sim'"
        )

    def test_first_in_panel(self):
        # A missing baseline may not move an event to the second purchase.
        df = pd.DataFrame({"firmid": ["a", "a", "b", "b"], "srobot": [2, 1, None, 1]})
        self.assertEqual(prepare.first_records(df, "srobot").index.tolist(), [0, 3])

    def test_classification(self):
        a = replay.classify(
            np.array([0.9, 1.2, 1.1, 1, 1.2]), np.array([1.4, 1.1, 0.7, 1.2, 1]), 0
        )
        self.assertEqual(a.tolist(), [0, 1, 2, 2, 2])
        self.assertEqual(
            replay.classify(
                np.array([0.95, 1.05]), np.array([1.4, 1.3]), 0.05
            ).tolist(),
            [2, 2],
        )

    def test_industry_prices(self):
        self.assertAlmostEqual(prepare.inflation(37, 2007, 2009), 1.015 * 0.999)
        self.assertAlmostEqual(prepare.inflation(0, 2008, 2010), 0.946 * 1.055)
        self.assertAlmostEqual(prepare.inflation(40, 2000, 2002), 0.987 * 0.978)

    def test_cohort(self):
        p = self.pred.query("run=='main' and model=='sim'")
        self.assertEqual(p.case.nunique(), 338)
        self.assertEqual(
            self.main.t.value_counts().sort_index().tolist(), [77, 80, 79, 54]
        )
        self.assertEqual(
            self.main.actual.value_counts().sort_index().tolist(), [94, 170, 26]
        )
        self.assertEqual(((self.main.jobs < 1) & (self.main.output > 1)).sum(), 54)
        self.assertEqual(self.main.correct.sum(), 171)
        self.assertTrue((self.pred.last_outcome < self.pred.t).all())

    def test_no_labels_in_design(self):
        altered = self.o.copy()
        altered.loc[altered.end >= 2008, ["end_n", "q_ratio"]] = 99999
        for a, b in zip(
            replay.folds(self.c, self.o, "main", 2008)[:2],
            replay.folds(self.c, altered, "main", 2008)[:2],
        ):
            pd.testing.assert_frame_equal(a, b)
        for run in replay.RUNS:
            for t in range(2006, 2008 if run == "long" else 2010):
                train, test, _ = replay.folds(self.c, self.o, run, t)
                self.assertLess(train.end.max(), t)
                self.assertFalse(set(test.case) & set(train.case))
                self.assertTrue(
                    (test.base <= t if run == "after" else test.base < t).all()
                )
                self.assertFalse(set(test.columns) & {"q_ratio", "end_n"})

    def test_no_dose(self):
        train, test, _ = replay.folds(self.c, self.o, "main", 2006)
        x = pd.concat([train[test.columns], test], ignore_index=True)
        z = x.assign(value=1, units=1)
        pd.testing.assert_frame_equal(
            replay.design(x, len(train), False), replay.design(z, len(train), False)
        )
        self.assertFalse(
            replay.design(x, len(train), True).equals(
                replay.design(z, len(train), True)
            )
        )

    def test_scenarios_match_native_rule(self):
        # Independent closed-form check of the 2007 cohort, including firms with missing follow-up.
        train, test, _ = replay.folds(self.c, self.o, "main", 2007)
        x = pd.concat([train[test.columns], test], ignore_index=True)
        q, alpha = replay.scenarios(x, train, True)
        n = np.maximum(1, np.rint(q / alpha))
        production = np.minimum(q, 1.5 * n * alpha)
        lab = replay.classify(n / test.base_n.to_numpy()[:, None], production, 0)
        p = (
            self.pred.query("run=='main' and t==2007 and model=='sim'")
            .set_index("case")
            .loc[test.case]
        )
        for j, k in enumerate(replay.CLASSES):
            np.testing.assert_allclose((lab == j).mean(1), p[k], atol=1e-9)

    def test_ranking_pairs(self):
        for k in ["cut", "expand"]:
            wins = []
            for _, g in self.main.groupby("t"):
                a = g.loc[g["obs_" + k] == 1, k]
                b = g.loc[g["obs_" + k] == 0, k]
                wins.extend(1 if x > y else 0.5 if x == y else 0 for x in a for y in b)
            self.assertAlmostEqual(score.auc(self.main, k), np.mean(wins))

    def test_simplex(self):
        p = self.pred[replay.CLASSES]
        np.testing.assert_allclose(p.sum(axis=1), 1, atol=1e-9)
        self.assertTrue(((p >= 0) & (p <= 1)).all().all())


if __name__ == "__main__":
    unittest.main()
