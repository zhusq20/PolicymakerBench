import unittest
from dataclasses import replace

import numpy as np
from threadpoolctl import threadpool_limits

from evaluate_hours import dollars, previous, weekly_forecasts
from fit import train
from hours import Forecast, hours_band, job_hours, outcomes, sample, weights
from survey import CUTOFF, load


class HoursTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base, waves = load()
        cls.training, cls.test = sample(waves, True), sample(waves, False)
        cls.prior = previous(cls.test, train(base, waves))
        cls.known = [r for r in cls.test if r.old_hours]
        cls.both = [r for r in cls.known if r.new_hours]
        cls.models = [Forecast(cls.training, mode) for mode in ("effective", "main", "reported")]

    def test_boundaries_and_sample(self):
        np.testing.assert_array_equal(
            hours_band([1, 19, 20, 34, 35, 39, 40, 41, 99]), [0, 0, 1, 1, 2, 2, 3, 4, 4]
        )
        self.assertEqual(
            [len(self.training), len(self.test), len(self.known), len(self.both)],
            [7054, 2746, 1133, 658],
        )
        self.assertEqual([m.n for m in self.models], [3193, 3068, 1935])
        self.assertLess(max(r.lost for r in self.training), CUTOFF)
        self.assertGreaterEqual(min(r.lost for r in self.test), CUTOFF)
        with self.assertRaises(ValueError):
            Forecast(self.training + self.both[:1])
        self.assertEqual(sum(r.current_hours is None for r in self.known), 32)
        self.assertTrue(
            all(
                0 < h <= 99
                for r in self.training + self.test
                for h in (r.old_hours, r.new_hours, r.main_hours)
                if h is not None
            )
        )

    def test_decomposition(self):
        for r in self.both:
            self.assertAlmostEqual(r.new_rate / r.old_rate, r.hourly_ratio)
            self.assertAlmostEqual(sum(dollars(r)), r.old - r.new)
            self.assertEqual(r.current_hours, r.new_hours)
        # Neither component has to fall 20% for their product to cross 20%.
        r = replace(
            self.both[0],
            old=800,
            old_hours=40,
            old_rate=20,
            new=630,
            new_hours=35,
            new_rate=18,
            hourly_ratio=0.9,
        )
        self.assertEqual(dollars(r), (95, 75, 0))
        np.testing.assert_array_equal(outcomes([r], "reported"), [[True, False, False]])

    def test_no_new_job_information(self):
        original = self.both[:32]
        changed = [
            replace(
                r,
                dest=0,
                new=0,
                new_hours=None,
                main_hours=None,
                new_rate=None,
                new_extras=-1,
                new_ft=False,
                jobs=-1,
                new_class=-1,
                hourly_ratio=None,
                nominal=None,
                rate_topcoded=True,
                topcoded=True,
            )
            for r in original
        ]
        for model in self.models:
            after = model.predict(changed)
            for key, score in model.predict(original).items():
                np.testing.assert_array_equal(score, after[key])

    def test_calibration(self):
        for model in self.models:
            recent = [
                r
                for r in self.training
                if r.survey >= CUTOFF - 2 and r.old_hours and job_hours(r, model.mode)
            ]
            w = weights(recent)
            target = np.average(outcomes(recent, model.mode), axis=0, weights=w)
            for key, p in model.predict(recent).items():
                if not key.endswith("_raw") and not key.startswith("loss_"):
                    j = {"hours": 1, "rate": 2}.get(key, 0)
                    self.assertAlmostEqual(np.average(p, weights=w), target[j], places=8)
            _, joint, _ = model.raw(self.known)
            self.assertTrue((joint >= 0).all())
            np.testing.assert_allclose(joint.sum(axis=1), 1.0)
            if model.mode != "reported":
                # Both components lost >=20% implies the product did too.
                np.testing.assert_array_equal(joint[:, 6], 0.0)

    def test_loss_size(self):
        for model in self.models:
            f = model.predict(self.known)
            for name in ("split", "weekly", "split_raw", "weekly_raw"):
                # Loss is at least 20% on hits and at most 20% on misses.
                size = f["loss_" + name]
                self.assertTrue((size >= 0.2 * f[name] - 1e-10).all())
                self.assertTrue((size <= 0.2 + 0.8 * f[name] + 1e-10).all())

    def test_full_sample(self):
        missing = np.array([not r.old_hours for r in self.test])
        y = np.array([r.ratio <= 0.8 for r in self.test])
        scores, _ = weekly_forecasts(self.test, self.models[0], self.prior)
        for p in scores.values():
            np.testing.assert_array_equal(p[missing], self.prior[missing])
            self.assertTrue(((p >= 0) & (p <= 1)).all())
        for name, expected in (("previous", 0.20344023), ("split", 0.19934312), ("direct", 0.19937904)):
            self.assertAlmostEqual(
                np.average((scores[name] - y) ** 2, weights=weights(self.test)), expected, places=6
            )


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        unittest.main()
