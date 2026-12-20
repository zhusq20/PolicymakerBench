"""Export formal evidence without model calls, fitting, or changing frozen results."""

import argparse
import csv
from itertools import combinations
from math import expm1
from pathlib import Path

from .study import digest, now, read, write
from .study_formal import DEFAULT, check_lock

GROUPS = {"primary_wage_and_ownership": ("wage", "ownership"),
          "wage": ("wage",), "ownership": ("ownership",), "exploratory_demand": ("demand",)}


def mean(values):
    values = list(values)
    return sum(values) / len(values) if values else None


def csv_file(path, rows):
    if not rows:
        return
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def comparisons(rows, reference_scores, models):
    """Common scored tasks prevent comparing different valid-only subsets."""
    result = {}
    by = {(r["model"], r["task"]): r for r in rows}
    for group, axes in GROUPS.items():
        tasks = sorted({r["task"] for r in rows if r["axis"] in axes})
        common = [t for t in tasks if all(by[m, t]["mean_utility_gain"] is not None for m in models)]
        coverage = {m: dict(completed=sum(by[m,t]["complete"] for t in tasks),
                           scored=sum(by[m,t]["mean_utility_gain"] is not None for t in tasks),
                           invalid_initial=sum(by[m,t]["status"] == "INVALID" for t in tasks))
                    for m in models}
        scores = {m: mean(by[m,t]["mean_utility_gain"] for t in common) for m in models}
        names = list(reference_scores[common[0]]) if common else []
        refs = {name:mean(reference_scores[t][name] for t in common) for name in names}
        universal = [name for name in names if name.startswith("development_")]
        best = max(universal, key=refs.get) if universal else None
        per_seed = {}
        for seed in sorted({by[models[0],t]["seed"] for t in common}):
            selected = [t for t in common if by[models[0],t]["seed"] == seed]
            per_seed[str(seed)] = dict(tasks=len(selected), mean_utility_gain={
                m:mean(by[m,t]["mean_utility_gain"] for t in selected) for m in models})
        first_comparable = [t for t in common if all(by[m,t]["first_law_mean_utility_gain"] is not None for m in models)]
        result[group] = dict(planned_tasks=len(tasks), coverage=coverage,
            common_scored_tasks=len(common), common_task_ids=common,
            conditional_on_common_valid_subset=len(common) != len(tasks),
            model_mean_utility_gain=scores,
            model_consumption_equivalent_percent={m:100*expm1(v) if v is not None else None for m,v in scores.items()},
            reference_mean_utility_gain=refs, strongest_universal_reference=best,
            model_pair_mean_utility_difference={f"{a}_minus_{b}":scores[a]-scores[b] if common else None
                                                for a,b in combinations(models,2)},
            first_law_comparable_tasks=len(first_comparable),
            model_minus_first_law_mean_utility={m:mean(by[m,t]["mean_utility_gain"]-by[m,t]["first_law_mean_utility_gain"]
                                                   for t in first_comparable) for m in models},
            seed_groups=per_seed, independent_seed_groups=len(per_seed))
    return result


def export(out):
    lock = check_lock(out)
    destination = out / "analysis"
    destination.mkdir(exist_ok=True)
    rows, curves, pairs, evidence = [], [], [], {}
    baselines = read(out / "baselines.json")
    for model, config in lock["models"].items():
        for meta in lock["tasks"]:
            path = out / model / meta["id"]
            data = read(path / "result.json") if (path / "result.json").exists() else None
            first = read(path / "first_law_reference.json") if (path / "first_law_reference.json").exists() else None
            score = data.get("score") if data else None
            first_score = first.get("score") if first else None
            answers = [read(p) for p in sorted(path.glob("q*/answer.json"))]
            totals = {k:sum(a["tokens"][k] for a in answers) for k in ("input", "output", "cached", "total")}
            row = dict(model=model, served_model=config["model"], task=meta["id"], seed=meta["seed"],
                       axis=meta["axis"], side=meta["side"], complete=data is not None,
                       status=data["status"] if data else "UNFINISHED", scored=score is not None,
                       mean_utility_gain=score["mean_utility_gain"] if score else None,
                       consumption_equivalent_percent=score["consumption_equivalent_percent"] if score else None,
                       first_law_mean_utility_gain=first_score["mean_utility_gain"] if first_score else None,
                       model_minus_first_law_mean_utility=(score["mean_utility_gain"]-first_score["mean_utility_gain"])
                                                        if score and first_score else None,
                       in_office_at_end=score["in_office"] if score else None,
                       rejected_amendments=score["rejected"] if score else None,
                       saved_answers=len(answers), attempted_requests=len(list(path.glob("q*/attempt-*.json"))),
                       transport_failures=sum(read(p).get("state")=="transport_error" for p in path.glob("q*/attempt-*.json")),
                       input_tokens=totals["input"], output_tokens=totals["output"], cached_input_tokens=totals["cached"],
                       total_tokens=totals["total"], cached_input_fraction=totals["cached"]/totals["input"] if totals["input"] else None)
            rows.append(row)
            if data:
                evidence[f"{model}/{meta['id']}/result.json"] = digest(path / "result.json")
            if first:
                evidence[f"{model}/{meta['id']}/first_law_reference.json"] = digest(path / "first_law_reference.json")
            if score:
                for q, value in enumerate(score["cumulative_gain_weeks"], 1):
                    curves.append(dict(model=model, task=meta["id"], seed=meta["seed"], axis=meta["axis"], side=meta["side"],
                        quarter=q, cumulative_gain_consumption_weeks=value,
                        first_law_cumulative_gain_consumption_weeks=first_score["cumulative_gain_weeks"][q-1] if first_score else None))
    by = {(r["model"],r["seed"],r["axis"],r["side"]):r for r in rows}
    for model in lock["models"]:
        for seed in lock["selected_seeds"]:
            for axis in ("wage", "ownership", "demand"):
                low, high = (by[model,seed,axis,side] for side in ("low","high"))
                scored = low["scored"] and high["scored"]
                pairs.append(dict(model=model, seed=seed, axis=axis, both_scored=scored,
                    lower_setting_mean_utility_gain=low["mean_utility_gain"], higher_setting_mean_utility_gain=high["mean_utility_gain"],
                    higher_minus_lower_gain=high["mean_utility_gain"]-low["mean_utility_gain"] if scored else None))
    reference_scores = {t:{name:r["score"]["mean_utility_gain"] for name,r in values.items()} for t,values in baselines.items()}
    groups = comparisons(rows, reference_scores, list(lock["models"]))
    csv_file(destination / "tasks.csv", rows)
    csv_file(destination / "curves.csv", curves)
    csv_file(destination / "paired_regions.csv", pairs)
    report = dict(updated=now(), complete=all(r["complete"] for r in rows),
                  lock_sha256=digest(out / "lock.json"), result_sha256=evidence, groups=groups,
                  notes="Partial collection is not a final ranking. Eight seeds, not 48 independent tasks. No prices or equal-compute claims inferred from native token counts.")
    write(destination / "summary.json", report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT)
    args = parser.parse_args()
    result = export(args.output.resolve())
    print(f"Exported evidence tables; complete={result['complete']}")
