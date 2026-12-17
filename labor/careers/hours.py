"""Predict real weekly losses before seeing the new job. Export aggregate tables only."""

from dataclasses import dataclass

import numpy as np
from sklearn.linear_model import LogisticRegression, Ridge

from survey import CUTOFF, OCC


def sample(waves, training):
    return [
        r
        for y, rows in waves.items()
        if (y <= CUTOFF) == training
        for r in rows
        if r.paired and r.weeks > 0 and (training or r.lost >= CUTOFF)
    ]


def weights(rows):
    w = np.array([r.weight for r in rows])
    return w / w.mean()


def features(rows, details="direct"):
    """Same pre-hire information for the weekly and component models."""

    def one(r):
        pay = np.log(r.old / 800)
        x = [pay, max(pay, 0), r.gap == 2, r.gap == 3, *[r.origin == j for j in OCC]]
        if details != "basic":
            x.extend([r.old_extras == 1, r.old_ft])
        if details in ("add_hours", "direct"):
            h = r.old_hours
            x.extend([np.log(h / 40), h < 35, h == 40, h > 40])
        if details in ("add_rate", "direct"):
            x.append(np.log(r.old_rate / 20))
        return x

    return np.array([one(r) for r in rows])


def logit(x, y, w):
    return LogisticRegression(C=0.1, tol=1e-9, max_iter=500).fit(x, y, sample_weight=w)


@dataclass
class Distribution:
    """Conditional log pay with a weighted empirical distribution of shocks."""

    fit: Ridge
    shock: np.ndarray
    mass: np.ndarray
    hours: np.ndarray
    extra: np.ndarray

    @classmethod
    def estimate(cls, x, response, rows, hours, extra):
        w = weights(rows)
        fit = Ridge(alpha=10).fit(x, response, sample_weight=w)
        recent = np.array([r.survey >= CUTOFF - 2 for r in rows])
        mass = w[recent] / w[recent].sum()
        shock = (response - fit.predict(x))[recent]
        return cls(fit, shock, mass, hours[recent], extra[recent])

    def draws(self, x):
        return self.fit.predict(x)[:, None] + self.shock


def expected_loss(amount, p, odds):
    # Columns are unconditional contributions below and at/above a 20% loss.
    return (amount[:, 0] + odds * amount[:, 1]) / (1 - p + odds * p)


def job_hours(r, mode):
    if mode == "reported":
        return r.new_hours
    if mode == "main":
        return r.main_hours
    return r.current_hours


def hours_band(h):
    return np.digitize(h, [20, 35, 40, 41])


def adjust(p, odds):
    return p * odds / (1 - p + p * odds)


def calibrate(p, w, target):
    """Match the last two training waves with one common odds multiplier."""
    lo, hi = -30.0, 30.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if np.average(adjust(p, np.exp(mid)), weights=w) < target:
            lo = mid
        else:
            hi = mid
    return np.exp(mid)


# Each atom encodes three losses of at least 20%: weekly pay, hours, hourly rate.
EVENTS = (np.arange(8)[:, None] & [1, 2, 4] > 0).astype(float)


def reweight(prob, factors):
    tilted = prob * factors
    return tilted / tilted.sum(axis=1, keepdims=True)


def balance(prob, w, target):
    """Fit three common odds shifts while keeping the joint outcomes feasible."""
    factors = np.ones(8)
    for _ in range(100):
        for j, goal in enumerate(target):
            hit = EVENTS[:, j]
            p = reweight(prob, factors) @ hit
            factors[hit > 0] *= calibrate(p, w, goal)
        fitted = np.average(reweight(prob, factors) @ EVENTS, weights=w, axis=0)
        if max(abs(fitted - target)) < 1e-9:
            return factors
    raise ArithmeticError("Joint calibration failed to converge")


def outcomes(rows, mode):
    hours = np.array([job_hours(r, mode) / r.old_hours for r in rows])
    pay = np.array([r.ratio for r in rows])
    rate = np.array([r.hourly_ratio for r in rows]) if mode == "reported" else pay / hours
    return np.column_stack((pay, hours, rate)) <= 0.8


