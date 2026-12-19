"""Exploratory diagnostics on c1 development economies only. Never touch locked results."""
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path
import csv
from statistics import fmean
from env_v2.develop import SEEDS
from env_v2.engine import replay
from env_v2.law import policy
from env_v2.scenarios import generate

HERE = Path(__file__).resolve().parent
GRID = list(product([0, .25, .45], [0, .06, .12], [.15, .25, .35], [0, 125, 250, 375]))


def rule(params, adaptive=False):
    levy, hire, tax, benefit = params
    if adaptive:
        # In tight labor markets vary the purchase tax and hiring credit.
        # In slack ones strengthen employment protection and vary the benefit.
        levy = f"(0.50 if u > 0.25 else {levy})"
        hire = f"(0.12 if u > 0.25 else {hire})"
        tax = f"(0.35 if u > 0.25 else {tax})"
        benefit = f"({benefit} if u > 0.25 else 0)"
    return policy(str(levy), f"{hire}*hire*pay",
                  f"({benefit} if pay == 0 else -{tax}*pay) if lost else -{tax}*pay",
                  "0.35*div")


def run(job):
    kind, seed = job
    case = generate(kind, seed)
    rows = []
    modes = ("constant", "auto") if kind == "technology" else ("constant",)
    for mode in modes:
        for i, params in enumerate(GRID):
            law = rule(params, mode == "auto")
            for side, w in enumerate(case["worlds"]):
                pair = [replay(w, path, law) for path in case["paths"]]
                a, b = pair
                both = zip(a["rows"], b["rows"])
                diff = sum(x["read"] != y["read"] for x, y in both)
                for future, r in enumerate(pair):
                    post = r["rows"][5:]
                    rows.append(dict(kind=kind, seed=seed, mode=mode, candidate=i,
                                     levy=params[0], hire=params[1], tax=params[2], benefit=params[3],
                                     side=side, future=future, status=r["status"],
                                     utility=r.get("utility"), employment=r.get("employment"),
                                     machines=sum(q["machines"] for q in post),
                                     failed=fmean(q["failed"] for q in post) if post else None,
                                     trigger=sum(q["read"]["u"] > .25 for q in post),
                                     different_publications=diff))
    return rows


if __name__ == "__main__":
    jobs = [(k, seed) for k in ("technology", "vacancies") for seed in SEEDS[k]]
    with ProcessPoolExecutor(max_workers=5) as pool, (HERE/"development.csv").open("w") as f:
        for j, rows in enumerate(pool.map(run, jobs)):
            if j == 0:
                writer = csv.DictWriter(f, fieldnames=rows[0].keys(), lineterminator="\n")
                writer.writeheader()
            writer.writerows(rows)
            print(jobs[j], flush=True)
