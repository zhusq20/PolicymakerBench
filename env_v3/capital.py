"""Domestic AI utility. Money, book values and claims are integer cents.

At par, private and public claims sum to the installed stock plus retained cash.
Today's subscribers cannot receive today's dividend or supply today's services.
"""
from math import ceil, floor, isfinite

from env_v2.engine import check, distribute, split


def initial(world):
    stock = 100 * world["initial_weeks"] * world["unit_cost"]
    return dict(stock=stock, cash=0, public=0, private=stock)


def capacity(world, shock, provider, enabled=True):
    eta = shock["eta"]
    if not isfinite(eta) or eta <= 0:
        raise ValueError("AI efficiency")
    potential = floor(provider["stock"] * eta / (100 * world["unit_cost"]))
    return min(potential, world["energy_weeks"]) if enabled else 0


def shares(amount, provider, world, n):
    """Split public distributions equally. Private portfolio weights are fixed."""
    nav = provider["public"] + provider["private"]
    if nav == 0 and amount:
        raise ArithmeticError("no opening equity")
    public = round(amount * provider["public"] / nav) if nav else 0
    citizens = split(public, n)
    investors = distribute(amount - public, n, world["ai_pooled"])
    return citizens, investors


def operate(world, shock, provider, market, receipt, final, path, q):
    weeks = market["used_weeks"]
    if not 0 <= weeks <= market["capacity"] or weeks > market["requested"]:
        raise ArithmeticError("AI services exceed capacity or orders")
    check(path, q, "AI fees", receipt, -weeks * world["fee"] * 100)
    cost = 100 * world["operating_cost"] * weeks
    depreciation = round(world["wear"] * provider["stock"])
    profit = receipt - cost - depreciation
    dividend = max(0, round(profit * world["payout_rate"]))
    cash = provider["cash"] + receipt - cost - dividend
    remaining = provider["stock"] - depreciation
    # Last observed requests, current technology and energy. No future shocks.
    unit = 100 * world["unit_cost"]
    target = min(market["requested"], world["energy_weeks"])
    value = (world["fee"] - world["operating_cost"]) * shock["eta"]
    profitable = value > (world["wear"] + world["hurdle"]) * world["unit_cost"]
    need = 0
    if world["reinvest"] and profitable and not final:
        need = max(0, ceil(target * unit / shock["eta"]) - remaining)
        if not world["expand"]:
            need = min(need, depreciation)
    internal = min(need, floor(cash * world["finance"]))
    return dict(opening=provider.copy(), capacity=market["capacity"], used=weeks,
                requested=market["requested"], eta=shock["eta"], revenue=receipt,
                cost=cost, depreciation=depreciation, profit=profit, payout=dividend,
                available=cash, need=need, internal=internal, gap=need-internal)


def invest(provider, account, subscription, path, q):
    """Issue new equity after depreciation, profits and distributions at book NAV."""
    a = account
    if not 0 <= subscription <= a["gap"]:
        raise ArithmeticError("unfunded subscription")
    investment = a["internal"] + subscription
    retained = a["profit"] - a["payout"]
    opening = provider["public"] + provider["private"]
    public_return = round(retained * provider["public"] / opening) if opening else 0
    updated = dict(stock=provider["stock"] - a["depreciation"] + investment,
                   cash=a["available"] - a["internal"],
                   public=provider["public"] + public_return + subscription,
                   private=provider["private"] + retained - public_return)
    if min(updated.values()) < 0:
        raise ArithmeticError("negative AI account")
    check(path, q, "AI equity", updated["stock"], updated["cash"],
          -updated["public"], -updated["private"])
    check(path, q, "AI cash", provider["cash"], a["revenue"], -a["cost"],
          -a["payout"], subscription, -investment, -updated["cash"])
    provider.update(updated)
    a.update(subscription=subscription, investment=investment, closing=updated)
