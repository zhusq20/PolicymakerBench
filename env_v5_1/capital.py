"""Simultaneous quotes and marginal investment using only local past observations."""

from math import ceil, floor
from statistics import fmean

from env_v5 import capital as base

initial = base.initial
consolidate = base.consolidate


def charge(w, a):
    return (
        100
        * w["unit_cost"]
        * (w["wear"] + w["hurdle"])
        / (a["hardware"] * a["algorithm"])
    )


def terms(w, shock, providers, q, enabled=True, *, ticks=1):
    t = base.terms(w, shock, providers, q, enabled, ticks=ticks)
    if w["pricing"] == "v5" or len(providers) == 1:
        return t
    return reprice(w, providers, t)


def reprice(w, providers, t, *, compete=True):
    """Apply adaptive pricing, including the no-rival limit in matched comparisons."""
    # Preserve initial conditions. The target is full-load replacement cost
    # plus markup. Idle equipment can compete below that long-run reference.
    for p, a in zip(providers, t["offers"], strict=True):
        if p["last_fee"] is None:
            continue
        normal = round((a["operating"] + charge(w, a)) * (1 + w["markup"]))
        target = normal
        rivals = [
            other["last_fee"]
            for other, b in zip(providers, t["offers"], strict=True)
            if b["id"] != a["id"] and b["capacity"] and other["last_load"] is not None
        ]
        if compete and rivals and p["last_load"] is not None:
            idle = 1 - p["last_load"]
            if w["pricing"] == "follow":
                target = min(normal, min(rivals) * (1 - w["markup"] * idle))
            else:
                # A sold-out firm can return toward its cost-based quote even
                # if a competitor cut yesterday. Only idle capacity chases bids.
                discount = min(normal, min(rivals)) * (1 - w["markup"])
                target = normal + idle * (discount - normal)
        a["reference"] = normal
        a["fee"] = max(
            a["operating"],
            round(p["last_fee"] + w["response"] * (target - p["last_fee"])),
        )
    return t


def supported_weeks(history, spread, capital_charge):
    """Profit on the kth additional service position, using the empirical demand tail.

    Each historical request has already been capped by the shared grid. The
    k-th position earns the forecast spread only when demand reaches k.
    """
    for count, qty in enumerate(sorted(history, reverse=True), 1):
        if spread * count > capital_charge * len(history):
            return qty
    return 0


def plan(w, a, remaining, target):
    p = a["opening"]
    pending = sum(x for _, _, x in p["projects"])
    scale = 100 * w["unit_cost"] / a["hardware"]
    # The replacement test uses surviving capacity, so retirements and
    # expansion compete on the same expected-return criterion.
    gap = max(
        0,
        target / a.get("ticks_per_week", 1) / a["algorithm"] - a["surviving"] - pending,
    )
    need = ceil(gap * scale) if remaining and w["reinvest"] else 0
    if not w["expand"]:
        need = min(need, a["depreciation"])
    if remaining < w["build"]:
        need = min(need, a["quick_limit"])
    internal = min(need, floor(a["available"] * w["finance"]))
    a.update(
        target=target,
        profitable=target > 0,
        need=need,
        internal=internal,
        gap=need - internal,
    )


def operate(w, providers, market, receipt, terms, remaining, n):
    ai, citizen, private = base.operate(
        w, providers, market, receipt, terms, remaining, n
    )
    if w["planning"] != "spot" and len(providers) > 1:
        apply_plan(w, ai, remaining)
    return ai, citizen, private


def apply_plan(w, ai, remaining):
    targets = []
    for a in ai["providers"]:
        history = (*a["opening"].get("signals", ()), a["forecast"])[-w["memory"] :]
        spread = a["fee"] - a["operating"]
        if w["planning"] == "tail":
            support = supported_weeks(history, spread, charge(w, a))
        elif w["planning"] == "smooth":
            support = round(fmean(history)) if a["profitable"] else 0
        else:
            # Forecast the volume of recurring orders. A new unit is viable
            # up to that volume at the current spread, never beyond it.
            support = round(fmean(history)) if spread > charge(w, a) else 0
        targets.append(support)
        a.update(
            signals=history,
            supported=support,
            unit_charge=charge(w, a),
            old_test=a["profitable"],
            old_need=a["need"],
        )
    # A regional grid ceiling also applies to forward plans. Never sum
    # multiple firms' peak requests and treat them as guaranteed power.
    granted = base.apportion(min(sum(targets), ai["grid"]), targets)
    for a, target in zip(ai["providers"], granted, strict=True):
        plan(w, a, remaining, target)
    for key in ("need", "internal", "gap"):
        ai[key] = sum(a[key] for a in ai["providers"])


def invest(w, providers, ai, subscription, path, q):
    base.invest(w, providers, ai, subscription, path, q)
    for p, a in zip(providers, ai["providers"], strict=True):
        if "signals" in a:
            p["signals"] = a["signals"]
            a["closing"] = p.copy()
