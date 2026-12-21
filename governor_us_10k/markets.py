"""Capacity-constrained service purchases, labor matching and goods sales."""

import numpy as np

from .accounting import allocate, cents, aggregate


def employer(law, stats, pay, invoice=0, hire=0, course=0, software=0, first=0):
    return law.values("employer", stats, pay=pay, invoice=invoice, software=software,
                      hire=hire, course=course, first=first)


def purchase(law, stats, old, software, staff):
    return law.values("purchase", stats, old=old, software=software, staff=staff)


def service_market(c, w, shock, providers, required, wage, price, rates, human_aid, q):
    """Whole-job autonomous contracts; split delivery across suppliers is allowed."""
    jobs = len(required)
    capital_charge = c.ai_unit_cost / shock["hardware"] * (c.ai_depreciation + c.ai_hurdle) / shock["software"]
    operating = c.ai_operating_per_week * shock["energy"] / shock["software"] * np.linspace(.9, 1.1, c.providers)
    target = (operating + capital_charge) * (1 + c.ai_markup)
    target *= 1 + .2 * np.maximum(0, providers["load"] - .9)
    target *= 1 - .15 * np.maximum(0, .7 - providers["load"])
    quotes = np.maximum(operating, .5 * providers["fee"] + .5 * target)
    potential = providers["capacity"] * shock["software"]
    available = np.where(providers["closed"], 0., potential)
    grid = c.workforce * c.initial_ai_job_share * c.weeks * 1.5 * shock["grid"] * shock["power"]
    if available.sum() > grid:
        available *= grid / available.sum()
    opening_available = available.copy()
    mix = np.zeros((jobs, c.providers))
    bills = np.zeros(jobs, dtype=np.int64)
    levies = np.zeros(jobs, dtype=np.int64)
    machine = np.zeros(jobs, dtype=bool)
    needed = c.weeks / (1.15 * shock["productivity"])
    live = np.flatnonzero(available > 1e-9)
    demand = np.zeros(c.providers)
    human_cost = (wage - human_aid) * c.weeks
    if len(live):
        cheapest = float(quotes[live].min())
        eligible = required & (w["automation_threshold"] < shock["coverage"])
        savings = human_cost - needed * cheapest * (1 + rates)
        selected = np.flatnonzero(eligible & (savings > 0))
        # Requested capacity includes economically viable unserved contracts.
        demand[live] = len(selected) * needed / len(live)
        order = selected[np.argsort(-savings[selected], kind="stable")]
        for j in order:
            suppliers = sorted(live, key=lambda i: (quotes[i], (int(i) - j - q) % c.providers))
            left, delivery = needed, np.zeros(c.providers)
            for i in suppliers:
                used = min(left, available[i])
                delivery[i], left = used, left - used
            if left > 1e-7:
                continue
            bill = int(cents(delivery * quotes).sum())
            levy = int(np.rint(bill * rates[j]))
            # Compare actual quoted costs against expected labor costs and revenue.
            if bill + levy >= int(cents(human_cost[j])) or bill + levy >= int(cents(w["job_output"][j] * c.weeks * price[w["job_firm"][j]] * (1 - c.input_share))):
                continue
            machine[j], mix[j], bills[j], levies[j] = True, delivery, bill, levy
            available -= delivery
    supplier_receipts = cents(mix * quotes).sum(axis=0)
    if int(supplier_receipts.sum()) != int(bills.sum()):
        raise ArithmeticError("service invoice split")
    return dict(machine=machine, mix=mix, bills=bills, levies=levies, quotes=quotes,
                operating=operating, used=mix.sum(axis=0), available=opening_available,
                demand=demand, receipts=supplier_receipts, human_cost=human_cost,
                rates=rates, needed_weeks=needed, grid=grid)