class Forecast:
    """Fit on reemployed workers with known hours. Never select test rows by new hours."""

    def __init__(self, rows, mode="effective"):
        if mode not in ("effective", "main", "reported"):
            raise ValueError(mode)
        self.mode = mode
        rows = [r for r in rows if r.old_hours and job_hours(r, mode)]
        if any(r.survey > CUTOFF or r.lost >= CUTOFF for r in rows):
            raise ValueError("Later wave in training data")
        self.n = len(rows)
        w = weights(rows)
        x = features(rows)
        h = np.array([job_hours(r, mode) for r in rows])
        new = np.array([r.new for r in rows])
        rate = np.array([r.new_rate for r in rows]) if mode == "reported" else new / h
        extra = np.log(new / (h * rate)) if mode == "reported" else np.zeros(len(h))
        self.weekly = Distribution.estimate(x, np.log(new), rows, h, extra)
        self.hours = logit(x, hours_band(h), w)
        self.rates = []
        for group in self.hours.classes_:
            mask = hours_band(h) == group
            subset = [r for r, keep in zip(rows, mask) if keep]
            self.rates.append(
                Distribution.estimate(x[mask], np.log(rate[mask]), subset, h[mask], extra[mask])
            )

        # A direct binary classifier checks the value of the old-job fields
        # alone, with no assumptions about the shape of the pay distribution.
        y = np.array([r.ratio <= 0.8 for r in rows])
        self.direct = {
            name: logit(features(rows, name), y, w)
            for name in ("basic", "flags", "add_hours", "add_rate", "direct")
        }
        recent = [r for r in rows if r.survey >= CUTOFF - 2]
        mass = weights(recent)
        target = np.average(outcomes(recent, mode), weights=mass, axis=0)
        raw, joint, _ = self.raw(recent)
        self.odds = {k: calibrate(p, mass, target[0]) for k, p in raw.items()}
        self.factors = balance(joint, mass, target)

    def predict(self, rows):
        raw, joint, amounts = self.raw(rows)
        result = {k: adjust(raw[k], odds) for k, odds in self.odds.items()}
        result.update(weekly_raw=raw["weekly"], split_raw=raw["split"])
        result["joint"], result["hours"], result["rate"] = (reweight(joint, self.factors) @ EVENTS).T
        result["hours_raw"], result["rate_raw"] = (joint @ EVENTS[:, 1:]).T
        for name, amount in amounts.items():
            result["loss_" + name] = expected_loss(amount, raw[name], self.odds[name])
            result["loss_" + name + "_raw"] = amount.sum(axis=1)
        return result

    def raw(self, rows):
        x = features(rows)
        old = np.array([r.old for r in rows])
        h0 = np.array([r.old_hours for r in rows])
        rate0 = np.array([r.old_rate for r in rows]) if self.mode == "reported" else old / h0
        limit = np.log(0.8 * old)
        weekly = self.weekly.draws(x)
        hit = weekly <= limit[:, None]
        result = {"weekly": hit @ self.weekly.mass}
        loss = np.maximum(1 - np.exp(weekly) / old[:, None], 0)
        amounts = {
            "weekly": np.column_stack([(loss * k) @ self.weekly.mass for k in (~hit, hit)]),
            "split": np.zeros((len(rows), 2)),
        }
        for name, model in self.direct.items():
            result[name] = model.predict_proba(features(rows, name))[:, 1]

        probs = self.hours.predict_proba(x)
        joint = np.zeros((len(rows), 8))
        for p, dist in zip(probs.T, self.rates):
            # Integrate over the recent training workers in this hours band.
            # Keep their hours, rate shock and any pay discrepancy together.
            rate = dist.draws(x)
            weekly = rate + np.log(dist.hours) + dist.extra
            hit = weekly <= limit[:, None]
            loss = np.maximum(1 - np.exp(weekly) / old[:, None], 0)
            for j, k in enumerate((~hit, hit)):
                amounts["split"][:, j] += p * ((loss * k) @ dist.mass)
            code = (
                hit.astype(int)
                + 2 * (dist.hours <= 0.8 * h0[:, None])
                + 4 * (rate <= np.log(0.8 * rate0[:, None]))
            )
            for j in range(8):
                joint[:, j] += p * ((code == j) @ dist.mass)
        result["split"] = joint @ EVENTS[:, 0]
        return result, joint, amounts
