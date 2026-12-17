"""Auditable per-worker L01 replay. Same order of events as simulator.simulate."""

import math
from functions import sim

C = sim.CAP


def limit(value, lo, hi):
    if not math.isfinite(value):
        raise ValueError("nonfinite transfer")
    return min(hi, max(lo, float(value)))


def employer(rule, w, bill, software, new):
    return limit(
        rule("employer", w, bill, software, new),
        -0.15 * w,
        0.15 * min(w, C) + 0.8 * min(w, bill),
    )


def transfer(rule, w, y, lost):
    return limit(rule("person", w, y, lost), -0.35 * y, (0.8 if y else 0.65) * C)


def firm(rule, w, j, software, world):
    keep = employer(rule, w, 0, 0, 0)
    if not world.technology:
        return 0.0, 0.0, 1.25 * w, 0.0, keep
    k = sim.DIFFICULTY[j] * (world.software_cost if software else world.robot_cost)
    tool = 0.16 * k
    gain = sim.ASSIST[j] * world.assist_gain

    def tax(staff):
        return world.invoice_share * limit(rule("purchase", w, software, staff), 0, 0.5)

    t0, t1 = tax(0), tax(1)
    aid = employer(rule, w, tool * world.invoice_share * w, software, 0)
    # In units of the original wage. Original L01 tie-break favors retention.
    advantage = gain - (1 + t1) * tool + (aid - keep) / w
    assist = advantage > 0
    cutoff = (1 - keep / w - max(advantage, 0)) / (1 + t0)
    low, high = 0.4 * k, 1.6 * k
    frac = min(1.0, max(0.0, (cutoff - low) / (high - low)))
    spend = w * frac * (low + 0.5 * frac * (high - low))
    augment = w * (1 - frac) * tool * assist
    product = w * (1.25 + (1 - frac) * gain * assist) - (spend + augment) * (
        1 - world.supplier_rent
    )
    return (
        frac,
        (1 - frac) * assist,
        product,
        spend * t0 + augment * t1,
        (1 - frac) * (aid if assist else keep),
    )


def simulate(rule, world):
    output = displaced = assisted = levy = credits = 0.0
    initial = [0.0] * 5
    applications = [0.0] * 5
    seekers = []
    people = []
    for w, cell, m, bracket in sim.PEOPLE:
        j = cell["origin"]
        initial[j] += m
        lost = 0.0
        for soft, share in [(1, sim.SOFTWARE[j]), (0, 1 - sim.SOFTWARE[j])]:
            frac, aug, product, tax, credit = firm(rule, w, j, soft, world)
            lost += m * share * frac
            assisted += m * share * aug
            output += m * share * product
            levy += m * share * tax
            credits += m * share * credit
        displaced += lost
        people.append((m - lost, bracket, w, transfer(rule, w, w, 0)))
        benefit = transfer(rule, w, 0, 1)
        for move in cell["flows"]:
            dest = move["destination"]
            y = w * move["earnings_ratio"]
            cash = transfer(rule, w, y, 1)
            odds = cell["employment"] / (1 - cell["employment"])
            odds *= world.mobility * math.exp(
                world.search_response * (cash - benefit) / w
            )
            count = lost * move["share"]
            applicants = count * odds / (1 + odds)
            applications[dest] += applicants
            seekers.append((dest, count, applicants, bracket, y, cash, benefit))
    vacancies = [
        m * sim.VACANCIES[j] * (0.025 + world.new_tasks * displaced)
        for j, m in enumerate(initial)
    ]
    filled = [min(1.0, v / a) if a else 1.0 for v, a in zip(vacancies, applications)]
    rehired = 0.0
    for dest, count, applicants, bracket, y, cash, benefit in seekers:
        hired = applicants * filled[dest]
        rehired += hired
        output += hired * y * 1.15
        credits += hired * employer(rule, y, 0, 0, 1)
        people.extend([(hired, bracket, y, cash), (count - hired, bracket, 0, benefit)])
    earnings = sum(m * y for m, _, y, _ in people)
    transfers = sum(m * b for m, _, _, b in people)
    profits = output - earnings - levy + credits
    # Settle the dividend tax using actual post-matching population weights.
    capital_tax = sim.BASE_TAX * profits
    incomes = []
    for m, bracket, y, cash in people:
        for owner in sim.OWNERS[bracket]:
            weight = m * owner["prob"]
            gross = profits * (
                world.pooled + (1 - world.pooled) * owner["relative_dividend"]
            )
            tax = limit(rule("owner", gross), -0.8 * C, 0.35 * gross)
            capital_tax += weight * tax
            incomes.append(
                (weight, bracket, y, (1 - sim.BASE_TAX) * (gross + y) - tax + cash)
            )
    dividend = sim.BASE_TAX * earnings + capital_tax + levy - transfers - credits
    r = dict(
        net_output=output,
        earnings=earnings,
        pretax_profits=profits,
        levy=levy,
        credits=credits,
        transfers=transfers,
        capital_tax=capital_tax,
        dividend=dividend,
        displaced=displaced,
        assisted=assisted,
        rehired=rehired,
        nonemployed=displaced - rehired,
    )
    if dividend < 0:
        return dict(r, status="DEFICIT")
    utility = bottom = consumed = 0.0
    for m, bracket, y, base in incomes:
        if m == 0:
            continue
        amount = base + dividend
        if amount <= 0:
            return dict(r, status="NO_CONSUMPTION")
        u = math.log(amount) - sim.PENALTY * (y == 0)
        utility += m * u
        consumed += m * amount
        if bracket == "bottom":
            bottom += m * u / 0.4
    assert abs(consumed - output) < 1e-7
    return dict(
        r, status="FEASIBLE", consumed=consumed, utility=utility, bottom_utility=bottom
    )
