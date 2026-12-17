"""Shared numerical search, including a separate rerun without taxes on new hires."""

import argparse
from multiprocessing import Pool
import random
import json
import numpy as np
from functions import ALL, BASE, OUT, WORLDS, dimension, bind, legacy
from economy import score, C, bound

SEEDS = (20261217, 20261218, 20261219)
BUDGET = 4800
POP = 48
GENERATIONS = 75


def instrument(rule, mode):
    def call(name, *args):
        value = rule(name, *args)
        if mode == "guarded" and name == "person":
            old, pay, lost = args
            benefit = bound(rule("person", old, 0.0, 1.0), 0, 0.65 * C)
            return np.where(
                (lost == 1) & (pay > 0), np.maximum(value, benefit - 0.90 * pay), value
            )
        if name == "employer" and (
            mode == "no_employer_tax"
            or (mode in ("no_hire_tax", "guarded") and args[-1] == 1)
        ):
            return np.maximum(0, value)
        return value

    if mode == "main":
        return rule
    if mode not in ("no_hire_tax", "no_employer_tax", "guarded"):
        raise ValueError(mode)
    return call


def rule_for(f, x, mode):
    return instrument(bind(f, x), mode) if x is not None else legacy(BASE)


def clip(x):
    return min(1.0, max(0.0, x))


def optimize(job):
    mode, t, f, seed = job
    rng = random.Random(seed)
    n = dimension(f)
    best = 0.0
    winner = None
    counts = {}
    progress = {}
    calls = 0

    def evaluate(x):
        nonlocal calls, best, winner
        calls += 1
        try:
            r = score(t, rule_for(f, x, mode))
        except (FloatingPointError, ZeroDivisionError, OverflowError):
            r = {"status": "INVALID"}
        key = r["status"]
        counts[key] = counts.get(key, 0) + 1
        v = r.get("cev_pct", -1e6)
        if v > best:
            best, winner = v, x.copy()
        if calls in (48, 960, 3648, 4800):
            progress[calls] = best
        return v

    pop = [[v] * n for v in (0.0, 0.25, 0.5, 0.75, 1.0)]
    pop += [[rng.random() for _ in range(n)] for _ in range(POP - len(pop))]
    vals = list(map(evaluate, pop))
    for _ in range(GENERATIONS):
        for i, base in enumerate(pop):
            a, b, c = rng.sample([j for j in range(POP) if j != i], 3)
            start = pop[a] if rng.random() < 0.55 or winner is None else winner
            delta = rng.uniform(0.45, 0.95)
            force = rng.randrange(n)
            x = [
                clip(start[j] + delta * (pop[b][j] - pop[c][j]))
                if j == force or rng.random() < 0.8
                else base[j]
                for j in range(n)
            ]
            v = evaluate(x)
            if v >= vals[i]:
                pop[i], vals[i] = x, v
    step = 0.125
    while calls < BUDGET:
        prev = best
        for j in rng.sample(range(n), n):
            x = winner.copy() if winner else [0.0] * n
            for sign in (-1, 1):
                trial = x.copy()
                trial[j] = clip(x[j] + sign * step)
                evaluate(trial)
                if calls >= BUDGET:
                    break
            if calls >= BUDGET:
                break
        if best <= prev + 1e-11:
            step /= 2
        if step < 1e-7:
            step = 0.0625
    r = score(t, rule_for(f, winner, mode))
    assert r["cev_pct"] == best and calls == BUDGET
    return dict(
        mode=mode,
        task=t,
        family=f,
        seed=seed,
        n=n,
        params=winner,
        counts=counts,
        progress=progress,
        result=r,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--workers", type=int, default=8)
    p.add_argument(
        "--mode",
        choices=["main", "no_hire_tax", "no_employer_tax", "guarded"],
        default="main",
    )
    p.add_argument("families", nargs="*")
    args = p.parse_args()
    dest = OUT / args.mode / "runs"
    dest.mkdir(parents=True, exist_ok=True)
    jobs = [
        (args.mode, t, f, seed)
        for seed in SEEDS
        for f in (args.families or ALL)
        for t in WORLDS
    ]
    np.seterr(over="raise", divide="raise", invalid="raise")
    with Pool(args.workers) as pool:
        for row in pool.imap_unordered(optimize, jobs):
            name = "{task}-{family}-{seed}".format(**row)
            (dest / (name + ".json")).write_text(
                json.dumps(row, indent=2, allow_nan=False) + "\n"
            )
            print(name, round(row["result"]["cev_pct"], 6), flush=True)
