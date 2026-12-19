"""Independent provider balance sheets. All providers draw on one regional grid."""

from math import floor
from statistics import fmean, pstdev

from env_v2.engine import split
from env_v3.capital import shares
from env_v4 import capital as base
from env_v4.scenarios import CAPEX, ENERGY, OTHER, UTILIZATION, technical


def initial(w):
    n = w["providers"]
    providers = []
    for size, spare in zip(
        split(w["initial_weeks"], n), split(w["spare"], n), strict=True
    ):
        p = base.initial(dict(w, initial_weeks=size, spare=spare))
        providers.append(dict(p, last_fee=None, last_load=None))
    return providers


def consolidate(providers):
    return dict(
        **{
            k: sum(p[k] for p in providers)
            for k in ("cash", "stock", "public", "private", "compute", "room")
        },
        projects=tuple(j for p in providers for j in p["projects"]),
    )


def terms(w, shock, providers, q, enabled=True, *, ticks=1):
    """Simultaneous quotes. A rival with free capacity puts more pressure on price."""
    t = technical(w, shock, q)
    grid = floor(t["electricity"] / t["per_week"] * ticks + 1e-9)
    offers = []
    d = w["heterogeneity"]
    for i, p in enumerate(providers):
        # Throughput differences affect equipment and non-electric expense.
        # One service week still consumes the common regional kWh equivalent.
        efficiency = 1 + (i - 1) * d
        a = t["algorithm"] * efficiency
        rate = w["opex_basis"] * (2 - efficiency) / (4 * CAPEX * UTILIZATION)
        operating = round(
            rate * (OTHER / a + ENERGY * w["energy_price"] * t["per_week"]) * 100
        )
        replacement = (
            100
            * w["unit_cost"]
            * (w["wear"] + w["hurdle"])
            / (a * t["hardware"] * max(0.25, p["utilization"]))
        )
        reference = round((operating + replacement) * (1 + w["markup"]))
        potential = floor(p["compute"] * a * ticks + 1e-9)
        capacity = min(potential, grid) if enabled else 0
        offers.append(
            dict(
                t,
                algorithm=a,
                grid=grid,
                potential=potential,
                capacity=capacity,
                reference=reference,
                operating=operating,
                fee=reference,
                id=i,
                task=tuple(1 + d * (1 if j % 3 == i else -0.5) for j in range(5)),
            )
        )
    for i, offer in enumerate(offers):
        rivals = [
            p
            for j, p in enumerate(providers)
            if j != i and offers[j]["capacity"] and p["last_load"] is not None
        ]
        load = providers[i]["last_load"]
        if rivals and load is not None:
            # Rival benchmark is historical. With all suppliers sold out keep the
            # replacement-cost quote. Slack invites undercutting, down to OpEx.
            slack = max(1 - load, 1 - min(p["last_load"] for p in rivals))
            target = min(p["last_fee"] for p in rivals) * (1 - w["markup"] * (1 - load))
            ref = offer["reference"]
            offer["fee"] = max(
                offer["operating"],
                round(ref + w["response"] * slack * (min(ref, target) - ref)),
            )
    return dict(
        t,
        grid=grid,
        capacity=min(grid, sum(x["capacity"] for x in offers)),
        offers=offers,
        q=q,
        partial=w["partial"],
    )


def apportion(amount, weights):
    """Largest remainders, integer cents (or weeks), with deterministic ties."""
    total = sum(weights)
    if not 0 <= amount <= total:
        raise ArithmeticError("over-allocation")
    if not total:
        return [0] * len(weights)
    parts = [amount * x // total for x in weights]
    for i in sorted(range(len(parts)), key=lambda i: -(amount * weights[i] % total))[
        : amount - sum(parts)
    ]:
        parts[i] += 1
    return parts


def operate(w, providers, market, receipt, terms, remaining, n, *, settle=base.operate):
    accounts = []
    citizen, private = [0] * n, [0] * n
    used, requests = market["deliveries"], market["requests"]
    # Protect actual deliveries. Only the remainder of the regional grid can
    # support additional investment demand, even when several firms sold out.
    unmet = [r - u for r, u in zip(requests, used, strict=True)]
    extra = apportion(min(terms["grid"] - sum(used), sum(unmet)), unmet)
    for i, (p, offer) in enumerate(zip(providers, terms["offers"], strict=True)):
        forecast = used[i] + extra[i]
        m = {"used_weeks": used[i], "requested": requests[i]}
        revenue = (
            market["receipts"][i] if "receipts" in market else used[i] * offer["fee"]
        )
        a = settle(w, p, m, revenue, dict(offer, grid=forecast), remaining)
        public_div, private_div = shares(a["payout"], p, w, n)
        for j in range(n):
            citizen[j] += public_div[j]
            private[j] += private_div[j]
        a.update(
            public_payout=sum(public_div),
            private_payout=sum(private_div),
            forecast=forecast,
            grid=terms["grid"],
            load=a["used"] / a["capacity"] if a["capacity"] else None,
            margin=a["profit"] / a["revenue"] if a["revenue"] else None,
        )
        accounts.append(a)
    ai = {k: v for k, v in terms.items() if k != "offers"}
    ai.update(
        eta=terms["algorithm"],
        providers=accounts,
        opening=consolidate(providers),
        active_jobs=market["active_jobs"],
        eligible_jobs=market["eligible_jobs"],
    )
    for k in (
        "used",
        "requested",
        "revenue",
        "cost",
        "depreciation",
        "profit",
        "payout",
        "available",
        "internal",
        "need",
        "gap",
        "energy_used",
        "public_payout",
        "private_payout",
        "potential",
    ):
        ai[k] = sum(a[k] for a in accounts)
    if ai["revenue"] != receipt or ai["used"] > ai["capacity"]:
        raise ArithmeticError("regional service balance")
    prices = [a["fee"] for a in accounts if a["capacity"]]
    ai.update(
        fee=receipt * ai.get("ticks_per_week", 1) / ai["used"] if ai["used"] else None,
        hhi=sum((a["used"] / ai["used"]) ** 2 for a in accounts)
        if ai["used"]
        else None,
        price_cv=pstdev(prices) / fmean(prices) if prices and sum(prices) else None,
        margin=ai["profit"] / receipt if receipt else None,
        load=ai["used"] / ai["capacity"] if ai["capacity"] else None,
    )
    return ai, citizen, private


def invest(w, providers, ai, subscription, path, q):
    amounts = apportion(subscription, [a["gap"] for a in ai["providers"]])
    for p, a, amount in zip(providers, ai["providers"], amounts, strict=True):
        base.invest(w, p, a, amount, path, q)
        p.update(last_fee=a["fee"], last_load=a["load"])
        a["closing"] = p.copy()
    ai["closing"] = consolidate(providers)
    for k in ("subscription", "investment", "quick", "online"):
        ai[k] = sum(a[k] for a in ai["providers"])