def labor_market(c, w, h, required, wage, law, stats, q, seed, outside):
    """Retain willing incumbents, then at most job_contacts firm contacts per job seeker."""
    old_job = h["job"].copy()
    assignment = np.full(c.adults, -1, dtype=int)
    occupant = np.full(len(required), -1, dtype=int)
    lost = h["lost"].copy()
    qualified = h["qualified"]

    def willing(ids, pay, lost_value):
        yes = law.values("person", stats, old=w["old"][ids], pay=pay, lost=lost_value)
        no = law.values("person", stats, old=w["old"][ids], pay=0, lost=lost_value)
        return (1 - c.base_tax) * pay + yes - no > outside + .1 * w["old"][ids]

    incumbents = np.flatnonzero((old_job >= 0) & w["worker"])
    incumbents = incumbents[required[old_job[incumbents]]]
    incumbents = incumbents[willing(incumbents, wage[old_job[incumbents]], lost[incumbents])]
    assignment[incumbents] = old_job[incumbents]
    occupant[old_job[incumbents]] = incumbents
    lost[w["worker"] & (assignment < 0)] = 1
    vacancies = required & (occupant < 0)
    initial_vacancies = int(vacancies.sum())
    rng = np.random.default_rng(seed + q * 1_000_003)
    priority = rng.permutation(c.adults)
    firms_by_sector = [np.flatnonzero(w["firm_sector"] == s) for s in range(c.sectors)]
    contacted = np.zeros(c.adults, dtype=bool)
    for attempt in range(c.job_contacts):
        applicants = priority[(assignment[priority] < 0) & w["worker"][priority]]
        if not len(applicants) or not vacancies.any():
            break
        sectors = h["sector"][applicants].copy()
        # Trained second qualifications can be used; search is not all-to-all.
        for sector in range(c.sectors):
            use = ((qualified[applicants] & (1 << sector)) != 0) & ((applicants + attempt) % c.sectors == sector)
            sectors[use] = sector
        contacts = np.empty(len(applicants), dtype=int)
        for sector, choices in enumerate(firms_by_sector):
            ix = np.flatnonzero(sectors == sector)
            contacts[ix] = rng.choice(choices, len(ix))
        for firm in np.unique(contacts):
            positions = np.arange(w["job_start"][firm], w["job_start"][firm] + w["max_positions"][firm])
            jobs = positions[vacancies[positions]]
            if not len(jobs):
                continue
            candidates = applicants[contacts == firm]
            for skill in (3, 2, 1):
                available_jobs = jobs[w["job_skill"][jobs] == skill]
                ids = candidates[(assignment[candidates] < 0) & (h["skill"][candidates] >= skill)]
                if not len(available_jobs) or not len(ids):
                    continue
                pay = wage[available_jobs[0]]
                accepts = willing(ids, pay, 1)
                contacted[ids[accepts]] = True
                ids = ids[accepts][:len(available_jobs)]
                filled = available_jobs[:len(ids)]
                assignment[ids], occupant[filled], vacancies[filled] = filled, ids, False
    employed = assignment >= 0
    hired = employed & (assignment != old_job)
    new_sector = h["sector"].copy()
    new_sector[employed] = w["firm_sector"][w["job_firm"][assignment[employed]]]
    switched = employed & (new_sector != h["sector"])
    # All willing unplaced workers can remain searching; published separately from inactivity.
    unemployed = np.flatnonzero(w["worker"] & ~employed)
    searching = np.zeros(c.adults, dtype=bool)
    searching[unemployed] = willing(unemployed, w["old"][unemployed], 1)
    h.update(job=assignment, lost=lost, sector=new_sector)
    return dict(occupant=occupant, hired=hired, switched=switched, searching=searching,
                vacancies=vacancies, initial_vacancies=initial_vacancies,
                retained=len(incumbents), contacted=contacted)


def goods_market(household_budget, export_budget, output, prices, elasticity):
    """Price-sensitive demand, exact cash settlement, no sale of unavailable goods."""
    household_budget = np.asarray(household_budget, dtype=np.int64)
    total_budget = int(household_budget.sum()) + int(export_budget)
    caps = cents(output * prices)
    sales = np.zeros(len(output), dtype=np.int64)
    weights = np.where(caps > 0, np.maximum(output, 1) * prices ** (-elasticity), 0)
    # Reallocate unsatisfied demand when a cheap firm sells out.
    remaining = total_budget
    for _ in range(len(output) + 1):
        live = (sales < caps) & (weights > 0)
        if remaining <= 0 or not live.any():
            break
        offered = allocate(remaining, weights * live)
        bought = np.minimum(offered, caps - sales)
        sales += bought
        spent = int(bought.sum())
        if not spent:
            break
        remaining -= spent
    actual = int(sales.sum())
    demand_weights = np.r_[household_budget, int(export_budget)]
    spent = allocate(actual, demand_weights) if actual else np.zeros(len(demand_weights), dtype=np.int64)
    if (spent > demand_weights).any():
        raise ArithmeticError("goods spending exceeds cash budget")
    quantities = sales / 100 / prices
    average_price = actual / 100 / quantities.sum() if actual else 1.
    unconstrained = allocate(total_budget, weights) / 100 / prices if weights.sum() else np.zeros(len(output))
    return dict(sales=sales, household_spending=spent[:-1], exports=int(spent[-1]),
                quantity=quantities, price_index=float(average_price),
                unconstrained_demand=unconstrained, rationing=actual / max(1, total_budget))
