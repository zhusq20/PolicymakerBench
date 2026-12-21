"""Offline development panel and population-size checks. Never executes holdout."""

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import csv
from dataclasses import asdict
import gzip
import json
from pathlib import Path
from time import perf_counter

import numpy as np

from .accounting import serializable
from .config import Config, DEVELOPMENT_SEEDS
from .law import policy
from .office import govern
from .protocol import score
from .release import design, verify_sources
from .scenarios import scenario, resized


POLICIES = {
    "keep": ("维持零额外政策", {}),
    "purchase_10pct": ("机器和协作工具购买税10%", dict(purchase=".10")),
    "dividend_cap": ("股息总税率23.8%", dict(owner=".138*div")),
    "income_support": ("无工作者参考工资25%补助、每周最多225美元", dict(person="min(225,.25*old) if pay == 0 else 0")),
    "job_support": ("工资补贴15%、每周最多46.15美元", dict(employer="min(.15*pay,2400/52)")),
    "training_half": ("真实培训费用补贴50%", dict(employer=".5*course")),
    "public_equity": ("可用财政结余用于购买供应商股权", dict(fund="1")),
    "targeted_mix": ("购买税5%、股息附加税5%、定向收入和培训补贴", dict(purchase=".05", owner=".05*div", person="min(225,.25*old) if pay == 0 else 0", employer=".5*course")),
    "broad_support": ("全体成年人每周100美元补助", dict(person="100")),
}
SCALE_POLICIES = ("keep", "purchase_10pct", "training_half", "targeted_mix")


def evaluate_job(job):
    panel, adults, seed, future, output = job
    config = resized(Config(), adults)
    case = scenario(seed, future, config)
    baseline = govern(case, lambda _: None)
    names = tuple(POLICIES) if panel == "development" else SCALE_POLICIES
    records, traces = [], {}
    for name in names:
        source = policy(**POLICIES[name][1]).source
        run = baseline if name == "keep" else govern(case, lambda _: source)
        evaluation = score(run, baseline, config)
        rows = run["rows"]
        records.append(dict(panel=panel, adults=adults, firms=config.firms, potential_workers=config.workforce,
            seed=seed, future=future, policy=name, **evaluation,
            status=run["status"], elapsed_seconds=run["elapsed_seconds"],
            employment_rate=evaluation["mean_employment"] / config.workforce,
            first_employment=rows[0]["employment"], final_employment=rows[-1]["employment"],
            mean_weekly_real_consumption=float(np.mean([r["mean_weekly_real_consumption"] for r in rows])),
            total_trainees=sum(r["trained"] for r in rows),
            total_public_subscription_dollars=sum(r["public_equity_dollars"] for r in rows),
            max_abs_cash_residual_cents=max(abs(r["audit"]["cash_residual_cents"]) for r in rows),
            audited_quarters=len(rows), audited_resident_quarters=adults * len(rows),
            audited_firm_quarters=config.firms * len(rows)))
        traces[name] = run
    with gzip.open(Path(output) / "trajectories" / f"{panel}_{adults}_{future}_{seed}.json.gz", "wt", encoding="utf-8") as stream:
        json.dump(serializable(dict(config=asdict(config), seed=seed, future=future, runs=traces)), stream, separators=(",", ":"))
    return records


def summarize(records):
    result = []
    groups = sorted(set((r["panel"], r["adults"], r["policy"]) for r in records))
    for panel, adults, policy_name in groups:
        group = [r for r in records if (r["panel"], r["adults"], r["policy"]) == (panel, adults, policy_name)]
        gains = np.array([r["consumption_equivalent_percent"] for r in group])
        seed_means = [np.mean([r["consumption_equivalent_percent"] for r in group if r["seed"] == seed]) for seed in sorted({r["seed"] for r in group})]
        result.append(dict(panel=panel, adults=adults, firms=adults // 20, policy=policy_name,
            label=POLICIES[policy_name][0], tasks=len(group), independent_seeds=len(seed_means),
            mean_consumption_equivalent_percent=float(gains.mean()), min_percent=float(gains.min()), max_percent=float(gains.max()),
            seed_mean_standard_error_percent=float(np.std(seed_means, ddof=1) / np.sqrt(len(seed_means))),
            positive_tasks=int((gains > 1e-10).sum()), negative_tasks=int((gains < -1e-10).sum()),
            dismissed_tasks=sum(not r["in_office"] for r in group), rejected_proposals=sum(r["rejected"] for r in group),
            mean_employment_rate=float(np.mean([r["employment_rate"] for r in group])),
            median_seconds=float(np.median([r["elapsed_seconds"] for r in group])),
            total_trainees=sum(r["total_trainees"] for r in group),
            total_public_subscription_dollars=sum(r["total_public_subscription_dollars"] for r in group)))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    (args.out / "trajectories").mkdir()
    release = design()
    (args.out / "design.json").write_text(json.dumps(release, ensure_ascii=False, indent=2))
    (args.out / "policies.json").write_text(json.dumps({k: dict(label=v[0], law=json.loads(policy(**v[1]).source)) for k, v in POLICIES.items()}, ensure_ascii=False, indent=2))
    jobs = [("development", 10000, seed, future, str(args.out)) for future in ("limited", "moderate", "rapid") for seed in DEVELOPMENT_SEEDS]
    jobs += [("scale", adults, seed, "moderate", str(args.out)) for adults in (2000, 5000, 10000, 20000) for seed in DEVELOPMENT_SEEDS[:4]]
    started, records = perf_counter(), []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(evaluate_job, job) for job in jobs]
        for completed, future in enumerate(as_completed(futures), 1):
            records.extend(future.result())
            print(f"Finished {completed}/{len(jobs)} scenario groups; {len(records)} complete trajectories", flush=True)
    verify_sources(release["source_sha256"])
    records.sort(key=lambda r: (r["panel"], r["adults"], r["future"], r["seed"], r["policy"]))
    with (args.out / "results.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)
    summary = dict(trajectories=len(records), audited_quarters=sum(r["audited_quarters"] for r in records),
        audited_resident_quarters=sum(r["audited_resident_quarters"] for r in records),
        audited_firm_quarters=sum(r["audited_firm_quarters"] for r in records),
        max_abs_cash_residual_cents=max(r["max_abs_cash_residual_cents"] for r in records),
        elapsed_wall_seconds=perf_counter() - started, workers=args.workers,
        model_calls=0, holdout_tasks_executed=0,
        qualification="Development controls, not LLM results or evidence that scale invariance or US macro realism has been established. Runtime includes audits, under concurrent local load. Standard errors cluster the three futures within each seed.",
        groups=summarize(records))
    (args.out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2))
    print(json.dumps({k: v for k, v in summary.items() if k != "groups"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
