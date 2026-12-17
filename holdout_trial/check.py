"""Re-evaluate retained policies with the vector and per-worker accounting paths."""

import argparse
from collections import Counter
import gzip
import json
from multiprocessing import get_context

from contest import (
    BASE,
    SIDES,
    MODES,
    REF,
    OUT,
    economy,
    fn,
    jobs,
    key,
    prepare,
    search,
    sim,
)
from scalar import simulate


def load_runs(worlds, mode):
    with gzip.open(OUT / f"{mode}.jsonl.gz", "rt") as fp:
        rows = [json.loads(line) for line in fp]
    assert list(map(key, rows)) == jobs(mode, worlds)
    return rows


def match(x, y):
    assert x["status"] == y["status"] == "FEASIBLE"
    err = max(abs(x[k] - v) for k, v in y.items() if k != "status")
    assert err < 1e-7, (err, x, y)
    return err


def check_one(row):
    mode, t, f, seed = key(row)
    rule = search.rule_for(f, row["params"], mode)
    assert sum(row["counts"].values()) == search.BUDGET
    assert row["n"] == 10
    progress = list(row["progress"].values())
    assert progress == sorted(progress) and progress[-1] == row["result"]["cev_pct"]
    w = sim.WORLDS[t]
    r = economy.compare(economy.run(rule, w, True), REF[t])
    if mode == "guarded":
        assert r["hire_tax"] == r["worse_mass"] == 0
    assert abs(r["consumed"] - r["net_output"]) < 1e-7
    assert abs(r["transfers"] - r["person_grant"] + r["person_tax"]) < 1e-8
    assert abs(r["credits"] - r["employer_grant"] + r["employer_tax"]) < 1e-8
    assert (
        abs(
            r["capital_tax"]
            - sim.BASE_TAX * r["pretax_profits"]
            - r["owner_tax"]
            + r["owner_grant"]
        )
        < 1e-8
    )
    assert (
        abs(
            r["dividend"]
            + r["transfers"]
            + r["credits"]
            - r["capital_tax"]
            - r["levy"]
            - sim.BASE_TAX * r["earnings"]
        )
        < 1e-8
    )
    assert r["dividend"] >= 0
    v = simulate(rule, w)
    for k, field in [("cev_pct", "utility"), ("bottom_cev_pct", "bottom_utility")]:
        v[k] = sim.welfare_change(v[field], REF[t][field])
    return max(match(r, row["result"]), match(row["result"], v))


def verify(worlds, workers):
    base = max(
        match(economy.run(fn.legacy(BASE), w), REF[t]) for t, w in worlds.items()
    )
    print("D", len(worlds), "original simulator checks, max error", base)
    with get_context("fork").Pool(workers) as pool:
        for mode in MODES:
            rows = load_runs(worlds, mode)
            errors = pool.map(check_one, rows)
            print(mode, len(rows), "per-worker replays, max error", max(errors))
            for side, families in SIDES.items():
                counts = Counter()
                for row in rows:
                    if row["family"] in families:
                        counts.update(row["counts"])
                assert (
                    sum(counts.values())
                    == len(worlds) * len(families) * len(search.SEEDS) * search.BUDGET
                )
                print(mode, side, dict(counts))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--workers", type=int, default=12)
    verify(prepare(), p.parse_args().workers)
