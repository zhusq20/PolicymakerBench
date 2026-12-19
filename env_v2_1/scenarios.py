"""Same draws as c1 for all shared primitives, separate RNG for the new parameters."""

import random

from env_v2 import scenarios as base

from .law import SPEC

FORK, LOCAL, FEEDBACK = base.FORK, base.LOCAL, base.FEEDBACK


def generate(kind, seed):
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
        w["firms"] = [dict(f, **x) for f, x in zip(w["firms"], extras, strict=True)]
    return case


def brief(world):
    return dict(
        base.brief(world),
        occupations=5,
        initial_skills=[1 + i % 2 for i in range(len(world["old"]))],
    )
