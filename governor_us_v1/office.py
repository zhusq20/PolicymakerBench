"""Logged decisions, atomic rejection and independent ledgers; no global patches."""

from copy import deepcopy

from env_v3.engine import initial
from env_v3.law import InvalidLaw, SPEC
from env_v3.welfare import low_ids, weighted
from env_v3_1.score import PROFILES
from env_v6.market import debt_limit
from env_v8 import market as payout
from governor_events import office as events
from long_horizon.office import floor_utility
from policy_interface.parametric_market import _bind
from .calibration import HORIZON, PAYOUT_REFERENCE
from .law import CARETAKER, DEFAULTS, Law

# Function-local dependencies: neither the old engine nor the frozen v2 runner is mutated.
def responsive(elasticity):
    return _bind(payout.responsive(elasticity), REFERENCE=PAYOUT_REFERENCE)


quarter_with = _bind(events.quarter_with, responsive=responsive)


def govern(case, agent, *, audit=True):
    """agent(public_observation) -> full formula JSON string or None (keep).

    Initial format errors are rejected just like amendments. Fiscal insolvency ends
    the term, but all 40 quarters remain in the score. Failed attempts are recorded
    separately from executed rows; rollback restores every balance and inventory.
    """
    return _govern(case, agent, audit=audit)


def _govern(case, agent, *, audit=True, law_type=Law, caretaker=CARETAKER):
    """law_type/caretaker exist only for labelled old-baseline diagnostics, not prompts."""
    if len(case["path"]) != HORIZON or len(case["worlds"]) != HORIZON:
        raise ValueError("40 quarters required")
    world, pref = case["world"], PROFILES["legacy"]
    people, firms = initial(world)
    providers = payout.MAIN.initial(world)
    gov = dict(debt=0, due=0, assets=world.get("assets", 0))
    stats = dict(DEFAULTS, wage=world["scale"], outside=world["outside"])
    demand, anchor = 1, None
    active = law_type(caretaker)
    bottom, limit = low_ids(world), debt_limit(world)
    rows, decisions, record = [], [], []
    in_office, amended, rejected = True, 0, 0
    quarters = {x: quarter_with(x, payout.ELASTICITY) for x in set(case["outlay"])}

    for q, shock in enumerate(case["path"], 1):
        decision = dict(quarter=q, submitted=None, outcome="caretaker", errors=[], attempts=[])
        proposal = None
        if in_office:
            obs = payout.MAIN.public_update(rows, active, "legacy")
            for row, report in zip(rows, obs["history"], strict=True):
                report["public_service"] = row["budget"]["service"] / (100 * 13 * 22)
            obs["last_decision"] = deepcopy(decisions[-1]) if decisions else None
            source = agent(obs)
            decision["submitted"] = source
            decision["outcome"] = "kept"
            if source is not None and source != active.source:
                try:
                    proposal = law_type(source)
                except (InvalidLaw, TypeError) as exc:
                    rejected += 1
                    decision.update(outcome="rejected")
                    decision["errors"].append(str(exc))
        start = deepcopy((people, firms, providers, gov))

        def run(law):
            return quarters[case["outlay"][q - 1]](
                case["worlds"][q - 1], shock, law, stats, people, firms, providers,
                gov, demand, q, "us-v1", remaining=HORIZON - q,
                anchor=anchor, provider_model=payout.MAIN,
            )

        row = None
        for law in ((proposal, active) if in_office else ()):
            if law is None:
                continue
            try:
                row = run(law)
            except InvalidLaw as exc:
                people, firms, providers, gov = deepcopy(start)
                row = None
                rejected += 1
                decision["errors"].append(str(exc))
                decision["attempts"].append(dict(law=law.source, status="INVALID", reason=str(exc)))
                decision["outcome"] = "rejected" if law is proposal else "active_law_failed"
                continue
            decision["attempts"].append(dict(law=law.source, status=row["status"]))
            if row["status"] != "FEASIBLE":
                people, firms, providers, gov = deepcopy(start)
                in_office, row = False, None
                decision["outcome"] = "dismissed"
            else:
                if law is proposal:
                    amended += 1
                    decision["outcome"] = "accepted"
                active = law
            break
        if row is None:
            active = law_type(caretaker)
            row = run(active)
        row["published"]["debt"] = (gov["debt"] + gov["due"]) / limit
        stats, demand = row["published"], row["demand"]
        if q == SPEC["fork"]:
            anchor = stats
        try:
            row.update(pref.quarter(people, row["ai"]["algorithm"], bottom))
        except ValueError:
            row["utility"] = floor_utility(people, pref)
        decision.update(executed_law=active.source, executed_status=row["status"])
        decisions.append(decision)
        rows.append(row)
        record.append(dict(q=q, utility=row["utility"], status=row["status"],
                           in_office=int(in_office), debt=stats["debt"],
                           employment=row["employment"], amended=amended, rejected=rejected))

    clean = all(r["status"] == "FEASIBLE" for r in rows)
    # Never silently call an unaudited failed baseline an acceptable benchmark task.
    # Independent full-path audit is available for every positive-consumption path.
    auditable = all("moment" in r for r in rows)
    status = "FEASIBLE" if clean else next(r["status"] for r in rows if r["status"] != "FEASIBLE")
    if audit and auditable:
        scores = weighted(rows, [pref.beta**t for t in range(HORIZON)]) if clean else {}
        payout.MAIN.audit(world, dict(rows=rows, profile="legacy", status=status, **scores))
    return dict(status=status, record=record, decisions=decisions, rows=rows,
                ledger_audited=bool(audit and auditable), in_office=in_office)
