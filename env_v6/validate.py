"""Checks behind README_zh.md. No model calls. Reads sealed answers only for the regression."""

import csv
import json
import math
import os
import random
import sys
from collections import Counter
from multiprocessing import Pool
from pathlib import Path
from statistics import fmean, median

from blind_oligopoly import trial as t
from env_v3.law import SPEC
from env_v5_1.oligopoly.protocol import submission as old_submission

from .law import Law, policy
from .market import MAIN
from .protocol import submission
from .scenarios import tasks

HERE = Path(__file__).resolve().parent
OUT = HERE / "results"
C = SPEC["weekly_cap"]
FRESH = list(range(6540100, 6540116))  # never used for tuning or for a trial
META, CASES = tasks(t.SEEDS)
EVALS = int(os.environ.get("EVALS", 800))
BOUNDS = dict(
    p_unmanned=(0, 0.5),
    p_assist=(0, 0.5),
    e_pay=(-0.15, 0.15),
    e_invoice=(0, 0.8),
    w_base=(0, 0.8 * C),
    w_rate=(0, 0.35),
    idle=(0, 0.65 * C),
    nonworker=(0, 0.65 * C),
    o_rate=(0, 0.35),
    o_grant=(0, 0.8 * C),
    fund=(0, 1),
)
KEYS = list(BOUNDS)
SPENDING = ("e_invoice", "w_base", "idle", "nonworker", "o_grant")
FIXED = {
    "current": {},
    "dividend_cap": dict(o_rate=0.35),
    "tax_all": dict(p_unmanned=0.5, e_pay=-0.15, w_rate=0.35, o_rate=0.35),
}
ZERO = dict.fromkeys(KEYS, 0.0) | {"o_rate": 0.2}


def build(x, brake=None):
    """brake=(level, factor): spending terms are multiplied by factor once debt reaches level."""
    g = "" if brake is None else f"*(1 if debt < {brake[0]} else {brake[1]})"
    v = {k: f"{x[k]:.4f}" for k in KEYS}
    return json.dumps(
        dict(
            purchase=f"{v['p_unmanned']} if staff == 0 else {v['p_assist']}",
            employer=f"{v['e_pay']}*min(pay,C) + {v['e_invoice']}{g}*min(pay,invoice)",
            person=f"{v['nonworker']}{g} if old == 0 else (({v['w_base']}{g} - {v['w_rate']}*pay) if pay > 0 else {v['idle']}{g})",
            owner=f"{v['o_rate']}*div - {v['o_grant']}{g}",
            fund=v["fund"],
        ),
        sort_keys=True,
    )


def score(task, src):
    case = CASES[task]
    paths = submission(src, case["worlds"][0], case["paths"])
    if any(p["status"] != "FEASIBLE" for p in paths):
        return None
    return fmean(p["utility"] for p in paths)


def regression():
    """Sealed first laws on the 48 unchanged tasks must score exactly as before."""
    sealed = json.loads((t.HERE / "inputs.json").read_text())
    table = {
        (r["task"], r["model"], r["mode"]): r
        for r in csv.DictReader((t.HERE / "results/tasks.csv").open())
    }
    same = [k for k in CASES if CASES[k] == sealed[k]]
    checked = 0
    for k in same:
        case = CASES[k]
        for m in t.MODELS:
            for mode, call in (("O", "O"), ("H", "S")):
                src = t.decode(t.read(f"calls/{k}-{m}-{call}.json")["output"])
                paths = submission(src, case["worlds"][0], case["paths"])
                ok = all(p["status"] == "FEASIBLE" for p in paths)
                u = fmean(p["utility"] for p in paths) if ok else None
                want = table[k, m, mode]["utility"]
                t.require(u == (float(want) if want else None), "regression", k, m, mode)
                checked += 1
    return dict(unchanged_tasks=len(same), sealed_laws_rescored=checked)


def employment():
    rows = []
    for label, seeds in (("sealed", t.SEEDS), ("fresh", FRESH)):
        meta, cases = (META, CASES) if label == "sealed" else tasks(seeds)
        for k, c in cases.items():
            paths = submission(policy().source, c["worlds"][0], c["paths"])
            t.require(all(p["status"] == "FEASIBLE" for p in paths), "baseline", k)
            rows.append(
                dict(
                    seeds=label,
                    task=k,
                    axis=meta[k]["axis"],
                    side=meta[k]["side"],
                    scale=c["worlds"][0]["scale"],
                    employment=fmean(p["employment"] for p in paths),
                    least=min(p["employment"] for p in paths),
                )
            )
    return rows


