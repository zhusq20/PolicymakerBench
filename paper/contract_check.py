"""Replay sealed one-shot laws at two contract sizes. No model calls."""

import csv
from pathlib import Path
from statistics import fmean

from blind_v4 import evaluate as blind
from blind_v4 import trial
from env_v2.score import ranks
from env_v3_1.score import evaluate
from env_v4.audit import require
from market_structure.model import Economy


def replay(case, laws, ticks):
    market = Economy("v4", ticks=ticks)
    world = case["worlds"][0]
    scores, statuses = {}, {}
    for model, law in laws.items():
        paths = market.submission(law, world, case["paths"], profile=trial.PROFILE)
        statuses[model] = tuple(r["status"] for r in paths)
        score = evaluate(world, paths, trial.PROFILE)
        scores[model] = score and score["utility"]
    return scores, statuses, ranks(scores)


def compare():
    cases = trial.check()
    require(blind.manifest(blind.OUT) == trial.read("results/manifest.json"), "seal")
    with (blind.OUT / "tasks.csv").open(newline="") as f:
        original = {
            (r["version"], r["original"], r["model"]): r
            for r in csv.DictReader(f) if r["arm"] == "O"
        }
    for task, case in sorted(cases.items()):
        laws = {m: blind.source(task, m, "O") for m in trial.MODELS}
        weekly, old_status, old_rank = replay(case, laws, 1)
        fine, new_status, new_rank = replay(case, laws, 40)
        version = blind.VERSIONS[task[0]]
        for m in laws:
            ref = original[version, "N" + task[1:], m]
            require(
                old_status[m] == (ref["path0"], ref["path1"])
                and old_rank[m] == float(ref["rank"])
                and weekly[m] == (float(ref["utility"]) if ref["utility"] else None),
                task, m, "weekly replay mismatch",
            )
            yield dict(
                scenario=version, task=task, model=m,
                weekly_path0=old_status[m][0], weekly_path1=old_status[m][1],
                fine_path0=new_status[m][0], fine_path1=new_status[m][1],
                weekly_utility=weekly[m], fine_utility=fine[m],
                weekly_rank=old_rank[m], fine_rank=new_rank[m],
            )


if __name__ == "__main__":
    rows = list(compare())
    require(len(rows) == 256, "incomplete one-shot panel")
    with Path(__file__).with_suffix(".csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    for scenario in ("near", "super"):
        for m in trial.MODELS:
            group = [r for r in rows if r["scenario"] == scenario and r["model"] == m]
            require(len(group) == 32, scenario, m)
            a = {r["task"] for r in group if r["weekly_utility"] is not None}
            b = {r["task"] for r in group if r["fine_utility"] is not None}
            print(scenario, m, "feasible", len(a), len(b), "lost", len(a-b),
                  "gained", len(b-a), "mean ranks",
                  fmean(r["weekly_rank"] for r in group),
                  fmean(r["fine_rank"] for r in group))
