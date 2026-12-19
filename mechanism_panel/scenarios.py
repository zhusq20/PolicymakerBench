"""Paired regions that differ in one economic mechanism, on the v6 market.

An axis belongs here only after admission.py shows that its two sides need different laws.
"""

from env_v4 import scenarios as base
from env_v6.market import configure
from env_v6.scenarios import PRESETS

SHOCKS = base.SHOCKS
SIDES = ("low", "high")
# name: world key, low side, high side.
AXES = {
    "ownership": ("pooled", 0.0, 1.0),  # who receives downstream dividends
    "wage": ("scale", 650, 1250),  # wage level against a product set near 1083
    "demand": ("demand_ratio", 1.0, 2.5),  # how much extra output the market absorbs
}
# Written before the search. The coefficient expected to move and the sign of high minus low.
PREDICTION = {"ownership": ("o_rate", -1), "wage": ("e_pay", 1), "demand": ("p_unmanned", -1)}


def pair(seed, axis, shock):
    """Two regions with the same people, firms and shocks. Only the axis key differs."""
    key, *levels = AXES[axis]
    cases = []
    for value in levels:
        c = base.challenge(seed, "scale", shock)[0]
        w = c["worlds"][0]
        w["scale"] = w["reference_scale"]
        w[key] = value
        cases.append(c)
    return cases


def panel(seeds):
    """Every axis meets every shock once per 2*len(AXES) seeds."""
    names = tuple(AXES)
    for i, seed in enumerate(seeds):
        axis, shock = names[i % len(names)], SHOCKS[(i // len(names)) % len(SHOCKS)]
        yield seed, axis, shock, pair(seed, axis, shock)


def tasks(seeds):
    """Ids as in blind_oligopoly: stage letter, then two regions per seed."""
    meta, cases = {}, {}
    for i, (seed, axis, shock, two) in enumerate(panel(seeds)):
        for j, c in enumerate(two):
            for p, settings in PRESETS.items():
                t = f"{p}{2 * i + j + 1:02d}"
                meta[t] = dict(seed=seed, axis=axis, shock=shock, side=SIDES[j], preset=p)
                cases[t] = dict(c, worlds=[configure(c["worlds"][0], **settings)])
    return meta, cases
