"""Gates one and two on matched 40-quarter regions with four events and entry.

See ADMISSION_zh.md for the design written before the run. Uses processes, not
threads. No model calls. --resume continues saved per-task searches; --report
recomputes tables without running the simulator.
"""

import argparse
import csv
import hashlib
import json
import math
import os
import platform
import random
import subprocess
from datetime import datetime, timezone
from multiprocessing import Pool
from pathlib import Path
from statistics import fmean, median

from long_horizon.agents import fixed
from long_horizon.curve import BETA
from long_horizon.office import CARETAKER
from mechanism_panel import admission as old

from .office import HORIZON, govern
from .panel import AXES, PREDICTION, SEEDS, partner, tasks

ROOT = Path(__file__).resolve().parent
EVALS = int(os.environ.get("EVALS", 800))
BOUNDS = old.BOUNDS | dict(p_unmanned=(0, 50.0), p_assist=(0, 50.0))
KEYS, SPENDING, DOLLARS = old.KEYS, old.SPENDING, old.DOLLARS
MARGIN, LOSS, WORLD, COVER, LEVELS = old.MARGIN, old.LOSS, old.WORLD, old.COVER, old.LEVELS
STARTS, ZERO, LOG = old.STARTS, old.ZERO, ("p_unmanned", "p_assist")
build, cev = old.build, old.cev
META, CASES = tasks()


def reference(x, money=1.0, level=1.0):
    return {k: min(BOUNDS[k][1], v * (MARGIN * level if k in SPENDING else 1)
                   * (money if k in DOLLARS else 1)) for k, v in x.items()}


def mean_utility(rows):
    weights = [BETA ** (r["q"] - 1) for r in rows]
    return sum(w * r["utility"] for w, r in zip(weights, rows, strict=True)) / sum(weights)


def evaluate(task, source, *, audit=True):
    record = govern(CASES[task], fixed(source), audit=audit)
    if len(record) != HORIZON or any(not math.isfinite(r["utility"]) for r in record):
        raise ArithmeticError("incomplete or nonfinite governance outcome")
    arrival = CASES[task]["arrival"]
    return dict(utility=mean_utility(record), jobs=fmean(r["employment"] for r in record),
                utility_before=mean_utility(record[:arrival - 1]),
                utility_after=mean_utility(record[arrival - 1:]),
                in_office=record[-1]["in_office"],
                dismissed_q=next((r["q"] for r in record if not r["in_office"]), None),
                rejected=record[-1]["rejected"],
                bad_quarters=sum(r["status"] != "FEASIBLE" for r in record))


def baseline(task):
    return dict(task=task, **META[task], **evaluate(task, CARETAKER))


def search(task):
    """The previous 11-coefficient search and budget on a complete office path."""
    rand = random.Random(f"governor_events_v2/admission/{task}")
    best, best_u, n = None, -math.inf, 0

    def trial(x):
        nonlocal best, best_u, n
        n += 1
        u = evaluate(task, build(x), audit=False)["utility"]
        if u > best_u:
            best, best_u = x, u
            return True
        return False

    for change in STARTS:
        trial(ZERO | change)
    while n < EVALS * 0.2:
        x = {k: rand.uniform(*BOUNDS[k]) for k in KEYS}
        trial(x | {k: math.expm1(x[k] / BOUNDS[k][1] * math.log1p(BOUNDS[k][1])) for k in LOG})
    step, stall = 0.25, 0
    scans = [0.2 * EVALS, 0.6 * EVALS]
    while n < EVALS:
        if scans and n >= scans[0]:
            scans.pop(0)
            for k in LOG:
                for i in range(1, 13):
                    trial(best | {k: math.expm1(i / 12 * math.log1p(BOUNDS[k][1]))})
        x = dict(best)
        for k in rand.sample(KEYS, rand.choice((1, 1, 2, 3))):
            lo, hi = BOUNDS[k]
            if rand.random() < 0.15:
                x[k] = rand.choice((lo, hi))
            elif k in LOG:
                x[k] = math.expm1(math.log1p(x[k]) + rand.gauss(0, step * math.log1p(hi)))
            else:
                x[k] += rand.gauss(0, step * (hi - lo))
            x[k] = min(hi, max(lo, x[k]))
        if trial(x):
            stall = 0
        else:
            stall += 1
            if stall > 40:
                step, stall = max(0.01, step * 0.7), 0
    checked = evaluate(task, build(best))
    if abs(checked["utility"] - best_u) > 1e-12:
        raise ArithmeticError("audited search replay changed utility")
    return dict(task=task, **META[task], evaluations=n, **best,
                source=build(best), reference_source=build(reference(best)), **checked)


