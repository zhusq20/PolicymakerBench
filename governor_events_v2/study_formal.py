"""Frozen 48-task model experiment: paired wages/ownership, exploratory demand."""

import argparse
import csv
from math import expm1
from pathlib import Path
import subprocess

from long_horizon.agents import fixed, law
from long_horizon.curve import BETA, cumulative
from long_horizon.office import CARETAKER
from .study import (DEFAULT as PILOT, ROOT, Journal, digest, exclusive,
                         now, read, replay, sources, write, frozen_first_law)
from .office import ALL, HORIZON, govern, scenario
from .panel import pair
from .protocol import conduct

DEFAULT = Path(__file__).parent / "study_results" / "formal"
AXES = ("wage", "ownership", "demand")
SCALE = 13 * sum(BETA ** q for q in range(HORIZON))
REFERENCE_FILE = Path(__file__).with_name("results_energy_power_outlay_wage") / "joint_laws.csv"


def check_sources(lock):
    changed = [name for name, expected in lock["source_sha256"].items()
               if not (ROOT / name).is_file() or digest(ROOT / name) != expected]
    if changed:
        raise ValueError(f"Frozen sources changed: {changed}")
    for name, expected in lock.get("proxy_config_sha256",{}).items():
        if digest(Path(name)) != expected:
            raise ValueError("Frozen proxy configuration changed")


def case_for(meta):
    return pair(meta["seed"], meta["axis"])[0 if meta["side"] == "low" else 1]


def references():
    laws = {"current": CARETAKER, "dividend_only": law(owner="0.35*div")}
    with REFERENCE_FILE.open() as handle:
        for row in csv.DictReader(handle):
            laws[f"development_fold{row['fold']}_{row['law']}"] = row["source"]
    if len(laws) != 8:
        raise ValueError("Expected current law, dividend-only law and six development laws")
    return laws


def score_reference(record, baseline):
    gain = cumulative([r["utility"] for r in record], [r["utility"] for r in baseline])[-1]
    return dict(gain_weeks=gain, mean_utility_gain=gain / SCALE,
                consumption_equivalent_percent=100 * expm1(gain / SCALE),
                in_office=record[-1]["in_office"],
                infeasible_quarters=sum(r["status"] != "FEASIBLE" for r in record))


def check_pilot(pilot):
    lock, summary = read(pilot / "lock.json"), read(pilot / "summary.json")
    check_sources(lock)
    if not summary["configured_pilot_passed"]:
        raise ValueError("Complete and verify the pilot first")
    configs = {}
    for name, config in lock["models"].items():
        served = set()
        for seed in lock["seeds"]:
            path = pilot / name / str(seed)
            result = replay(path, scenario(seed, ALL), config)
            if result != read(path / "result.json"):
                raise ValueError("Pilot no longer replays")
            served.update(read(p)["served"] for p in path.glob("q*/answer.json"))
        if len(served) != 1:
            raise ValueError("Pilot model identifier changed")
        configs[name] = config | dict(model=served.pop())
    return configs


