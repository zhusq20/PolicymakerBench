"""Development-only search. This module never generates an acceptance mandate."""
import json
from statistics import fmean, stdev
from time import perf_counter

from .engine import replay
from .law import ROOT, policy
from .scenarios import FEEDBACK, LOCAL, generate
from .score import aggregate, cev

GRID = (0, .05, .10, .15, .20, .25, .30, .35)
CONDITION = dict(pay_cycle="wage < 900", outside_cycle="outside > 300", technology="u > 0.25")
SEEDS = {kind: list(range(i * 100 + 1000, i * 100 + 1012))
         for i, kind in enumerate((*LOCAL, *FEEDBACK, "ordinary"))}


def candidate(rate, condition=None):
    tax = f"({rate} if {condition} else 0.35)" if condition else str(rate)
    return policy("0.45", "0.12*hire*pay", f"-{tax}*pay", "0.35*div")


def search():
    log, laws = {}, {}
    grid = {f"tax{i}": candidate(v) for i, v in enumerate(GRID)}
    controls = dict(current=policy(), uniform=policy(person="-0.15*pay", owner="0.15*div"),
                    simple=candidate(0.15, "u < 0.20"))
    jobs = 0
    for kind, seeds in SEEDS.items():
        cases = [generate(kind, seed) for seed in seeds]
        choices = {}
        for label in (("P", "Q") if kind in LOCAL else
                      ("auto", "constant") if kind in FEEDBACK else ("optimized",)):
            table = []
            for rate in GRID:
                law = candidate(rate, CONDITION[kind] if label == "auto" else None)
                paths = [[replay(c["worlds"][int(label == "Q")], shocks, law) for shocks in c["paths"]]
                         for c in cases]
                jobs += 2 * len(cases)
                scores = [aggregate(p) for p in paths]
                valid = [s for s in scores if s is not None]
                table.append(dict(rate=rate, feasible=len(valid), mean=fmean(valid) if valid else None))
            best = max(table, key=lambda x: (x["feasible"], x["mean"] or -1e9))
            choices[label] = candidate(best["rate"], CONDITION[kind] if label == "auto" else None)
            log[kind + "/" + label] = dict(best=best, trials=table)
            print(kind, label, best, flush=True)
        if kind == "ordinary":
            controls.update(choices)
        else:
            laws[kind] = choices

    # Direct estimates of replay noise and variation across the specified pair of futures.
    noise, spreads = [], {}
    for kind in FEEDBACK:
        gaps = []
        for seed in SEEDS[kind]:
            c = generate(kind, seed)
            effects = []
            for path in c["paths"]:
                a, b = [replay(c["worlds"][0], path, laws[kind][k]) for k in ("auto", "constant")]
                repeat = replay(c["worlds"][0], path, laws[kind]["auto"])
                if a != repeat:
                    raise ArithmeticError("non-deterministic development replay")
                noise.append(0)
                if all("utility" in x for x in (a, b)):
                    effects.append(cev(a["utility"] - b["utility"]))
            if len(effects) == 2:
                gaps.append(effects[0] - effects[1])
        spreads[kind] = dict(n=len(gaps), paired_difference_sd=stdev(gaps) if len(gaps) > 1 else None)
    output = dict(seeds=SEEDS, search=log, search_paths=jobs, repeats=len(noise), max_error=max(noise),
                  spreads=spreads, grid=GRID, policies={k: {name: law.source for name, law in v.items()}
                  for k, v in dict(laws, controls=controls, grid=grid).items()})
    return output


if __name__ == "__main__":
    start = perf_counter()
    data = search()
    (ROOT / "protocol/development.json").write_text(json.dumps(data, indent=2) + "\n")
    print(data["search_paths"], data["spreads"], "seconds", round(perf_counter()-start, 2))
