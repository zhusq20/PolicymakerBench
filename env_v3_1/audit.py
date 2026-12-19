"""Independent checks on recorded rows. Does not call market or settlement code."""
from math import floor, isclose, log
from statistics import fmean

from env_v3.law import SPEC
from .score import PROFILES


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
        require(len(people) == 22 and [p["uid"] for p in people] == list(range(22)), q, "ids")
        if prev is not None:
            require(prev["ai"]["closing"] == old, q, "stock carry")
            require(all(p["opening"] == h["savings"] for p,h in zip(people,prev["households"])), q, "saving carry")
        require(a["used"] == r["machines"] * 13 - r["fallback"] * 3, q, "delivered weeks")
        require(a["used"] <= min(a["capacity"], a["requested"], a["eligible_jobs"] * 13), q, "capacity")
        require(a["capacity"] <= min(world["energy_weeks"], floor(old["stock"]*a["eta"]/(100*world["unit_cost"]))), q, "physical stock")
        require(a["cost"] == 100 * world["operating_cost"] * a["used"], q, "operation")
        require(a["revenue"] == 100 * world["fee"] * a["used"], q, "service invoice")
        require(a["profit"] == a["revenue"] - a["cost"] - a["depreciation"], q, "profit")
        require(a["investment"] == a["internal"] + b["subscription"], q, "sources")
        require(a["internal"] <= a["available"] * world["finance"], q, "finance")
        require(new["stock"] == old["stock"] - a["depreciation"] + a["investment"], q, "investment")
        require(new["cash"] == old["cash"] + a["revenue"] - a["cost"] - a["payout"] - a["internal"], q, "provider cash")
        require(new["private"] + new["public"] == new["cash"] + new["stock"], q, "book value")
        require(b["surplus"] == b["rebate"] + b["subscription"] and b["subscription"] == a["subscription"], q, "funding")
        require(0 <= b["subscription"] <= min(a["gap"], b["surplus"]), q, "no public overdraft")
        debt = prev["budget"]["debt"] if prev else 0
        require(b["debt"] == debt + b["interest"] + b["service"] + b["spend"] + b["paid_due"] - b["due"] - b["revenue"] - b["sale"] + b["rebate"] + b["subscription"], q, "public balance")
        def total(key):
            return sum(p[key] for p in people)
        require(total("rebate") == b["rebate"] and total("wages") == firms["wages"], q, "income")
        require(total("ai_public") == a["public_payout"] and total("ai_private") == a["private_payout"], q, "claims")
        require(total("ai_public")+total("ai_private") == a["payout"], q, "AI distributions")
        require(total("dividend") == firms["payout"] + a["payout"], q, "all dividends")
        require(total("consumption") == r["consumption"], q, "consumption")
        require(r["net_output"] == firms["sales"] + total("home") - (r["imports"] - a["investment"]) - r["depreciation"], q, "production")
        require(r["net_output"] == total("consumption") + b["service"] + r["invest"] - r["depreciation"] + r["exports"] - r["imports"], q, "expenditure")
        for p in people:
            resources = (p["wages"] + p["home"] + p["dividend"] + p["transfer"] + p["rebate"]
                         - p["wage_tax"] - p["dividend_tax"] + p["paid_claim"] - p["claim"])
            require(resources == p["resources"] and p["opening"] + resources == p["savings"] + p["consumption"], q, p["uid"])
        if result["status"] == "FEASIBLE":
            require(all(p["searching"] == (p["uid"] < 20 and p["hours"] == 0
                        and p["uid"] in r["willing"]) for p in people), q, "willing")
            require(sum(p["searching"] for p in people) == r["failed"]
                    and r["failed"]/20 == r["published"]["u"], q, "published search")
            cs = [(p["consumption"] + p["settlement"]) / 1300 for p in people]
            u = [(log(c) if pref.sigma == 1 else log(1000)+1-1000/c)
                 + pref.alpha*(1-p["hours"]/40) - .06*p["switched"]
                 for c, p in zip(cs, people, strict=True)]
            require(isclose(fmean(u), r["utility"], rel_tol=0, abs_tol=1e-10), q, "welfare")
            moments = [1 if pref.sigma == 1 else 1000/c for c in cs]
            for name, values in (("moment", moments), ("bottom_moment", [moments[i] for i in low])):
                require(isclose(fmean(values), r[name], rel_tol=0, abs_tol=1e-10), q, name)
            weights.append(SPEC["discount"]**(q-1))
            means.append(fmean(u))
            bottoms.append(fmean(u[i] for i in low))
        prev = r
    if result["status"] != "FEASIBLE":
        return
    require(a["investment"] == 0, q, "terminal investment")
    require(total("ai_equity") == new["public"]+new["private"] and total("fund_equity") == new["public"], q, "terminal claims")
    require(total("equity") == firms["cash"]+firms["capital"]+total("ai_equity"), q, "liquidation")
    require(total("settlement") == total("equity")+total("savings")+b["assets"]-b["debt"], q, "settlement")
    for k, series in (("utility", means), ("bottom", bottoms)):
        observed = sum(x*w for x,w in zip(series, weights))/sum(weights)
        require(isclose(observed, result[k], abs_tol=1e-10, rel_tol=0), k)
