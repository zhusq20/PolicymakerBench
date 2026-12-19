"""Separate settlement rules for parametric trials, leaving sealed v5.1 intact."""

from copy import deepcopy
from types import FunctionType

from env_v3.law import SPEC, InvalidLaw, money
from env_v5 import audit as accounts, engine
from env_v5_1.granularity.model import finalize
from env_v5_1.oligopoly.market import MAIN, TICKS, configure
from .parameters import ParameterLaw

# Chetty and Saez (2005, QJE 120(3)): regular dividends rose about 20% as the
# average tax rate on dividends fell from 29% to 17%, ln(1.2)/ln(.83/.71).
ELASTICITY = 1.17
REFERENCE = 0.3  # burden under current law, where payout ratios are unchanged
FIRM_PAYOUT = 0.8


def settle(law, stats, channel, args, trace=None):
    if channel != "owner":
        return engine.settle(law, stats, channel, args, trace)
    # The original treasury adds rounded base tax separately. Return only
    # the adjustment, including any credit needed for a lower total rate.
    gross = money(args[0], engine.W)
    basic = round(engine.TAX * gross)
    weekly = law.call(channel, stats, *args, trace=trace)
    if law.dividend_mode == "dividend_surtax":
        # Round once. Independently rounding 10% and 90% can leave a cent
        # uncollected even at a 100% surcharge.
        amount = round(engine.TAX * gross + 100 * engine.W * weekly)
    elif law.dividend_mode == "dividend_tax":
        amount = money(weekly, engine.W)
    else:
        amount = basic + money(weekly, engine.W)
    return min(gross, max(0, amount)) - basic


def _bind(fn, **dependencies):
    """Give only these two sealed engine functions private dependency bindings.

    The archived trial hashes engine.py and cannot accept edits to its imports.
    Never modify module globals, including during concurrent legacy replays.
    """
    if not dependencies.keys() <= set(fn.__code__.co_names):
        raise RuntimeError(f"v5 engine contract changed: {fn.__name__}")
    local = FunctionType(fn.__code__, fn.__globals__ | dependencies,
                         fn.__name__, fn.__defaults__, fn.__closure__)
    local.__kwdefaults__ = fn.__kwdefaults__
    return local


_quarter = _bind(engine.quarter, settle=settle)
_replay = _bind(engine.replay, quarter=_quarter, Law=ParameterLaw)


def firm_close(share):
    """env_v2.engine.firm_close with the payout share as a parameter."""
    def close(cash, capital, flow, orders, expected, finance, project):
        depreciation = round(capital * SPEC["depreciation"])
        profit = flow - depreciation
        payout = max(0, round(share * profit))
        available = cash + flow - payout
        invest = project if (orders and expected > 0.04 * project and
                             available * finance >= project) else 0
        return dict(profit=profit, payout=payout, retained=profit - payout,
                    depreciation=depreciation, invest=invest, cash=available - invest,
                    capital=capital - depreciation + invest)

    return close


def burden(law, stats, people):
    """Statutory tax as a share of dividends, before rounding to cents."""
    total = owed = 0.0
    for p in people:
        d = p["dividend"] / (100 * engine.W)
        if d > 0:
            basic = 0 if law.dividend_mode == "dividend_tax" else engine.TAX * d
            owed += min(d, max(0, basic + law.call("owner", stats, d)))
            total += d
    return round(owed / total, 6) if total else None


def responsive(elasticity, log):
    """Companies pay out less of their profit when dividends are taxed more."""
    def quarter(world, shock, law, stats, people, firms, providers, gov, demand, q, path,
                **options):
        # Price the law on the dividends an unchanged payout would deliver.
        trial = deepcopy((people, firms, providers, gov))
        _quarter(world, shock, law, stats, *trial, demand, q, path,
                 **(options | dict(logging=False)))
        share = burden(law, stats, trial[0])
        factor = 1.0 if share is None else ((1 - share) / (1 - REFERENCE)) ** elasticity
        rates = dict(firms=min(1.0, FIRM_PAYOUT * factor),
                     providers=min(1.0, world["payout_rate"] * factor))
        log.append(dict(q=q, burden=share, **rates))
        run = _bind(engine.quarter, settle=settle, firm_close=firm_close(rates["firms"]))
        return run(dict(world, payout_rate=rates["providers"]), shock, law, stats, people,
                   firms, providers, gov, demand, q, path, **options)

    return quarter


def audit(w, result, log):
    """The sealed ledger audit, told which payout ratio applied in each quarter."""
    rates = {x["q"]: x["providers"] for x in log}

    def providers(world, row, prev, **options):
        accounts.audit_providers(dict(world, payout_rate=rates[row["q"]]), row, prev, **options)

    ledger = _bind(accounts.audit, audit_providers=providers)
    _bind(type(MAIN).audit, ledger=ledger)(MAIN, w, result)


def submission(source, world, paths, *, profile="legacy", revise=None,
               payout_elasticity=ELASTICITY):
    """Replay one policy on two synchronized paths. Revisions replace the full bundle.

    payout_elasticity=0 reproduces the fixed payout ratios of sealed v5.1.
    """
    w = configure(world)
    if (len(paths) != 2 or paths[0][:5] != paths[1][:5]
            or any(len(p) != w["horizon"] for p in paths)):
        raise ValueError("expected two synchronized full-length futures")
    if type(payout_elasticity) not in (int, float) or not 0 <= payout_elasticity <= 10:
        raise ValueError("payout elasticity")
    try:
        law = ParameterLaw(source)
    except InvalidLaw as exc:
        return [dict(status="INVALID", reason=str(exc), rows=[], decisions=[]) for _ in paths]
    results = []
    for path in paths:
        if payout_elasticity:
            log = []
            replay = _bind(engine.replay, quarter=responsive(payout_elasticity, log),
                           Law=ParameterLaw)
            result = replay(w, path, law, profile=profile, revise=revise, provider_model=MAIN)
            audit(w, result, log)
            result["dividend_response"] = log
        else:
            result = _replay(w, path, law, profile=profile, revise=revise, provider_model=MAIN)
            MAIN.audit(w, result)
        results.append(finalize(result, TICKS))
    return results
