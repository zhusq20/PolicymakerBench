"""Physical compute and financial accounts. Projects earn no service fees until online."""

from math import ceil, floor

from env_v3.capital import initial as start
from env_v3.capital import invest as settle

from .scenarios import CAPEX, ENERGY, OTHER, UTILIZATION, technical


def initial(w):
    return dict(
        start(w),
        compute=float(w["initial_weeks"]),
        projects=(),
        utilization=w["utilization"],
        room=w["initial_weeks"] + w["spare"],
    )


def terms(w, shock, p, q, enabled=True):
    t = technical(w, shock, q)
    a, h = t["algorithm"], t["hardware"]
    grid = floor(t["electricity"] / t["per_week"] + 1e-9)
    potential = floor(p["compute"] * a + 1e-9)
    # Proxy annual OpEx/CapEx at Epoch utilization. Quote before current demand.
    rate = w["opex_basis"] / (4 * CAPEX * UTILIZATION)
    operating = round(
        rate * (OTHER / a + ENERGY * w["energy_price"] * t["per_week"]) * 100
    )
    u = max(0.25, p["utilization"])
    replacement = 100 * w["unit_cost"] * (w["wear"] + w["hurdle"]) / (a * h * u)
    fee = max(operating, round((operating + replacement) * (1 + w["markup"])))
    return dict(
        **t,
        grid=grid,
        potential=potential,
        capacity=min(potential, grid) if enabled else 0,
        fee=fee,
        operating=operating,
    )


def operate(w, p, m, receipt, terms, remaining):
    used = m["used_weeks"]
    if (
        not 0 <= used <= min(terms["capacity"], m["requested"])
        or receipt != used * terms["fee"]
    ):
        raise ArithmeticError("service delivery")
    pending = sum(c for _, c, _ in p["projects"])
    installed = p["stock"] - pending
    depreciation = round(installed * w["wear"])
    cost = terms["operating"] * used
    profit = receipt - cost - depreciation
    payout = max(0, round(w["payout_rate"] * profit))
    cash = p["cash"] + receipt - cost - payout
    a, h = terms["algorithm"], terms["hardware"]
    unit = 100 * w["unit_cost"]
    # Book and physical retirements cover installed assets only.
    surviving = p["compute"] * (1 - w["wear"]) if installed > depreciation else 0.0
    target = min(m["requested"], terms["grid"]) / a
    gap = max(0.0, target - surviving - sum(x for _, _, x in p["projects"]))
    # A low load affects the next quote and the investment test, never the current invoice.
    load = used / terms["capacity"] if terms["capacity"] else p["utilization"]
    util = 0.75 * p["utilization"] + 0.25 * load
    profit_test = (terms["fee"] - terms["operating"]) * a * h * util > unit * (
        w["wear"] + w["hurdle"]
    )
    need = 0
    if remaining and w["reinvest"] and profit_test:
        need = ceil(gap * unit / h)
        if not w["expand"]:
            need = min(need, depreciation)
    # In-room replacements or spare racks take one quarter. Greenfield projects lock
    # in today's purchase efficiency. No project is funded beyond the scoring horizon.
    quick_limit = max(0, floor((p["room"] - surviving) * unit / h + 1e-7))
    if remaining < w["build"]:
        need = min(need, quick_limit)
    internal = min(need, floor(cash * w["finance"]))
    return dict(
        **terms,
        eta=a,
        opening=p.copy(),
        used=used,
        requested=m["requested"],
        revenue=receipt,
        cost=cost,
        depreciation=depreciation,
        profit=profit,
        payout=payout,
        available=cash,
        need=need,
        internal=internal,
        gap=need - internal,
        quick_limit=quick_limit,
        surviving=surviving,
        utilization=util,
        energy_used=used * terms["per_week"],
        profitable=profit_test,
    )


def invest(w, p, a, subscription, path, q):
    # v3 handles ownership and sources/uses of cash, with the full construction
    # pipeline included at paid cost. The physical register is separate.
    settle(p, a, subscription, path, q)
    amount = a["investment"]
    quick = min(amount, a["quick_limit"])
    scale = a["hardware"] / (100 * w["unit_cost"])
    projects = list(p["projects"])
    if amount > quick:
        projects.append((q + w["build"], amount - quick, (amount - quick) * scale))
    online = sum(x for ready, _, x in projects if ready == q + 1)
    p.update(
        compute=a["surviving"] + quick * scale + online,
        room=p["room"] + online,
        projects=tuple(j for j in projects if j[0] > q + 1),
        utilization=a["utilization"],
    )
    a.update(
        subscription=subscription,
        investment=amount,
        quick=quick,
        online=online,
        closing=p.copy(),
    )
