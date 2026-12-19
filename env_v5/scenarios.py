"""The same households, exogenous paths and aggregate endowments as v4."""

from math import isfinite

from env_v4 import scenarios as base

NEAR = base.NEAR.copy()
SUPERINTELLIGENCE = base.SUPERINTELLIGENCE.copy()

MARKET = {
    "providers": 3,
    "response": 0.5,
    "heterogeneity": 0.0,
    "switch_cost": 0.0,
    "partial": False,
}


def configure(world, **changes):
    w = base.configure(world, **{k: v for k, v in changes.items() if k not in MARKET})
    for k, default in MARKET.items():
        w[k] = changes.get(k, w.get(k, default))
    if type(w["partial"]) is not bool:
        raise ValueError("partial")
    if type(w["providers"]) is not int or w["providers"] not in (1, 3):
        raise ValueError("providers")
    for k in ("response", "heterogeneity", "switch_cost"):
        x = w[k]
        if type(x) not in (int, float) or not isfinite(x) or x < 0:
            raise ValueError(k)
    if w["response"] > 1 or w["heterogeneity"] >= 1:
        raise ValueError("invalid response or technology spread")
    if w["providers"] == 1 and w["heterogeneity"]:
        raise ValueError("heterogeneity requires three providers")
    return w


def generate(kind, seed, *, horizon=20, **changes):
    case = base.generate(kind, seed, horizon=horizon)
    case["worlds"] = [configure(case["worlds"][0], **changes)]
    return case


def brief(w):
    return base.brief(w) | {k: w[k] for k in MARKET}
