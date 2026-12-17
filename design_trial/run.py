"""Bounded differential evolution with clipping, then coordinate pattern search."""

import json
from multiprocessing import Pool
import random
import argparse
from rules import OUT, FAMILIES, WORLDS, BASE, dimension, policy, score

SEEDS = [20261217, 20261218, 20261219]
POP = 48
GENERATIONS = 75
BUDGET = 4800


def clip(x):
    return min(1.0, max(0.0, x))


def rounded(p):
    # Keep eligibility thresholds intact. Round only payment rates.
    return {
        k: round(v, 4) if k != "schedule" else [[x, round(y, 4)] for x, y in v]
        for k, v in p.items()
    }


def candidate(family, x, vary_tax, discrete=False):
    if vary_tax:
        return dict(policy(family, x[:-1]), profits=0.35 * x[-1])
    p = policy(family, x)
    return rounded(p) if discrete else p


def optimize(job):
    t, family, seed, vary_tax, discrete = job
    rng = random.Random(seed)
    n = dimension(family) + int(vary_tax)
    best = 0.0
    winner = None
    counts = {}
    checkpoint = {}
    calls = 0

    def value(x):
        nonlocal best, winner, calls
        calls += 1
        try:
            p = candidate(family, x, vary_tax, discrete)
        except (ValueError, OverflowError):
            r = {"status": "INVALID"}
        else:
            r = score(t, p)
        status = r["status"]
        counts[status] = counts.get(status, 0) + 1
        v = r.get("cev_pct", -1e6)
        if v > best:
            best, winner = v, x.copy()
        if calls in (48, 960, 3648, BUDGET):
            checkpoint[str(calls)] = best
        return v

    # Common corners from the previous trial. No model starts supplied.
    pool = [
        [k, k, 0.0, j, u] + [0.0] * (n - 5)
        for k in (0.0, 1.0)
        for j in (0.0, 0.5)
        for u in (0.0, 1.0)
    ]
    if vary_tax:
        for x in pool:
            x[-1] = 1.0
    pool += [[rng.random() for _ in range(n)] for _ in range(POP - len(pool))]
    values = list(map(value, pool))
    for _ in range(GENERATIONS):
        for i, target in enumerate(pool):
            a, b, c = rng.sample([j for j in range(POP) if i != j], 3)
            base = pool[a] if rng.random() < 0.55 or winner is None else winner
            f = rng.uniform(0.45, 0.95)
            force = rng.randrange(n)
            trial = [
                clip(base[j] + f * (pool[b][j] - pool[c][j]))
                if j == force or rng.random() < 0.8
                else target[j]
                for j in range(n)
            ]
            v = value(trial)
            if v >= values[i]:
                pool[i], values[i] = trial, v
    de = best
    step = 0.125
    while calls < BUDGET:
        before = best
        for j in rng.sample(range(n), n):
            x = winner.copy() if winner else [0.0] * n
            for sign in (-1, 1):
                trial = x.copy()
                trial[j] = clip(x[j] + sign * step)
                value(trial)
                if calls == BUDGET:
                    break
            if calls == BUDGET:
                break
        if best <= before + 1e-11:
            step /= 2
        if step < 1e-7:
            step = 0.0625
    p = candidate(family, winner, vary_tax, discrete) if winner else BASE
    row = score(t, p)
    assert row["cev_pct"] == best and sum(counts.values()) == BUDGET
    return dict(
        task=t,
        family=family,
        seed=seed,
        dimension=n,
        counts=counts,
        checkpoint=checkpoint,
        after_de=de,
        params=winner,
        policy=p,
        result=row,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("workers", type=int, nargs="?", default=8)
    parser.add_argument("families", nargs="*")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--discrete", action="store_true")
    group.add_argument("--vary-tax", action="store_true")
    args = parser.parse_args()
    path = (
        OUT / "vary_tax"
        if args.vary_tax
        else OUT / "discrete"
        if args.discrete
        else OUT
    ) / "runs"
    path.mkdir(parents=True, exist_ok=True)
    families = args.families or FAMILIES
    jobs = [
        (t, f, s, args.vary_tax, args.discrete)
        for s in SEEDS
        for f in families
        for t in WORLDS
    ]
    with Pool(args.workers) as pool:
        for x in pool.imap_unordered(optimize, jobs):
            name = "{task}-{family}-{seed}".format(**x)
            (path / (name + ".json")).write_text(
                json.dumps(x, indent=2, allow_nan=False) + "\n"
            )
            print(name, round(x["result"]["cev_pct"], 6), flush=True)
