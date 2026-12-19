"""One government in office for 40 quarters while superintelligence arrives.

The economy starts in the near-term stage. In one quarter, which the government is not told,
every task becomes eligible, agents get several times faster, and chips, software and power
grow at the superintelligence rates from then on. The date and the speed differ by task.

The loop is long_horizon.office.govern, run on the v8 market with the world of each quarter.
"""

import random

from env_v4.scenarios import DEFAULT, SUPERINTELLIGENCE
from env_v7.market import PURCHASE_CAP, purchase_cap
from env_v8.market import ELASTICITY, MAIN, responsive
from long_horizon import office as base
from policy_interface.parametric_market import _bind

HORIZON = base.HORIZON
ARRIVAL = (8, 30)  # first quarter of the new stage, drawn uniformly
SPEEDS = (2.0, 3.5, 5.0, 8.0)  # agent output multiplier after arrival. The fixed preset uses 5
LATE = dict(
    chip_growth=SUPERINTELLIGENCE["chip_growth"],
    software_growth=DEFAULT["software_growth"],  # the preset leaves software at the default
    grid_factor=SUPERINTELLIGENCE["grid_factor"],
)


def stages(world, arrival, speed):
    """The world of every quarter. Chip, software and power indices stay continuous at arrival.

    env_v4.scenarios.technical reads growth rates as if they had applied since quarter 5 or 1,
    so each later quarter gets the rates that reproduce the index reached along the way.
    """
    if arrival is None:
        return [world] * world["horizon"]
    worlds = []
    for q in range(1, world["horizon"] + 1):
        if q < arrival:
            worlds.append(world)
            continue
        before, after = arrival - 1, q - arrival + 1  # quarters under each stage's rates
        w = dict(world, frontier=True, productivity=world["productivity"] * speed)
        years = (q - 5) / 4
        for k in ("chip_growth", "software_growth"):
            index = (1 + world[k]) ** (max(before - 5, 0) / 4) * (1 + LATE[k]) ** (after / 4)
            w[k] = index ** (1 / years) - 1
        power = world["energy_weeks"] * world["grid_factor"] ** ((before - 1) / 20) * LATE["grid_factor"] ** (after / 20)
        w["grid_factor"] = (power / world["energy_weeks"]) ** (20 / (q - 1))
        worlds.append(w)
    return worlds


def scenario(seed, arrives=True):
    """Near-term world, one shock path with unannounced regimes, and the stage of every quarter."""
    world, path, regimes = base.scenario(seed, "R")
    rand = random.Random(seed * 11 + 3)
    arrival, speed = rand.randint(*ARRIVAL), rand.choice(SPEEDS)
    if not arrives:
        arrival = None
    return dict(seed=seed, world=world, path=path, regimes=regimes, arrival=arrival, speed=speed,
                worlds=stages(world, arrival, speed))


def govern(case, agent, *, profile="legacy", every=1, audit=True, elasticity=ELASTICITY):
    """agent(observation) returns a law string, or None to keep the law in force."""
    inner = responsive(elasticity)
    worlds = case["worlds"]

    def quarter(world, shock, law, stats, people, firms, providers, gov, demand, q, path, **options):
        return inner(worlds[q - 1], shock, law, stats, people, firms, providers, gov, demand, q, path, **options)

    run = _bind(base.govern, quarter=quarter, MAIN=MAIN)
    with purchase_cap(PURCHASE_CAP):
        return run(case["world"], case["path"], agent, profile=profile, every=every, audit=audit)
