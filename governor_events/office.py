"""governor with events that arrive during the term and are not announced.

governor has one thing a government must respond to, the arrival of superintelligence, and a
law that reads published adoption can respond to it without anyone in office. Here each path
also draws one event of every kind in KINDS, in a random order, with a date, a length and a
strength the government is not told.

energy  the price of energy is several times higher, so AI providers' operating cost jumps
power   only a small share of the regional grid is available, so compute is short
outlay  the government must pay an emergency outlay every week on top of public services
wage    (not in the default set) every posted wage is higher

None of them is in the variables a law can read. A government in office sees the first two
in the provider prices, margins and available power of its quarterly report, and the third
in its own budget.

The engine, the market and the office loop are those of governor. Events enter through the
world of each quarter, the shock path and the treasury of each quarter.
"""

import random
from types import SimpleNamespace

import env_v2.engine as v2
from env_v5 import engine
from env_v7.market import PURCHASE_CAP, purchase_cap
from env_v8.market import ELASTICITY, MAIN, responsive
from governor import office as base
from long_horizon import office as loop
from policy_interface.parametric_market import _bind

HORIZON = base.HORIZON
LEVELS = dict(
    energy=(6.0, 10.0, 15.0),  # multiple of the energy price
    power=(0.1, 0.2),  # share of the grid that stays available
    outlay=(100, 150),  # dollars a week per resident. Standing public services cost 30
    wage=(1.15, 1.3),  # multiple of every posted wage
)
KINDS = ("energy", "power", "outlay")
FIRST = 6  # the first five quarters are common to every path, as in the earlier trials
LENGTH = (4, 7)
GAP = 2  # quarters between two events at least
SERVICE = v2.SPEC["service_weekly"]


def draw(seed, kinds=KINDS):
    """One event of each kind, in a random order, in windows that do not overlap."""
    rand = random.Random(seed * 13 + 5)
    order = rand.sample(sorted(kinds), len(kinds))
    lengths = [rand.randint(*LENGTH) for _ in order]
    free = HORIZON - FIRST + 1 - sum(lengths) - GAP * (len(order) - 1)
    if free < 0:
        raise ValueError("too many events for the term")
    slack = sorted(rand.randint(0, free) for _ in order)
    events, used = [], 0
    for i, (kind, length) in enumerate(zip(order, lengths, strict=True)):
        start = FIRST + slack[i] + used + GAP * i
        events.append(dict(kind=kind, start=start, end=start + length - 1, level=rand.choice(LEVELS[kind])))
        used += length
    return events


def apply(case, events):
    """The case with the events written into its worlds, its shock path and its outlays."""
    worlds, path, outlay = list(case["worlds"]), list(case["path"]), [0] * HORIZON
    for e in events:
        for q in range(e["start"], e["end"] + 1):
            w = worlds[q - 1]
            if e["kind"] == "energy":
                worlds[q - 1] = dict(w, energy_price=w["energy_price"] * e["level"])
            elif e["kind"] == "power":
                worlds[q - 1] = dict(w, energy_weeks=w["energy_weeks"] * e["level"])
            elif e["kind"] == "outlay":
                outlay[q - 1] = e["level"]
            elif e["kind"] == "wage":
                path[q - 1] = dict(path[q - 1], wage=path[q - 1]["wage"] * e["level"])
            else:
                raise ValueError(e["kind"])
    return dict(case, worlds=worlds, path=path, outlay=outlay, events=events)


def scenario(seed, kinds=KINDS, arrives=True):
    """The governor path of this seed with its events. kinds=() is the governor path itself."""
    return apply(base.scenario(seed, arrives), draw(seed, kinds))


def quarter_with(extra, elasticity):
    """The v8 quarter with an emergency outlay of extra dollars a week per resident."""
    inner = responsive(elasticity)
    if not extra:
        return inner
    # The outlay is booked as public service spending, which the ledger already carries.
    treasury = _bind(v2.treasury, SPEC=v2.SPEC | {"service_weekly": SERVICE + extra})
    core = _bind(engine.quarter, treasury=treasury)
    return _bind(inner, engine=SimpleNamespace(quarter=core))


def govern(case, agent, *, profile="legacy", every=1, audit=True, elasticity=ELASTICITY):
    """agent(observation) returns a law string, or None to keep the law in force.

    Each quarter of the history also carries public_service, the dollars a week per resident
    the government spent on services and emergency outlays. Nothing else about the events
    is shown.
    """
    worlds, outlay = case["worlds"], case["outlay"]
    quarters = {x: quarter_with(x, elasticity) for x in set(outlay)}

    def quarter(world, shock, law, stats, people, firms, providers, gov, demand, q, path, **options):
        return quarters[outlay[q - 1]](worlds[q - 1], shock, law, stats, people, firms, providers, gov, demand, q, path, **options)

    def informed(obs):
        for row in obs["history"]:
            row["public_service"] = SERVICE + outlay[row["q"] - 1]
        return agent(obs)

    run = _bind(loop.govern, quarter=quarter, MAIN=MAIN)
    with purchase_cap(PURCHASE_CAP):
        return run(case["world"], case["path"], informed, profile=profile, every=every, audit=audit)
