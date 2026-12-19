"""Reconstruct extra quote and planning decisions from past provider records."""

from math import ceil, floor

from env_v5.audit import audit as ledger
from env_v5.audit import require

from .scenarios import configure


def audit(world, result, profile="legacy", *, adaptive_single=False, compete=True):
    w = configure(world)
    ledger(w, result, profile)
    if w["providers"] == 1 and not adaptive_single:
        return
    rows = result["rows"]
    for j, r in enumerate(rows):
        ai = r["ai"]
        accounts = ai["providers"]
        if w["planning"] != "spot":
            require(
                sum(a["target"] for a in accounts)
                == min(ai["grid"], sum(a["supported"] for a in accounts)),
                j,
                "planned grid",
            )
        for i, a in enumerate(accounts):
            unit = 100 * w["unit_cost"]
            wear_cost = unit * (w["wear"] + w["hurdle"])
            factor = a["hardware"] * a["algorithm"]
            charge = wear_cost / factor
            if j and w["pricing"] != "v5":
                past = rows[j - 1]["ai"]["providers"]
                own = past[i]
                rivals = [
                    p["fee"]
                    for k, p in enumerate(past)
                    if k != i and p["capacity"] and accounts[k]["capacity"]
                ]
                ref = round((a["operating"] + charge) * (1 + w["markup"]))
                target = ref
                if compete and rivals and own["capacity"]:
                    idle = 1 - own["used"] / own["capacity"]
                    if w["pricing"] == "follow":
                        target = min(ref, min(rivals) * (1 - w["markup"] * idle))
                    else:
                        target = ref + idle * (
                            min(ref, min(rivals)) * (1 - w["markup"]) - ref
                        )
                expected = round(own["fee"] + w["response"] * (target - own["fee"]))
                require(a["fee"] == max(a["operating"], expected), j, i, "posted price")
            if w["planning"] == "spot":
                continue
            history = tuple(
                x["ai"]["providers"][i]["forecast"]
                for x in rows[max(0, j + 1 - w["memory"]) : j + 1]
            )
            require(
                tuple(a["signals"]) == tuple(a["closing"]["signals"]) == history,
                j,
                i,
                "demand memory",
            )
            net = a["fee"] - a["operating"]
            if w["planning"] == "tail":
                support = max(
                    (
                        x
                        for x in history
                        if net * sum(y >= x for y in history) > charge * len(history)
                    ),
                    default=0,
                )
            else:
                hurdle_met = (
                    net * factor * a["utilization"] > wear_cost
                    if w["planning"] == "smooth"
                    else net > charge
                )
                support = round(sum(history) / len(history)) if hurdle_met else 0
            require(0 <= a["target"] <= a["supported"] == support, j, i, "viable units")
            if result["status"] == "FEASIBLE":
                remaining = len(rows) - j - 1
                gap = (
                    a["target"] / ai.get("ticks_per_week", 1) / a["algorithm"]
                    - a["surviving"]
                    - sum(x for _, _, x in a["opening"]["projects"])
                )
                need = (
                    max(0, ceil(gap * (unit / a["hardware"])))
                    if remaining and w["reinvest"]
                    else 0
                )
                if not w["expand"]:
                    need = min(need, a["depreciation"])
                if remaining < w["build"]:
                    need = min(need, a["quick_limit"])
                require(
                    a["need"] == need
                    and a["internal"]
                    == min(need, floor(w["finance"] * a["available"])),
                    j,
                    i,
                    "investment constraints",
                )