def freeze(out, pilot=PILOT):
    configs = check_pilot(pilot)
    if out.exists() and any(out.iterdir()):
        raise ValueError("Refusing to overwrite formal experiment")
    laws = references()
    frozen_sources = sources()
    for name in ("blind_governor/PLAN_zh.md", "governor_events_v2/EXPERIMENT_zh.md"):
        frozen_sources[name] = digest(ROOT / name)
    design = dict(kind="formal_paired_48", created=now(), models=configs,
                  base_commit=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
                  source_sha256=frozen_sources, task_sha256=digest(Path(__file__).with_name("TASK_en.md")),
                  reference_file_sha256=digest(REFERENCE_FILE), references=laws,
                  pilot_lock_sha256=digest(pilot / "lock.json"),
                  proxy_config_sha256=read(pilot / "lock.json").get("proxy_config_sha256",{}),
                  primary_axes=["wage", "ownership"], exploratory_axes=["demand"],
                  pairs_per_axis=8, tasks_per_model=48, horizon=40, events=list(ALL), entry=True,
                  seed_candidates=list(range(6560100, 6560132)),
                  admission="Keep a seed only if current law is feasible in all quarters on all six regions, with some employment on every region; otherwise replace the whole seed. Never select using model or reference-law scores.",
                  sampling="One response per decision; no answer repair; fixed receipts and complete public history; no real past answers",
                  maximum_model_calls=5760,
                  first_law_comparison="Offline replay the same model's first accepted initial law without further amendments, preserving its conditional formulas. No extra model calls.",
                  score="Average discounted per-quarter utility gain versus current law; convert the average to CEV. Main aggregate uses wage and ownership with equal task weight; demand is separate.",
                  invalid_initial="Report as INVALID with no score. Report valid fraction and explicitly conditional valid-only mean; do not fill with zero or present a complete-score ranking.",
                  reference_comparison="Report model-minus-reference utility differences for all six frozen universal laws. The strongest reference is selected by highest aggregate score within the reported group, never separately by task.",
                  dependence="48 regions share eight external-condition seeds. Paired sides and axes are not independent samples. No uncertainty claim from treating 48 rows as independent.",
                  stop_rule="No policy-performance stopping. Only execution, information-leakage or scoring bugs justify repair.",
                  transport="Stop on unanswered recorded request; explicit resume only after inspecting transport failure.")
    # This file is committed to disk BEFORE any reserved seed is evaluated.
    write(out / "design.json", design)
    tasks, rejected, baselines = [], [], {}
    selected = []
    for seed in design["seed_candidates"]:
        rows = []
        for axis in AXES:
            for side, case in zip(("low", "high"), pair(seed, axis), strict=True):
                record = govern(case, fixed(CARETAKER))
                rows.append((dict(id=f"{axis}_{seed}_{side}", seed=seed, axis=axis, side=side), case, record))
        if any(any(r["status"] != "FEASIBLE" for r in record)
               or not any(r["employment"] > 0 for r in record) for _, _, record in rows):
            rejected.append(dict(seed=seed, reason="Current-law feasibility or employment admission failed"))
            continue
        selected.append(seed)
        for meta, case, baseline in rows:
            tasks.append(meta)
            refs = {}
            for name, law in laws.items():
                record = baseline if name == "current" else govern(case, fixed(law))
                refs[name] = dict(record=record, score=score_reference(record, baseline))
            baselines[meta["id"]] = refs
        if len(selected) == design["pairs_per_axis"]:
            break
    if len(selected) != 8:
        raise ValueError("Not enough eligible seed groups; keep design and inspect before changing the study")
    write(out / "baselines.json", baselines)
    lock = design | dict(frozen=now(), selected_seeds=selected, rejected_seed_groups=rejected,
                         tasks=tasks, design_sha256=digest(out / "design.json"),
                         baselines_sha256=digest(out / "baselines.json"))
    write(out / "lock.json", lock)
    print(f"Frozen {len(tasks)} regions across {len(selected)} independent seed groups", flush=True)
    return lock


def check_lock(out):
    lock = read(out / "lock.json")
    check_sources(lock)
    for file, field in (("design.json", "design_sha256"), ("baselines.json", "baselines_sha256")):
        if digest(out / file) != lock[field]:
            raise ValueError(f"Frozen {file} changed")
    return lock


def aggregate(rows, references_by_task):
    valid = [r for r in rows if r.get("score") is not None]
    complete = all(r["complete"] for r in rows)
    if not valid:
        return dict(tasks=len(rows), complete=complete, scored_tasks=0, mean_utility_gain=None,
                    conditional_on_valid_answers=True, consumption_equivalent_percent=None,
                    invalid_initial=sum(r.get("status") == "INVALID" for r in rows),
                    unfinished=sum(not r["complete"] for r in rows))
    mean = sum(r["score"]["mean_utility_gain"] for r in valid) / len(valid)
    ref_mean = {name: sum(references_by_task[r["task"]][name]["score"]["mean_utility_gain"]
                          for r in valid) / len(valid) for name in references_by_task[valid[0]["task"]]}
    first_law_rows = [r for r in valid if r.get("first_law_score") is not None]
    first_law_difference = (sum(r["score"]["mean_utility_gain"] - r["first_law_score"]["mean_utility_gain"]
                               for r in first_law_rows) / len(first_law_rows)) if first_law_rows else None
    candidates = [name for name in ref_mean if name.startswith("development_")]
    strongest = max(candidates or [name for name in ref_mean if name != "current"], key=ref_mean.get)
    return dict(tasks=len(rows), complete=complete, scored_tasks=len(valid),
                conditional_on_valid_answers=len(valid) != len(rows),
                mean_utility_gain=mean, consumption_equivalent_percent=100 * expm1(mean),
                dismissed=sum(not r["score"]["in_office"] for r in valid),
                invalid_initial=sum(r.get("status") == "INVALID" for r in rows),
                unfinished=sum(not r["complete"] for r in rows),
                rejected_amendments=sum(r["score"]["rejected"] for r in valid),
                reference_mean_utility_gain=ref_mean,
                model_minus_reference_mean_utility={name: mean - value for name, value in ref_mean.items()},
                strongest_universal_reference=strongest,
                first_law_comparable_tasks=len(first_law_rows),
                model_minus_first_law_mean_utility=first_law_difference)


