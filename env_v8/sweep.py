"""Where does the best dividend surtax sit once payouts respond? Ownership pairs of mechanism_panel.

Two settings per task. `alone` changes only the surtax of current law. `v7law` takes the
reference law searched on v7 for that task and changes only its surtax. No model calls.

    python3.12 -B -m env_v8.sweep
"""

import csv
import math
from multiprocessing import Pool
from pathlib import Path
from statistics import fmean

from env_v6.law import policy
from mechanism_panel import admission as adm
from mechanism_panel.scenarios import tasks

from .protocol import submission

ROOT = Path(__file__).resolve().parent
SEEDS = list(range(6550200, 6550212))
RATES = (-0.1, 0, 0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.35)  # the base tax is 0.1, so -0.1 is no tax at all
MODES = ("alone", "v7law")
META, CASES = tasks(SEEDS)
NAMES = [t for t in sorted(CASES) if META[t]["axis"] == "ownership"]
V7 = {r["task"]: r for r in csv.DictReader((ROOT.parent / "mechanism_panel/results_v7/search.csv").open())}


def run(job):
    task, rate, mode = job
    if mode == "alone":
        src = policy(owner=f"{rate}*div").source
    else:
        x = adm.reference({k: float(V7[task][k]) for k in adm.KEYS})
        src = adm.build(x | {"o_rate": rate})
    case = CASES[task]
    paths = submission(src, case["worlds"][0], case["paths"])
    ok = all(p["status"] == "FEASIBLE" for p in paths)
    return dict(
        task=task, side=META[task]["side"], preset=META[task]["preset"], mode=mode, rate=rate,
        utility=fmean(p["utility"] for p in paths) if ok else None,
        status="/".join(p["status"] for p in paths),
    )


def main():
    jobs = [(t, r, m) for t in NAMES for r in RATES for m in MODES if not (m == "v7law" and r < 0)]
    with Pool() as pool:
        rows = pool.map(run, jobs)
    (ROOT / "results").mkdir(exist_ok=True)
    with (ROOT / "results/sweep.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    u = {(r["task"], r["rate"], r["mode"]): r["utility"] for r in rows}
    for m in MODES:
        print(f"\n{m}: consumption-equivalent change in percent against the 0.2 surtax of current law, x infeasible")
        print("task side ".ljust(12), *[f"{r:>6}" for r in RATES])
        for t in NAMES:
            ref = u[t, 0.2, m]
            cells = [
                "      " if (t, r, m) not in u else "     x" if u[t, r, m] is None or ref is None
                else "%+6.1f" % (100 * math.expm1(u[t, r, m] - ref))
                for r in RATES
            ]
            print(f"{t} {META[t]['side']:5}".ljust(12), *cells)


if __name__ == "__main__":
    main()
