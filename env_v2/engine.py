"""One deterministic path. No RNG or access to the scenario generator from a law."""
import math
from statistics import fmean

from .law import C, DEFAULTS, SPEC, InvalidLaw, employer, limit, money, person
from .market import Applicant, Slot, clearing, comparison, preference

W = SPEC["weeks"]
TAX = SPEC["base_tax"]


def split(amount, n):
    base, extra = divmod(amount, n)
    return [base + (i < extra) for i in range(n)]


def distribute(total, n, pooled):
    shared = round(pooled * total)
    result = split(shared, n)
    result[-2:] = [a + b for a, b in zip(result[-2:], split(total - shared, 2))]
    return result


def check(path, q, account, *terms):
    residual = sum(terms)
    tolerance = (0 if all(isinstance(t, int) for t in terms)
                 else 1e-8 * max(1, sum(map(abs, terms))))
    if not math.isfinite(residual) or abs(residual) > tolerance:
        raise ArithmeticError((path, q, account, residual, terms))


def firm_close(cash, capital, flow, orders, expected, finance, project):
    """Self-financed indivisible investment, finance is the usable cash fraction."""
    depreciation = round(capital * SPEC["depreciation"])
    profit = flow - depreciation
    payout = max(0, round(0.8 * profit))
    available = cash + flow - payout
    invest = project if (orders and expected > 0.04 * project and
                         available * finance >= project) else 0
    return dict(profit=profit, payout=payout, retained=profit - payout,
                depreciation=depreciation, invest=invest, cash=available - invest,
                capital=capital - depreciation + invest)


def treasury(debt, revenue, spend, n, due=0, deferred=0, sale=0, assets=0):
    """Public assets are non-yielding and sold to the external sector at book value."""
    if not 0 <= sale <= assets or not 0 <= deferred <= spend:
        raise ValueError("sale or deferral")
    interest = round(debt * SPEC["interest"])
    service = n * money(SPEC["service_weekly"], W)
    gap = debt + interest + service + spend + due - deferred - revenue - sale
    # Reserve enough for next quarter's accrued claims before rebating a surplus.
    rebate = max(0, -gap - deferred)
    return dict(debt=gap + rebate, service=service, interest=interest, rebate=rebate,
                due=deferred, assets=assets - sale, revenue=revenue, spend=spend,
                sale=sale, paid_due=due)


def liquidation(gov, claims, wealth, equity):
    """Settle all arrears, retire debt, and redeem household and corporate assets."""
    n = len(wealth)
    if sum(claims) != gov["due"]:
        raise ArithmeticError("unfunded claims")
    residual = split(gov["assets"] - gov["debt"] - gov["due"], n)
    return [sum(parts) for parts in zip(claims, wealth, equity, residual, strict=True)]


def initial(world):
    residents = []
    for i, wage in enumerate(world["old"] + [0, 0]):
        residents.append(dict(uid=i, old=wage, occupation=i % 5, skill=1 + i % 2,
                              job=i if i < world["initial"] else None, savings=money(300, W),
                              duration=0, claim=0, lost=int(i >= world["initial"] and wage > 0)))
    firms = [dict(cash=money(200, W), capital=money(350, W)) for _ in world["firms"]]
    return residents, firms


