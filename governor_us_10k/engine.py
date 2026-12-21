"""One quarter in a cash-accounted open economy with genuinely multi-worker firms.

Cash moves between named sectors. Imports, exports and sovereign debt are explicit
external flows. Unsold services perish; neither prices nor sales are fixed receipts.
"""

from copy import deepcopy
import numpy as np

from .accounting import allocate, aggregate, cents
from .markets import employer, purchase, service_market, labor_market, goods_market


def owner_income(c, w, providers, firm_dividends, provider_dividends):
    public = np.rint(provider_dividends * providers["public_share"]).astype(np.int64)
    private = int(firm_dividends.sum() + provider_dividends.sum() - public.sum())
    return allocate(private, w["ownership"]) + allocate(int(public.sum()), np.ones(c.adults))


def dividends(c, w, state, law, stats):
    firms, providers = state["firms"], state["providers"]
    proposed = []
    for account, ratio in ((firms, c.firm_payout), (providers, c.ai_payout)):
        proposed.append(np.minimum(np.maximum(0, np.rint(account["profit"] * ratio)).astype(np.int64),
                                   np.maximum(0, account["cash"] // 4)))
    trial = owner_income(c, w, providers, *proposed)
    extra = cents(law.values("owner", stats, div=trial / (100 * c.weeks)) * c.weeks)
    burden = c.base_tax + extra.sum() / trial.sum() if trial.sum() else c.payout_reference
    factor = ((1 - burden) / (1 - c.payout_reference)) ** c.payout_elasticity
    paid = [np.minimum(np.rint(x * factor).astype(np.int64), a["cash"] // 4)
            for x, a in zip(proposed, (firms, providers), strict=True)]
    for account, amount in zip((firms, providers), paid, strict=True):
        account["cash"] -= amount
    return paid, owner_income(c, w, providers, *paid), float(factor)


def quarter(case, state, law, stats, q):
    c, w, shock = case["config"], case["world"], case["path"][q - 1]
    h, firms, providers = state["households"], state["firms"], state["providers"]
    n, f, p, weeks = c.adults, c.firms, c.providers, c.weeks
    opening = deepcopy(state)
    previous_jobs = h["job"].copy()
    # Skills and paid-for equipment arrive only on their scheduled date.
    studying = h["pending_skill"] > 0
    h["skill"][studying] = np.maximum(h["skill"][studying], h["pending_skill"][studying])
    h["qualified"][studying] |= 1 << h["pending_sector"][studying]
    h["pending_skill"][:] = 0
    h["pending_sector"][:] = -1
    delivered = np.zeros(p, dtype=np.int64)
    delivered_capacity = np.zeros(p)
    keep = []
    for project in providers["projects"]:
        if project["due"] == q:
            i = project["provider"]
            delivered[i] += project["cost"]
            delivered_capacity[i] += project["capacity"]
        else:
            keep.append(project)
    providers["projects"] = keep
    providers["capital"] += delivered
    providers["capacity"] += delivered_capacity
    (firm_dividends, provider_dividends), dividend, payout_factor = dividends(c, w, state, law, stats)
    h["cash"] += dividend

    jf = w["job_firm"]
    wage = w["job_wage"] * shock["wage"]
    sw = (w["firm_sector"][jf] % 2 == 0).astype(int)
    tool_rate = purchase(law, stats, w["job_wage"], sw, 1)
    machine_rate = purchase(law, stats, w["job_wage"], sw, 0)
    expected_hire = np.ones(len(jf), dtype=int)
    expected_hire[previous_jobs[previous_jobs >= 0]] = 0
    ordinary_aid = employer(law, stats, wage, hire=expected_hire)
    collaborative_aid = employer(law, stats, wage, invoice=w["tool_weekly"], software=sw,
                                  hire=expected_hire, first=(~state["collaborated"]).astype(int))
    expected_extra = w["job_output"] * w["assist_gain"] * firms["price"][jf] * (1 - c.input_share)
    assisted = expected_extra + collaborative_aid - ordinary_aid > w["tool_weekly"] * (1 + tool_rate)
    expected_product = w["job_output"] * (1 + assisted * w["assist_gain"]) * weeks
    reference_product = np.bincount(jf, weights=expected_product, minlength=f) / w["max_positions"]
    desired = np.maximum(0, np.rint(firms["expected"] * shock["orders"] / reference_product)).astype(int)
    physical = np.minimum(w["max_positions"], np.floor(firms["capital"] / (100 * c.firm_capital_per_position)).astype(int))
    max_pay = np.zeros(f)
    np.maximum.at(max_pay, jf, wage)
    # Advance funding: no wage, tax or input bill is paid with nonexistent firm cash.
    affordable = np.maximum(0, firms["cash"] // np.maximum(1, cents(max_pay * weeks * 1.5))).astype(int)
    target = np.minimum.reduce((desired, physical, affordable))
    target[firms["closed"] | shock["outages"]] = 0
    required = w["local_position"] < target[jf]
    market = service_market(c, w, shock, providers, required, wage, firms["price"], machine_rate, ordinary_aid, q)
    machine = market["machine"]
    labor = labor_market(c, w, h, required & ~machine, wage, law, stats, q, case["seed"], c.outside_weekly * shock["outside"])
    state["vacancy_age"] = np.where(labor["vacancies"], state["vacancy_age"] + 1, 0)
    mismatch = np.zeros(len(jf), dtype=bool)
    for sector in range(c.sectors):
        for skill in (1, 2, 3):
            qualified_searchers = labor["searching"] & (h["skill"] >= skill) & ((h["qualified"] & (1 << sector)) != 0)
            if not qualified_searchers.any():
                mismatch |= labor["vacancies"] & (w["firm_sector"][jf] == sector) & (w["job_skill"] == skill)
    jobs = h["job"]
    employees = np.flatnonzero(jobs >= 0)
    used_jobs = jobs[employees]
    human = np.zeros(len(jf), dtype=bool)
    human[used_jobs] = True
    collab = human & assisted
    weekly_pay = np.zeros(n)
    weekly_pay[employees] = wage[used_jobs]
    payroll_household = cents(weekly_pay * weeks)
    payroll_firm = aggregate(jf[used_jobs], payroll_household[employees], f)
    worker_aid = np.zeros(n, dtype=np.int64)
    worker_aid[employees] = cents(employer(law, stats, weekly_pay[employees],
        invoice=np.where(collab[used_jobs], w["tool_weekly"][used_jobs], 0),
        hire=labor["hired"][employees].astype(int), software=sw[used_jobs],
        first=(collab[used_jobs] & ~state["collaborated"][used_jobs]).astype(int)) * weeks)
    first_collaborative = collab & ~state["collaborated"]
    state["collaborated"] |= collab
    aid_firm = aggregate(jf[used_jobs], worker_aid[employees], f)
    tool_bill_job = np.where(collab, cents(w["tool_weekly"] * weeks), 0)
    tool_tax_job = np.rint(tool_bill_job * tool_rate).astype(np.int64)
    machine_bill_firm = aggregate(jf, market["bills"], f)
    tool_bill_firm = aggregate(jf, tool_bill_job, f)
    purchase_tax_firm = aggregate(jf, market["levies"] + tool_tax_job, f)
    job_output = w["job_output"] * weeks * (human + machine) * (1 + collab * w["assist_gain"])
    output = np.bincount(jf, weights=job_output, minlength=f)
    inputs = cents(output * c.input_share)
    firms["cash"] += aid_firm - payroll_firm - machine_bill_firm - tool_bill_firm - purchase_tax_firm - inputs
    h["cash"] += payroll_household
    providers["cash"] += market["receipts"]
    operating_cost = cents(market["used"] * market["operating"])
    # Small fixed operating costs while open, including idle equipment.
    operating_cost += cents(np.where(providers["closed"], 0, providers["capacity"] * c.ai_operating_per_week * .05))
    if (providers["cash"] < operating_cost).any():
        # Providers curtail fixed maintenance if cash is exhausted; never borrow implicitly.
        operating_cost = np.minimum(operating_cost, providers["cash"])
    providers["cash"] -= operating_cost

    # Training is an actual paid service for an unfilled skilled position, available next quarter.
    tuition_firm = np.zeros(f, dtype=np.int64)
    training_grant_firm = np.zeros(f, dtype=np.int64)
    training_grant_household = np.zeros(n, dtype=np.int64)
    trained = np.zeros(n, dtype=bool)
    course_weekly = c.training_weekly_cost
    grant_weekly = float(employer(law, stats, 0, course=course_weekly))
    course_cost, grant_cost = int(cents(course_weekly * weeks)), int(cents(grant_weekly * weeks))
    training_cap = round(c.workforce * c.max_training_workforce_share) if q < c.quarters else 0
    available_people = np.flatnonzero(w["worker"] & (jobs < 0) & labor["searching"])
    for j in np.flatnonzero(labor["vacancies"]):
        if trained.sum() >= training_cap:
            break
        firm, sector, skill = jf[j], w["firm_sector"][jf[j]], w["job_skill"][j]
        expected_benefit = int(cents(.12 * wage[j] * weeks))
        if course_cost - grant_cost >= expected_benefit or firms["cash"][firm] < course_cost - grant_cost:
            continue
        candidates = available_people[~trained[available_people] & (h["skill"][available_people] >= skill - 1)]
        # Do not pay for qualifications the candidate already has.
        candidates = candidates[((h["qualified"][candidates] & (1 << sector)) == 0) | (h["skill"][candidates] < skill)]
        if not len(candidates):
            continue
        person = candidates[(q + int(j)) % len(candidates)]
        trained[person] = True
        h["pending_skill"][person], h["pending_sector"][person] = skill, sector
        firms["cash"][firm] -= course_cost - grant_cost
        tuition_firm[firm] += course_cost
        training_grant_firm[firm] += grant_cost
        training_grant_household[person] = grant_cost

    transfer = cents(law.values("person", stats, old=w["old"], pay=weekly_pay, lost=h["lost"]) * weeks)
    wage_tax = np.rint(payroll_household * c.base_tax).astype(np.int64)
    owner_tax = np.rint(dividend * c.base_tax).astype(np.int64) + cents(law.values("owner", stats, div=dividend / (100 * weeks)) * weeks)
    h["cash"] += transfer - wage_tax - owner_tax
    revenue = int(wage_tax.sum() + owner_tax.sum() + purchase_tax_firm.sum() + np.maximum(0, -transfer).sum())
    spending = int(np.maximum(0, transfer).sum() + aid_firm.sum() + training_grant_firm.sum())
    service = int(cents((c.service_weekly + shock["outlay"]) * weeks * n))
    interest = round(state["debt"] * c.debt_interest)
    balance = revenue - spending - service - interest
    borrowed, repaid = max(0, -balance), min(state["debt"], max(0, balance))
    state["debt"] += borrowed - repaid
    surplus = max(0, balance - repaid)

    # Provider replacement and expansion: real cash purchases, no free entry capital.
    ai_depreciation = np.rint(providers["capital"] * c.ai_depreciation).astype(np.int64)
    providers["capital"] -= ai_depreciation
    providers["capacity"] *= 1 - c.ai_depreciation
    providers["profit"] = market["receipts"] - operating_cost - ai_depreciation
    providers["losses"] = np.where(providers["profit"] < 0, providers["losses"] + 1, 0)
    pending_cost = np.zeros(p, dtype=np.int64)
    pending_capacity = np.zeros(p)
    for project in providers["projects"]:
        pending_cost[project["provider"]] += project["cost"]
        pending_capacity[project["provider"]] += project["capacity"]
    provider_exit = (~providers["closed"] & (providers["losses"] >= c.ai_loss_patience)
                     & (market["used"] < market["available"] * .5) & (pending_cost == 0) & (q < c.quarters))
    provider_writeoff = np.where(provider_exit, providers["capital"], 0)
    providers["capital"] -= provider_writeoff
    providers["capacity"][provider_exit] = 0
    providers["closed"] |= provider_exit
    providers["profit"] -= provider_writeoff
    providers["demand_history"].append(market["demand"].copy())
    providers["demand_history"] = providers["demand_history"][-4:]
    forecast = np.mean(providers["demand_history"], axis=0) / shock["software"]
    unit_cost = c.ai_unit_cost / shock["hardware"]
    desired_capacity = np.minimum(forecast, c.workforce * c.weeks / p)
    replacement_capacity = opening["providers"]["capacity"] * c.ai_depreciation
    expansion_capacity = np.maximum(0, desired_capacity - providers["capacity"] - pending_capacity - replacement_capacity)
    viable = (market["quotes"] - market["operating"]) > unit_cost * (c.ai_depreciation + c.ai_hurdle) / shock["software"]
    replacement_cost = cents(replacement_capacity * unit_cost)
    expansion_cost = cents(expansion_capacity * unit_cost)
    replacement_cost[providers["closed"] | ~viable | (q >= c.quarters)] = 0
    expansion_cost[providers["closed"] | ~viable | (q + c.ai_build_quarters > c.quarters)] = 0
    plan = replacement_cost + expansion_cost
    private_funding = np.minimum(plan, np.maximum(0, providers["cash"] // 2))
    gap = plan - private_funding
    fraction = float(law.values("fund", stats, surplus=surplus / (100 * weeks * n)))
    subscription_total = min(int(gap.sum()), round(surplus * fraction))
    subscription = allocate(subscription_total, gap) if subscription_total else np.zeros(p, dtype=np.int64)
    book = providers["cash"] + providers["capital"] + pending_cost
    denominator = book + subscription
    providers["public_share"] = np.divide(providers["public_share"] * book + subscription, denominator,
                                          out=np.zeros(p), where=denominator > 0)
    providers["cash"] += subscription
    provider_investment = private_funding + subscription
    providers["cash"] -= provider_investment
    for i, amount in enumerate(provider_investment):
        replacement = min(int(amount), int(replacement_cost[i]))
        for investment, lag in ((replacement, 1), (int(amount) - replacement, c.ai_build_quarters)):
            if investment:
                providers["projects"].append(dict(provider=i, due=q + lag, cost=investment,
                                                  capacity=investment / 100 / unit_cost))
    rebate_total = surplus - subscription_total
    rebate = allocate(rebate_total, np.ones(n))
    h["cash"] += rebate

    net_income = payroll_household + dividend + transfer - wage_tax - owner_tax + rebate
    consumption_budget = np.minimum(h["cash"], np.maximum(0, np.rint(
        c.consumption_income_share * net_income + c.consumption_cash_share * opening["households"]["cash"])).astype(np.int64))
    export_budget = int(cents(w["initial_output"].sum() * c.export_share * shock["orders"]))
    goods = goods_market(consumption_budget, export_budget, output, firms["price"], c.price_elasticity)
    h["cash"] -= goods["household_spending"]
    firms["cash"] += goods["sales"]
    firm_depreciation = np.rint(firms["capital"] * c.firm_depreciation).astype(np.int64)
    firms["capital"] -= firm_depreciation
    firms["profit"] = (goods["sales"] + aid_firm + training_grant_firm - payroll_firm - machine_bill_firm
                       - tool_bill_firm - purchase_tax_firm - inputs - tuition_firm - firm_depreciation)
    firms["losses"] = np.where(firms["profit"] < 0, firms["losses"] + 1, 0)
    firm_exit = (~firms["closed"] & (firms["losses"] >= 4) & (output == 0)
                 & (firms["cash"] < cents(max_pay * weeks * 1.5)) & (q < c.quarters))
    firm_writeoff = np.where(firm_exit, firms["capital"], 0)
    firms["capital"] -= firm_writeoff
    firms["profit"] -= firm_writeoff
    firms["closed"] |= firm_exit
    desired_stock = cents(w["base_positions"] * c.firm_capital_per_position)
    wanted_stock = np.minimum(cents(w["max_positions"] * c.firm_capital_per_position),
                              desired_stock + np.where(goods["rationing"] < .95, desired_stock // 20, 0))
    reserve = np.maximum(cents(max_pay * weeks * 1.5), payroll_firm)
    investment = np.minimum(np.maximum(0, wanted_stock - firms["capital"]), np.maximum(0, firms["cash"] - reserve))
    investment[firms["closed"] | (q == c.quarters)] = 0
    firms["cash"] -= investment
    firms["capital"] += investment
    firms["expected"] = .8 * firms["expected"] + .2 * goods["unconstrained_demand"] / shock["orders"]
    sold_fraction = np.divide(goods["quantity"], output, out=np.zeros(f), where=output > 0)
    price_change = c.price_response * (sold_fraction - .90)
    firms["price"] = np.clip(firms["price"] * (1 + price_change), .5, 2.)
    providers["load"] = np.divide(market["used"], market["available"], out=np.zeros(p), where=market["available"] > 0)
    providers["fee"] = market["quotes"]

    # Terminal book-value liquidation is reported separately from current production.
    settlement = np.zeros(n, dtype=np.int64)
    if q == c.quarters:
        provider_book = providers["cash"] + providers["capital"]
        for project in providers["projects"]:
            provider_book[project["provider"]] += project["cost"]
        public_book = np.rint(provider_book * providers["public_share"]).astype(np.int64)
        private_book = int((firms["cash"] + firms["capital"]).sum() + provider_book.sum() - public_book.sum())
        settlement = h["cash"] + allocate(private_book, w["ownership"]) + allocate(int(public_book.sum()) - state["debt"], np.ones(n))
    employed = jobs >= 0
    home = cents((c.home_weekly + w["worker"] * (~employed) * c.outside_weekly * shock["outside"]) * weeks)
    real_consumption = goods["household_spending"] / goods["price_index"] + home
    with_terminal = real_consumption + settlement / goods["price_index"]
    utility = np.log(np.maximum(100 * weeks, with_terminal) / (100 * weeks)) + c.leisure_weight * (~employed) - c.switching_cost * labor["switched"]
    status = "DEBT_LIMIT" if state["debt"] > c.debt_limit_cents else "NO_CONSUMPTION" if (with_terminal <= 0).any() else "FEASIBLE"
    production_firms = np.bincount(jf[human | machine], minlength=f) > 0
    ai_firms = np.bincount(jf[machine | collab], minlength=f) > 0
    public_equity = float(np.dot(providers["public_share"], providers["cash"] + providers["capital"]))
    provider_equity = int((providers["cash"] + providers["capital"]).sum())
    publication = dict(u=float(labor["searching"].sum() / c.workforce),
        wage=float(weekly_pay[employees].mean()) if len(employees) else c.weekly_wage,
        outside=c.outside_weekly * shock["outside"], vacancy=float(labor["vacancies"].sum() / c.workforce),
        rent=float(goods["price_index"]), adoption=float(ai_firms.sum() / max(1, production_firms.sum())),
        fill=float(labor["hired"].sum() / max(1, labor["initial_vacancies"])),
        vacancy_age=float(state["vacancy_age"][labor["vacancies"]].mean()) if labor["vacancies"].any() else 0.,
        mismatch=float(mismatch.sum() / max(1, labor["initial_vacancies"])),
        order_index=float(required.sum() / c.workforce), ai_eff=float(shock["software"]),
        ai_load=float(market["used"].sum() / max(1e-9, market["available"].sum())),
        ai_share=float(market["used"].sum() / max(1, market["used"].sum() + len(employees) * weeks)),
        public_share=public_equity / max(1, provider_equity), debt=state["debt"] / c.debt_limit_cents)
    budget = dict(opening_debt=opening["debt"], revenue=revenue, spending=spending, service=service,
                  interest=interest, borrowed=borrowed, repaid=repaid, surplus=surplus,
                  subscription=subscription_total, rebate=rebate_total, closing_debt=state["debt"])
    groups = []
    for decile in range(10):
        mask = w["decile"] == decile
        groups.append(dict(initial_income_group=decile + 1, adults=int(mask.sum()),
                           potential_workers=int((mask & w["worker"]).sum()), employed=int((mask & employed).sum()),
                           mean_weekly_real_consumption=float(real_consumption[mask].mean() / (100 * weeks)),
                           mean_utility=float(utility[mask].mean())))
    row = dict(q=q, status=status, utility=float(utility.mean()), published=publication,
        employment=int(len(employees)), mean_weekly_real_consumption=float(real_consumption.mean() / (100 * weeks)),
        consumption_dollars=int(goods["household_spending"].sum()) / 100,
        sales_dollars=int(goods["sales"].sum()) / 100,
        net_output_dollars=float((goods["sales"].sum() + home.sum() - inputs.sum() - tool_bill_firm.sum()
                                - operating_cost.sum() - tuition_firm.sum() - firm_depreciation.sum() - ai_depreciation.sum()
                                - firm_writeoff.sum() - provider_writeoff.sum()) / 100),
        machine_jobs=int(machine.sum()), collaborative_jobs=int(collab.sum()),
        first_collaborative_jobs=int(first_collaborative.sum()),
        trained=int(trained.sum()), training_grants_dollars=int(training_grant_firm.sum()) / 100,
        public_equity_dollars=subscription_total / 100, public_service_weekly=c.service_weekly + shock["outlay"],
        ordinary_firms_open=int((~firms["closed"]).sum()), providers_open=int((~providers["closed"]).sum()),
        price_index=goods["price_index"], budget=budget, groups=groups, payout_factor=payout_factor,
        terminal_settlement_dollars=int(settlement.sum()) / 100,
        investment_dollars=int(investment.sum() + provider_investment.sum()) / 100,
        providers=[dict(id=i, price=float(market["quotes"][i]), capacity=float(market["available"][i]),
                        used=float(market["used"][i]), closed=bool(providers["closed"][i]),
                        cash_dollars=int(providers["cash"][i]) / 100,
                        public_share=float(providers["public_share"][i])) for i in range(p)])
    ledger = dict(opening=opening, closing=deepcopy(state), payroll_household=payroll_household,
        payroll_firm=payroll_firm, wage_tax=wage_tax, owner_tax=owner_tax, dividend=dividend,
        firm_dividends=firm_dividends, provider_dividends=provider_dividends, transfer=transfer,
        rebate=rebate, household_spending=goods["household_spending"], sales=goods["sales"],
        inputs=inputs, tool_bill_firm=tool_bill_firm, machine_bill_firm=machine_bill_firm,
        purchase_tax_firm=purchase_tax_firm, aid_firm=aid_firm, worker_aid=worker_aid,
        tuition_firm=tuition_firm, training_grant_firm=training_grant_firm,
        training_grant_household=training_grant_household, trained=trained,
        firm_depreciation=firm_depreciation, firm_writeoff=firm_writeoff, investment=investment,
        operating_cost=operating_cost, ai_depreciation=ai_depreciation, provider_writeoff=provider_writeoff,
        provider_investment=provider_investment, subscription=subscription, delivered=delivered,
        output=output, sold=goods["quantity"], exports=goods["exports"], market=market,
        tool_bill_job=tool_bill_job, tool_tax_job=tool_tax_job, tool_rate=tool_rate,
        home=home, real_consumption=real_consumption, settlement=settlement, utility=utility,
        previous_jobs=previous_jobs, weekly_pay=weekly_pay, switched=labor["switched"],
        human=human, required=required, trained_before=studying)
    return row, ledger
