"""Paired productivity paths built from c3 primitives. Configurable institutions."""
import random

from env_v2_2 import scenarios as base
from .law import SPEC

FORK = base.FORK
DEFAULT = dict(
    ai_pooled=0.0, coverage=1.0, initial_weeks=39, energy_weeks=312,
    unit_cost=2600, fee=720, operating_cost=130, wear=0.05,
    payout_rate=0.65, hurdle=0.04, reinvest=True, expand=True,
)


def configure(world, **changes):
    settings = {k: v for k, v in changes.items() if k in DEFAULT or k == "finance"}
    w = DEFAULT | base.configure(world, **{k: v for k, v in changes.items()
                                          if k not in settings}) | settings
    for k in ("ai_pooled", "coverage", "payout_rate", "wear", "hurdle", "finance"):
        if type(w[k]) not in (float, int) or not 0 <= w[k] <= 1:
            raise ValueError(k)
    for k in ("initial_weeks", "energy_weeks", "unit_cost", "fee", "operating_cost"):
        if type(w[k]) is not int or w[k] < 0:
            raise ValueError(k)
    if not w["unit_cost"] or w["fee"] < w["operating_cost"]:
        raise ValueError("capital settings")
    if any(type(w[k]) is not bool for k in ("reinvest", "expand")):
        raise ValueError("investment settings")
    return w


def generate(kind, seed, *, horizon=20, **changes):
    if kind not in ("technology", "ordinary") or horizon not in (20, 40):
        raise ValueError("expected technology/ordinary and 20/40 quarters")
    case = base.generate(kind, seed)
    world = case["worlds"][0]
    rng = random.Random(f"v3/tasks/{seed}")
    for firm in world["firms"]:
        firm["threshold"] = rng.random()
    case["worlds"] = [configure(world, **changes)]
    # Only autonomous productivity changes between futures. Tool rents are fixed.
    extra = random.Random(f"v3/horizon/{seed}")
    for q in range(SPEC["quarters"], horizon):
        common = dict(orders=round(extra.uniform(.93, 1.07), 3),
                      closure=extra.randrange(20), wage=1, outside=1)
        for path in case["paths"]:
            path.append(dict(common, price=path[-1]["price"]))
    for path in case["paths"]:
        for shock in path:
            shock["eta"] = 1.38 / shock["price"]
            shock["price"] = 1.38
    return case


def brief(world):
    return base.brief(world) | {k: world[k] for k in DEFAULT or k == "finance"}
