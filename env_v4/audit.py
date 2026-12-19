"""Independent checks on recorded rows. Does not call market or settlement code."""

from math import floor, isclose, log
from statistics import fmean

from env_v3.law import SPEC
from env_v3_1.score import PROFILES


def require(ok, *message):
    if not ok:
        raise ArithmeticError(message)


def audit(world, result, profile="legacy"):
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
        for j in machines:
            window = 10 if j["late"] else 13
            cap = round(j["cap"] * window / 13)
            unit = j["ai_week"]
            require(
                world["firms"][j["firm"]]["threshold"] < a["coverage"],
                q,
                "not qualified",
            )
            require(
                j["sale"] == min(cap, unit * window)
                and j["weeks"] == (j["sale"] + unit - 1) // unit,
                q,
                "AI output",
            )
            require(j["bill"] == j["weeks"] * a["fee"], q, "service rate")
        require(a["used"] == sum(j["weeks"] for j in machines), q, "delivered weeks")
        require(
            a["used"] <= min(a["capacity"], a["requested"], a["eligible_jobs"] * 13),
            q,
            "capacity",
        )
        require(
            a["capacity"]
            <= min(
                floor(a["electricity"] / a["per_week"] + 1e-9),
                floor(old["compute"] * a["algorithm"] + 1e-9),
            ),
            q,
            "physical stock",
        )
        require(
            isclose(a["energy_used"], a["used"] * a["per_week"])
            and a["energy_used"] <= a["electricity"] + 1e-8,
            q,
            "energy",
        )
        require(a["cost"] == a["operating"] * a["used"], q, "operation")
        require(a["revenue"] == sum(j["bill"] for j in machines), q, "service invoice")
        live = old["stock"] - sum(x[1] for x in old["projects"])
        require(
            live >= 0 and a["depreciation"] == round(live * world["wear"]),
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
        require(a["investment"] == a["internal"] + b["subscription"], q, "sources")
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
