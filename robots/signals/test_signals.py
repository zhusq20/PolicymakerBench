"""Offline tests for the information set, source joins and firm-level replay."""

import unittest
import numpy as np
import pandas as pd

from features import HERE, frame, prior_features
from test_market import synthetic
from replay import CLASSES


def read(name):
    return pd.read_csv(HERE / "results" / (name + ".csv"), dtype={"case": str})


class Checks(unittest.TestCase):
    def test_future_fields(self):
        p = synthetic().assign(
            industry_4="3711", provincecode=33, 本年应付工资总额=100.0
        )
        x = pd.DataFrame(
            {
                "industry": [37, 37, 37],
                "year": [2005, 2006, 2007],
                "growth": [0.12, 1.0, 2.0],
            }
        )
        old = frame(p, 2007, x)
        self.assertTrue(old.foreign_growth.eq(0.12).all())
        x.loc[x.year > 2005, "growth"] = 100
        p.loc[
            p.year >= 2007,
            [
                "n",
                "q",
                "finished",
                "labor2",
                "本年应付工资总额",
                "exportdelivery",
                "provincecode",
            ],
        ] = 123456.0
        pd.testing.assert_frame_equal(old, frame(p, 2007, x))

    def test_peer_excludes_self(self):
        p = synthetic().assign(
            industry_4="3711", provincecode=33, 本年应付工资总额=100.0
        )
        p = pd.concat([p, p.assign(case="x" + p.case)], ignore_index=True)
        x = pd.read_csv(HERE / "data/trade.csv")
        prev = prior_features(p, 2007, x)
        p.loc[(p.case == p.case.iloc[0]) & (p.year == 2006), "salesoutput"] = 100.0
        new = prior_features(p, 2007, x)
        keep = new.case.eq(p.case.iloc[0])
        self.assertTrue(
            np.allclose(prev.loc[keep, "peer_growth"], new.loc[keep, "peer_growth"])
        )
        self.assertTrue(
            (new.loc[~keep, "peer_growth"] > prev.loc[~keep, "peer_growth"]).all()
        )

    def test_round_two_is_reproduced(self):
        p = read("predictions")
        old = pd.read_csv(
            HERE.parent / "competition/results/predictions.csv", dtype={"case": str}
        )
        cols = ["case", "t", "model", "sample"]
        m = old.merge(p, on=cols, validate="one_to_one")
        self.assertEqual(len(m), 680 * 3)
        for key in CLASSES + ["median_output", "median_jobs"]:
            np.testing.assert_allclose(
                m[key + "_x"], m[key + "_y"], atol=1e-9, equal_nan=True
            )

    def test_no_event_or_later_training(self):
        g = read("training")
        self.assertTrue((g["last"] < g.t).all())
        self.assertTrue((g.trade_year == g.t - 2).all())
        self.assertLess(g.gap.max(), 1e-10)

    def test_missing_signal_is_neutral(self):
        p = read("predictions")
        sub = p[p.t.isin([2004, 2009, 2010])]
        a, b = [sub[sub.model == m][CLASSES] for m in ["market", "end_only"]]
        np.testing.assert_array_equal(a.to_numpy(), b.to_numpy())

    def test_survey(self):
        a = read("survey_inputs")
        self.assertEqual(len(a), 126)
        self.assertTrue(a.t.eq(2008).all())
        transport = a[a.industry == 37]
        self.assertTrue(len(transport) > 0 and transport.order_balance.eq(46.8).all())
        self.assertTrue(transport.utilization.eq(78.9).all())
        self.assertTrue(a.loc[a.region.eq("east"), "jobs_balance"].eq(39).all())

    def test_forward_comparisons(self):
        forward = read("forward")
        self.assertTrue((forward.cut_n == forward.found + forward.missed).all())
        up = (
            forward.query("outcome=='from_closing' and subset=='up_annual_cut'")
            .groupby("model")
            .sum(numeric_only=True)
        )
        self.assertEqual(up.loc["v2", "cut_n"], 89)
        self.assertEqual(up.loc["end_only", "found"], up.loc["v2", "found"])
        c = read("closings")
        self.assertTrue(c[c.t != 2006].after.isna().all())
        self.assertTrue((c.before > 0).all())

    def test_cases(self):
        d = read("firms")
        self.assertEqual(
            d.groupby("sample").size().to_dict(),
            dict(first=290, repeat=257, short=68, early=116),
        )
        self.assertFalse(d.duplicated(["sample", "case"]).any())
        self.assertTrue(np.allclose(read("predictions")[CLASSES].sum(axis=1), 1))
        self.assertEqual(
            d[d["sample"] == "early"].case.isin(d[d["sample"] == "repeat"].case).sum(),
            39,
        )
        pred = read("predictions")
        self.assertEqual(
            d[d["sample"] == "early"]
            .case.isin(pred[pred["sample"] == "repeat"].case)
            .sum(),
            41,
        )
        self.assertTrue(
            (
                read("closing_check")
                .query("subset=='available' and start=='before'")
                .n.sum()
                == 477
            )
        )


if __name__ == "__main__":
    unittest.main()
