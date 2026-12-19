"""Same draws as c1 for all shared primitives, separate RNG for the new parameters."""

import random

from env_v2 import scenarios as base

from .law import SPEC

FORK, LOCAL, FEEDBACK = base.FORK, base.LOCAL, base.FEEDBACK


# Synthetic reference institution. No fitting to benchmark performance.
REFERENCE = dict(
    wage_share=0.25,
    profit_share=0.0,
    raises=True,
    training=True,
    fallback=True,
    matching=True,
)


def configure(world, **changes):
    if changes.keys() - (REFERENCE.keys() | {"pooled"}):
        raise ValueError("unknown institution")
    w = REFERENCE | world | changes
    for k in ("wage_share", "profit_share", "pooled"):
        if type(w[k]) not in (float, int) or not 0 <= w[k] <= 1:
            raise ValueError(k)
    for k in ("raises", "training", "fallback", "matching"):
        if type(w[k]) is not bool:
            raise ValueError(k)
    return w


def generate(kind, seed, **institutions):
    case = base.generate(kind, seed)
    if len(case["paths"][0]) != SPEC["quarters"]:
        raise ValueError("baseline horizon")
    rng = random.Random(f"c2-technology/{seed}")
    # Both sides of a local pair share the same underlying firms in the base generator.
    extras = [
        dict(
            robot_gain=round(rng.uniform(0.10, 0.44), 4),
            assist_gain=round(rng.uniform(0.12, 0.35), 4),
            tool_cost=round(rng.uniform(0.13, 0.22), 4),
            tuition=round(rng.uniform(0.12, 0.23), 4),
        )
        for _ in case["worlds"][0]["firms"]
    ]
    for w in case["worlds"]:
        w.update(configure(w, **institutions))
        w["firms"] = [dict(f, **x) for f, x in zip(w["firms"], extras, strict=True)]
    return case


def brief(world):
    return dict(
        base.brief(world),
        **{k: world[k] for k in REFERENCE},
        occupations=5,
        initial_skills=[1 + i % 2 for i in range(len(world["old"]))],
    )
