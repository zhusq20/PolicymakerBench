"""Run the scripted governments on fresh seeds and write the curves for the figure."""

import csv
import json
import math
import os
import random
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path
from statistics import fmean

from .agents import AGENTS, C, TAXES, fixed, law, worker
from .curve import BETA, cumulative
from .office import HORIZON, PRESETS, govern, scenario

OUT = Path(__file__).resolve().parent / "results"
SEEDS = list(range(6550100, 6550116))  # development seeds for the prototype
EVALS = int(os.environ.get("EVALS", 300))
SCALE = 13 * sum(BETA**t for t in range(HORIZON))


def total(record):
    return sum(BETA ** (r["q"] - 1) * r["utility"] for r in record)


def hindsight(world, path, seed):
    """Best never-amended law of a small family, found with the path in hand."""
    rand = random.Random(seed)
    bounds = dict(idle=(0, 0.65 * C), grant=(0, 0.8 * C), stop=(0.05, 1.0), o_grant=(0, 0.5 * C))

    def source(x):
        return law(
            **(TAXES | {"owner": f"0.35*div - {x['o_grant']:.2f}*(1 if debt < {x['stop']:.3f} else 0)"}),
            person=worker(f"({x['idle']:.2f} if debt < {x['stop']:.3f} else 0)", x["grant"]),
        )

    best = dict(idle=0.0, grant=0.0, stop=0.5, o_grant=0.0)
    best_u = total(govern(world, path, fixed(source(best))))
    step = 0.25
    for i in range(EVALS):
        x = dict(best)
        for k in rand.sample(list(bounds), rand.choice((1, 2))):
            lo, hi = bounds[k]
            x[k] = rand.uniform(lo, hi) if i < EVALS * 0.2 else min(hi, max(lo, x[k] + rand.gauss(0, step * (hi - lo))))
        u = total(govern(world, path, fixed(source(x))))
        if u > best_u:
            best, best_u = x, u
        elif i % 40 == 39:
            step = max(0.02, step * 0.7)
    return fixed(source(best))


def work(job):
    seed, preset = job
    world, path, regimes = scenario(seed, preset)
    runs = {name: govern(world, path, make()) for name, make in AGENTS.items()}
    runs["hindsight_fixed"] = govern(world, path, hindsight(world, path, seed))
    base = [r["utility"] for r in runs["current"]]
    rows = []
    for name, record in runs.items():
        gains = cumulative([r["utility"] for r in record], base)
        for r, g in zip(record, gains, strict=True):
            rows.append(dict(scenario=preset, seed=seed, agent=name, **r, gain=g))
    return rows, dict(seed=seed, scenario=preset, regimes=json.dumps(regimes))


def main():
    OUT.mkdir(exist_ok=True)
    jobs = [(s, p) for s in SEEDS for p in PRESETS]
    with Pool(os.cpu_count()) as pool:
        results = pool.map(work, jobs)
    rows = [r for part, _ in results for r in part]
    save("curves.csv", rows)
    save("regimes.csv", [m for _, m in results])
    mean = defaultdict(list)
    for r in rows:
        mean[r["scenario"], r["agent"], r["q"]].append(r["gain"])
    save("mean.csv", [dict(scenario=s, agent=a, q=q, gain=round(fmean(v), 3), runs=len(v)) for (s, a, q), v in sorted(mean.items())])
    for s in PRESETS:
        print(s)
        for a in (*AGENTS, "hindsight_fixed"):
            last = [r for r in rows if r["scenario"] == s and r["agent"] == a and r["q"] == HORIZON]
            out = [r for r in last if not r["in_office"]]
            ends = [min(x["q"] for x in rows if x["scenario"] == s and x["agent"] == a and x["seed"] == r["seed"] and not x["in_office"]) - 1 for r in out]
            g = fmean(r["gain"] for r in last)
            print("  %-16s final %+7.1f weeks (score %+5.1f%%)  dismissed %2d/%d%s  amendments %.1f  rejected %.1f" % (
                a, g, 100 * math.expm1(g / SCALE), len(out), len(last),
                " at quarter %.0f" % fmean(ends) if ends else "", fmean(r["amended"] for r in last), fmean(r["rejected"] for r in last)))


def save(name, rows):
    with (OUT / name).open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main()
