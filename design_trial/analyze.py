"""Offline replay, including out-of-task checks. No model calls or optimization."""

import csv
import json
from statistics import median
from rules import BASE, OUT, ROOT, FAMILIES, MODELS, RANDOM, WORLDS, score, sim
from run import SEEDS, BUDGET, candidate, rounded


def save(name, rows, out=OUT):
    fields = dict.fromkeys(k for r in rows for k in r)
    with (out / name).open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(fields), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def read(t, f, s, vary_tax=False, discrete=False):
    out = OUT / ("vary_tax" if vary_tax else "discrete" if discrete else "")
    x = json.loads((out / "runs" / f"{t}-{f}-{s}.json").read_text())
    assert (x["task"], x["family"], x["seed"]) == (t, f, s)
    assert x["policy"] == (
        candidate(f, x["params"], vary_tax, discrete) if x["params"] else BASE
    )
    assert x["result"] == score(t, x["policy"])
    assert sum(x["counts"].values()) == BUDGET
    assert list(x["checkpoint"].values()) == sorted(x["checkpoint"].values())
    assert x["checkpoint"][str(BUDGET)] == value(x)
    return x


def value(x):
    return x["result"]["cev_pct"]


def presets():
    rows = []
    for folder in ("policy_trial/policies", "policy_trial/results", "examples"):
        for path in sorted((ROOT / folder).glob("*.json")):
            p = sim.parse(path.read_bytes())
            for t in WORLDS:
                rows.append(
                    dict(
                        task=t,
                        source=folder,
                        preset=path.stem,
                        profits=p["profits"],
                        **score(t, p),
                    )
                )
    save("presets.csv", rows)


def difference(x, y):
    if x["status"] != "FEASIBLE" or y["status"] != "FEASIBLE":
        return {}
    return dict(
        gap_pp=x["cev_pct"] - y["cev_pct"],
        direct_cev_pct=sim.welfare_change(x["utility"], y["utility"]),
        bottom_gap_pp=x["bottom_cev_pct"] - y["bottom_cev_pct"],
        employment_gap_pp=x["employment_pp"] - y["employment_pp"],
        output_gap_pp=x["output_pct"] - y["output_pct"],
    )


def summarize(vary_tax=False, discrete=False):
    out = OUT / ("vary_tax" if vary_tax else "discrete" if discrete else "")
    (out / "policies").mkdir(exist_ok=True)
    runs, summary, comparisons, transfers = [], [], [], []
    for t in WORLDS:
        best = {}
        for f in FAMILIES:
            xs = [read(t, f, s, vary_tax, discrete) for s in SEEDS]
            for x in xs:
                runs.append(
                    dict(
                        task=t,
                        family=f,
                        seed=x["seed"],
                        dimension=x["dimension"],
                        feasible=x["counts"].get("FEASIBLE", 0),
                        invalid=x["counts"].get("INVALID", 0),
                        **{"best_" + k: v for k, v in x["checkpoint"].items()},
                        **x["result"],
                    )
                )
            y = best[f] = max(xs, key=value)
            p = y["policy"]
            (out / "policies" / f"{t}-{f}.json").write_text(
                json.dumps(p, indent=2) + "\n"
            )
            summary.append(
                dict(
                    task=t,
                    family=f,
                    minimum=min(map(value, xs)),
                    median=median(map(value, xs)),
                    best_seed=y["seed"],
                    **y["result"],
                    **{k: p[k] for k in BASE},
                    schedule=json.dumps(p.get("schedule", [])),
                )
            )
        groups = {
            "LLM": MODELS,
            "Random": list(RANDOM),
            "Preset": ["NonePaid", "Loss", "Triangle", "Bridge"],
        }
        winners = {k: max(fs, key=lambda f: value(best[f])) for k, fs in groups.items()}
        model = winners["LLM"]
        for other in dict.fromkeys(
            [
                winners["Preset"],
                winners["Random"],
                "Bridge",
                "Loss",
                "Triangle",
                "NonePaid",
                "Grid4",
                "Grid10",
                "Free10",
            ]
        ):
            x, y = best[model]["result"], best[other]["result"]
            comparisons.append(
                dict(
                    task=t,
                    model=model,
                    comparator=other,
                    model_cev_pct=x["cev_pct"],
                    comparator_cev_pct=y["cev_pct"],
                    **difference(x, y),
                )
            )
        if t == "A":
            for name, w in sim.WORLDS.items():
                ref = sim.simulate(BASE, w)
                test = {
                    f: sim.compare(x["policy"], w, reference=ref)
                    for f, x in best.items()
                }
                for f, y in test.items():
                    transfers.append(
                        dict(
                            world=name,
                            outside_ABC=name not in WORLDS.values(),
                            family=f,
                            **y,
                            **{
                                k + "_vs_bridge": v
                                for k, v in difference(y, test["Bridge"]).items()
                            },
                        )
                    )
    save("runs.csv", runs, out)
    save("summary.csv", summary, out)
    save("comparisons.csv", comparisons, out)
    save("transfer.csv", transfers, out)
    # Freeze the design selected on A, with no re-selection at transfer.
    selected = max(
        (r for r in summary if r["task"] == "A" and r["family"] in MODELS),
        key=lambda r: r["cev_pct"],
    )["family"]
    outside = {(r["world"], r["family"]): r for r in transfers if r["outside_ABC"]}
    gaps = []
    for f in FAMILIES:
        values = []
        for name in sim.WORLDS:
            if (name, f) in outside:
                delta = difference(outside[name, selected], outside[name, f])
                if delta:
                    values.append(delta["gap_pp"])
        gaps.append(
            dict(
                model=selected,
                comparator=f,
                feasible_pairs=len(values),
                higher=sum(v > 0 for v in values),
                higher_by_001=sum(v >= 0.01 for v in values),
                lower_by_001=sum(v <= -0.01 for v in values),
                median_gap_pp=median(values) if values else None,
            )
        )
    save("transfer_summary.csv", gaps, out)
    print(
        len(runs),
        "optimizations,",
        len(runs) * BUDGET,
        "trials,",
        len(summary),
        "retained policies,",
        len(transfers),
        "replays",
    )


def precision():
    rows = []
    for t in WORLDS:
        for f in FAMILIES:
            name = f"{t}-{f}.json"
            orig = sim.parse((OUT / "policies" / name).read_bytes())
            grid = sim.parse((OUT / "discrete" / "policies" / name).read_bytes())
            assert grid == rounded(grid)
            for stage, p in [
                ("continuous", orig),
                ("round_joint_only", dict(orig, joint=round(orig["joint"], 4))),
                ("round_all", rounded(orig)),
                ("optimize_on_grid", grid),
            ]:
                rows.append(
                    dict(task=t, family=f, stage=stage, joint=p["joint"], **score(t, p))
                )
    save("precision.csv", rows)


if __name__ == "__main__":
    presets()
    summarize()
    summarize(True)
    summarize(discrete=True)
    precision()
