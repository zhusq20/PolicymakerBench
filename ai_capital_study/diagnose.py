"""Paired mechanism checks, independent of model submissions and benchmark seeds."""
import csv
from itertools import product
from math import exp
from pathlib import Path
from statistics import fmean

from env_v3.law import policy
from env_v3.scenarios import generate
from env_v3_1.audit import audit, require
from env_v3_1.engine import replay

HERE = Path(__file__).resolve().parent
SEEDS = range(8164000, 8164032)
# GATE specifies dQ/dt = investment - 0.30 Q in years. Hold all other rules fixed.
WEAR = {"original": .05, "gate_rate": 1 - exp(-.30/4)}
ARMS = list(product((312, 78), ("fixed", "fast"), (False, True), WEAR))


def simulate(seed, energy, tech, expand, wear):
    case = generate("technology", seed, energy_weeks=energy, expand=expand,
                    wear=WEAR[wear], pooled=0, ai_pooled=0)
    world, shocks = case["worlds"][0], case["paths"][1]
    if tech == "fixed":
        shocks = [dict(s, eta=1.0) for s in shocks]
    run = replay(world, shocks, policy())
    audit(world, run)
    require(run["status"] == "FEASIBLE" and len(run["rows"]) == 20, seed, run["status"])
    rows = run["rows"]
    series = [r["ai"] for r in rows]
    if not expand:
        require(all(a["investment"] <= a["depreciation"] for a in series), seed)
    if tech == "fast":
        require(series[4]["eta"] == 1 and series[5]["eta"] == 1.38 / .76, seed)
    last = series[-1]
    unit = 100 * world["unit_cost"]
    return dict(
        seed=seed, energy=energy, tech=tech, expand=int(expand), wear=wear,
        quarterly_wear=WEAR[wear],
        q1_used=series[0]["used"], q6_capacity=series[5]["capacity"],
        q20_units=last["opening"]["stock"]/unit, q20_capacity=last["capacity"],
        q20_used=last["used"], q20_requested=last["requested"],
        mean_used=fmean(a["used"] for a in series),
        mean_human=fmean(sum(h["hours"]/40*13 for h in r["households"]) for r in rows),
        mean_net_dollars=run["output"]/100,
        mean_employed=run["employment"],
        investment_dollars=sum(a["investment"] for a in series)/100,
        weeks_used=sum(a["used"] for a in series),
        quarters_no_jobs=sum(r["employment"] == 0 for r in rows),
    )


def save(name, rows):
    with (HERE / name).open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main():
    data = {(s, *arm): simulate(s, *arm) for s in SEEDS for arm in ARMS}
    results = []
    for energy, tech, expand, wear in ARMS:
        panel = [data[s, energy, tech, expand, wear] for s in SEEDS]
        controls = [data[s, energy, tech, False, wear] for s in SEEDS]
        row = dict(energy=energy, tech=tech, expand=int(expand), wear=wear, n=len(panel))
        for k in panel[0]:
            if k not in row and k != "seed":
                row[k] = round(fmean(r[k] for r in panel), 5)
        diffs = [r["mean_used"]-c["mean_used"] for r,c in zip(panel,controls,strict=True)]
        row.update(delta_mean_used=round(fmean(diffs),5), positive=sum(d>0 for d in diffs))
        results.append(row)
    save("paths.csv", list(data.values()))
    save("summary.csv", results)


if __name__ == "__main__":
    main()
