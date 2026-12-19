"""The v4 stress panel with a high-wage level that keeps people employed under current law."""

from env_v4 import scenarios as base
from env_v4.scenarios import SUPERINTELLIGENCE
from env_v5_1.oligopoly.market import configure
from env_v5_1.oligopoly.protocol import NEAR

# At 1650 no firm can cover a wage and all 16 high-wage tasks had zero employment
# in every quarter under current law. See README_zh.md for the scan behind 1250.
LEVELS = {"scale": (650, 1250), "energy_weeks": base.LEVELS["energy_weeks"]}
PRESETS = {"R": NEAR, "F": SUPERINTELLIGENCE}


def panel(seeds):
    for seed, axis, shock, pair in base.panel(seeds):
        for case, value in zip(pair, LEVELS[axis], strict=True):
            case["worlds"][0][axis] = value
        yield seed, axis, shock, pair


def tasks(seeds):
    """Task ids follow blind_oligopoly: preset letter, then two regions per seed."""
    meta, cases = {}, {}
    for i, (seed, axis, shock, pair) in enumerate(panel(seeds)):
        for j, c in enumerate(pair):
            for p, settings in PRESETS.items():
                t = f"{p}{2 * i + j + 1:02d}"
                meta[t] = dict(seed=seed, axis=axis, shock=shock, side=("low", "high")[j], preset=p)
                cases[t] = dict(c, worlds=[configure(c["worlds"][0], **settings)])
    return meta, cases
