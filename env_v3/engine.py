"""One deterministic path. No RNG or access to the scenario generator from a law."""

from statistics import fmean

from env_v2.engine import check, distribute, firm_close, liquidation, split, treasury
from env_v2.engine import initial as baseline_initial

from .law import DEFAULTS, SPEC, C, InvalidLaw, employer, limit, money, person
from env_v2_2.market import comparison, preference
from . import capital
from .welfare import BASELINE, low_ids, weighted
from .production import W, allocate, course_payment, idle

TAX = SPEC["base_tax"]
HOUSEHOLD = (
    "uid job hours searching switched hired assisted first wages bonus wage_tax "
    "transfer home dividend profit_share dividend_tax paid_claim claim rebate "
    "resources opening consumption savings equity public_net settlement employer_aid "
    "tool_aid course_aid ai_private ai_public ai_equity fund_equity"
).split()


def initial(world):
    people, firms = baseline_initial(world)
    for p in people:
        p.update(course=None, certified=())
    for f in firms:
        f.update(experience=0.0, age=0, premium=0.0)
    return people, firms


def settle(law, stats, channel, args, trace=None):
    if channel == "fund":
        surplus, gap, n = args
        fraction = limit(law.call("fund", stats, surplus / (100 * W * n), trace=trace), 0, 1)
        return min(gap, round(surplus * fraction))
    if channel == "course":
        return course_payment(law, stats, args[0], trace)
    if channel == "purchase":
        return round(
            args[3] * limit(law.call(channel, stats, *args[:3], trace=trace), 0, 0.5)
        )
    if channel == "employer":
        pay, hire, invoice, sw, first = args
        return employer(law, stats, pay, hire, W, trace, invoice, sw, first)
    if channel == "owner":
        d = args[0]
        return money(
            limit(law.call(channel, stats, d, trace=trace), -0.8 * C, 0.35 * d), W
        )
    return person(law, stats, *args, W, trace)


