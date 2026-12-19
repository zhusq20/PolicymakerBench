"""governor_events on the market with entry.

In governor_events a provider that leaves never returns, and the best law written on day one
taxes all three out within the first year on nearly every development path, so the region
has no AI when the new stage arrives. governor_v2 lets an entrant replace every closed
provider in the arrival quarter. This is the same rule on the paths with events.

The events, their draw and the report are those of governor_events. The entrants and the
ledger are those of governor_v2. Nothing else differs: with entry=False a path is the
governor_events path, and without events it is the governor_v2 path.
"""

from env_v7.market import PURCHASE_CAP, purchase_cap
from env_v8.market import ELASTICITY
from governor_events import office as events
from governor_v2 import office as v2
from governor_v2.office import endowments
from long_horizon import office as loop
from policy_interface.parametric_market import _bind

HORIZON = events.HORIZON
KINDS = events.KINDS
ALL = (*KINDS, "wage")
SERVICE = events.SERVICE
scenario = events.scenario
# A provider that closed in the quarter before arrival still carries the capacity it offered
# in that quarter, and the engine would count its entrant as a rival that offered it. The
# sealed ledger does not count a provider that closed as last quarter's rival, and the
# entrant has no equipment, so it starts with nothing on offer. Events make such late exits
# common. A provider that closed earlier already has nothing on offer.
ENTRY = v2.ENTRY | dict(offered_ticks=0)
enter = _bind(v2.enter, ENTRY=ENTRY)


class Market(v2.Market):
    audit = _bind(v2.Market.audit, ENTRY=ENTRY)


def govern(case, agent, *, profile="legacy", every=1, audit=True, elasticity=ELASTICITY, entry=True):
    """agent(observation) returns a law string, or None to keep the law in force."""
    worlds, outlay = case["worlds"], case["outlay"]
    quarters = {x: events.quarter_with(x, elasticity) for x in set(outlay)}
    arrival = case["arrival"] if entry and case["arrival"] else 0
    cash = endowments(case["world"])

    def quarter(world, shock, law, stats, people, firms, providers, gov, demand, q, path, **options):
        if q == arrival:
            enter(providers, cash)
        return quarters[outlay[q - 1]](worlds[q - 1], shock, law, stats, people, firms, providers, gov, demand, q, path, **options)

    def informed(obs):
        for row in obs["history"]:
            row["public_service"] = SERVICE + outlay[row["q"] - 1]
        return agent(obs)

    run = _bind(loop.govern, quarter=quarter, MAIN=Market(arrival=arrival))
    with purchase_cap(PURCHASE_CAP):
        return run(case["world"], case["path"], informed, profile=profile, every=every, audit=audit)
