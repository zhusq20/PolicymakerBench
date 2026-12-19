"""Repeat the paper's order-size and investment checks in the main market."""

from concurrent.futures import ProcessPoolExecutor
from statistics import fmean, stdev
from math import sqrt
from env_v3.law import policy
from env_v4.experiment import FLAT, MATCH, SEEDS
from env_v4.scenarios import generate
from env_v5_1.oligopoly.calibration import save
from env_v5_1.oligopoly.market import MAIN, require


def run(settings, seed):
    case = generate("technology", seed, pooled=0, ai_pooled=0, **settings)
    path = case["paths"][1]
    result = MAIN.replay(case["worlds"][0], path, policy(), detail=True)
    require(result["status"] == "FEASIBLE", seed)
    rows = result["rows"]
    basket = [i for i in range(rows[0]["orders"]) if i != path[0]["closure"]]
    return {
        "weeks": fmean(row["ai"]["used"] for row in rows),
        "jobs": result["employment"],
        "automation": 100
        * fmean(row["firms"][i]["machine"] for i in basket for row in rows[-4:]),
        "exits": sum(a["exit"] for row in rows for a in row["ai"]["providers"]),
    }


def paired(seed):
    checks = {
        str(k): (
            dict(MATCH, demand_ratio=k),
            dict(MATCH, demand_ratio=k, productivity=5.0),
        )
        for k in (1.25, 1.5, 2.0, 2.5, 3.0)
    }
    checks["expansion"] = (dict(FLAT, expand=False), FLAT)
    pairs = []
    for name, (before, after) in checks.items():
        a, b = run(before, seed), run(after, seed)
        row = {"check": name, "seed": seed}
        for k in a:
            row["base_" + k] = a[k]
            row["test_" + k] = b[k]
            row["change_" + k] = b[k] - a[k]
        pairs.append(row)
    return pairs


if __name__ == "__main__":
    with ProcessPoolExecutor(4) as pool:
        paths = [r for group in pool.map(paired, SEEDS) for r in group]
    groups = []
    for name in dict.fromkeys(r["check"] for r in paths):
        group = [r for r in paths if r["check"] == name]
        change = [r["change_weeks"] for r in group]
        groups.append(
            {
                "check": name,
                "pairs": len(group),
                **{k: fmean(r[k] for r in group) for k in list(group[0])[2:]},
                "se_weeks": stdev(change) / sqrt(len(group)),
                "higher": sum(d > 0 for d in change),
                "lower": sum(d < 0 for d in change),
            }
        )
    save("orders.csv", paths)
    save("order_summary.csv", groups)
