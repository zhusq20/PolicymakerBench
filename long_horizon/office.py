"""One government in office for the whole path. It may amend the law before every quarter.

Differences from the paired-futures trial:
- one path per task, with regime changes at dates the government is not told
- an amendment that does not compile, or that fails at run time, is rejected and the
  law in force continues
- a law that would cross the debt limit is struck down and ends the government's term.
  That quarter and the rest of the path run under current law as a caretaker, and the
  curve keeps running
"""

import random
from copy import deepcopy
from math import log
from statistics import fmean

from env_v3.engine import initial
from env_v3.law import SPEC, InvalidLaw
from env_v3.production import W
from env_v3.welfare import low_ids, weighted
from env_v3_1.score import PROFILES
from env_v4.scenarios import SUPERINTELLIGENCE, generate
from env_v5.engine import quarter
from env_v5_1.oligopoly.protocol import NEAR
from env_v6.law import DEBT, DEFAULTS, Law, policy
from env_v6.market import MAIN, configure, debt_limit

HORIZON = 40
PRESETS = {"R": NEAR, "F": SUPERINTELLIGENCE}
CARETAKER = policy().source
REGIMES = {
    "calm": {},
    "orders_low": {"orders": 0.55},
    "orders_high": {"orders": 1.25},
    "home_low": {"outside": 50},
    "home_high": {"outside": 550},
}


def scenario(seed, preset):
    """World and one shock path. Regimes last three to eight quarters from quarter 6 on."""
    case = generate("technology", seed, horizon=HORIZON, pooled=0, ai_pooled=0)
    world = configure(case["worlds"][0], **PRESETS[preset])
    path = case["paths"][1]
    rand = random.Random(seed * 7 + 1)
    q, last, regimes = 6, "calm", []
    while q <= HORIZON:
        name = rand.choice([k for k in REGIMES if k != last])
        length = rand.randint(3, 8)
        regimes.append((q, name))
        for event in path[q - 1 : q - 1 + length]:
            change = REGIMES[name]
            if "orders" in change:
                event["orders"] *= change["orders"]
            if "outside" in change:
                event["outside"] = change["outside"] / world["outside"]
        q, last = q + length, name
    for event in path[5:]:
        event["pace"] = 1.0
    return world, path, regimes


def floor_utility(people, pref):
    """Utility of a quarter in which someone has no consumption. One dollar a week stands in."""
    values = []
    for p in people:
        c = max(1.0, (p["consumption"] + p["settlement"]) / (100 * W))
        values.append(log(c) + pref.alpha * (1 - p["hours"] / 40) - pref.kappa * p["switched"])
    return fmean(values)


def govern(world, shocks, agent, *, profile="legacy", every=1, audit=True):
    """agent(observation) returns a law string, or None to keep the law in force.

    The first call has an empty history and must return a law. Returns one record per quarter.
    audit=False skips the ledger checks, for searches that replay a path thousands of times.
    """
    pref = PROFILES[profile]
    people, firms = initial(world)
    providers = MAIN.initial(world)
    gov = {"debt": 0, "due": 0, "assets": world.get("assets", 0)}
    stats, demand, anchor = dict(DEFAULTS), 1, None
    bottom = low_ids(world)
    limit = debt_limit(world)
    rows, record = [], []
    active = Law(agent(MAIN.public_update(rows, Law(CARETAKER), profile)) or CARETAKER)
    in_office, rejected, amended, audited = True, 0, 0, True
    for q, shock in enumerate(shocks, 1):
        proposal = None
        if in_office and q > 1 and (q - 1) % every == 0:
            source = agent(MAIN.public_update(rows, active, profile))
            if source is not None and source != active.source:
                try:
                    proposal = Law(source)
                except InvalidLaw:
                    rejected += 1
        state = deepcopy((people, firms, providers, gov))

        def run(law):
            return quarter(
                world, shock, law, stats, people, firms, providers, gov, demand, q,
                "office", remaining=len(shocks) - q, anchor=anchor, provider_model=MAIN,
            )

        row = None
        for law in (proposal, active) if in_office else ():
            if law is None:
                continue
            try:
                row = run(law)
            except InvalidLaw:
                # The quarter is replayed from the saved state under the previous law.
                people, firms, providers, gov = deepcopy(state)
                rejected += law is proposal
                row = None
                continue
            if row["status"] != "FEASIBLE":
                # A law that breaks the debt limit or leaves someone without consumption is
                # struck down. The quarter is replayed under current law and the term ends.
                people, firms, providers, gov = deepcopy(state)
                in_office, row = False, None
            else:
                amended += law is proposal
                active = law
            break
        if row is None:
            active = Law(CARETAKER)
            row = run(active)
        row["published"][DEBT] = (gov["debt"] + gov["due"]) / limit
        stats, demand = row["published"], row["demand"]
        if q == SPEC["fork"]:
            anchor = row["published"]
        rows.append(row)
        try:
            row.update(pref.quarter(people, row["ai"]["algorithm"], bottom))
            utility = row["utility"]
        except ValueError:
            # Someone has no consumption. A debt breach in the same quarter hides this status.
            utility, audited = floor_utility(people, pref), False
        record.append(
            dict(
                q=q,
                utility=utility,
                status=row["status"],
                in_office=int(in_office),
                debt=row["published"][DEBT],
                employment=row["employment"],
                amended=amended,
                rejected=rejected,
            )
        )
    # Same independent ledger checks as the sealed trials, on every quarter of the path.
    # A quarter without consumption has no log utility for the ledger to recompute.
    if audit and audited:
        clean = all(r["status"] == "FEASIBLE" for r in rows)
        scores = weighted(rows, [pref.beta**t for t in range(len(rows))]) if clean else {}
        status = "FEASIBLE" if clean else next(r["status"] for r in rows if r["status"] != "FEASIBLE")
        MAIN.audit(world, dict(rows=rows, profile=profile, status=status, **scores))
    return record
