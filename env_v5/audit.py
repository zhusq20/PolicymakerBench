"""Independent checks on recorded rows. Does not call market or settlement code."""

from math import floor, isclose, log
from statistics import fmean, pstdev

from env_v3.law import SPEC
from env_v3_1.score import PROFILES


def require(ok, *message):
    if not ok:
        raise ArithmeticError(message)


def audit(world, result, profile="legacy", *, exit_market=False):
    pref = PROFILES[profile]
    rows = result["rows"]
    low = sorted(range(20), key=lambda i: (i < world["initial"], world["old"][i]))[:9]
    weights, means, bottoms = [], [], []
    prev = None
    for r in rows:
        q, a, b = r["q"], r["ai"], r["budget"]
        people, firms = r["households"], r["groups"]["firms"]
        old, new = a["opening"], a["closing"]
        require(
            len(people) == 22 and [p["uid"] for p in people] == list(range(22)),
            q,
            "ids",
        )
        if prev is not None:
            require(prev["ai"]["closing"] == old, q, "stock carry")
            require(
                all(
                    p["opening"] == h["savings"]
                    for p, h in zip(people, prev["households"])
                ),
                q,
                "saving carry",
            )
        books = r["order_book"]
        machines = [j for j in books if j["machine"]]
        require(
            len(machines) == r["machines"]
            and sum(j["late"] for j in machines) == r["fallback"],
            q,
            "contracts",
        )
        require(
            len(books) == a["active_jobs"]
            and len({j["firm"] for j in books}) == len(books),
            q,
            "orders",
        )
        require(
            all(0 <= j["sale"] <= j["cap"] for j in books)
            and sum(j["sale"] for j in books) == firms["sales"],
            q,
            "order cap",
        )
        ticks = a.get("ticks_per_week", 1)
        for j in machines:
            window = 10 if j["late"] else 13
            cap = round(j["cap"] * window / 13)
            mix = j["mix"]
            suppliers = a["providers"]
            require(
                len(mix) == len(suppliers)
                and all(type(x) is int and x >= 0 for x in mix)
                and 0 < sum(mix) == j["weeks"] <= window * ticks,
                q,
                "contract mix",
            )
            require(
                world["firms"][j["firm"]]["threshold"] < a["coverage"],
                q,
                "qualification",
            )
            task = j["firm"] % 5
            output = sum(
                x * max(1, round(j["ai_week"] * t["task"][task]))
                for x, t in zip(mix, suppliers)
            )
            require(j["sale"] == min(cap, round(output / ticks)), q, "AI output")
            require(
                world.get("partial", False)
                or j["sale"] == cap
                or j["weeks"] == window * ticks,
                q,
                "incomplete order",
            )
            require(
                j["bill"]
                == sum(round(x * t["fee"] / ticks) for x, t in zip(mix, suppliers)),
                q,
                "service rate",
            )
            last = (
                next(
                    (b["mix"] for b in prev["order_book"] if b["firm"] == j["firm"]), ()
                )
                if prev
                else ()
            )
            prior = tuple(i for i, x in enumerate(last) if x)
            changes = (
                sum(x > 0 and i not in prior for i, x in enumerate(mix)) if prior else 0
            )
            require(
                tuple(j["prior_suppliers"]) == prior
                and j["switching"]
                == changes * round(100 * world.get("switch_cost", 0)),
                q,
                "switching",
            )
        require(a["used"] == sum(j["weeks"] for j in machines), q, "delivered weeks")
        require(
            a["used"]
            <= min(a["capacity"], a["requested"], a["eligible_jobs"] * 13 * ticks),
            q,
            "capacity",
        )
        require(
            a["capacity"]
            <= min(
                floor(a["electricity"] / a["per_week"] * ticks + 1e-9),
                sum(t["potential"] for t in a["providers"]),
            ),
            q,
            "physical stock",
        )
        require(
            isclose(a["energy_used"], a["used"] / ticks * a["per_week"])
            and a["energy_used"] <= a["electricity"] + 1e-8,
            q,
            "energy",
        )
        require(a["revenue"] == sum(j["bill"] for j in machines), q, "service invoice")
        audit_providers(world, r, prev, exit_market=exit_market)
        require(
            b["surplus"] == b["rebate"] + b["subscription"]
            and b["subscription"] == a["subscription"],
            q,
            "funding",
        )
        require(
            0 <= b["subscription"] <= min(a["gap"], b["surplus"]),
            q,
            "no public overdraft",
        )
        debt = prev["budget"]["debt"] if prev else 0
        require(
            b["debt"]
            == debt
            + b["interest"]
            + b["service"]
            + b["spend"]
            + b["paid_due"]
            - b["due"]
            - b["revenue"]
            - b["sale"]
            + b["rebate"]
            + b["subscription"],
            q,
            "public balance",
        )

        def total(key, people=people):
            return sum(p[key] for p in people)

        require(
            total("rebate") == b["rebate"] and total("wages") == firms["wages"],
            q,
            "income",
        )
        require(
            total("ai_public") == a["public_payout"]
            and total("ai_private") == a["private_payout"],
            q,
            "claims",
        )
        require(
            total("ai_public") + total("ai_private") == a["payout"],
            q,
            "AI distributions",
        )
        require(total("dividend") == firms["payout"] + a["payout"], q, "all dividends")
        require(total("consumption") == r["consumption"], q, "consumption")
        require(
            r["net_output"]
            == firms["sales"]
            + total("home")
            - (r["imports"] - a["investment"])
            - r["depreciation"],
            q,
            "production",
        )
        require(
            r["net_output"]
            == total("consumption")
            + b["service"]
            + r["invest"]
            - r["depreciation"]
            + r["exports"]
            - r["imports"],
            q,
            "expenditure",
        )
        for p in people:
            resources = (
                p["wages"]
                + p["home"]
                + p["dividend"]
                + p["transfer"]
                + p["rebate"]
                - p["wage_tax"]
                - p["dividend_tax"]
                + p["paid_claim"]
                - p["claim"]
            )
            require(
                resources == p["resources"]
                and p["opening"] + resources == p["savings"] + p["consumption"],
                q,
                p["uid"],
            )
        if result["status"] == "FEASIBLE":
            require(
                all(
                    p["searching"]
                    == (p["uid"] < 20 and p["hours"] == 0 and p["uid"] in r["willing"])
                    for p in people
                ),
                q,
                "willing",
            )
            require(
                sum(p["searching"] for p in people) == r["failed"]
                and r["failed"] / 20 == r["published"]["u"],
                q,
                "published search",
            )
            cs = [(p["consumption"] + p["settlement"]) / 1300 for p in people]
            u = [
                (log(c) if pref.sigma == 1 else log(1000) + 1 - 1000 / c)
                + pref.alpha * (1 - p["hours"] / 40)
                - 0.06 * p["switched"]
                for c, p in zip(cs, people, strict=True)
            ]
            require(
                isclose(fmean(u), r["utility"], rel_tol=0, abs_tol=1e-10), q, "welfare"
            )
            moments = [1 if pref.sigma == 1 else 1000 / c for c in cs]
            for name, values in (
                ("moment", moments),
                ("bottom_moment", [moments[i] for i in low]),
            ):
                require(
                    isclose(fmean(values), r[name], rel_tol=0, abs_tol=1e-10), q, name
                )
            weights.append(SPEC["discount"] ** (q - 1))
            means.append(fmean(u))
            bottoms.append(fmean(u[i] for i in low))
        prev = r
    if result["status"] != "FEASIBLE":
        return
    require(a["investment"] == 0 and not new["projects"], q, "terminal investment")
    require(
        total("ai_equity") == new["public"] + new["private"]
        and total("fund_equity") == new["public"],
        q,
        "terminal claims",
    )
    require(
        total("equity") == firms["cash"] + firms["capital"] + total("ai_equity"),
        q,
        "liquidation",
    )
    require(
        total("settlement")
        == total("equity") + total("savings") + b["assets"] - b["debt"],
        q,
        "settlement",
    )
    for k, series in (("utility", means), ("bottom", bottoms)):
        observed = sum(x * w for x, w in zip(series, weights)) / sum(weights)
        require(isclose(observed, result[k], abs_tol=1e-10, rel_tol=0), k)