def quarter(
    world,
    shock,
    law,
    stats,
    people,
    firms,
    provider,
    gov,
    demand,
    q,
    path,
    disable=False,
    technology=True,
    final=False,
    anchor=None,
    logging=True,
):
    workers = len(people) - 2
    n = len(people)
    beginning = (
        sum(p["savings"] for p in people) + sum(f["cash"] for f in firms)
        + provider["cash"] - gov["debt"]
    )
    opening_capital = sum(f["capital"] for f in firms) + provider["stock"]
    target = world["slots"] * shock["orders"] + 2 * (demand - 1)
    orders = max(0, min(len(firms), round(target)))
    wage = world["scale"] * shock["wage"]
    outside = world["outside"] * shock["outside"]
    events, changes = [], []

    def record(channel, uid, value, args):
        if not logging:
            return
        trace = []
        actual = settle(law, stats, channel, args, trace)
        check(path, q, f"payment/{channel}/{uid}", value, -actual)
        if trace or value:
            events.append([channel, uid, trace, value])
        if anchor is not None and stats != anchor:
            # Reprice the exact realized contract at the pre-fork publication.
            try:
                base = settle(law, anchor, channel, args)
            except InvalidLaw:
                changes.append([channel, uid, None])
                return
            if base != actual:
                delta = (
                    actual - base
                    if channel in ("person", "employer", "course", "fund")
                    else base - actual
                )
                changes.append([channel, uid, delta])

    market, transactions, assigned, slots = allocate(
        world,
        shock,
        law,
        stats,
        people,
        firms,
        orders,
        outside,
        technology,
        disable,
        final,
        record,
        capital.capacity(world, shock, provider, technology),
    )
    check(
        path,
        q,
        "slots",
        sum(t["sales"] > 0 for t in transactions.values()),
        -len(assigned),
        -sum(t["machine"] for t in transactions.values()),
    )
    check(
        path,
        q,
        "claims",
        market["credits"],
        -sum(transactions[r["job"][0]]["subsidy"] for r in market["records"]),
    )

    receipt = sum(t["invoice"] for t in transactions.values() if t["machine"])
    check(path, q, "AI delivery", market["used_weeks"],
          -sum(t.get("service_weeks", 0) for t in transactions.values()))
    ai = capital.operate(world, shock, provider, market, receipt, final, path, q)
    citizen, private = capital.shares(ai["payout"], provider, world, n)
    ai.update(public_payout=sum(citizen), private_payout=sum(private),
              eligible_jobs=market["eligible_jobs"], active_jobs=market["active_jobs"])
    for j, f in enumerate(firms):
        t = transactions.get(j) or idle()
        f["service_weeks"] = 0
        fee = t["invoice"] if t["machine"] else 0
        flow = t["sales"] + t["subsidy"] - t["imports"] - t["wages"] - t["levy"] - fee
        project = money(200, W)
        check(path, q, f"cashflow/{j}", flow, -t["margin"])
        close = firm_close(
            f["cash"],
            f["capital"],
            flow,
            t["sales"] > 0,
            0.08 * project - 0.02 * f["capital"],
            world["finance"],
            project,
        )
        check(
            path,
            q,
            f"equity/{j}",
            f["cash"],
            f["capital"],
            close["retained"],
            -close["cash"],
            -close["capital"],
        )
        f.update(t, **close)

    def total(key):
        return sum(f[key] for f in firms)

    pool = round(total("payout") * world["profit_share"])
    shares = split(pool, workers) + [0, 0]
    divs = [
        a + b
        for a, b in zip(distribute(total("payout") - pool, n, world["pooled"]), shares)
    ]
    divs = [a+b+c for a,b,c in zip(divs, citizen, private, strict=True)]
    check(path, q, "dividends", total("payout"), ai["payout"], -sum(divs))
    revenue, spend = total("levy"), total("subsidy")
    old_claims = sum(p["claim"] for p in people)
    for i, p in enumerate(people):
        j, hours, hired = assigned.get(i, (None, 0, False))
        worker = i < workers
        if worker and (j is None or j != p["job"]):
            p["lost"] = 1
        switched = int(hired and j % 5 != p["occupation"])
        if j is not None:
            p["occupation"] = j % 5
        rate = transactions[j]["rate"] if hours else 0
        gross = rate * (hours / 40)
        wages = money(gross, W)
        searching = bool(
            worker
            and not hours
            and (
                i in market["willing"]
                or preference(
                    law, stats, p["old"], wage, 1, W, outside + 0.10 * p["old"]
                )
            )
        )
        args = p["old"], gross, p["lost"]
        transfer = person(law, stats, *args, W)
        record("person", i, transfer, args)
        d = divs[i] / (100 * W)
        owner = settle(law, stats, "owner", (d,))
        record("owner", i, owner, (d,))
        tax = round(wages * TAX) + round(divs[i] * TAX) + owner
        revenue += tax
        spend += transfer
        home = money(150 + (outside * (1 - hours / 40) if worker else 0), W)
        claim = round(max(0, transfer) * world.get("defer", 0))
        income = wages + divs[i] + home - tax + transfer + p["claim"] - claim
        t = transactions[j] if hours else {}
        aid = t.get("subsidy", 0)
        # Informational employer amounts, never counted as household income.
        tool_aid = 0
        if logging and t.get("assisted") and not (disable and hired):
            try:
                tool_aid = aid - employer(law, stats, gross, int(hired), W)
            except InvalidLaw:
                tool_aid = None
        p.update(
            ai_private=private[i], ai_public=citizen[i], ai_equity=0, fund_equity=0,
            profit_share=shares[i],
            wage_tax=round(wages * TAX),
            dividend_tax=round(divs[i] * TAX) + owner,
            paid_claim=p["claim"],
            employer_aid=aid,
            tool_aid=tool_aid if logging else None,
            assisted=bool(t.get("assisted")),
            first=bool(t.get("first")),
            bonus=wages - money(slots[j].pay * (hours / 40), W) if hours else 0,
            course_aid=market["courses"].get(i, (0, 0, 0))[2],
            equity=0,
            public_net=0,
            job=j,
            hours=hours,
            hourly=rate / 40,
            searching=searching,
            duration=p["duration"] + 1 if searching else 0,
            switched=switched,
            dividend=divs[i],
            wages=wages,
            tax=tax,
            transfer=transfer,
            home=home,
            claim=claim,
            income=income,
            hired=hired,
        )

    check(path, q, "payroll", total("wages"), -sum(p["wages"] for p in people))
    check(path, q, "population", len({p["uid"] for p in people}), -n)
    check(path, q, "employment", sum(p["hours"] > 0 for p in people), -len(assigned))
    # Separate negative transfers as receipts for the budget.
    charges = sum(max(0, -p["transfer"]) for p in people) + sum(
        max(0, -f["subsidy"]) for f in firms
    )
    budget = treasury(
        gov["debt"],
        revenue + charges,
        spend + charges,
        n,
        old_claims,
        sum(p["claim"] for p in people),
        shock.get("sale", 0),
        gov["assets"],
    )
    args = (budget["rebate"], ai["gap"], n)
    subscription = settle(law, stats, "fund", args) if ai["gap"] else 0
    if ai["gap"]:
        record("fund", 0, subscription, args)
    budget["surplus"] = budget["rebate"]
    budget["subscription"] = subscription
    budget["rebate"] -= subscription
    capital.invest(provider, ai, subscription, path, q)
    check(
        path,
        q,
        "budget",
        gov["debt"],
        budget["interest"],
        spend,
        budget["service"],
        old_claims,
        -budget["due"],
        -budget["sale"],
        -revenue,
        budget["rebate"],
        subscription,
        -budget["debt"],
    )
    check(path, q, "assets", gov["assets"], -budget["assets"], -budget["sale"])
    gov.update(budget)
    for p, rebate in zip(people, split(budget["rebate"], n)):
        resources = p["income"] + rebate
        consumption = round(0.90 * resources + 0.20 * p["savings"])
        p.update(
            opening=p["savings"],
            resources=resources,
            savings=p["savings"] + resources - consumption,
            consumption=consumption,
            rebate=rebate,
            settlement=0,
        )
    consumed = sum(p["consumption"] for p in people)
    output = total("sales") + sum(p["home"] for p in people)
    end = sum(p["savings"] for p in people) + total("cash") + provider["cash"] - gov["debt"]
    # Equipment imports enter both investment and imports. Only depreciation
    # and current imported inputs reduce this period's domestic net product.
    inputs = total("imports") + ai["cost"]
    investment = total("invest") + ai["investment"]
    depreciation = total("depreciation") + ai["depreciation"]
    closing_capital = total("capital") + provider["stock"]
    exports = end - beginning + gov["interest"] - gov["sale"]
    check(
        path,
        q,
        "resources",
        output,
        -consumed,
        -gov["service"],
        -investment,
        -inputs,
        -exports,
    )
    check(
        path,
        q,
        "capital",
        opening_capital,
        investment,
        -depreciation,
        -closing_capital,
    )
    check(
        path,
        q,
        "net product",
        output,
        -depreciation,
        -consumed,
        -gov["service"],
        opening_capital,
        -closing_capital,
        -inputs,
        -exports,
    )
    if final:
        equity = distribute(total("cash") + total("capital"), n, world["pooled"])
        fund_claims = split(provider["public"], n)
        private_claims = distribute(provider["private"], n, world["ai_pooled"])
        for i, p in enumerate(people):
            p["fund_equity"] = fund_claims[i]
            p["ai_equity"] = fund_claims[i] + private_claims[i]
            equity[i] += p["ai_equity"]
        amounts = liquidation(
            gov,
            [p["claim"] for p in people],
            [p["savings"] for p in people],
            equity,
        )
        check(
            path,
            q,
            "liquidation",
            sum(amounts),
            -end,
            -closing_capital,
            -gov["assets"],
        )
        for p, amount in zip(people, amounts):
            p["settlement"] = amount
            p["equity"] = equity[p["uid"]]
            p["public_net"] = amount - p["claim"] - p["savings"] - p["equity"]
    status = "FEASIBLE"
    if gov["debt"] + gov["due"] > SPEC["debt_quarters"] * money(world["scale"], W) * n:
        status = "DEBT_LIMIT"
    elif min(p["consumption"] + min(0, p["settlement"]) for p in people) <= 0:
        status = "NO_CONSUMPTION"
    failed = sum(p["searching"] for p in people)
    human_weeks = W * sum(p["hours"] for p in people) / 40
    published = dict(
        ai_eff=shock["eta"],
        ai_load=ai["used"] / max(1, ai["capacity"]),
        ai_share=ai["used"] / max(1, ai["used"] + human_weeks),
        public_share=provider["public"] / max(1, provider["public"] + provider["private"]),
        u=failed / workers,
        wage=fmean(transactions[j]["rate"] for j, _, _ in assigned.values())
        if assigned
        else DEFAULTS["wage"],
        outside=outside,
        vacancy=len(market["unfilled"]) / workers,
        rent=shock["price"],
        order_index=orders / workers,
        fill=market["hires"] / len(market["posted"])
        if market["posted"]
        else DEFAULTS["fill"],
        mismatch=len(market["mismatch"]) / max(1, len(market["posted"])),
        vacancy_age=fmean(firms[j]["age"] for j in market["unfilled"])
        if market["unfilled"]
        else 0,
        adoption=(total("machine") + total("assisted"))
        / max(1, len(assigned) + total("machine")),
    )
    groups = {}
    for name, group in (
        ("employed", [p for p in people if p["hours"]]),
        ("nonemployed", [p for p in people[:workers] if not p["hours"]]),
        ("investors", people[workers:]),
    ):
        groups[name] = dict(
            count=len(group),
            **{
                k: sum(p[k] for p in group)
                for k in (
                    "wages",
                    "hours",
                    "home",
                    "tax",
                    "dividend",
                    "transfer",
                    "savings",
                    "consumption",
                    "settlement",
                )
            },
        )
    groups["firms"] = {
        k: total(k)
        for k in (
            "cash",
            "capital",
            "retained",
            "profit",
            "payout",
            "wages",
            "subsidy",
            "levy",
            "sales",
        )
    }
    return dict(
        q=q,
        status=status,
        read=stats,
        published=published,
        events=events,
        orders=orders,
        groups=groups,
        households=[{k: p[k] for k in HOUSEHOLD} for p in people] if logging else [],
        first=sum(t.get("first", False) for t in transactions.values()),
        changes=changes,
        assisted=total("assisted"),
        fallback=total("fallback"),
        tech_output=total("gain"),
        rentals=total("invoice"),
        courses=market["courses"],
        tuition_grants=market["grants"],
        mismatch=market["mismatch"],
        unfilled=market["unfilled"],
        trained=sum(bool(p["certified"]) for p in people),
        raises=sum(f["premium"] > 0 for f in firms),
        experience=fmean(f["experience"] for f in firms),
        employment=len(assigned),
        failed=failed,
        part_time=sum(p["hours"] == 20 for p in people),
        inactive=workers - len(assigned) - failed,
        filled=[r["job"] for r in market["records"]],
        credits=market["credits"],
        openings=len(market["posted"]),
        budget=budget,
        ai=ai,
        output=output,
        net_output=output - inputs - depreciation,
        consumption=consumed,
        exports=exports + inputs + ai["investment"],
        net_exports=exports,
        imports=inputs + ai["investment"],
        invest=investment,
        depreciation=depreciation,
        machines=sum(f["machine"] for f in firms),
        demand=consumed / (n * money(world["scale"], W)),
    )


