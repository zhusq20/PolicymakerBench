"""Fixed laws as reference entrants. Re-ranks the sealed answers on the 48 unchanged tasks.

A model shows skill only where it beats the better fixed law, which needs no brief.
Run after validate.py. No model calls.
"""

import csv
import json
import math
from pathlib import Path
from statistics import fmean

from blind_oligopoly import trial as t
from env_v2.score import ranks

from .scenarios import tasks

HERE = Path(__file__).resolve().parent
FIXED = ("dividend_cap", "tax_all")
MODES = ("O", "H", "S")


def main():
    sealed = json.loads((t.HERE / "inputs.json").read_text())
    _, cases = tasks(t.SEEDS)
    same = {k for k in cases if cases[k] == sealed[k]}
    fixed = {r["task"]: r for r in csv.DictReader((HERE / "results/search.csv").open())}
    answers = list(csv.DictReader((t.HERE / "results/tasks.csv").open()))
    rows = []
    for preset in t.PRESETS:
        names = sorted(k for k in same if k[0] == preset)
        for mode in MODES:
            score = {
                (r["task"], r["model"]): float(r["utility"]) if r["utility"] else None
                for r in answers
                if r["mode"] == mode and r["task"] in same
            }
            for k in names:
                for f in FIXED:
                    score[k, f] = float(fixed[k]["u_" + f])
            entrants = (*t.MODELS, *FIXED)
            pos = {k: ranks({m: score[k, m] for m in entrants}) for k in names}
            for m in entrants:
                bar = {k: max(score[k, f] for f in FIXED) for k in names}
                passed = [k for k in names if score[k, m] is not None]
                rows.append(
                    dict(
                        scenario=preset,
                        mode=mode,
                        entrant=m,
                        tasks=len(names),
                        rank=fmean(pos[k][m] for k in names),
                        feasible=len(passed),
                        beats_fixed=sum(score[k, m] > bar[k] for k in passed),
                        cev_over_fixed=100
                        * math.expm1(fmean(score[k, m] - bar[k] for k in passed))
                        if passed
                        else None,
                        cev_over_current=100
                        * math.expm1(
                            fmean(score[k, m] - float(fixed[k]["u_current"]) for k in passed)
                        )
                        if passed
                        else None,
                    )
                )
    with (HERE / "results/reference.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    for r in rows:
        if r["mode"] == "S":
            print(
                r["scenario"], r["entrant"].ljust(12), "rank %.2f" % r["rank"],
                "pass %2d/%d" % (r["feasible"], r["tasks"]), "beats fixed %2d" % r["beats_fixed"],
                "over fixed %+.1f%%" % r["cev_over_fixed"], "over current %+.1f%%" % r["cev_over_current"],
            )


if __name__ == "__main__":
    main()
