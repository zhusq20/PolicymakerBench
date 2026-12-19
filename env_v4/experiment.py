"""Reproducible paired mechanism checks. No submissions, external calls or fitting."""

import csv
from math import sqrt
from pathlib import Path
from statistics import fmean

from env_v3.law import policy
from env_v3.scenarios import generate as old_generate
from env_v3_1.audit import audit as old_audit
from env_v3_1.engine import replay as old_replay

from .audit import audit, require
from .engine import replay
from .scenarios import generate

OUT = Path(__file__).with_name("results")
SEEDS = range(4900100, 4900132)
# Unless stated otherwise both sides see identical orders and concentrated ownership.
MATCH = {
    "coverage": 1.0,
    "energy_weeks": 312,
    "grid_factor": 1.0,
    "wear": 0.05,
    "hurdle": 0.04,
}
FLAT = {"chip_growth": 0.0, "software_growth": 0.0}
PLANS = {
    "v31": {},
    "v31_x5": {},
    "matched": MATCH,
    "matched_x5": MATCH | {"productivity": 5.0},
    "reference": {},
    "frontier": {
        "frontier": True,
        "productivity": 5.0,
        "chip_growth": 0.49,
        "grid_factor": 3.0,
    },
    "flat": FLAT,
    "flat_maintain": FLAT | {"expand": False},
    "chip49": {"chip_growth": 0.49},
    "electricity": {"energy_weeks": 39, "grid_factor": 1.0},
    "power3": {"energy_weeks": 39, "grid_factor": 3.0},
    "energy_price2": {"energy_price": 2.0},
    "capital_price2": {"unit_cost": 5200},
    "lag4": {"spare": 0, "build": 4},
    "lag12": {"spare": 0, "build": 12},
    "decade": {"horizon": 40},
    "decade_flat": FLAT | {"horizon": 40},
}


def market_per_hour(rows):
    hours = sum(h["hours"] * 13 for r in rows for h in r["households"])
    value = sum(
        r["groups"]["firms"]["sales"] - r["imports"] + r["ai"]["investment"]
        for r in rows
    )
    if hours:
        return value / (100 * hours)


def run(seed, arm, spec):
    old = arm.startswith("v31")
    make, simulate, check = (
        (old_generate, old_replay, old_audit) if old else (generate, replay, audit)
    )
    case = make("technology", seed, pooled=0, ai_pooled=0, **spec)
    w, path = case["worlds"][0], case["paths"][1]
    if arm == "v31_x5":
        for f in w["firms"]:
            f["robot_gain"] = (1 + f["robot_gain"]) * 5 - 1
    law = policy(fund=".5") if arm.startswith("lag") else policy()
    result = simulate(w, path, law, detail=True)
    check(w, result)
    require(
        result["status"] == "FEASIBLE" and len(result["rows"]) == len(path),
        arm,
        seed,
        result["status"],
    )
    rows = result["rows"]
    # Fixed baseline basket: full-time slots active in Q1, equal weights.
    basket = [i for i in range(rows[0]["orders"]) if i != path[0]["closure"]]
    active = [
        i
        for i in basket
        if w["firms"][i]["threshold"] < (1 if w.get("frontier") else w["coverage"])
    ]
    last = rows[-4:]
    automated = fmean(
        sum(r["firms"][i]["machine"] for i in basket) / len(basket) for r in last
    )
    sales = fmean(r["groups"]["firms"]["sales"] / 100 for r in rows)
    ai = [r["ai"] for r in rows]
    # Re-evaluate both engines against the same order ceiling, not an observed demand residual.
    violations = 0
    for r in rows:
        for s, f in zip(w["firms"], r["firms"], strict=True):
            base = round(round(w["scale"] * s["relative"], 2) * s["productivity"], 2)
            violations += f["sales"] > round(100 * 13 * (base * 1.25))

    def mean(key):
        return fmean(a[key] for a in ai)

    first_hour = market_per_hour(rows[:4])
    last_hour = market_per_hour(last)
    return {
        "seed": seed,
        "arm": arm,
        "quarters": len(rows),
        "jobs": result["employment"],
        "zero": sum(r["employment"] == 0 for r in rows),
        "sales": sales,
        "net_per_person": result["output"] / 2200,
        "consumption": fmean(r["consumption"] / 2200 for r in rows),
        "capacity": mean("capacity"),
        "delivered": mean("used"),
        "last_used": ai[-1]["used"],
        "investment": sum(a["investment"] for a in ai) / 100,
        "year5_pct": 100
        * fmean(
            sum(r["firms"][i]["machine"] for i in basket) / len(basket)
            for r in rows[16:20]
        ),
        "eligible_pct": 100 * len(active) / len(basket),
        "auto_pct": 100 * automated,
        "exceeded": violations,
        "first_hour": first_hour,
        "last_hour": last_hour,
        "hourly_growth": 100
        * ((last_hour / first_hour) ** (1 / (len(rows) / 4 - 1)) - 1)
        if first_hour and last_hour
        else None,
        "fee": 720 if old else mean("fee") / 100,
        "energy": None if old else mean("energy_used"),
        "new_room": None if old else sum(a["online"] for a in ai),
        "public": sum(a["subscription"] for a in ai) / 100,
        "load": 100 * mean("used") / mean("capacity"),
    }


def save(name, rows):
    with (OUT / name).open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main():
    OUT.mkdir(exist_ok=True)
    data = {(arm, s): run(s, arm, spec) for arm, spec in PLANS.items() for s in SEEDS}
    results = []
    for arm in PLANS:
        panel = [data[arm, s] for s in SEEDS]
        out = {"arm": arm, "n": len(panel)}
        for key in panel[0]:
            if key in ("seed", "arm"):
                continue
            col = [r[key] for r in panel]
            out[key] = round(fmean(col), 6) if None not in col else None
        results.append(out)
    comparisons = []
    for first, base, key in [
        ("v31_x5", "v31", "sales"),
        ("matched_x5", "matched", "sales"),
        ("matched_x5", "matched", "delivered"),
        ("flat", "flat_maintain", "delivered"),
        ("lag4", "lag12", "delivered"),
        ("power3", "electricity", "delivered"),
        ("capital_price2", "reference", "delivered"),
        ("energy_price2", "reference", "fee"),
        ("chip49", "reference", "delivered"),
        ("decade", "decade_flat", "hourly_growth"),
    ]:
        diffs = [
            data[first, s][key] - data[base, s][key]
            for s in SEEDS
            if None not in (data[first, s][key], data[base, s][key])
        ]
        avg = fmean(diffs)
        se = sqrt(sum((v - avg) ** 2 for v in diffs) / (len(diffs) * (len(diffs) - 1)))
        comparisons.append(
            {
                "arm": first,
                "base": base,
                "metric": key,
                "n": len(diffs),
                "mean": avg,
                "se": se,
                "positive": sum(v > 0 for v in diffs),
                "negative": sum(v < 0 for v in diffs),
            }
        )
    save("paths.csv", list(data.values()))
    save("summary.csv", results)
    save("contrasts.csv", comparisons)
    print(
        f"{len(data)} audited paths, {sum(d['quarters'] for d in data.values())} quarters"
    )


if __name__ == "__main__":
    main()
