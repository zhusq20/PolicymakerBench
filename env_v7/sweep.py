"""Welfare, jobs and machine use as the unmanned purchase tax rises, all else at current law."""

import csv
import json
import math
from multiprocessing import Pool
from pathlib import Path
from statistics import fmean, median

from mechanism_panel.scenarios import tasks

from .market import OLD_CAP, PURCHASE_CAP
from .protocol import submission

OUT = Path(__file__).resolve().parent / "results"
SEEDS = range(6550200, 6550212)
RATES = (0, OLD_CAP, 1, 2, 3, 4, 5, 6, 8, 10, 15, 20, 30, 40, PURCHASE_CAP)
META, CASES = tasks(SEEDS)


def run(job):
    task, rate = job
    c = CASES[task]
    law = json.dumps(dict(purchase=f"{rate} if staff == 0 else 0", employer="0", person="0", owner="0.2*div"))
    paths = submission(law, c["worlds"][0], c["paths"])
    row = dict(task=task, **META[task], rate=rate, status=",".join(sorted({p["status"] for p in paths})))
    if row["status"] == "FEASIBLE":
        rows = [x for p in paths for x in p["rows"]]
        row.update(
            utility=fmean(p["utility"] for p in paths),
            jobs=fmean(p["employment"] for p in paths),
            machines=fmean(x["machines"] for x in rows),
            levy=fmean(x["groups"]["firms"]["levy"] for x in rows) / 100,
            exits=fmean(sum(a["exit"] for x in p["rows"] for a in x["ai"]["providers"]) for p in paths),
        )
    return row


def main():
    OUT.mkdir(exist_ok=True)
    with Pool() as pool:
        rows = pool.map(run, [(t, r) for t in sorted(CASES) for r in RATES])
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with (OUT / "sweep.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    at = {(r["task"], r["rate"]): r for r in rows}
    for p in "RF":
        names = [t for t in sorted(CASES) if t[0] == p]
        best = {t: max(RATES, key=lambda r: at[t, r].get("utility", -math.inf)) for t in names}
        gain = lambda t, r: 100 * math.expm1(at[t, r]["utility"] - at[t, OLD_CAP]["utility"])
        print(p, "best rate: median %g, range %g to %g." % (median(best.values()), min(best.values()), max(best.values())),
              "Gain over %g: median %+.1f%%." % (OLD_CAP, median(gain(t, best[t]) for t in names)),
              "At the cap against the best rate: median %+.1f%%." % median(gain(t, PURCHASE_CAP) - gain(t, best[t]) for t in names))
        for r in RATES:
            xs = [at[t, r] for t in names]
            print("  rate %-4g welfare %+6.1f%%  jobs %5.2f  machines %5.2f  levy per quarter %8.0f  provider exits %.2f" % (
                r, median(gain(t, r) for t in names), fmean(x["jobs"] for x in xs), fmean(x["machines"] for x in xs),
                fmean(x["levy"] for x in xs), fmean(x["exits"] for x in xs)))


if __name__ == "__main__":
    main()
