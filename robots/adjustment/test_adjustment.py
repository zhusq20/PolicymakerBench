import unittest

import numpy as np
import pandas as pd

from paths import HERE, KEY, bridge, VARIANTS
from check_results import read, LABELS, PAIRS, references
from within import shocks


def results(k):
    return read(HERE / "results", k)


class TestAdjustment(unittest.TestCase):
    def test_archived_endpoints(self):
        p = results("predictions")
        self.assertEqual(set(p.model), set(VARIANTS))
        self.assertFalse(p.duplicated(KEY + ["model"]).any())
        self.assertEqual(len(p), 1196 * len(VARIANTS))
        references(p)

    def test_probabilities_and_accounting(self):
        p = results("predictions")
        np.testing.assert_allclose(p[LABELS].sum(1), 1, atol=1e-8)
        for k in LABELS + ["same", "release_risk", "unfilled"]:
            self.assertTrue(p[k].between(0, 1).all())
        delta = p.hires - p.quits - p.releases + p.temp_start - p.temp_end
        np.testing.assert_allclose(delta + p.base_n, p.closing, rtol=1e-7)
        two = p[p.end - p.base == 2]
        np.testing.assert_allclose(two[PAIRS].sum(1), 1, atol=1e-8)
        np.testing.assert_allclose(two.down_up + two.up_down, two.turn, atol=1e-8)
        self.assertEqual(p[p.model == "no_releases"].releases.max(), 0)
        self.assertEqual(p[p.model == "refill"].not_replaced.max(), 0)
        self.assertEqual(
            p[(p.model == "delay") & (p.window == "follow")].temp_start.max(), 0
        )

    def test_time_boundaries(self):
        x = pd.DataFrame(
            dict(
                case=["a", "a", "a"],
                year=[2000, 2001, 2002],
                q=[20, 23, 25],
                labor1=[6, 5, 6],
                industry_2=[37] * 3,
            )
        )
        with self.assertRaises(AssertionError):
            bridge(x, 2001, [])
        with self.assertRaises(AssertionError):
            bridge(x, 2002, ["a"])
        np.testing.assert_array_equal(bridge(x, 2002, []), [[0.0, 0.0]])
        g = results("calibration")
        self.assertTrue((g["last"] <= g.base).all())
        self.assertTrue(g.band.between(0, 0.15).all())

    def test_profile_boundaries(self):
        x = pd.DataFrame(
            {"case": ["a", "a"], "year": [2006, 2007], "labor1": [100, 25]}
        )
        h = pd.DataFrame({"case": ["a"], "first": [True], "end": [2006], "end_n": [90]})
        d = shocks(h, x, 2006, pd.DataFrame({"case": ["b"]}))
        self.assertAlmostEqual(d.iloc[0], 0.1)
        with self.assertRaises(AssertionError):
            shocks(h, x, 2006, h)

    def test_flat_and_split(self):
        x = results("within_predictions")
        y = results("predictions")
        both = x[x.profile == "level"].merge(
            y, on=KEY + ["model"], validate="one_to_one"
        )
        self.assertEqual(len(both), 409 * 3)
        for k in LABELS:
            np.testing.assert_array_equal(both[k + "_x"], both[k + "_y"])
        self.assertTrue(x[x.profile == "level"].outside.eq(0).all())
        self.assertTrue(x[x.profile == "split"].outside.gt(0).any())
        self.assertEqual(len(results("within_actual")), 398)

    def test_decisions_and_growth_rank(self):
        f = results("firms")
        counts = results("confusion")
        rank = results("growing")
        for w, d in f.groupby("window"):
            table = counts[(counts.window == w) & (counts.model == "dynamic")]
            for row in table.itertuples():
                for label in LABELS:
                    n = (d.actual.eq(row.outcome) & d.decision.eq(label)).sum()
                    self.assertEqual(n, getattr(row, "predicted_" + label))
            up = d[d.q_ratio.gt(1 + 1e-12) & d.base_n.ne(d.end_n)]
            ordered = pairs = 0
            for _, g in up.groupby("event"):
                delta = np.subtract.outer(
                    g[g.actual == "cut"].cut.to_numpy(),
                    g[g.actual == "expand"].cut.to_numpy(),
                )
                ordered += (delta > 0).sum() + 0.5 * (delta == 0).sum()
                pairs += delta.size
            r = rank[(rank.window == w) & (rank.model == "dynamic")].iloc[0]
            self.assertEqual(r.n, len(up))
            self.assertAlmostEqual(ordered / pairs, r.auc_cut)

    def test_measured_intermediate_outcomes(self):
        f = results("firms")
        self.assertEqual(
            f.groupby("window").size().to_dict(),
            dict(one_year=157, follow=241, two_year=241, annual=477),
        )
        x = f[f.window == "two_year"].copy()
        self.assertEqual(
            (np.sign(x.interim - x.base_n) * np.sign(x.end_n - x.interim) == -1).sum(),
            69,
        )


if __name__ == "__main__":
    unittest.main()
