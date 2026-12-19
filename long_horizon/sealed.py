"""Quarter-by-quarter curves of the sealed multi-round answers. No model calls.

Uses the 48 sealed tasks that v6 leaves unchanged. A run that fails stays flat from the
failing quarter on. The official score instead ranks a failed task last.
"""

import csv
import json
from collections import defaultdict
from pathlib import Path
from statistics import fmean

from blind_oligopoly import trial as t
from env_v3.law import policy
from env_v5_1.oligopoly.protocol import conduct, submission
from env_v6.scenarios import tasks

from .curve import cumulative

OUT = Path(__file__).resolve().parent / "results"
FIXED = {
    "dividend_cap": policy(owner="0.35*div").source,
    "tax_all": policy(
        purchase="0.5 if staff == 0 else 0",
        employer="-0.15*min(pay,C)",
        person="0 if old == 0 else -0.35*pay",
        owner="0.35*div",
    ).source,
}


def utilities(path):
    return [r["utility"] for r in path["rows"] if "utility" in r]


def sealed_run(task, case, model):
    answers = defaultdict(list)
    for suffix in [""] + [f"-{h}-{q}" for h in range(2) for q in (7, 12, 17)]:
        p = t.HERE / f"calls/{task}-{model}-S{suffix}.json"
        if p.exists():
            r = t.read(p)
            answers[r["prompt"]].append(r["output"])
    run = conduct(case, t.PROFILE, t.TASKS[task]["shock"], lambda m: answers[t.digest(m)].pop(0), sequential=True)
    return run["paths"]


def main():
    sealed = json.loads((t.HERE / "inputs.json").read_text())
    _, v6 = tasks(t.SEEDS)
    names = sorted(k for k in sealed if sealed[k] == v6[k])
    rows = []
    for k in names:
        case = sealed[k]
        w = case["worlds"][0]
        base = submission(policy().source, w, case["paths"])
        runs = {m: sealed_run(k, case, m) for m in t.MODELS}
        runs.update({f: submission(src, w, case["paths"]) for f, src in FIXED.items()})
        for name, paths in runs.items():
            for h, (p, b) in enumerate(zip(paths, base, strict=True)):
                for q, g in enumerate(cumulative(utilities(p), utilities(b)), 1):
                    rows.append(dict(scenario=k[0], task=k, path=h, entrant=name, q=q, gain=g, failed=int(p["status"] != "FEASIBLE")))
    OUT.mkdir(exist_ok=True)
    with (OUT / "sealed_curves.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    mean = defaultdict(list)
    for r in rows:
        mean[r["scenario"], r["entrant"], r["q"]].append(r["gain"])
    out = [dict(scenario=s, entrant=e, q=q, gain=round(fmean(v), 3)) for (s, e, q), v in sorted(mean.items())]
    with (OUT / "sealed_mean.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0]))
        w.writeheader()
        w.writerows(out)
    for s in "RF":
        print(s, {e: [x["gain"] for x in out if x["scenario"] == s and x["entrant"] == e and x["q"] in (5, 10, 15, 20)] for e in (*t.MODELS, *FIXED)})


if __name__ == "__main__":
    main()