def report_model(out, lock, model):
    rows = []
    for meta in lock["tasks"]:
        path = out / model / meta["id"]
        result = read(path / "result.json") if (path / "result.json").exists() else None
        first = read(path / "first_law_reference.json") if (path / "first_law_reference.json").exists() else None
        rows.append(dict(task=meta["id"], axis=meta["axis"], seed=meta["seed"], side=meta["side"],
                         complete=result is not None, status=result["status"] if result else None,
                         score=result["score"] if result else None,
                         first_law_score=first.get("score") if first else None,
                         saved_answers=len(list(path.glob("q*/answer.json")))))
    refs = read(out / "baselines.json")
    groups = {axis: aggregate([r for r in rows if r["axis"] == axis], refs) for axis in AXES}
    groups["primary_wage_and_ownership"] = aggregate([r for r in rows if r["axis"] in lock["primary_axes"]], refs)
    summary = dict(updated=now(), model=lock["models"][model],
                   completed_tasks=sum(r["complete"] for r in rows), total_tasks=len(rows), groups=groups, tasks=rows)
    write(out / model / "summary.json", summary)
    return summary


def collect(out, model, retry_pending=False):
    lock = check_lock(out)
    config = lock["models"][model]
    with exclusive(out / model / "collect.lock"):
        for meta in lock["tasks"]:
            path = out / model / meta["id"]
            case = case_for(meta)
            if (path / "result.json").exists():
                if replay(path, case, config) != read(path / "result.json"):
                    raise ValueError("Completed formal task does not replay")
                continue
            journal = Journal(path, config, retry_pending=retry_pending)
            try:
                result = conduct(case, journal)
                journal.check_all_used()
                if replay(path, case, config) != result:
                    raise ValueError("Independent formal replay differed")
                served = {read(p)["served"] for p in path.glob("q*/answer.json")}
                if served != {config["model"]}:
                    raise ValueError("Served model changed")
                write(path / "verification.json", dict(checked=now(), exact_replay=True, served=list(served)))
                write(path / "first_law_reference.json", frozen_first_law(case, result))
                write(path / "result.json", result)
            except Exception:
                report_model(out, lock, model)
                raise
            report_model(out, lock, model)
            print(f"{model} {meta['id']}: {result['status']}, {len(result['calls'])} decisions; exact replay", flush=True)
    return report_model(out, lock, model)


def verify(out):
    lock = check_lock(out)
    summaries = {}
    for name, config in lock["models"].items():
        for meta in lock["tasks"]:
            path = out / name / meta["id"]
            if not (path / "result.json").exists():
                continue
            if replay(path, case_for(meta), config) != read(path / "result.json"):
                raise ValueError("Formal result does not replay")
            if {read(p)["served"] for p in path.glob("q*/answer.json")} != {config["model"]}:
                raise ValueError("Formal model identifier differs from the lock")
        summaries[name] = report_model(out, lock, name)
    write(out / "summary.json", dict(updated=now(), models=summaries,
                                     complete=all(s["completed_tasks"] == s["total_tasks"] for s in summaries.values())))
    return {name: s["completed_tasks"] for name, s in summaries.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "collect", "verify"))
    parser.add_argument("--output", type=Path, default=DEFAULT)
    parser.add_argument("--pilot", type=Path, default=PILOT)
    parser.add_argument("--model", choices=("gpt", "claude", "gemini"))
    parser.add_argument("--retry-pending", action="store_true")
    args = parser.parse_args()
    if args.action == "freeze":
        freeze(args.output.resolve(), args.pilot.resolve())
    elif args.action == "collect":
        if not args.model:
            parser.error("collect requires --model")
        collect(args.output.resolve(), args.model, args.retry_pending)
    else:
        print(verify(args.output.resolve()))


if __name__ == "__main__":
    main()
