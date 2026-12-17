"""Post-hoc check of the initial 48 evaluations, separating the five fixed points."""

import random
from multiprocessing import get_context
import argparse
from contest import SIDES, MODES, prepare, save_csv, economy, search
from check import load_runs


def evaluate(row):
    mode, t, f, seed = (row[k] for k in ("mode", "task", "family", "seed"))
    rng = random.Random(seed)

    def value(x):
        return economy.score(t, search.rule_for(f, x, mode)).get("cev_pct", -1e6)

    fixed = max(0.0, *(value([v] * 10) for v in (0.0, 0.25, 0.5, 0.75, 1.0)))
    random_points = [value([rng.random() for _ in range(10)]) for _ in range(48)]
    first = max(fixed, *random_points[:43])
    assert first == row["progress"]["48"]
    return (mode, t, f, seed), dict(
        original48=first,
        fixed5=fixed,
        random43=max(0.0, *random_points[:43]),
        random48=max(0.0, *random_points),
    )


def run(worlds, workers):
    rows = [row for mode in MODES for row in load_runs(worlds, mode)]
    with get_context("fork").Pool(workers) as pool:
        data = dict(pool.map(evaluate, rows))
    table = []
    for mode in MODES:
        for t in worlds:
            for subset in next(iter(data.values())):
                a, b = (
                    max(
                        data[mode, t, f, seed][subset]
                        for seed in search.SEEDS
                        for f in group
                    )
                    for group in SIDES.values()
                )
                table.append(
                    dict(
                        mode=mode,
                        task=t,
                        subset=subset,
                        model_score=a,
                        cross_score=b,
                        gap_pp=a - b,
                    )
                )
    save_csv("starts.csv", table)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--workers", type=int, default=12)
    run(prepare(), p.parse_args().workers)
