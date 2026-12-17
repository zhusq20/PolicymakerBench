"""Produce comparisons from the complete set of saved results, without refitting."""

from collections import Counter
from math import fsum
from statistics import mean, median
import json
from contest import (
    MODES,
    NAMES,
    OUT,
    REF,
    SIDES,
    economy,
    fn,
    prepare,
    save_csv,
    search,
    sim,
)
from check import load_runs
from scenarios import OWNERSHIP

TOL = 0.01


def pair(mode, selection, t, a, b):
    d = a["cev_pct"] - b["cev_pct"]
    out = dict(
        mode=mode,
        selection=selection,
        task=t,
        pooled=OWNERSHIP[t[-1]],
        model=a["family"],
        cross=b["family"],
        model_score=a["cev_pct"],
        cross_score=b["cev_pct"],
        gap_pp=d,
        direct_cev_pct=sim.welfare_change(a["utility"], b["utility"]),
        verdict="close" if abs(d) < TOL else "model" if d > 0 else "cross",
        bottom_gap_pp=a["bottom_cev_pct"] - b["bottom_cev_pct"],
        employment_gap_pp=a["employment_pp"] - b["employment_pp"],
        output_gap_pp=a["output_pct"] - b["output_pct"],
    )
    for k in ("bottom_cev_pct", "employment_pp", "output_pct", "seed"):
        out["model_" + k], out["cross_" + k] = a[k], b[k]
    return out


def aggregate(rows):
    for label in ("all", *OWNERSHIP):
        data = [r for r in rows if label == "all" or r["task"].endswith(label)]
        gaps = [r["gap_pp"] for r in data]
        counts = Counter(r["verdict"] for r in data)
        result = dict(
            mode=rows[0]["mode"],
            selection=rows[0]["selection"],
            ownership=label,
            n=len(data),
            higher=sum(x > 0 for x in gaps),
            equal=gaps.count(0),
            lower=sum(x < 0 for x in gaps),
            model_wins=counts["model"],
            close=counts["close"],
            cross_wins=counts["cross"],
            mean_gap_pp=mean(gaps),
            median_gap_pp=median(gaps),
            min_gap_pp=min(gaps),
            max_gap_pp=max(gaps),
        )
        for k in (
            "model_score",
            "cross_score",
            "direct_cev_pct",
            "bottom_gap_pp",
            "employment_gap_pp",
            "output_gap_pp",
        ):
            result["mean_" + k] = mean(r[k] for r in data)
        yield result


def compare_mode(mode, worlds):
    runs = load_runs(worlds, mode)
    by_seed = {
        (r["task"], r["family"], r["seed"]): dict(
            family=r["family"], seed=r["seed"], **r["result"]
        )
        for r in runs
    }
    table = {}
    params = {}
    for r in runs:
        k = (r["task"], r["family"])
        if k not in table or r["result"]["cev_pct"] > table[k]["cev_pct"]:
            table[k] = by_seed[k[0], k[1], r["seed"]]
            params[k] = r["params"]

    def pick(t, options, seed=None):
        return max(
            (table[t, f] if seed is None else by_seed[t, f, seed] for f in options),
            key=lambda r: r["cev_pct"],
        )

    def held_out(t, options):
        # The three ownership variants of the held-out economy always stay together.
        others = [u for u in worlds if u[:-1] != t[:-1]]
        best = max(
            options,
            key=lambda f: fsum(
                table[u, f]["utility"] - REF[u]["utility"] for u in others
            ),
        )
        return table[t, best]

    pairs, summary, details, designs, checkpoints = [], [], [], [], []
    selected = {}
    for method in ("best", "held_out", *search.SEEDS):
        group = []
        for t in worlds:
            if method == "held_out":
                a, b = (held_out(t, opts) for opts in SIDES.values())
            else:
                seed = None if method == "best" else method
                a, b = (pick(t, opts, seed) for opts in SIDES.values())
            group.append(pair(mode, method, t, a, b))
            if method == "best":
                selected[t] = [a["family"], b["family"]]
        pairs.extend(group)
        summary.extend(aggregate(group))

    for f in NAMES:
        side = "model" if f in SIDES["model"] else "cross"
        group = []
        for t, w in worlds.items():
            r = table[t, f]
            x = params[t, f]
            seed_points = [by_seed[t, f, s]["cev_pct"] for s in search.SEEDS]
            rule = search.rule_for(f, x, mode)
            y = economy.compare(economy.run(rule, w, True), REF[t])
            assert y["cev_pct"] == r["cev_pct"]
            group.append(
                dict(
                    mode=mode,
                    task=t,
                    side=side,
                    family=f,
                    chosen=int(f in selected[t]),
                    seed=r["seed"],
                    min_score=min(seed_points),
                    median_score=median(seed_points),
                    **y,
                    **dict(zip(fn.PARAMS, x or [None] * 10, strict=True)),
                )
            )
        details.extend(group)
        for label in ("all", *OWNERSHIP):
            part = [r for r in group if label == "all" or r["task"].endswith(label)]
            designs.append(
                dict(
                    mode=mode,
                    side=side,
                    family=f,
                    ownership=label,
                    n=len(part),
                    selected=sum(r["chosen"] for r in part),
                    mean_score=mean(r["cev_pct"] for r in part),
                    mean_utility_gain=mean(
                        r["utility"] - REF[r["task"]]["utility"] for r in part
                    ),
                    median_seed_range=median(
                        r["cev_pct"] - r["min_score"] for r in part
                    ),
                )
            )
    prog = {(r["task"], r["family"], r["seed"]): r["progress"] for r in runs}
    for n in runs[0]["progress"]:
        for t in worlds:
            a, b = (
                max(prog[t, f, s][n] for s in search.SEEDS for f in opts)
                for opts in SIDES.values()
            )
            checkpoints.append(
                dict(
                    mode=mode,
                    task=t,
                    per_search=int(n),
                    model_score=a,
                    cross_score=b,
                    gap_pp=a - b,
                )
            )
    return dict(
        pairs=pairs,
        summary=summary,
        details=details,
        designs=designs,
        checkpoints=checkpoints,
    )


def main(worlds):
    results = [compare_mode(mode, worlds) for mode in MODES]
    for name in results[0]:
        rows = results[0][name] + results[1][name]
        save_csv(name + ".csv", rows)
        if name == "pairs":
            save_csv("winners.csv", [r for r in rows if r["selection"] == "best"])
        if name == "details":
            policies = {}
            for r in rows:
                if r["chosen"]:
                    x = {k: r[k] for k in fn.PARAMS}
                    policies["-".join(r[k] for k in ("mode", "task", "side"))] = (
                        dict(
                            family=r["family"],
                            mode=r["mode"],
                            params=x,
                            code=fn.spec(r["family"])[0],
                        )
                        if r["a"] is not None
                        else fn.BASE
                    )
            (OUT / "policies.json").write_text(
                json.dumps(policies, indent=2, allow_nan=False) + "\n"
            )


if __name__ == "__main__":
    main(prepare())