def quarter(world, shock, law, stats, people, firms, gov, demand, q, path,
            disable=False, technology=True, final=False):
    workers = len(people) - 2
    n = len(people)
    beginning = sum(p["savings"] for p in people) + sum(f["cash"] for f in firms) - gov["debt"]
    opening_capital = sum(f["capital"] for f in firms)
    target = world["slots"] * shock["orders"] + 2 * (demand - 1)
    orders = max(0, min(len(firms), round(target)))
    wage = world["scale"] * shock["wage"]
    outside = world["outside"] * shock["outside"]
    prior = {p["job"]: p for p in people if p["job"] is not None}
    slots, transactions, assigned, events = [], {}, {}, []
    pay = [round(wage * f["relative"], 2) for f in world["firms"]]

    def reservation(p):
        return outside + 0.10 * p["old"]

    def event(channel, uid, trace, cents):
        if trace or cents:
            events.append([channel, uid, trace, cents])

    for j, (setting, state) in enumerate(zip(world["firms"], firms, strict=True)):
        if j >= orders or j == shock["closure"]:
            continue
        w = pay[j]
        product = round(w * setting["productivity"] + 0.08 * state["capital"] / (100 * W), 2)
        recruiting = round(setting["cost"] * w, 2)
        training = round(0.04 * w, 2)
        incumbent = prior.get(j)
        hours = 0
        if incumbent:
            hours = preference(law, stats, incumbent["old"], w, incumbent["lost"],
                               W, reservation(incumbent))
        new = int(not hours)
        fraction = (hours or 40) / 40
        credit = 0 if disable and new else employer(law, stats, w * fraction, new, W)
        cost = money(w * fraction, W) - credit + new * money(recruiting + training, W)
        surplus = money(product * fraction, W) - cost
        if technology:
            trace = []
            rate = limit(law.call("purchase", stats, w, setting["software"], 0, trace=trace), 0, 0.5)
            invoice = money(w * setting["difficulty"] * shock["price"], W)
            levy = round(invoice * rate)
            sales = money(product, W)
            if sales - invoice - levy > max(0, surplus):
                transactions[j] = dict(sales=sales, imports=invoice, levy=levy, wages=0,
                                       subsidy=0, machine=True)
                event("purchase", j, trace, levy)
                continue
        if hours and surplus > 0:
            assigned[incumbent["uid"]] = (j, hours, False)
        else:
            slots.append(Slot(j, 0, j % 5, setting["skill"], w, product, recruiting, training))

    available = [p for p in people[:workers] if p["uid"] not in assigned]
    pool = [Applicant(p["uid"], (p["occupation"], (p["occupation"] + 1) % 5),
                      p["skill"], p["old"], reservation(p), (p["job"], 0)) for p in available]
    market = clearing(slots, pool, law, stats, W, disable)
    for record in market["records"]:
        assigned[record["uid"]] = (record["job"][0], record["hours"], True)

    for uid, (j, hours, hired) in assigned.items():
        setting = world["firms"][j]
        w = pay[j]
        gross = w * hours / 40
        product = round(w * setting["productivity"] + 0.08 * firms[j]["capital"] / (100 * W), 2)
        trace = []
        aid = 0 if disable and hired else employer(law, stats, gross, int(hired), W, trace)
        event("employer", j, trace, aid)
        expense = money(round(setting["cost"] * w, 2) + round(0.04 * w, 2), W) if hired else 0
        transactions[j] = dict(sales=money(product * hours / 40, W), imports=expense,
                               levy=0, wages=money(gross, W), subsidy=aid, machine=False)
    check(path, q, "slots", len(transactions), -len(assigned),
          -sum(t["machine"] for t in transactions.values()))
    check(path, q, "claims", market["credits"],
          -sum(transactions[r["job"][0]]["subsidy"] for r in market["records"]))

    for j, f in enumerate(firms):
        t = transactions.get(j, dict(sales=0, imports=0, wages=0, subsidy=0, levy=0, machine=False))
        flow = t["sales"] + t["subsidy"] - t["imports"] - t["wages"] - t["levy"]
        project = money(200, W)
        close = firm_close(f["cash"], f["capital"], flow, j in transactions,
                           0.08 * project - 0.02 * f["capital"], world["finance"], project)
        check(path, q, f"equity/{j}", f["cash"], f["capital"], close["retained"],
              -close["cash"], -close["capital"])
        f.update(t, **close)

    def total(key):
        return sum(f[key] for f in firms)

    divs = distribute(total("payout"), n, world["pooled"])
    check(path, q, "dividends", total("payout"), -sum(divs))
    revenue, spend = total("levy"), total("subsidy")
    old_claims = sum(p["claim"] for p in people)
    relief = {}
    for i, p in enumerate(people):
        j, hours, hired = assigned.get(i, (None, 0, False))
        worker = i < workers
        if worker and (j is None or j != p["job"]):
            p["lost"] = 1
        switched = int(hired and j % 5 != p["occupation"])
        if j is not None:
            p["occupation"] = j % 5
        rate = pay[j] if hours else 0
        gross = rate * hours / 40
        wages = money(gross, W)
        searching = bool(worker and not hours and (i in market["willing"] or
                         preference(law, stats, p["old"], wage, 1, W, reservation(p))))
        trace = []
        transfer = person(law, stats, p["old"], gross, p["lost"], W, trace)
        event("person", i, trace, transfer)
        if trace and trace[0][1] and wages:
            saving = transfer + money(0.35 * gross, W)
            if saving > 0:
                relief[i] = saving
        trace = []
        d = divs[i] / (100 * W)
        owner = money(limit(law.call("owner", stats, d, trace=trace), -0.8 * C, 0.35 * d), W)
        event("owner", i, trace, owner)
        tax = round(wages * TAX) + round(divs[i] * TAX) + owner
        revenue += tax
        spend += transfer
        home = money(150 + (outside * (1 - hours / 40) if worker else 0), W)
        claim = round(max(0, transfer) * world.get("defer", 0))
        income = wages + divs[i] + home - tax + transfer + p["claim"] - claim
        p.update(job=j, hours=hours, hourly=rate / 40, searching=searching,
                 duration=p["duration"] + 1 if searching else 0, switched=switched,
                 dividend=divs[i], wages=wages, tax=tax, transfer=transfer, home=home,
                 claim=claim, income=income, hired=hired)

    check(path, q, "payroll", total("wages"), -sum(p["wages"] for p in people))
    check(path, q, "population", len({p["uid"] for p in people}), -n)
    check(path, q, "employment", sum(p["hours"] > 0 for p in people), -len(assigned))
    # Separate negative transfers as receipts for the budget.
    charges = sum(max(0, -p["transfer"]) for p in people) + sum(max(0, -f["subsidy"]) for f in firms)
    budget = treasury(gov["debt"], revenue + charges, spend + charges, n, old_claims,
                      sum(p["claim"] for p in people), shock.get("sale", 0), gov["assets"])
    check(path, q, "budget", gov["debt"], budget["interest"], spend, budget["service"],
          old_claims, -budget["due"], -budget["sale"], -revenue, budget["rebate"], -budget["debt"])
    check(path, q, "assets", gov["assets"], -budget["assets"], -budget["sale"])
    gov.update(budget)
    for p, rebate in zip(people, split(budget["rebate"], n)):
        resources = p["income"] + rebate
        consumption = round(0.90 * resources + 0.20 * p["savings"])
        p.update(savings=p["savings"] + resources - consumption, consumption=consumption,
                 rebate=rebate, settlement=0)
    consumed = sum(p["consumption"] for p in people)
    output = total("sales") + sum(p["home"] for p in people)
    end = sum(p["savings"] for p in people) + total("cash") - gov["debt"]
    exports = end - beginning + gov["interest"] - gov["sale"]
    check(path, q, "resources", output, -consumed, -gov["service"], -total("invest"),
          -total("imports"), -exports)
    check(path, q, "capital", opening_capital, total("invest"), -total("depreciation"),
          -total("capital"))
    check(path, q, "net product", output, -total("depreciation"), -consumed, -gov["service"],
          opening_capital, -total("capital"), -total("imports"), -exports)
    if final:
        amounts = liquidation(gov, [p["claim"] for p in people], [p["savings"] for p in people],
                              distribute(total("cash") + total("capital"), n, world["pooled"]))
        check(path, q, "liquidation", sum(amounts), -end, -total("capital"), -gov["assets"])
        for p, amount in zip(people, amounts):
            p["settlement"] = amount
    status = "FEASIBLE"
    if gov["debt"] + gov["due"] > SPEC["debt_quarters"] * money(world["scale"], W) * n:
        status = "DEBT_LIMIT"
    elif min(p["consumption"] + min(0, p["settlement"]) for p in people) <= 0:
        status = "NO_CONSUMPTION"
    failed = sum(p["searching"] for p in people)
    published = dict(u=failed / workers, wage=fmean(pay[j] for j, _, _ in assigned.values())
                     if assigned else DEFAULTS["wage"], outside=outside,
                     vacancy=(len(market["posted"]) - market["hires"]) / workers)
    groups = {}
    for name, group in (("employed", [p for p in people if p["hours"]]),
                        ("nonemployed", [p for p in people[:workers] if not p["hours"]]),
                        ("investors", people[workers:])):
        groups[name] = dict(count=len(group), **{
            k: sum(p[k] for p in group) for k in ("wages", "hours", "home", "tax", "dividend",
                                                  "transfer", "savings", "consumption", "settlement")})
    groups["firms"] = {k: total(k) for k in ("cash", "capital", "retained", "profit", "payout",
                                             "wages", "subsidy", "levy", "sales")}
    return dict(q=q, status=status, read=stats, published=published, events=events, orders=orders,
                groups=groups, relief_vs_max_tax=relief,
                employment=len(assigned), failed=failed, part_time=sum(p["hours"] == 20 for p in people),
                inactive=workers - len(assigned) - failed, filled=[r["job"] for r in market["records"]],
                credits=market["credits"], openings=len(market["posted"]), budget=budget,
                output=output, net_output=output - total("imports") - total("depreciation"),
                consumption=consumed, exports=exports, imports=total("imports"), invest=total("invest"),
                depreciation=total("depreciation"), machines=sum(f["machine"] for f in firms),
                demand=consumed / (n * money(world["scale"], W)))