def cross(job):
    source, target, text, kind, level = job
    return dict(src=source, dst=target, kind=kind, level=level, **evaluate(target, text))


def candidates(found):
    laws = [dict(src=t, origin=t, kind="local_reference", source=found[t]["reference_source"])
            for t in sorted(found)]
    path = ROOT / "results_energy_power_outlay_wage/joint_laws.csv"
    for row in read_csv(path):
        laws.append(dict(src=f"gate3_fold{row['fold']}_{row['law']}", origin="",
                         kind="previous_day_one", source=row["source"]))
    return laws


def adjustments(found):
    jobs = []
    for task, row in sorted(found.items()):
        x = {k: row[k] for k in KEYS}
        other = partner(task)
        for level in LEVELS:
            for target in (task, other):
                jobs.append((task, target, build(reference(x, level=level)), "spending", level))
        if META[task]["axis"] == "wage":
            ratio = CASES[other]["world"]["scale"] / CASES[task]["world"]["scale"]
            jobs.append((task, other, build(reference(x, money=ratio)), "wage_rescaled", 1.0))
    return jobs


def kept(utility, current, target_reference):
    gain = target_reference - current
    return (utility - current) / gain if gain > 1e-12 else None


def analysis(baselines, found, transfers, adjusted, laws):
    """Pure reporting: no searches or simulations, including on resume/report."""
    names = sorted(found)
    current = {r["task"]: r["utility"] for r in baselines}
    lookup = {(r["src"], r["dst"]): r for r in transfers}
    own = {t: lookup[t, t]["utility"] for t in names}
    stronger = {t: max(current[t], found[t]["utility"], own[t]) for t in names}
    for r in [*transfers, *adjusted]:
        stronger[r["dst"]] = max(stronger[r["dst"]], r["utility"])
    spending = {}
    scaled = {}
    for r in adjusted:
        key = r["src"], r["dst"]
        if r["kind"] == "spending":
            spending[key] = max(spending.get(key, -math.inf), r["utility"])
        else:
            scaled[key] = r["utility"]
    pairs = []
    for lo in names:
        if META[lo]["side"] != "low":
            continue
        hi = partner(lo)
        row = dict(low=lo, high=hi, seed=META[lo]["seed"], axis=META[lo]["axis"],
                   arrival=META[lo]["arrival"], speed=META[lo]["speed"],
                   world_cev_percent=cev(current[hi] - current[lo]),
                   own_gain_low_percent=cev(own[lo] - current[lo]),
                   own_gain_high_percent=cev(own[hi] - current[hi]))
        raw, shaped = [], []
        for label, a, b in (("low_on_high", lo, hi), ("high_on_low", hi, lo)):
            row[f"loss_{label}_percent"] = cev(lookup[a, b]["utility"] - own[b])
            row[f"keep_{label}"] = kept(lookup[a, b]["utility"], current[b], own[b])
            shape = cev(spending[a, b] - spending[b, b])
            row[f"adjusted_loss_{label}_percent"] = shape
            row[f"dismissed_{label}"] = 1 - lookup[a, b]["in_office"]
            row[f"rescaled_loss_{label}_percent"] = cev(scaled[a, b] - own[b]) if (a, b) in scaled else None
            raw.append(row[f"loss_{label}_percent"] <= -LOSS)
            shaped.append(shape <= -LOSS)
        key, sign = PREDICTION[row["axis"]]
        row.update(coefficient=key, value_low=found[lo][key], value_high=found[hi][key],
                   as_predicted=int(sign * (found[hi][key] - found[lo][key]) > 0),
                   passed_raw=int(abs(row["world_cev_percent"]) > WORLD and all(raw)),
                   passed_adjusted=int(abs(row["world_cev_percent"]) > WORLD and all(shaped)))
        row["passed_strict"] = int(row["passed_raw"] and row["passed_adjusted"])
        pairs.append(row)
    matrix = []
    for r in transfers:
        a, b = r["src"], r["dst"]
        matrix.append(r | dict(gain_cev_percent=cev(r["utility"] - current[b]),
                               own_reference_keep=kept(r["utility"], current[b], own[b]),
                               stronger_reference_keep=kept(r["utility"], current[b], stronger[b])))
    by_key = {(r["src"], r["dst"]): r for r in matrix}
    coverage = []
    for law in laws:
        src = law["src"]
        row = dict(src=src, kind=law["kind"], origin=law["origin"], total=len(names),
                   out_of_office=sum(1 - lookup[src, t]["in_office"] for t in names),
                   mean_gain_cev_percent=cev(fmean(lookup[src, t]["utility"] - current[t] for t in names)))
        for key in ("own_reference", "stronger_reference"):
            valid = {t: by_key[src, t][key + "_keep"] for t in names
                     if by_key[src, t][key + "_keep"] is not None}
            covered = {t for t, value in valid.items() if value >= COVER}
            row.update({key + "_covered": len(covered), key + "_assessable": len(valid),
                        key + "_other_covered": len(covered - {law["origin"]}),
                        key + "_other_total": len(set(names) - {law["origin"]})})
            for axis in AXES:
                row[key + "_" + axis] = sum(META[t]["axis"] == axis for t in covered)
        coverage.append(row)
    axes = {}
    for axis in AXES:
        rs = [r for r in pairs if r["axis"] == axis]
        axes[axis] = dict(pairs=len(rs), raw_passed=sum(r["passed_raw"] for r in rs),
                          adjusted_passed=sum(r["passed_adjusted"] for r in rs),
                          strict_passed=sum(r["passed_strict"] for r in rs),
                          required=6, passed=sum(r["passed_strict"] for r in rs) >= 6,
                          predictions=sum(r["as_predicted"] for r in rs))
        for direction in ("low_on_high", "high_on_low"):
            axes[axis]["median_adjusted_loss_" + direction + "_percent"] = median(
                r["adjusted_loss_" + direction + "_percent"] for r in rs)
    gate2 = {}
    for key in ("own_reference", "stronger_reference"):
        ranked = sorted(coverage, key=lambda r: (-r[key + "_covered"], r["src"]))
        best = ranked[0]
        unknown = len(names) - best[key + "_assessable"]
        left, selected = {t for t in names if by_key[best["src"], t][key + "_keep"] is not None}, []
        while left:
            src = min((r["src"] for r in coverage), key=lambda a: (
                -sum(by_key[a, t][key + "_keep"] >= COVER for t in left), a))
            got = {t for t in left if by_key[src, t][key + "_keep"] >= COVER}
            if not got:
                break
            selected.append(dict(src=src, newly_covered=len(got)))
            left -= got
        local = max((r for r in coverage if r["kind"] == "local_reference"), key=lambda r: r[key + "_covered"])
        gate2[key] = dict(best_source=best["src"], covered=best[key + "_covered"], total=len(names),
                          unassessable=unknown, majority=best[key + "_covered"] > len(names) / 2,
                          passed=unknown == 0 and best[key + "_covered"] <= len(names) / 2,
                          local_only_best_source=local["src"], local_only_covered=local[key + "_covered"],
                          greedy_cover=selected, uncovered=sorted(left))
    summary = dict(tasks=len(names), pairs=len(pairs), candidates=len(laws),
                   gate1=axes, gate1_passed=all(x["passed"] for x in axes.values()), gate2=gate2,
                   baseline_out_of_office=sum(1 - r["in_office"] for r in baselines),
                   baseline_bad_quarters=sum(r["bad_quarters"] for r in baselines),
                   searched_out_of_office=sum(1 - r["in_office"] for r in found.values()))
    return pairs, matrix, coverage, summary


