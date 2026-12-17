import unittest
import numpy as np
import pandas as pd
from model import HERE, DATA, load, targets
from score import evaluate, choose, outcomes
from audit_sources import number_in


def result(name):
    return pd.read_csv(HERE / "results" / (name + ".csv"))


class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frames = load()

    def test_stock_flow(self):
        a, b = self.frames
        self.assertEqual(len(a) + len(b), 166)
        self.assertEqual(a.firm.iloc[0], "Ponsse")
        self.assertEqual(a.intake[a.quarter == "2008Q2"].item(), 49.5)
        self.assertEqual(a.backlog[a.quarter == "2008Q2"].item(), 64.4)
        self.assertTrue(
            np.allclose(a.intake.groupby(a.period.dt.year).cumsum(), a.intake_meur)
        )
        self.assertTrue(np.allclose(b.intake, b.intake_meur))
        self.assertEqual(b.staff[b.quarter == "2022Q2"].item(), 17547)
        self.assertEqual(b.staff[b.quarter == "2024Q3"].item(), 18171)

    def test_predictions_using_prefix_only(self):
        rows = pd.read_csv(DATA / "all_forecasts.csv")
        for f in self.frames:
            for t in [26, 48, 64, 79]:
                x = f.iloc[: t + 1]
                for h in (1, 2):
                    _, paths = targets(x, h)
                    r = rows[
                        (rows.firm == f.firm.iat[0])
                        & (rows.origin == x.quarter.iat[-1])
                        & (rows.h == h)
                    ]
                    for tag, p in paths.items():
                        s, a = p[-1]
                        g = r[r.model == "direct_" + tag]
                        self.assertEqual(g.staff.item(), round(s / a))
                        self.assertAlmostEqual(g.production.item(), s, places=6)

    def test_dates_and_horizons(self):
        p = result("forecasts")
        self.assertTrue((pd.to_datetime(p.date) < pd.to_datetime(p.at_release)).all())
        self.assertTrue(
            (
                pd.PeriodIndex(p.origin, freq="Q") + p.h.to_numpy()
                == pd.PeriodIndex(p.target, freq="Q")
            ).all()
        )
        self.assertTrue(
            (
                pd.to_datetime(p.date).dt.to_period("Q")
                == pd.PeriodIndex(p.origin, freq="Q") + 1
            ).all()
        )
        self.assertEqual(
            p.groupby(["firm", "model", "h"]).size().unique().tolist(), [34]
        )
        self.assertFalse(p.duplicated(["firm", "model", "h", "target"]).any())

    def test_selection_boundary(self):
        rows = pd.read_csv(DATA / "all_forecasts.csv")
        d = rows.merge(outcomes(self.frames), on=["firm", "origin", "h", "target"])
        with self.assertRaises(AssertionError):
            choose(evaluate(d))
        self.assertEqual(
            choose(evaluate(d[d.phase == "dev"])).rule.iloc[0],
            result("selection").rule.iloc[0],
        )
        self.assertLessEqual(
            d[d.phase == "dev"].at_release.max(),
            pd.to_datetime(d[d.phase == "test"].date).dt.date.min(),
        )

    def test_payroll(self):
        p = pd.read_csv(DATA / "all_forecasts.csv").dropna(subset=["hires"])
        self.assertTrue((p.staff == p.initial + p.hires - p.quits - p.releases).all())
        self.assertTrue((p.staff > 0).all() and p.missed.between(0, 1).all())
        self.assertTrue(
            (p[(p.h == 1) & (p.model == "rule_07_orders")].releases == 0).all()
        )

    def test_events(self):
        a = result("event_windows")
        self.assertEqual(len(a), 90)
        self.assertFalse(a.duplicated(["event_id", "relative_quarter"]).any())
        self.assertTrue((a[a.event == "dismissal"].status != "confirmed_net").all())
        self.assertFalse(a.precision.isin(["publication", "year"]).any())
        z = a.set_index(["event_id", "relative_quarter"])
        self.assertEqual(z.loc[("E09", 0), "quarter"], "2009Q1")
        self.assertTrue(pd.isna(z.loc[("E09", 0), "count"]))
        self.assertEqual(z.loc[("E30", 0), "delta_staff"], -53)
        self.assertEqual(z.loc[("E30", 0), "count"], 255)
        self.assertFalse(z.loc[("E05", 0), "warning_known_before_event_window"])

    def test_carry(self):
        x = result("carry_forecasts")
        d = x[x["mode"] == "carry"]
        self.assertEqual(len(d), 68)
        for _, f in d.groupby("firm"):
            self.assertEqual(f.pressure_in.iloc[0], 0)
            np.testing.assert_array_equal(
                f.pressure_out.iloc[:-1], f.pressure_in.iloc[1:]
            )
        self.assertTrue((x.staff == x.initial + x.hires - x.quits - x.releases).all())
        self.assertEqual(x.loc[x["mode"] == "reset", "releases"].max(), 0)
        self.assertGreater(d.releases.max(), 0)
        self.assertTrue(d[d.releases > 0].pressure_in.lt(0).all())

    def test_counts(self):
        s = result("direction_summary")
        p = result("direction_forecasts")
        for h, x in p.groupby("h"):
            a = s[(s.model == "selected") & (s.firm == "both") & (s.h == h)].iloc[0]
            self.assertEqual(
                a.detected, ((x.staff < x.initial) & (x.actual < x.initial)).sum()
            )
            self.assertEqual(a.missed + a.detected, a.net_down)
            self.assertEqual(a.false_alarm + a.detected, a.alerts)
            self.assertEqual(a.correct, (x.decision == x.obs).sum())
        w = result("warning_counts")
        self.assertTrue((w.hit + w.false_alarm == w.alerts).all())
        f = result("flows")
        self.assertTrue(
            (f.unexplained == f.close - f.open - f.hires + f.resigned).all()
        )

    def test_token_presence(self):
        self.assertTrue(number_in("12345", "12,345"))
        self.assertFalse(number_in("12345", "12,3456"))
        self.assertFalse(number_in("10.1", "110.1"))
