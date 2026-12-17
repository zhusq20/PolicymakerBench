"""Vectorized L01 with fiscal callbacks. All world, flow and population inputs come from simulator.py."""

from functools import lru_cache
import numpy as np
from functions import sim, REF, WORLDS, BASE

C = sim.CAP
wage = np.array([r[0] for r in sim.PEOPLE])
origin = np.array([r[1]["origin"] for r in sim.PEOPLE])
mass = np.array([r[2] for r in sim.PEOPLE])
group = np.array([["bottom", "middle", "top"].index(r[3]) for r in sim.PEOPLE])
base_mass = np.bincount(origin, weights=mass)
vacancy = base_mass * np.array(sim.VACANCIES)
sw = np.tile([1.0, 0.0], len(wage))
w = np.repeat(wage, 2)
j = np.repeat(origin, 2)
sw_share = np.array(sim.SOFTWARE)[j]
mix = np.where(sw, sw_share, 1 - sw_share)
m = np.repeat(mass, 2) * mix
flows = [
    (
        i,
        x["destination"],
        x["share"],
        wage[i] * x["earnings_ratio"],
        cell["employment"] / (1 - cell["employment"]),
    )
    for i, (_, cell, _, _) in enumerate(sim.PEOPLE)
    for x in cell["flows"]
]
idx, dest, flow, earn, odds = map(np.array, zip(*flows))
oldpay = wage[idx]
# Each original wage cell splits into retained, rehired and non-employed.
groups = np.concatenate([group, group[idx], group[idx]])
old_all = np.concatenate([wage, oldpay, oldpay])
pay = np.concatenate([wage, earn, earn * 0])
lost_all = np.concatenate([wage * 0, earn * 0 + 1, earn * 0 + 1])
retained, rehired, unemployed = np.split(
    np.arange(len(pay)), [len(wage), len(wage) + len(earn)]
)
probs, rel = [
    np.array([[o[key] for o in sim.OWNERS[b]] for b in ("bottom", "middle", "top")])
    for key in ("prob", "relative_dividend")
]
own_mass = np.bincount(group, weights=mass)[:, None] * probs
weight = probs[groups]
bottom = groups == 0
penalty = sim.PENALTY * (pay == 0)
initial = (1 - sim.BASE_TAX) * pay


@lru_cache(None)
def context(world):
    k = np.array(sim.DIFFICULTY)[j] * np.where(
        sw, world.software_cost, world.robot_cost
    )
    tool = 0.16 * k if world.technology else w * 0
    gain = np.array(sim.ASSIST)[j] * world.assist_gain if world.technology else w * 0
    bill = tool * world.invoice_share * w
    return 0.4 * k, 1.6 * k, tool, gain, bill, world.pooled + (1 - world.pooled) * rel


def bound(x, lo, hi):
    return np.minimum(np.maximum(x, lo), hi)


def employers(rule, world):
    low, high, tool, gain, bill, _ = context(world)
    # Evaluate all three alternatives before the firm selects the best.
    empty = bound(rule("purchase", w, sw, 0.0), 0, 0.5) * world.invoice_share
    staffed = bound(rule("purchase", w, sw, 1.0), 0, 0.5) * world.invoice_share
    cap = 0.15 * np.minimum(w, C)
    keep = bound(rule("employer", w, 0.0, 0.0, 0.0), -0.15 * w, cap)
    aid = bound(
        rule("employer", w, bill, sw, 0.0), -0.15 * w, cap + 0.8 * np.minimum(w, bill)
    )
    advantage = gain - (1 + staffed) * tool + (aid - keep) / w
    assist = (advantage > 0) & world.technology
    cutoff = (1 - keep / w - np.maximum(advantage, 0)) / (1 + empty)
    frac = bound((cutoff - low) / (high - low), 0, 1) if world.technology else w * 0
    full = frac * (low + 0.5 * frac * (high - low))
    partial = (1 - frac) * tool * assist
    output = w * (1.25 + (1 - frac) * gain * assist) - w * (full + partial) * (
        1 - world.supplier_rent
    )
    levy = w * (empty * full + staffed * partial)
    credit = (1 - frac) * np.where(assist, aid, keep)
    return frac, (1 - frac) * assist, output, levy, credit