def replay(world, shocks, law, *, path="sample", freeze=None, disable=False,
           technology=True, detail=False):
    people, firms = initial(world)
    gov = dict(debt=0, due=0, assets=world.get("assets", 0))
    published, demand = DEFAULTS.copy(), 1
    rows = []
    bottom = set(sorted(range(len(people) - 2), key=lambda i: (i < world["initial"], world["old"][i]))
                 [:round(0.4 * len(people))])
    for q, shock in enumerate(shocks, 1):
        try:
            row = quarter(world, shock, law, published, people, firms, gov, demand, q,
                          path, disable, technology, q == len(shocks))
        except InvalidLaw:
            return dict(status="INVALID", q=q, rows=rows, law=law.digest)
        if freeze is None or q <= freeze:
            published = row["published"]
        demand = row["demand"]
        rows.append(row)
        if detail:
            row.update(residents=[p.copy() for p in people], firms=[f.copy() for f in firms])
        if row["status"] != "FEASIBLE":
            return dict(status=row["status"], q=q, rows=rows, law=law.digest)
        utils = [math.log((p["consumption"] + p["settlement"]) / (100 * W))
                 + SPEC["leisure"] * (1 - p["hours"] / 40)
                 - SPEC["unemployment"] * p["searching"] - SPEC["switch"] * p["switched"]
                 for p in people]
        row.update(utility=fmean(utils), bottom=fmean(utils[i] for i in sorted(bottom)))
    weights = [SPEC["discount"] ** i for i in range(len(rows))]

    def discounted(key):
        return sum(w * row[key] for w, row in zip(weights, rows)) / sum(weights)
    return dict(status="FEASIBLE", utility=discounted("utility"), bottom=discounted("bottom"),
                employment=fmean(r["employment"] for r in rows),
                output=fmean(r["net_output"] for r in rows), debt=gov["debt"], rows=rows, law=law.digest)


def paired(world, shocks, law, **kwargs):
    result = replay(world, shocks, law, **kwargs)
    control = replay(world, shocks, law, disable=True, **kwargs)
    result["no_credit_status"] = control["status"]
    for i, a in enumerate(result["rows"]):
        a["counterfactual"] = None
        if i < len(control["rows"]):
            b = control["rows"][i]
            a["counterfactual"] = dict(comparison(a, b), filled=b["filled"],
                                       employment=b["employment"], status=b["status"])
    return result


def submission(source, world, paths, mandate="submission"):
    """Compile one answer once for all futures. Engine errors propagate to the runner."""
    from .law import Law

    try:
        law = Law(source)
    except InvalidLaw as exc:
        return [dict(status="INVALID", reason=str(exc), rows=[]) for _ in paths]
    return [paired(world, shocks, law, path=f"{mandate}/{i}") for i, shocks in enumerate(paths)]
