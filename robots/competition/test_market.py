"""Offline checks on time boundaries, accounting and exact cohort comparability."""

import unittest

import numpy as np
import pandas as pd

import market
import panel
import assess
from replay import CLASSES
from uncertainty import bootstrap

HERE = panel.HERE
RESULTS = HERE / "results"


def read(name):
    return pd.read_csv(RESULTS / (name + ".csv"), dtype={"case": str})


def synthetic():
    rows = []
    for y in range(2004, 2010):
        for i, c in enumerate("abcdef"):
            r = dict.fromkeys(panel.FIELDS, 1.0)
            r.update(
                firmid=c,
                year=y,
                startyear=2000,
                industry_2=37,
                labor1=30 + i,
                output=6000 + i * 10 + y,
                srobot=int((c, y) in [("a", 2005), ("b", 2006), ("c", 2007)]),
            )
            r["srobotvalue"] = 10 * r["srobot"]
            rows.append(r)
    return panel.normalize(pd.DataFrame(rows))


class Boundaries(unittest.TestCase):
    def test_future_changes_cannot_affect_features(self):
        p = synthetic()
        before = panel.snapshot(p, 2007)
        p.loc[
            p.year >= 2007, ["n", "q", "profit", "fixed", "leverage", "salesoutput"]
        ] = 1e9
        p.loc[p.year > 2007, ["industry_2", "srobot", "srobotvalue"]] = 2
        pd.testing.assert_frame_equal(before, panel.snapshot(p, 2007))

    def test_holdout_and_control_status(self):
        p = synthetic()
        frames = {t: panel.snapshot(p, t) for t in range(2005, 2009)}
        d = market.training(
            frames, p[p.year < 2007], 2007, 2, frames[2007].query("first==True").case
        )
        self.assertEqual(d.end.unique().tolist(), [2006])
        self.assertEqual(d["first"].sum(), 1)
        # Exclude b (imports at endpoint) and c (test company).
        self.assertEqual(d.nonimport.sum(), 3)
        with self.assertRaises(AssertionError):
            market.training(frames, p, 2007, 2, [])

    def test_balanced_draws_and_same_shocks(self):
        x = panel.snapshot(synthetic(), 2007)
        rng = np.random.default_rng(7)
        errors = rng.normal(0, 0.05, size=(1024, 2))
        sample = market.balanced_shocks(errors, 64)
        self.assertEqual(sample.shape, (64, 2))
        self.assertTrue(set(map(tuple, sample)) <= set(map(tuple, errors)))
        zeros = np.zeros((len(x), 2))
        fit = market.Estimates(
            zeros, zeros.copy(), zeros.copy(), np.zeros(2), errors, None, 0
        )
        out, a, _ = market.simulate(x, fit, x.imported, 64)
        for method in ("independent", "mean_purchase", "no_purchase"):
            np.testing.assert_array_equal(out["market"], out[method])
        self.assertEqual(a.importer_gain.sum(), 0)
        fit.adjustment[:, 0] = 0.2
        _, a, book = market.simulate(x, fit, x.imported, 64)
        self.assertGreater(a.importer_gain.sum(), 0)
        self.assertLess(a.peer_gain.sum(), 0)
        self.assertAlmostEqual(book.assigned.sum(), book.q.sum())


class Archives(unittest.TestCase):
    def test_overlap_and_followup(self):
        p = read("predictions")
        o = read("observed")
        self.assertFalse(p[p.model == "market"].case.duplicated().any())
        self.assertEqual(
            p[p.model == "market"].groupby("sample").size().to_dict(),
            {"first": 338, "repeat": 274, "short": 68},
        )
        self.assertEqual(
            o.groupby("sample").size().to_dict(),
            {"first": 290, "repeat": 257, "short": 68},
        )
        self.assertFalse(p[CLASSES].isna().any().any())
        self.assertTrue(np.allclose(p[CLASSES].sum(axis=1), 1))
        m = read("matching")
        self.assertTrue((m.latest < m.t).all())
        self.assertTrue((m.matched == m.imports).all())
        self.assertTrue((m.mean_peers == 10).all())

    def test_prior_version_replayed(self):
        old = pd.read_csv(HERE.parent / "results/predictions.csv", dtype={"case": str})
        old = old.query('run=="main" and model=="sim"').sort_values("case")
        now = (
            read("predictions")
            .query('sample=="first" and model=="original"')
            .sort_values("case")
        )
        self.assertEqual(old.case.tolist(), now.case.tolist())
        cols = CLASSES + ["median_output", "median_jobs", "median_productivity"]
        np.testing.assert_allclose(old[cols], now[cols], atol=1e-8, rtol=0)
        self.assertEqual((old.t.to_numpy() == now.t.to_numpy()).sum(), 338)

    def test_total_output_and_firm_shares(self):
        s = read("industries")
        self.assertLess(s.max_relative_gap.max(), 1e-10)
        self.assertLess(
            ((s.importer_gain + s.peer_gain).abs() / s.projected_output).max(), 1e-10
        )
        m = read("breakdown").merge(
            read("observed"), on=["case", "sample", "t"], validate="one_to_one"
        )
        self.assertEqual(len(m), 615)
        np.testing.assert_allclose(
            m.actual_sector * m.actual_relative, m.q_ratio, rtol=1e-8
        )
        g = read("sector_check")
        for k in ("neutral", "assigned", "actual"):
            np.testing.assert_allclose(
                g[k + "_growth"] * g[k + "_share"] / g.q_share,
                g[k + "_target"],
                rtol=1e-8,
            )

    def test_identical_models_give_zero_paired_intervals(self):
        d = assess.get(RESULTS).query('model=="market" and sample=="first"')
        f = pd.concat([d, d.assign(model="copy")])
        b = bootstrap(f, assess.metrics(f), n=50)
        np.testing.assert_array_equal(b[["delta", "low", "high"]], 0)

    def test_annual_window_changes_only_followup(self):
        a = read("annual_predictions")
        b = read("predictions").query('sample=="first"')
        keys = ["case", "t", "industry", "base_n", "model"]
        pd.testing.assert_frame_equal(a[keys], b[keys].reset_index(drop=True))


if __name__ == "__main__":
    unittest.main()