def read_csv(path):
    with path.open() as f:
        return list(csv.DictReader(f))


def save_csv(path, rows):
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def save_json(path, value):
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    temp.replace(path)


def report(out):
    raw = json.loads((out / "replays.json").read_text())
    found = json.loads((out / "search.json").read_text())
    pairs, matrix, coverage, summary = analysis(**raw, found=found)
    save_csv(out / "pairs.csv", pairs)
    save_csv(out / "transfer.csv", matrix)
    save_csv(out / "coverage.csv", coverage)
    save_csv(out / "spending.csv", raw["adjusted"])
    save_csv(out / "laws.csv", raw["laws"])
    save_csv(out / "baselines.csv", raw["baselines"])
    save_csv(out / "search.csv", [found[k] for k in sorted(found)])
    save_json(out / "summary.json", summary)
    print("48 full-term tasks; each path has four events and provider entry", flush=True)
    for axis, r in summary["gate1"].items():
        print(f"gate one {axis}: raw {r['raw_passed']}/{r['pairs']}, spending-adjusted {r['adjusted_passed']}/{r['pairs']}, strict {r['strict_passed']}/{r['pairs']}, pass={r['passed']}", flush=True)
    for name, r in summary["gate2"].items():
        print(f"gate two {name}: {r['best_source']} covers {r['covered']}/{r['total']} at 80% gain; unknown={r['unassessable']}, pass={r['passed']}", flush=True)
    return summary


