"""Matched regions for gates one and two on the full 40-quarter entry environment."""

from governor.office import scenario as base_scenario, stages
from governor_events.office import apply, draw
from mechanism_panel.scenarios import AXES, PREDICTION

from .office import ALL

SEEDS = tuple(range(6550200, 6550208))
SIDES = ("low", "high")


def pair(seed, axis):
    """Only the axis parameter differs, including in every quarter's event world."""
    base = base_scenario(seed)
    key, *levels = AXES[axis]
    events = draw(seed, ALL)
    result = []
    for value in levels:
        world = dict(base["world"], scale=base["world"]["reference_scale"])
        world[key] = value
        case = dict(base, world=world, worlds=stages(world, base["arrival"], base["speed"]))
        result.append(apply(case, events))
    return result


def tasks(seeds=SEEDS):
    meta, cases = {}, {}
    for axis in AXES:
        for i, seed in enumerate(seeds, 1):
            for side, case in zip(SIDES, pair(seed, axis), strict=True):
                name = f"{axis}_{i:02d}_{side}"
                meta[name] = dict(seed=seed, axis=axis, side=side, value=case["world"][AXES[axis][0]],
                                  arrival=case["arrival"], speed=case["speed"])
                cases[name] = case
    return meta, cases


def partner(task):
    stem, side = task.rsplit("_", 1)
    return stem + ("_high" if side == "low" else "_low")