def audit_providers(world, row, prev, *, exit_market=False):
    q, ai = row["q"], row["ai"]
    ticks = ai.get("ticks_per_week", 1)
    providers = ai["providers"]
    require(len(providers) == world.get("providers", 3), q, "provider count")
    require(
        ai["grid"] == floor(ai["electricity"] / ai["per_week"] * ticks + 1e-9),
        q,
        "regional power",
    )
    require(
        ai["load"] == (ai["used"] / ai["capacity"] if ai["capacity"] else None),
        q,
        "load",
    )
    if not prev:
        require(
            ai["opening"]["compute"] == world["initial_weeks"]
            and ai["opening"]["stock"]
            == world["initial_weeks"] * 100 * world["unit_cost"]
            and ai["opening"]["room"] == world["initial_weeks"] + world["spare"],
            q,
            "initial endowment",
        )
    for k in (
        "used",
        "requested",
        "revenue",
        "cost",
        "depreciation",
        "profit",
        "payout",
        "internal",
        "gap",
        "subscription",
        "investment",
        "public_payout",
        "private_payout",
        "energy_used",
        "online",
    ):
        require(ai[k] == sum(a[k] for a in providers), q, k)
    for key in ("opening", "closing"):
        for k in ("cash", "stock", "private", "public", "compute", "room"):
            require(ai[key][k] == sum(a[key][k] for a in providers), q, key, k)
    require(
        sum(a["forecast"] for a in providers) == min(ai["grid"], ai["requested"]),
        q,
        "power forecast",
    )
    require(
        ai["capacity"] == min(ai["grid"], sum(a["capacity"] for a in providers)),
        q,
        "capacity",
    )
    prices = [a["fee"] for a in providers if a["capacity"]]
    require(
        ai["price_cv"] == (pstdev(prices) / fmean(prices) if sum(prices) else None),
        q,
        "dispersion",
    )
    require(
        ai["hhi"]
        == (
            sum((a["used"] / ai["used"]) ** 2 for a in providers)
            if ai["used"]
            else None
        ),
        q,
        "concentration",
    )
    require(
        ai["fee"] == (ai["revenue"] * ticks / ai["used"] if ai["used"] else None),
        q,
        "price",
    )
    require(
        ai["margin"] == (ai["profit"] / ai["revenue"] if ai["revenue"] else None),
        q,
        "margin",
    )
    for i, a in enumerate(providers):
        old, new = a["opening"], a["closing"]
        d = world.get("heterogeneity", 0)
        require(
            a["task"] == tuple(1 + d * (1 if j % 3 == i else -0.5) for j in range(5))
            and a["algorithm"] == ai["algorithm"] * (1 + (i - 1) * d)
            and a["potential"] == floor(old["compute"] * a["algorithm"] * ticks + 1e-9),
            q,
            i,
            "technology",
        )
        require(
            new["last_load"] == a["load"] and new["last_fee"] == a["fee"],
            q,
            i,
            "quote history",
        )
        require(
            a["id"] == i and (not prev or prev["ai"]["providers"][i]["closing"] == old),
            q,
            i,
            "carry",
        )
        require(
            a["used"] == sum(j["mix"][i] for j in row["order_book"] if j["machine"])
            and 0
            <= a["used"]
            <= a["capacity"]
            <= floor(old["compute"] * a["algorithm"] * ticks + 1e-9)
            and a["used"] <= a["forecast"] <= a["requested"],
            q,
            i,
            "deliveries",
        )
        require(
            a["revenue"]
            == sum(
                round(j["mix"][i] * a["fee"] / ticks)
                for j in row["order_book"]
                if j["machine"]
            )
            and a["cost"] == round(a["operating"] * a["used"] / ticks)
            and a["fee"] >= a["operating"]
            and a["energy_used"] == a["used"] / ticks * ai["per_week"],
            q,
            i,
            "operation",
        )
        require(
            a["margin"] == (a["profit"] / a["revenue"] if a["revenue"] else None)
            and a["load"] == (a["used"] / a["capacity"] if a["capacity"] else None),
            q,
            i,
            "ratios",
        )
        require(
            0 <= a["subscription"] <= a["gap"]
            and min(new[k] for k in ("public", "private", "stock", "cash")) >= 0,
            q,
            i,
            "solvency",
        )
        nav = old["private"] + old["public"]
        require(
            a["payout"] == max(0, round(a["profit"] * world["payout_rate"]))
            and a["private_payout"] + a["public_payout"] == a["payout"]
            and a["public_payout"] == round(a["payout"] * old["public"] / max(1, nav))
            and new["public"]
            == old["public"]
            + a["subscription"]
            + round((a["profit"] - a["payout"]) * old["public"] / max(1, nav)),
            q,
            i,
            "ownership",
        )
        live = old["stock"] - sum(x[1] for x in old["projects"])
        retirement = live if exit_market and a["exit"] else round(live * world["wear"])
        require(
            live >= 0 and a["depreciation"] == retirement,
            q,
            "active assets",
        )
        queued = [tuple(x) for x in old["projects"]]
        slow = a["investment"] - a["quick"]
        h = a["hardware"] / (100 * world["unit_cost"])
        require(
            0 <= slow <= a["investment"] and a["quick"] <= a["quick_limit"],
            q,
            "construction",
        )
        if slow:
            queued.append((q + world["build"], slow, slow * h))
        require(
            [tuple(x) for x in new["projects"]] == [x for x in queued if x[0] > q + 1],
            q,
            "project register",
        )
        delivered = sum(x[2] for x in queued if x[0] == q + 1)
        carry = (
            old["compute"] * (1 - world["wear"]) if live > a["depreciation"] else 0.0
        )
        require(
            isclose(new["compute"], carry + a["quick"] * h + delivered, abs_tol=1e-9)
            and isclose(new["room"], old["room"] + delivered)
            and new["compute"] <= new["room"] + 1e-8,
            q,
            "compute carry",
        )
        require(
            a["profit"] == a["revenue"] - a["cost"] - a["depreciation"], q, "profit"
        )
        require(a["investment"] == a["internal"] + a["subscription"], q, "sources")
        require(a["internal"] <= a["available"] * world["finance"], q, "finance")
        require(
            new["stock"] == old["stock"] - a["depreciation"] + a["investment"],
            q,
            "investment",
        )
        require(
            new["cash"]
            == old["cash"] + a["revenue"] - a["cost"] - a["payout"] - a["internal"],
            q,
            "provider cash",
        )
        require(
            new["private"] + new["public"] == new["cash"] + new["stock"],
            q,
            "book value",
        )
