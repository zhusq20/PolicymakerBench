"""Reproduce the order-size sensitivity table with python3.12 -m env_v4.demand_check.

Use the same fast path, fixed law, seeds and eligibility as the matched arms
in experiment.py. Differences are 5x minus baseline within each economy.
"""
from math import sqrt
from statistics import fmean, stdev

from ..experiment import MATCH, SEEDS, run, save


def compare(ratio):
    settings = MATCH | {"demand_ratio": ratio}
    pairs = [
        (
            run(seed, "matched", settings),
            run(seed, "matched_x5", settings | {"productivity": 5.0}),
        )
        for seed in SEEDS
    ]
    changes = [b["delivered"] - a["delivered"] for a, b in pairs]
    row = {"demand_ratio": ratio, "pairs": len(pairs)}
    for metric, label in (("delivered", "weeks"), ("year5_pct", "auto_pct"), ("jobs", "jobs")):
        for i, arm in enumerate(("base", "x5")):
            row[f"{arm}_{label}"] = fmean(pair[i][metric] for pair in pairs)
        diffs = [b[metric] - a[metric] for a, b in pairs]
        row[f"delta_{label}"] = fmean(diffs)
        row[f"se_{label}"] = stdev(diffs) / sqrt(len(pairs))
    row["x5_higher"] = sum(x > 0 for x in changes)
    row["x5_lower"] = sum(x < 0 for x in changes)
    return row


