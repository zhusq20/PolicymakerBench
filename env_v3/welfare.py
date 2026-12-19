"""Social evaluation of a fixed allocation. No access from a law or a market."""
from dataclasses import dataclass
from math import exp, expm1, isfinite, log, log1p
from statistics import fmean

from .law import SPEC


@dataclass(frozen=True)
class Preferences:
    sigma: float = 1
    alpha: float = SPEC["leisure"]
    penalty: float = SPEC["unemployment"]
    kappa: float = SPEC["switch"]
    leisure_power: float = 1
    fade_at: float | None = None
    reference: float = 1000
    beta: float = SPEC["discount"]

    def __post_init__(self):
        for name, x in vars(self).items():
            if name == "fade_at" and x is None:
                continue
            if type(x) not in (int, float) or not isfinite(x) or x < 0:
                raise ValueError(name)
        if not (0 < self.beta <= 1 and 0 < self.leisure_power <= 1 and self.reference > 0):
            raise ValueError("normalization, discount or leisure curvature")
        if self.fade_at is not None and self.fade_at <= 1:
            raise ValueError("end of transition must exceed initial efficiency")

    def search_cost(self, eta):
        # Exogenous technology only. Neither employment nor adoption sets the weight.
        if self.fade_at is None:
            return self.penalty
        return self.penalty * min(1, max(0, (self.fade_at-eta)/(self.fade_at-1)))

    def consumption(self, c):
        if c <= 0 or not isfinite(c):
            raise ValueError("positive finite weekly consumption required")
        if self.sigma == 1:
            return log(c), 1.0
        # Common slope 1/reference at the reference consumption, in dollars/week.
        r = 1 - self.sigma
        z = r * log(c/self.reference)
        return log(self.reference) + expm1(z)/r, exp(z)

    def quarter(self, people, eta, low, *, liquidation=True):
        penalty = self.search_cost(eta)
        values, moments = [], []
        for p in people:
            c = (p["consumption"] + (p["settlement"] if liquidation else 0))/(100*SPEC["weeks"])
            u, m = self.consumption(c)
            leisure = 1 - p["hours"]/40
            values.append(u + self.alpha * leisure**self.leisure_power
                          - penalty * p["searching"] - self.kappa * p["switched"])
            moments.append(m)
        return dict(utility=fmean(values), bottom=fmean(values[i] for i in low),
                    moment=fmean(moments), bottom_moment=fmean(moments[i] for i in low))

    def evaluate(self, world, result, *, liquidation=True):
        """Ex post, using only feasible, logged paths. Keep failures unrankable."""
        if result["status"] != "FEASIBLE":
            return None
        low = low_ids(world)
        rows = result["rows"]
        if not rows or any(len(x["households"]) != len(world["old"])+2 for x in rows):
            raise ValueError("resident ledger required")
        values = [self.quarter(x["households"], x["ai"]["eta"], low, liquidation=liquidation)
                  for x in rows]
        return weighted(values, [self.beta**t for t in range(len(rows))])

    def cev(self, delta, base_moment=1.0):
        """Percent scaling of reference consumption, holding non-consumption terms fixed.

        None means no positive finite proportional equivalent exists.
        """
        if self.sigma == 1:
            return 100 * expm1(delta)
        if base_moment <= 0 or not isfinite(base_moment):
            raise ValueError("invalid consumption moment")
        r = 1 - self.sigma
        change = r * delta / base_moment
        if change <= -1:
            return None
        return 100 * expm1(log1p(change)/r)


def low_ids(world):
    ids = range(len(world["old"]))
    return sorted(sorted(ids, key=lambda i: (i < world["initial"], world["old"][i]))
                  [:round(.4*(len(ids)+2))])


def weighted(values, weights):
    if any(v is None for v in values):
        return None
    if len(weights) != len(values) or any(not isfinite(w) or w < 0 for w in weights) or sum(weights) <= 0:
        raise ValueError("weights")
    return {k: sum(w*v[k] for w,v in zip(weights, values))/sum(weights)
            for k in ("utility", "bottom", "moment", "bottom_moment")}


BASELINE = Preferences()