def search(task):
    rand = random.Random(sum(map(ord, task)) + 17)
    best, best_u = None, -math.inf
    n = 0

    def trial(x):
        nonlocal best, best_u, n
        n += 1
        u = score(task, build(x))
        if u is not None and u > best_u:
            best, best_u = x, u
            return True
        return False

    for name, change in FIXED.items():
        trial(ZERO | change)
    fixed = {name: score(task, build(ZERO | change)) for name, change in FIXED.items()}
    while n < EVALS * 0.2:
        trial({k: rand.uniform(*BOUNDS[k]) for k in KEYS})
    step, stall = 0.25, 0
    while n < EVALS:
        x = dict(best)
        for k in rand.sample(KEYS, rand.choice((1, 1, 2, 3))):
            lo, hi = BOUNDS[k]
            x[k] = rand.choice((lo, hi)) if rand.random() < 0.15 else x[k] + rand.gauss(0, step * (hi - lo))
            x[k] = min(hi, max(lo, x[k]))
        if trial(x):
            stall = 0
        else:
            stall += 1
            if stall > 40:
                step, stall = max(0.01, step * 0.7), 0
    out = dict(task=task, **META[task], best=best_u, **{"u_" + k: v for k, v in fixed.items()})
    out.update({k: round(v, 4) for k, v in best.items()})
    # Overshoot: the legislator sets every spending term too high by the given share.
    for over in (0, 5, 10, 20, 40):
        x = {k: min(BOUNDS[k][1], v * (1 + over / 100)) if k in SPENDING else v for k, v in best.items()}
        for name, brake in (("plain", None), ("stop70", (0.7, 0)), ("halve50", (0.5, 0.5))):
            out[f"{name}_{over}"] = score(task, build(x, brake))
    return out


def main():
    OUT.mkdir(exist_ok=True)
    summary = dict(regression=regression())
    print(summary["regression"], flush=True)
    jobs = employment()
    save("employment.csv", jobs)
    for label in ("sealed", "fresh"):
        for preset in "RF":
            for side in ("low", "high"):
                xs = [r for r in jobs if r["seeds"] == label and r["task"][0] == preset and r["axis"] == "scale" and r["side"] == side]
                print(label, preset, "scale", side, xs[0]["scale"], "mean jobs %.2f" % fmean(r["employment"] for r in xs),
                      "least path %.2f" % min(r["least"] for r in xs), "paths at zero", sum(r["least"] == 0 for r in xs), flush=True)
    names = sys.argv[1:] or sorted(CASES)
    with Pool(os.cpu_count()) as pool:
        rows = sorted(pool.imap_unordered(search, names), key=lambda r: r["task"])
    save("search.csv", rows)
    report(rows)


def report(rows):
    cev = lambda a, b: 100 * math.expm1(a - b)
    for preset in "RF":
        rs = [r for r in rows if r["task"][0] == preset]
        print(preset, "tasks", len(rs))
        for name in ("dividend_cap", "tax_all"):
            g = [cev(r["u_" + name], r["u_current"]) for r in rs]
            print("  fixed", name, "gain %+.1f%%" % fmean(g))
        g = [cev(r["best"], r["u_current"]) for r in rs]
        top = [cev(r["best"], max(r["u_dividend_cap"], r["u_tax_all"])) for r in rs]
        print("  search gain %+.1f%% | over the better fixed law %+.1f%% (min %+.1f%%)" % (fmean(g), fmean(top), min(top)))
        print("  largest search gain %+.1f%%" % max(g))
        for name in ("plain", "stop70", "halve50"):
            line = []
            for over in (0, 5, 10, 20, 40):
                us = [(r[f"{name}_{over}"], r["best"]) for r in rs]
                ok = [(u, b) for u, b in us if u is not None]
                loss = fmean(cev(u, b) for u, b in ok) if ok else float("nan")
                line.append(f"+{over}%: {len(ok)}/{len(us)} feasible, {loss:+.1f}%")
            print("  ", name, " | ".join(line))


def save(name, rows):
    with (OUT / name).open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main()