def replay(
    world,
    shocks,
    law,
    *,
    path="sample",
    freeze=None,
    disable=False,
    technology=True,
    detail=False,
    preferences=BASELINE,
    logging=True,
):
    from .scenarios import configure

    world = configure(world)
    people, firms = initial(world)
    provider = capital.initial(world)
    gov = dict(debt=0, due=0, assets=world.get("assets", 0))
    published, demand = DEFAULTS.copy(), 1
    rows = []
    anchor = None
    bottom = low_ids(world)
    for q, shock in enumerate(shocks, 1):
        try:
            row = quarter(
                world,
                shock,
                law,
                published,
                people,
                firms,
                provider,
                gov,
                demand,
                q,
                path,
                disable,
                technology,
                q == len(shocks),
                anchor,
                logging,
            )
        except InvalidLaw:
            return dict(status="INVALID", q=q, rows=rows, law=law.digest)
        if freeze is None or q <= freeze:
            published = row["published"]
        if q == SPEC["fork"]:
            anchor = row["published"]
        demand = row["demand"]
        rows.append(row)
        if detail:
            row.update(
                residents=[p.copy() for p in people], firms=[f.copy() for f in firms]
            )
        if row["status"] != "FEASIBLE":
            return dict(status=row["status"], q=q, rows=rows, law=law.digest)
        row.update(preferences.quarter(people, shock["eta"], bottom))
    scores = weighted(rows, [preferences.beta**t for t in range(len(rows))])
    return dict(
        status="FEASIBLE",
        **scores,
        employment=fmean(r["employment"] for r in rows),
        output=fmean(r["net_output"] for r in rows),
        debt=gov["debt"],
        rows=rows,
        law=law.digest,
    )


def paired(world, shocks, law, **kwargs):
    result = replay(world, shocks, law, **kwargs)
    control = replay(
        world, shocks, law, disable=True, **dict(kwargs, logging=False, detail=False)
    )
    result["no_credit_status"] = control["status"]
    for i, a in enumerate(result["rows"]):
        a["counterfactual"] = None
        if i < len(control["rows"]):
            b = control["rows"][i]
            a["counterfactual"] = dict(
                comparison(a, b),
                filled=b["filled"],
                employment=b["employment"],
                status=b["status"],
            )
    return result


def submission(source, world, paths, mandate="submission", *, preferences=BASELINE):
    """Compile one answer once for all futures. Engine errors propagate to the runner."""
    from .law import Law

    try:
        law = Law(source)
    except InvalidLaw as exc:
        return [dict(status="INVALID", reason=str(exc), rows=[]) for _ in paths]
    return [
        paired(world, shocks, law, path=f"{mandate}/{i}", preferences=preferences)
        for i, shocks in enumerate(paths)
    ]
