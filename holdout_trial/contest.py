"""Run the frozen, two-sided comparison on new worlds with the existing optimizer."""

import argparse
import ast
import csv
from dataclasses import asdict
import gzip
import json
from multiprocessing import get_context
from pathlib import Path
import subprocess
import sys
from time import monotonic

import numpy as np
from scenarios import build

HERE = Path(__file__).resolve().parent
OUT = HERE / "results"
sys.path.insert(1, str(HERE.parent / "function_trial"))
import functions as fn  # noqa: E402
from functions import sim, BASE, REF  # noqa: E402
import economy  # noqa: E402
import experiment as search  # noqa: E402
from trial import MODELS  # noqa: E402

SIDES = dict(model=tuple(fn.MODELS), cross=tuple(fn.MATCHED))
NAMES = SIDES["model"] + SIDES["cross"]
MODES = ("main", "guarded")


def save_csv(filename, rows):
    rows = list(rows)
    with (OUT / filename).open("w", newline="") as fp:
        writer = csv.DictWriter(fp, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def prepare():
    for manifest in ("protocol.sha256", "answers.sha256"):
        subprocess.run(["sha256sum", "--quiet", "-c", manifest], cwd=HERE, check=True)
    assert len(NAMES) == len(set(NAMES)) == 12
    # Redirect the old answer loader before its first use. Never write to the previous trial.
    fn.HERE = HERE
    fn.spec.cache_clear()
    fn.program.cache_clear()
    for name in SIDES["model"]:
        raw = json.loads((HERE / "answers" / f"{name}.json").read_text())
        assert raw["model"] == MODELS[name[:-1]]
        assert raw["turns"] == raw["final_messages"] == 1
        assert set(raw["items"]) <= {"userMessage", "agentMessage", "reasoning"}
        assert fn.spec(name)[0] == json.loads(raw["output"])["code"]
    for name in NAMES:
        assert fn.dimension(name) == 10
        tree = ast.parse(fn.spec(name)[0])
        assert set(fn.PARAMS) <= {
            n.id for n in ast.walk(tree) if isinstance(n, ast.Name)
        }
    worlds = build(sim)
    # Register new keys only in this Python process, so experiment.optimize runs unmodified.
    for t, world in worlds.items():
        assert t not in sim.WORLDS and t not in fn.WORLDS
        sim.WORLDS[t] = world
        fn.WORLDS[t] = t
        REF[t] = sim.simulate(BASE, world)
        assert REF[t]["status"] == "FEASIBLE"
        assert economy.score(t, fn.legacy(BASE))["cev_pct"] == 0
    np.seterr(over="raise", divide="raise", invalid="raise")
    return worlds


def jobs(mode, worlds):
    return [(mode, t, f, seed) for t in worlds for f in NAMES for seed in search.SEEDS]


def key(row):
    return tuple(row[k] for k in ("mode", "task", "family", "seed"))


def export(worlds):
    OUT.mkdir(exist_ok=True)
    save_csv("scenarios.csv", [dict(task=t, **asdict(w)) for t, w in worlds.items()])
    save_csv("baseline.csv", [dict(task=t, **REF[t]) for t in worlds])
    src = OUT / "source"
    src.mkdir(exist_ok=True)
    for name in NAMES:
        (src / f"{name}.py.txt").write_text(fn.spec(name)[0])


def run(worlds, workers):
    start = monotonic()
    with get_context("fork").Pool(workers) as pool:
        for mode in MODES:
            queue = jobs(mode, worlds)
            rows = {}
            for n, row in enumerate(pool.imap_unordered(search.optimize, queue), 1):
                rows[key(row)] = row
                if n % 144 == 0:
                    print(
                        f"{mode} {n}/{len(queue)}, {monotonic() - start:.1f}s",
                        flush=True,
                    )
            assert set(rows) == set(queue)
            with gzip.GzipFile(OUT / f"{mode}.jsonl.gz", "wb", mtime=0) as fp:
                for job in queue:
                    fp.write((json.dumps(rows[job], allow_nan=False) + "\n").encode())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=16)
    args = parser.parse_args()
    worlds = prepare()
    export(worlds)
    print(len(worlds), "new worlds,", len(NAMES), "valid designs", flush=True)
    run(worlds, args.workers)
