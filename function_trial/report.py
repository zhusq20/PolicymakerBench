"""Create CSV tables and stand-alone, replayable policy files. No model or search calls."""

import csv
import json
from statistics import median
from functions import (
    ALL,
    MODELS,
    MATCHED,
    LEGACY,
    CONTROLS,
    OUT,
    WORLDS,
    PARAMS,
    sim,
    spec,
    legacy_policy,
    BASE,
)
from experiment import rule_for, SEEDS
from economy import run, reference, compare
from replay import load
from scalar import transfer, employer

GROUPS = {
    "legacy": LEGACY,
    "initial": CONTROLS,
    "models": MODELS,
    "matched": list(MATCHED),
}
MODES = ["main", "no_hire_tax", "no_employer_tax", "guarded"]


def save(name, rows):
    columns = list(dict.fromkeys(k for row in rows for k in row))
    with (OUT / name).open("w", newline="") as h:
        writer = csv.DictWriter(h, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def record(mode, t, f, seed):
    # Only functions that can levy employer taxes need to be refitted.
    if mode != "guarded" and f not in MATCHED and not f.startswith("Astra"):
        mode = "main"
    return json.loads((OUT / mode / "runs" / f"{t}-{f}-{seed}.json").read_text())


def export(t, f, x, mode):
    if not x:
        policy = BASE
    elif f in LEGACY:
        policy = legacy_policy(f, x)
    else:
        code, n = spec(f)
        policy = dict(
            family=f, mode=mode, params=dict(zip(PARAMS[:n], x, strict=True)), code=code
        )
        (OUT / "source" / f"{f}.py.txt").write_text(code.rstrip() + "\n")
    d = OUT / "policies" if mode == "main" else OUT / mode / "policies"
    d.mkdir(exist_ok=True)
    p = d / f"{t}-{f}.json"
    p.write_text(json.dumps(policy, ensure_ascii=False, indent=2) + "\n")
    return load(p)


def detail(rule, w):
    return compare(run(rule, w, True), reference(w))


def examples(t, f, rule):
    for w in (500, 1000, 2000, 4000):
        for label, y, lost in [
            ("retained", w, 0),
            ("unemployed", 0, 1),
            ("rehired_lower", w * 0.6, 1),
            ("rehired_same", w, 1),
            ("rehired_higher", 1.2 * w, 1),
        ]:
            grant = transfer(rule, w, y, lost)
            payroll = employer(rule, y, 0, 0, lost) if y else 0
            yield dict(
                task=t,
                family=f,
                status=label,
                old=w,
                pay=y,
                person_extra_net=grant,
                employer_net_no_invoice=payroll,
                after_wage_tax_and_person_payment=0.9 * y + grant,
            )


def main():
    for name in ["policies", "source"]:
        (OUT / name).mkdir(exist_ok=True)
    summary = []
    cases = []
    selected = []
    transfer_rows = []
    runs = []
    direct = []
    removed = []
    for mode in MODES:
        for t, key in WORLDS.items():
            world = sim.WORLDS[key]
            winners = {}
            for f in ALL:
                if mode == "guarded" and f in LEGACY:
                    continue
                xs = [record(mode, t, f, s) for s in SEEDS]
                for r in xs:
                    if r["mode"] == mode:
                        runs.append(
                            dict(
                                mode=mode,
                                task=t,
                                family=f,
                                seed=r["seed"],
                                **r["counts"],
                                **{"best_" + i: v for i, v in r["progress"].items()},
                                **r["result"],
                            )
                        )
                vals = [a["result"]["cev_pct"] for a in xs]
                best = xs[vals.index(max(vals))]
                x = best["params"]
                rule = export(t, f, x, mode)
                y = detail(rule, world)
                assert abs(y["cev_pct"] - max(vals)) < 1e-9
                row = dict(
                    mode=mode,
                    task=t,
                    family=f,
                    run_source=best["mode"],
                    seed=best["seed"],
                    min_cev=min(vals),
                    median_cev=median(vals),
                    **y,
                    params=json.dumps(x),
                )
                summary.append(row)
                winners[f] = row
                if mode == "main":
                    cases.extend(examples(t, f, rule))
                    if t == "A":
                        for name, w in sim.WORLDS.items():
                            transfer_rows.append(
                                dict(
                                    world=name,
                                    outside_ABC=name not in WORLDS.values(),
                                    family=f,
                                    **detail(rule, w),
                                )
                            )
                    if f in MODELS or f in MATCHED:
                        for restriction in MODES[1:]:
                            ablated = detail(rule_for(f, x, restriction), world)
                            removed.append(
                                dict(
                                    task=t,
                                    family=f,
                                    restriction=restriction,
                                    original_cev_pct=y["cev_pct"],
                                    **ablated,
                                )
                            )
            for label, names in GROUPS.items():
                if mode == "guarded" and label == "legacy":
                    continue
                f = max(names, key=lambda f: winners[f]["cev_pct"])
                selected.append(
                    dict(
                        group=label,
                        n_designs=len(names),
                        design_median=median(winners[a]["cev_pct"] for a in names),
                        **winners[f],
                    )
                )
            m = max(MODELS, key=lambda f: winners[f]["cev_pct"])
            for label, names in GROUPS.items():
                if mode == "guarded" and label == "legacy":
                    continue
                if label == "models":
                    continue
                rival = max(names, key=lambda f: winners[f]["cev_pct"])
                a, b = winners[m], winners[rival]
                direct.append(
                    dict(
                        mode=mode,
                        task=t,
                        model=m,
                        group=label,
                        rival=rival,
                        gap_pp=a["cev_pct"] - b["cev_pct"],
                        direct_cev_pct=sim.welfare_change(a["utility"], b["utility"]),
                        bottom_gap_pp=a["bottom_cev_pct"] - b["bottom_cev_pct"],
                        employment_gap_pp=a["employment_pp"] - b["employment_pp"],
                        output_gap_pp=a["output_pct"] - b["output_pct"],
                    )
                )
    save("summary.csv", summary)
    save("winners.csv", selected)
    save("comparisons.csv", direct)
    save("examples.csv", cases)
    save("transfer.csv", transfer_rows)
    save("without_reoptimization.csv", removed)
    save("runs.csv", runs)
    transfer_summary = []
    a_winners = {
        r["group"]: r["family"]
        for r in selected
        if r["mode"] == "main" and r["task"] == "A"
    }
    d = {(r["family"], r["world"]): r for r in transfer_rows if r["outside_ABC"]}
    for group, f in a_winners.items():
        gaps = []
        for k in sim.WORLDS:
            if k in WORLDS.values():
                continue
            a, b = d[a_winners["models"], k], d[f, k]
            if a["status"] == b["status"] == "FEASIBLE":
                gaps.append(a["cev_pct"] - b["cev_pct"])
        transfer_summary.append(
            dict(
                group=group,
                family=f,
                model=a_winners["models"],
                feasible=sum(
                    r["status"] == "FEASIBLE" for (fam, k), r in d.items() if fam == f
                ),
                pairs=len(gaps),
                model_higher=sum(v > 0 for v in gaps),
                median_gap_pp=median(gaps) if gaps else None,
            )
        )
    save("transfer_summary.csv", transfer_summary)
    print(len(runs), "optimizations,", len(transfer_rows), "frozen replays")


if __name__ == "__main__":
    main()
