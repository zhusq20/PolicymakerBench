"""A stronger hindsight reference for the gate in adapt.py. No model calls.

adapt.py found that the piecewise reference loses to the held-out contingent law on 8 of 32
paths, so it is not an upper reference there. A government in office can also enact a law
whose coefficients depend on published adoption. This script searches that law on each path
(path_contingent), starting from the path's piecewise coefficients, and takes the better of
the two on every path as the hindsight reference.

    python3.12 -B -m governor.adapt      # first
    python3.12 -B -m governor.hindsight
"""

import ast
import csv
import os
import random
from multiprocessing import Pool
from statistics import fmean, median

from long_horizon.agents import fixed

from .adapt import LEVELS, OUT, climb, contingent_law, case, pct, save, score, total, weeks
from .office import govern

EVALS = int(os.environ.get("E_HX", 1500))
DAY_ONE = ("joint_constant_held_out", "joint_contingent_held_out")


def search(row):
    seed = int(row["seed"])
    c = case(seed)
    found = ast.literal_eval(row["piecewise_coefficients"])
    start = ({"low": dict(found["before"]), "mid": dict(found["after"]), "high": dict(found["after"])}, found["stop"], (0.62, 0.9))
    best, _ = climb(lambda y, s, cuts: total(govern(c, fixed(contingent_law(y, s, cuts)), audit=False)), start, list(LEVELS), EVALS, random.Random(seed + 1))
    source = contingent_law(*best)
    base = score((seed, "current", None))[2]
    _, _, u, office, _ = score((seed, "joint", source))
    return seed, weeks(u, base), office, source


def main():
    old = list(csv.DictReader((OUT / "adapt.csv").open()))
    with Pool(os.cpu_count()) as pool:
        done = {seed: rest for seed, *rest in pool.imap_unordered(search, old)}
    rows = []
    for r in old:
        gain, office, source = done[int(r["seed"])]
        row = dict(seed=r["seed"], arrival=r["arrival"], speed=r["speed"])
        row |= {k: float(r[k]) for k in DAY_ONE + ("joint_contingent_fitted", "path_constant", "piecewise")}
        row |= dict(path_contingent=gain, path_contingent_in_office=office)
        row["hindsight"] = max(row["piecewise"], gain)
        row["day_one"] = max(row[k] for k in DAY_ONE)
        row["source"] = source
        rows.append(row)
    save("hindsight.csv", rows)
    best = max(DAY_ONE, key=lambda k: fmean(r[k] for r in rows))
    print(len(rows), "paths, gain over current law in weeks of consumption (and consumption equivalent)")
    for k in (*DAY_ONE, "piecewise", "path_contingent", "hindsight"):
        print("  %-28s %+7.1f weeks (%+5.1f%%)" % (k, fmean(r[k] for r in rows), pct(fmean(r[k] for r in rows))))
    print("  path_contingent out of office", sum(1 - int(r["path_contingent_in_office"]) for r in rows))
    for a in ("piecewise", "path_contingent", "hindsight"):
        d = [r[a] - r[best] for r in rows]
        print("  %s over %s: mean %+.1f weeks (%+.1f points), median %+.1f, min %+.1f, max %+.1f, below on %d paths" % (
            a, best, fmean(d), pct(fmean(r[a] for r in rows)) - pct(fmean(r[best] for r in rows)), median(d), min(d), max(d), sum(x < 0 for x in d)))
    for speed in sorted({r["speed"] for r in rows}, key=float):
        rs = [r for r in rows if r["speed"] == speed]
        print("  speed %s: %d paths, hindsight over %s %+.1f weeks" % (speed, len(rs), best, fmean(r["hindsight"] - r[best] for r in rs)))


if __name__ == "__main__":
    main()