def signature():
    paths = [Path(__file__), ROOT / "panel.py", ROOT / "office.py", ROOT.parent / "mechanism_panel/admission.py",
             ROOT / "results_energy_power_outlay_wage/joint_laws.csv", ROOT / "ADMISSION_zh.md"]
    return dict(evals=EVALS, seeds=SEEDS, axes=AXES, horizon=HORIZON,
                thresholds=dict(loss_percent=LOSS, world_percent=WORLD, cover=COVER, pairs_required=6),
                spending_margin=MARGIN, spending_levels=LEVELS,
                source_sha256={str(p.relative_to(ROOT.parent)): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "admission_results")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--resume", action="store_true")
    mode.add_argument("--report", action="store_true")
    args = parser.parse_args()
    if EVALS < len(STARTS):
        parser.error("EVALS must allow every starting law")
    out = args.output
    if args.report:
        report(out)
        return
    settings = json.loads(json.dumps(signature()))
    workers = int(os.environ.get("WORKERS", min(32, os.cpu_count() or 1)))
    if workers < 1:
        parser.error("WORKERS must be positive")
    if args.resume:
        run = json.loads((out / "run.json").read_text())
        if run["settings"] != settings:
            parser.error("source or search settings changed; use a new output directory")
        if run["status"] == "completed":
            parser.error("run already completed; use --report")
        found = json.loads((out / "search.json").read_text()) if (out / "search.json").exists() else {}
        run["resumed_utc"] = datetime.now(timezone.utc).isoformat()
    else:
        if out.exists() and any(out.iterdir()):
            parser.error("output directory is not empty; use --resume or a new directory")
        out.mkdir(parents=True, exist_ok=True)
        (out / "design.md").write_text((ROOT / "ADMISSION_zh.md").read_text())
        found = {}
        run = dict(status="running", started_utc=datetime.now(timezone.utc).isoformat(),
                   base_commit=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
                   python=platform.python_version(), settings=settings)
    run["workers"] = workers
    save_json(out / "run.json", run)
    print(f"48 tasks, 24 pairs, four events, entry, {EVALS} search budget per task, {workers} workers", flush=True)
    try:
        with Pool(workers) as pool:
            baselines = sorted(pool.map(baseline, sorted(CASES)), key=lambda r: r["task"])
            save_csv(out / "baselines.csv", baselines)
            if any(r["bad_quarters"] or not r["in_office"] for r in baselines):
                raise ArithmeticError("current law failed baseline admission; see baselines.csv")
            print("48 current-law paths passed audited baseline checks", flush=True)
            for row in pool.imap_unordered(search, sorted(set(CASES) - set(found))):
                found[row["task"]] = row
                save_json(out / "search.json", found)
                print(f"searched {len(found)}/48: {row['task']}, {row['evaluations']} evaluations", flush=True)
            laws = candidates(found)
            jobs = [(law["src"], t, law["source"], law["kind"], None) for law in laws for t in sorted(CASES)]
            transfers = []
            for row in pool.imap_unordered(cross, jobs, chunksize=4):
                transfers.append(row)
                if len(transfers) % 256 == 0:
                    print(f"audited transfers {len(transfers)}/{len(jobs)}", flush=True)
            adjusted = list(pool.imap_unordered(cross, adjustments(found), chunksize=4))
            print(f"audited spending and wage-rescaling replays {len(adjusted)}", flush=True)
        key = lambda r: (r["src"], r["dst"], r["kind"], r["level"] or 0)
        save_json(out / "replays.json", dict(baselines=baselines, laws=laws,
                                             transfers=sorted(transfers, key=key), adjusted=sorted(adjusted, key=key)))
        report(out)
        run.update(status="completed", exit_code=0, finished_utc=datetime.now(timezone.utc).isoformat(),
                   searches=len(found), evaluations=sum(r["evaluations"] for r in found.values()),
                   transfers=len(transfers), adjustments=len(adjusted))
        run["elapsed_seconds"] = (datetime.fromisoformat(run["finished_utc"])
                                  - datetime.fromisoformat(run["started_utc"])).total_seconds()
    except BaseException as exc:
        run.update(status="failed", error=f"{type(exc).__name__}: {exc}")
        save_json(out / "run.json", run)
        raise
    save_json(out / "run.json", run)


if __name__ == "__main__":
    main()
