"""Fresh draws with gradual technology; no old extreme event generator is called."""

import random
from copy import deepcopy
from statistics import median

from env_v4.scenarios import generate
from env_v5_1.oligopoly.market import configure
from governor_events.office import apply
from .calibration import AXES, DEVELOPMENT_SEEDS, EVENT_LEVELS, FUTURES, HORIZON, WAGE


def scenario(seed, future="moderate"):
    if future not in FUTURES:
        raise ValueError("unknown future scenario")
    base = generate("technology", seed, horizon=HORIZON)
    w = configure(base["worlds"][0], scale=WAGE, pooled=.14, ai_pooled=.14,
                  initial_weeks=39, chip_growth=.10, software_growth=.01,
                  grid_factor=1.25, coverage=.30, frontier=False)
    w.update(initial=19, slots=20, reference_scale=WAGE, outside=100)
    factor = WAGE / median(w["old"])
    w["old"] = [round(x * factor) for x in w["old"]]
    w["firms"] = [dict(f, assist_gain=.05 + (f["assist_gain"] - .12) / .23 * .20,
                        robot_gain=.10 + (f["robot_gain"] - .10) / .34 * .20)
                  for f in w["firms"]]
    path = deepcopy(base["paths"][1])
    rng = random.Random(f"us-v1/{seed}")
    arrival = rng.randint(8, 20)
    regimes = []
    for start in range(6, HORIZON + 1, 4):
        orders, home = rng.choice((.9, 1, 1.1)), rng.choice((.8, 1, 1.2))
        regimes.append(dict(start=start, orders=orders, home=home))
        for shock in path[start - 1:start + 3]:
            shock.update(orders=shock["orders"] * orders, outside=home)
    worlds = []
    for q in range(1, HORIZON + 1):
        progress = min(1, max(0, (q - arrival + 1) / 8))
        worlds.append(dict(w, productivity=1 + (FUTURES[future]["productivity"] - 1) * progress,
                           coverage=.30 + (FUTURES[future]["coverage"] - .30) * progress))
    # Each slot is wide enough for the longest event; windows never overlap.
    kinds = rng.sample(sorted(EVENT_LEVELS), len(EVENT_LEVELS))
    events = []
    for window, kind in zip((7, 15, 23, 31), kinds, strict=True):
        start, length = window + rng.randint(0, 3), rng.randint(1, 3)
        events.append(dict(kind=kind, start=start, end=start + length - 1,
                           level=rng.choice(EVENT_LEVELS[kind])))
    return apply(dict(seed=seed, future=future, world=w, worlds=worlds, path=path,
                      arrival=arrival, regimes=regimes), events)


def pair(seed, axis, future="moderate"):
    key, *levels = AXES[axis]
    base = scenario(seed, future)
    result = []
    for value in levels:
        case = deepcopy(base)
        case["world"][key] = value
        for world in case["worlds"]:
            world[key] = value
        if axis == "ownership":
            case["world"]["ai_pooled"] = value
            for world in case["worlds"]:
                world["ai_pooled"] = value
        case.update(axis=axis, side="low" if value == levels[0] else "high")
        result.append(case)
    return result


def tasks(seeds=DEVELOPMENT_SEEDS, futures=("limited", "moderate", "rapid")):
    for future in futures:
        for seed in seeds:
            for axis in AXES:
                for case in pair(seed, axis, future):
                    yield f"{future}_{axis}_{seed}_{case['side']}", case
