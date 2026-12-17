import unittest
import numpy as np
import pandas as pd
import timing
from evaluate_timing import read
from retention import adjust
from test_market import synthetic
from replay import CLASSES


def archive(k):
    return read(timing.HERE / "results", k)


class Tests(unittest.TestCase):
    def test_missing_closing_stays_missing(self):
        p = synthetic()
        p.loc[p.year == 2005, "labor2"] = np.nan
        q = timing.closing(p)
        self.assertTrue(q[q.year == 2005].n.isna().all())
        self.assertTrue(timing.snapshot(q, 2005, 1).empty)

    def test_follow_ignores_future_transactions(self):
        p = timing.closing(synthetic())
        a = timing.snapshot(p, 2006, 0)
        p = p[p.year < 2007]
        pd.testing.assert_frame_equal(a, timing.snapshot(p, 2006, 0))
        self.assertEqual(a.imported.sum(), 1)

    def test_before_ignores_later_operations(self):
        p = timing.closing(synthetic())
        a = timing.snapshot(p, 2005, 1)
        p.loc[p.year > 2005, ["q", "n", "fixed", "salesoutput"]] = 12345
        pd.testing.assert_frame_equal(a, timing.snapshot(p, 2005, 1))

    def test_archive(self):
        t = archive("training")
        self.assertTrue((t.gap < 1e-10).all())
        self.assertTrue((t.train_end <= t.known_import_through).all())
        self.assertEqual(
            t.loc[t.window == "follow", "known_import_through"].item(), 2006
        )
        x = archive("predictions")
        self.assertFalse(x.duplicated(["window", "case", "model"]).any())
        np.testing.assert_allclose(x[CLASSES].sum(axis=1), 1)
        o = archive("observed")
        self.assertEqual(o.case.nunique(), 398)
        self.assertEqual(
            o.groupby("window").size().to_dict(),
            dict(follow=241, one_year=157, two_year=241),
        )

    def test_reversals_treat_small_moves_as_stable(self):
        from sensitivity import robustness

        s = robustness(archive("paths")).query("group=='both'")
        self.assertEqual(s.reversed.tolist(), [69, 29, 15])
        self.assertTrue((s.reversed == s.down_then_up + s.up_then_down).all())

    def test_path_endpoints(self):
        d = archive("paths").merge(
            archive("observed").query('window=="follow"'),
            on="case",
            suffixes=["", "_new"],
            validate="one_to_one",
        )
        self.assertEqual(len(d), 241)
        np.testing.assert_array_equal(d.n06, d.base_n_new)
        np.testing.assert_array_equal(d.end_n, d.end_n_new)
        np.testing.assert_allclose(
            d.first_output_ratio * d.second_output_ratio, d.q_ratio, rtol=1e-8
        )
        self.assertEqual(d.turn.sum(), 69)
        self.assertEqual(d.growing_cut.sum(), 63)

    def test_probability_mass(self):
        p = (
            archive("predictions")
            .query('model=="market"')
            .merge(archive("unchanged"), on=["window", "case"])
        )
        same = adjust(p, p.simulated, p.simulated)
        np.testing.assert_allclose(same[CLASSES], p[CLASSES], atol=1e-9)
        hold = adjust(p, p.simulated, p.simulated * 0 + 1)
        np.testing.assert_array_equal(hold.other, 1)
        out = archive("hold_predictions")
        self.assertTrue((out[CLASSES] >= 0).all().all())
        np.testing.assert_allclose(out[CLASSES].sum(axis=1), 1)


if __name__ == "__main__":
    unittest.main()