def run(rule, world, detail=False):
    frac, assisted, output, levy, credit = employers(rule, world)
    lost = (m * frac).reshape(-1, 2).sum(axis=1)
    displaced = lost.sum()
    # Extra personal taxes have the opposite sign to benefits.
    cash = bound(
        rule("person", old_all, pay, lost_all),
        -0.35 * pay,
        np.where(pay == 0, 0.65, 0.8) * C,
    )
    diff = cash[rehired] - cash[unemployed]
    response = odds * world.mobility * np.exp(world.search_response * diff / oldpay)
    count = lost[idx] * flow
    applicants = count * response / (1 + response)
    applications = np.bincount(dest, weights=applicants)
    openings = vacancy * (0.025 + world.new_tasks * displaced)
    filled = np.minimum(
        1, np.divide(openings, applications, out=np.ones(5), where=applications > 0)
    )
    hires = applicants * filled[dest]
    pop = np.concatenate([mass - lost, hires, count - hires])
    earnings = pop @ pay
    product = m @ output + (hires @ earn) * 1.15
    levy = m @ levy
    hire_credit = bound(
        rule("employer", earn, 0.0, 0.0, 1.0), -0.15 * earn, 0.15 * np.minimum(earn, C)
    )
    credits = m @ credit + hires @ hire_credit
    profits = product - earnings - levy + credits
    gross = context(world)[-1] * profits
    owner = bound(rule("owner", gross), -0.8 * C, 0.35 * gross)
    capital_tax = sim.BASE_TAX * profits + (own_mass * owner).sum()
    transfers = pop @ cash
    dividend = sim.BASE_TAX * earnings + capital_tax + levy - transfers - credits
    nonemployed = displaced - hires.sum()
    r = dict(
        net_output=product,
        earnings=earnings,
        pretax_profits=profits,
        levy=levy,
        credits=credits,
        transfers=transfers,
        capital_tax=capital_tax,
        dividend=dividend,
        displaced=displaced,
        assisted=m @ assisted,
        rehired=hires.sum(),
        nonemployed=nonemployed,
    )
    if detail:
        # Compare same worker, same dividends and rebate, given the realized allocation.
        shortfall = -(initial[rehired] + diff)
        at_loss = hires @ (shortfall > 1.0e-8)
        r.update(
            worse_mass=at_loss,
            worse_share=at_loss / hires.sum() if hires.sum() else None,
            mean_loss_if_worse=hires @ np.maximum(shortfall, 0) / at_loss
            if at_loss
            else None,
        )
        r.update(
            person_tax=pop @ np.maximum(-cash, 0),
            person_grant=pop @ np.maximum(cash, 0),
            hire_tax=hires @ np.maximum(-hire_credit, 0),
            hire_credit=hires @ np.maximum(hire_credit, 0),
            employer_tax=m @ np.maximum(-credit, 0)
            + hires @ np.maximum(-hire_credit, 0),
            employer_grant=m @ np.maximum(credit, 0)
            + hires @ np.maximum(hire_credit, 0),
            owner_tax=(own_mass * np.maximum(owner, 0)).sum(),
            owner_grant=(own_mass * np.maximum(-owner, 0)).sum(),
            applicants=applicants.sum(),
            openings=openings.sum(),
        )
        for key, ids in zip(
            ["retained", "rehired", "unemployed"], [retained, rehired, unemployed]
        ):
            r[key + "_net_cash"] = pop[ids] @ cash[ids]
    if not np.isfinite(dividend):
        raise ArithmeticError("non-finite")
    if dividend < 0:
        return dict(r, status="DEFICIT")
    consumption = (initial + cash + dividend)[:, None] + (
        (1 - sim.BASE_TAX) * gross - owner
    )[groups]
    weights = pop[:, None] * weight
    if (consumption <= 0).any():
        if ((consumption <= 0) & (weights > 0)).any():
            return dict(r, status="NO_CONSUMPTION")
        consumption = np.where(weights > 0, consumption, 1.0)
    consumed = (weights * consumption).sum()
    if abs(consumed - product) > 1e-7 or not np.isfinite(consumed):
        raise ArithmeticError("resources")
    util = (weights * np.log(consumption)).sum(axis=1) - pop * penalty
    return dict(
        r,
        status="FEASIBLE",
        consumed=consumed,
        utility=util.sum(),
        bottom_utility=util[bottom].sum() / 0.4,
    )


def compare(r, ref):
    if r["status"] == "FEASIBLE":
        r.update(
            cev_pct=sim.welfare_change(r["utility"], ref["utility"]),
            bottom_cev_pct=sim.welfare_change(
                r["bottom_utility"], ref["bottom_utility"]
            ),
            employment_pp=100 * (ref["nonemployed"] - r["nonemployed"]),
            output_pct=100 * (r["net_output"] / ref["net_output"] - 1),
        )
    return r


def score(t, rule):
    return compare(run(rule, sim.WORLDS[WORLDS[t]]), REF[t])


@lru_cache(None)
def reference(world):
    return sim.simulate(BASE, world)
