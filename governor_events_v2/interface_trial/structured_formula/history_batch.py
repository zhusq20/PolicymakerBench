"""Six-path development run and public-response/cache reports."""

import argparse
from collections import Counter
import csv
import json
from math import expm1
from pathlib import Path
import subprocess
import sys
import time

from ...study import ROOT, digest, exclusive, now, read, sources, write
from ..native import MODELS
from .history_run import DEFAULT, VERSION
from .trial import unwrap

SEEDS = (6550100, 6550101)


def report(out):
    runs, quarters = [], []
    for model, config in MODELS.items():
        for seed in SEEDS:
            path = out / model / str(seed)
            result = read(path / "result.json") if (path / "result.json").exists() else None
            decisions = []
            for p in sorted(path.glob("q*/answer.json")):
                answer = read(p)
                q = int(p.parent.name[1:])
                try:
                    unwrap(answer)
                    format_error = False
                except (ValueError, TypeError, KeyError, RecursionError):
                    format_error = True
                t = answer["tokens"]
                row = dict(model=model, seed=seed, quarter=q, served=answer["served"],
                           input_tokens=t["input"], output_tokens=t["output"], cached_input_tokens=t["cached"],
                           cached_input_fraction=t["cached"] / t["input"] if t["input"] else None,
                           cache_creation_tokens=answer["usage"].get("cache_creation_input_tokens", 0),
                           seconds=answer["elapsed_seconds"], finish=answer["finish"], format_error=format_error)
                decisions.append(row)
                quarters.append(row)
            totals = {k: sum(r[k] for r in decisions) for k in (
                "input_tokens", "output_tokens", "cached_input_tokens", "cache_creation_tokens", "seconds")}
            later = [r for r in decisions if r["quarter"] > 1]
            later_input = sum(r["input_tokens"] for r in later)
            score = result.get("score") if result else None
            record = result.get("record", []) if result else []
            pending = [p.parent.name for p in path.glob("q*/request.json") if not p.with_name("answer.json").exists()]
            runs.append(dict(model=model, seed=seed, complete=result is not None, decisions=len(decisions),
                simulated_quarters=len(record), status=result["status"] if result else "RUNNING_OR_STOPPED",
                score=score, first_dismissed_quarter=next((r["q"] for r in record if not r["in_office"]), None),
                format_errors=sum(r["format_error"] for r in decisions),
                finishes=dict(Counter(r["finish"] for r in decisions)), pending=pending,
                transport_errors=[str(p.relative_to(out)) for p in path.glob("q*/transport_error.json")],
                totals=totals, cached_input_fraction=totals["cached_input_tokens"] / totals["input_tokens"] if totals["input_tokens"] else None,
                later_cached_input_fraction=sum(r["cached_input_tokens"] for r in later) / later_input if later_input else None,
                quarters_with_cache=sum(r["cached_input_tokens"] > 0 for r in decisions),
                verified=(path / "verification.json").exists()))
    groups = []
    for model in MODELS:
        selected = [r for r in runs if r["model"] == model]
        scored = [r for r in selected if r["score"] is not None]
        totals = {k: sum(r["totals"][k] for r in selected) for k in selected[0]["totals"]}
        groups.append(dict(model=model, completed=sum(r["complete"] for r in selected),
            decisions=sum(r["decisions"] for r in selected), scored_paths=len(scored),
            consumption_equivalent_percent=100 * expm1(sum(r["score"]["mean_utility_gain"] for r in scored) / len(scored)) if scored else None,
            totals=totals, cached_input_fraction=totals["cached_input_tokens"] / totals["input_tokens"] if totals["input_tokens"] else None))
    summary = dict(updated=now(), complete=all(r["complete"] for r in runs), runs=runs, models=groups,
                   total_responses=len(quarters), total_tokens=sum(r["input_tokens"] + r["output_tokens"] for r in quarters),
                   cache_definition="Sum of cached input tokens divided by sum of all input tokens; not the average of per-quarter fractions.")
    write(out / "summary.json", summary)
    if quarters:
        with (out / "quarters.csv").open("w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(quarters[0]))
            writer.writeheader()
            writer.writerows(quarters)
    return summary


def collect(out):
    out.mkdir(parents=True, exist_ok=True)
    with exclusive(out / "batch.lock"):
        if (out / "batch.json").exists():
            raise ValueError("Batch already started; inspect saved workers before resuming individually")
        routes = read(ROOT / "governor_events_v2/cli_proxy_routes.json")["routes"]
        write(out / "batch.json", dict(created=now(), version=VERSION, models=MODELS, seeds=SEEDS,
            horizon=40, maximum_responses=240, concurrency_per_model=2, automatic_retries=0,
            source_sha256=sources(), proxy_config_sha256={r["config"]: digest(Path(r["config"])) for r in routes.values()},
            context="Own real public responses from preceding quarters; no thinking or signatures; historical calls encoded as text.",
            stopping="Original initial-invalid/dismissal rules; dismissed paths continue under caretaker through q40.",
            cache="One call per decision; no repeat requests for cache warming; weighted cache reads reported separately from writes."))
        logs = out / "logs"
        logs.mkdir(exist_ok=True)
        workers, completed = {}, {}
        for model in MODELS:
            for seed in SEEDS:
                name = f"{model}-{seed}"
                with (logs / (name + ".log")).open("a") as handle:
                    proc = subprocess.Popen([sys.executable, "-u", "-B", "-m",
                        "governor_events_v2.interface_trial.structured_formula.history_run", "collect",
                        "--model", model, "--seed", str(seed), "--output", str(out)],
                        cwd=ROOT, stdout=handle, stderr=subprocess.STDOUT)
                workers[name] = proc
        write(out / "workers.json", {name: dict(pid=p.pid) for name, p in workers.items()})
        while workers:
            for name, proc in list(workers.items()):
                code = proc.poll()
                if code is not None:
                    completed[name] = dict(exit_code=code, finished=now())
                    del workers[name]
            summary = report(out)
            write(out / "batch_status.json", dict(updated=now(), active={n: p.pid for n, p in workers.items()}, completed=completed))
            print(json.dumps(dict(at=now(), responses=summary["total_responses"],
                progress={f"{r['model']}-{r['seed']}": r["decisions"] for r in summary["runs"]}, active=list(workers))), flush=True)
            if workers:
                time.sleep(15)
        return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("collect", "report"))
    parser.add_argument("--output", type=Path, default=DEFAULT)
    args = parser.parse_args()
    out = args.output.resolve()
    summary = collect(out) if args.action == "collect" else report(out)
    print(json.dumps({k: summary[k] for k in ("complete", "total_responses", "models")}, indent=2))


if __name__ == "__main__":
    main()
