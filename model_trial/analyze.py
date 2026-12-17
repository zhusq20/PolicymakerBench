"""Offline replay of all stored responses and numerical controls."""

import csv
import json
from statistics import median
from trial import (
    HERE,
    MODELS,
    WORLDS,
    KEYS,
    ZERO,
    prompts,
    evaluate,
    batch,
    policy,
    sim,
)
from search import uniform, axes, best

OUT = HERE / "results"


def save(name, rows):
    with (OUT / name).open("w", newline="") as f:
        wr = csv.DictWriter(
            f,
            fieldnames=list(dict.fromkeys(k for r in rows for k in r)),
            lineterminator="\n",
        )
        wr.writeheader()
        wr.writerows(rows)


def read(m, t, i):
    prev = None
    xs = []
    for j in (1, 2):
        folder = HERE / "answers" / m / f"{t}{i}"
        data = json.loads((folder / f"answer{j}.json").read_text())
        assert (
            data["model"] == MODELS[m]
            and data.get("served", data["model"]) == MODELS[m]
        )
        assert json.loads((folder / f"prompt{j}.json").read_text()) == prompts(t, prev)
        prev = data["output"]
        xs += batch(prev)
    return xs


def rows_for(t):
    yield "Axes", 1, axes(t)
    for seed in range(20261217, 20261317):
        yield "Uniform", seed, uniform(seed)
    for m in MODELS:
        for i in range(1, 4):
            yield m, i, read(m, t, i)


def main():
    OUT.mkdir(exist_ok=True)
    (OUT / "policies").mkdir(exist_ok=True)
    runs = []
    entries = []
    cross = []
    summary = []
    for t in WORLDS:
        for m, i, xs in rows_for(t):
            assert len(xs) == 8
            ids = dict(method=m, task=t, rep=i)
            results = [evaluate(t, x) for x in [ZERO] + xs]
            for j, (x, r) in enumerate(zip([ZERO] + xs, results)):
                runs.append(dict(**ids, slot=j, vector=json.dumps(x), **r))
            b4 = best(t, xs[:4])
            b8 = best(t, xs)

            def cev(k):
                return results[k].get("cev_pct")

            z = ([ZERO] + xs)[b8]
            entries.append(
                dict(
                    **ids,
                    first_cev=cev(1),
                    first4_cev=cev(b4),
                    second_first_cev=cev(5),
                    slot=b8,
                    **dict(zip(KEYS, z)),
                    **results[b8],
                )
            )
            if m in MODELS:
                (OUT / "policies" / f"{m}_{t}{i}.json").write_text(
                    json.dumps(policy(z), indent=2) + "\n"
                )
                for stage, k in [("first", 1), ("best4", b4), ("best8", b8)]:
                    for destination in WORLDS:
                        r = evaluate(destination, ([ZERO] + xs)[k])
                        cross.append(
                            dict(
                                **ids,
                                stage=stage,
                                slot=k,
                                test=destination,
                                status=r["status"],
                                cev=r.get("cev_pct"),
                                bottom=r.get("bottom_cev_pct"),
                            )
                        )

        def by(m):
            return [row for row in entries if row["method"] == m and row["task"] == t]

        uni = [r["cev_pct"] for r in by("Uniform")]
        for m in [*MODELS, "Axes", "Uniform"]:
            rr = by(m)

            def med(key):
                vals = [r[key] for r in rr if r[key] is not None]
                return median(vals) if vals else None

            score = med("cev_pct")
            summary.append(
                dict(
                    method=m,
                    task=t,
                    n=len(rr),
                    first_cev=med("first_cev"),
                    first4_cev=med("first4_cev"),
                    best8_cev=score,
                    min_cev=min(r["cev_pct"] for r in rr),
                    max_cev=max(r["cev_pct"] for r in rr),
                    improved=sum(r["cev_pct"] > r["first4_cev"] + 1e-9 for r in rr),
                    bottom=med("bottom_cev_pct"),
                    employment_pp=med("employment_pp"),
                    output_pct=med("output_pct"),
                    above_uniform_median=sum(
                        r["cev_pct"] > median(uni) + 1e-9 for r in rr
                    ),
                    above_axes=sum(
                        r["cev_pct"] > by("Axes")[0]["cev_pct"] + 1e-9 for r in rr
                    ),
                    uniform_below_score=sum(u < score - 1e-9 for u in uni),
                )
            )
    for name, rows in [
        ("trials.csv", runs),
        ("selected.csv", entries),
        ("transfer.csv", cross),
        ("summary.csv", summary),
    ]:
        save(name, rows)
    adapt = []
    for m in MODELS:
        for stage in ["first", "best4", "best8"]:
            for target in WORLDS:
                cell = {
                    (r["task"], r["rep"]): r["cev"]
                    for r in cross
                    if r["method"] == m and r["stage"] == stage and r["test"] == target
                }
                for src in WORLDS:
                    if src == target:
                        continue
                    dif = [
                        cell[target, i] - cell[src, i]
                        for i in (1, 2, 3)
                        if None not in (cell[target, i], cell[src, i])
                    ]
                    within = [
                        abs(cell[target, i] - cell[target, j])
                        for i, j in ((1, 2), (2, 3), (3, 1))
                        if None not in (cell[target, i], cell[target, j])
                    ]
                    adapt.append(
                        dict(
                            method=m,
                            stage=stage,
                            target=target,
                            source=src,
                            valid_pairs=len(dif),
                            wins=sum(d > 1e-9 for d in dif),
                            ties=sum(abs(d) <= 1e-9 for d in dif),
                            median_gain_pp=median(dif) if dif else None,
                            within_median_abs_pp=median(within) if within else None,
                        )
                    )
    save("adaptation.csv", adapt)
    save(
        "references.csv",
        [
            dict(
                task=t,
                reference=p,
                **evaluate(
                    t,
                    [
                        sim.parse(
                            (
                                HERE.parent / "policy_trial" / "policies" / f"{p}.json"
                            ).read_bytes()
                        )[k]
                        for k in KEYS
                    ],
                ),
            )
            for t in WORLDS
            for p in ["D", "T", "N"]
        ],
    )


if __name__ == "__main__":
    main()
