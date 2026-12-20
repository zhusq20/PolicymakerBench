"""Predeclared development controls. No model calls and no holdout evaluation."""

import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
import hashlib
import json
from math import expm1
from pathlib import Path
from statistics import fmean

from env_v6.law import Law as OldLaw, policy as old_policy
from . import VERSION
from .calibration import DEVELOPMENT_SEEDS, manifest
from .law import policy
from .office import _govern, govern
from .protocol import score
from .scenarios import tasks

ROOT = Path(__file__).resolve().parents[1]
CONTROLS = {
    "standing": None,
    "purchase_10_percent": policy(purchase=".10").source,
    "dividend_total_23_8_percent": policy(owner=".138*div").source,
    "nonworking_worker_support": policy(person="min(450,.5*old) if pay == 0 else 0").source,
    "employment_support": policy(employer="min(.15*pay,2400/52) if course == 0 else 0").source,
    "training_support": policy(employer=".5*course").source,
    "public_equity": policy(fund="1").source,
    "combined_support": policy(owner=".10*div", person="min(225,.25*old) if pay == 0 else 0",
                               employer=".5*course if course > 0 else min(.10*pay,40)").source,
    "additional_wage_tax": policy(person="-max(0,.20*(pay-1204))").source,
    "uniform_40_transfer": policy(person="40").source,
}


def fingerprints():
    """Source and old experiment checksums, not a cryptographic security analysis."""
    files = []
    for directory in ("env_v2", "env_v2_2", "env_v3", "env_v3_1", "env_v4", "env_v5",
                      "env_v5_1", "env_v6", "env_v7", "env_v8", "long_horizon",
                      "policy_interface", "governor_events", "governor_events_v2", "governor_us_v1"):
        files.extend(p for p in (ROOT / directory).rglob("*")
                     if p.suffix in (".py", ".md", ".json") and "__pycache__" not in p.parts
                     and "development_results" not in p.parts)
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(set(files))}


def metrics(run):
    rows = run["rows"]
    return dict(mean_employment=fmean(r["employment"] for r in rows),
                mean_machine_jobs=fmean(r["machines"] for r in rows),
                net_output_dollars=sum(r["net_output"] for r in rows) / 100,
                consumption_dollars=sum(r["consumption"] for r in rows) / 100,
                investment_dollars=sum(r["invest"] for r in rows) / 100,
                government_transfer_spending_dollars=sum(r["budget"]["spend"] for r in rows) / 100,
                public_equity_dollars=sum(r["budget"]["subscription"] for r in rows) / 100,
                training_grants_dollars=sum(r["tuition_grants"] for r in rows) / 100,
                employer_support_dollars=sum(r["groups"]["firms"]["subsidy"] for r in rows) / 100,
                refunds_dollars=sum(r["budget"]["rebate"] for r in rows) / 100,
                max_debt_ratio=max(r["published"]["debt"] for r in rows),
                provider_exit_count=sum(a["closing"]["closed"] for a in rows[-1]["ai"]["providers"]),
                no_provider_quarters=sum(all(a["closing"]["closed"] for a in r["ai"]["providers"]) for r in rows),
                ledger_audited=run["ledger_audited"])


def check_limits(run):
    """Independent checks of actual settled household amounts (one-cent rounding tolerance)."""
    for r in run["rows"]:
        for p in r["households"]:
            assert p["wage_tax"] + max(0, -p["transfer"]) <= .37 * p["wages"] + 1
            assert 0 <= p["dividend_tax"] <= .238 * p["dividend"] + 1
            assert p["employer_aid"] >= 0
            assert p["employer_aid"] <= 13 * 100 * 2400 / 52 + 1
            assert p["transfer"] <= 450 * 13 * 100 + 1
        assert 0 <= r["budget"]["subscription"] <= min(r["budget"]["surplus"], r["ai"]["gap"])


def evaluate(item):
    name, case = item
    baseline = govern(case, lambda _: None)
    if baseline["status"] != "FEASIBLE" or not baseline["ledger_audited"]:
        raise AssertionError(f"Baseline not viable: {name}")
    baseline_metrics = metrics(baseline)
    result = []
    for control, source in CONTROLS.items():
        run = baseline if source is None else govern(case, lambda _, source=source: source)
        check_limits(run)
        values = metrics(run)
        result.append(dict(task=name, seed=case["seed"], future=case["future"],
                           axis=case["axis"], side=case["side"], control=control,
                           **score(run, baseline), **values,
                           employment_change=values["mean_employment"] - baseline_metrics["mean_employment"],
                           output_change_percent=100 * (values["net_output_dollars"] / baseline_metrics["net_output_dollars"] - 1),
                           consumption_change_percent=100 * (values["consumption_dollars"] / baseline_metrics["consumption_dollars"] - 1)))
    # Same future and payout response, but former standing law (30% total dividend
    # tax) is deliberately evaluated OUTSIDE the new legal policy set.
    source = old_policy().source
    previous = _govern(case, lambda _: source, law_type=OldLaw, caretaker=source)
    result.append(dict(task=name, seed=case["seed"], future=case["future"], axis=case["axis"],
                       side=case["side"], control="old_initial_law_diagnostic_only",
                       **score(previous, baseline), **metrics(previous)))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path(__file__).with_name("development_results"))
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    before = fingerprints()
    design = dict(version=VERSION, calibration=manifest(), controls=CONTROLS,
                  old_initial_diagnostic="Same new economy; original 30% total dividend tax, outside new limits",
                  source_and_old_experiment_sha256=before,
                  selection_rule="No selecting individual tasks/seeds by policy gain. No model performance used. Holdout untouched.",
                  status="development; not a claim that all channels pass admission")
    (args.out / "design.json").write_text(json.dumps(design, indent=2))
    cases = list(tasks(DEVELOPMENT_SEEDS))
    rows = []
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        for i, batch in enumerate(executor.map(evaluate, cases), 1):
            rows.extend(batch)
            if i % 12 == 0:
                print(f"Completed {i}/{len(cases)} development cases", flush=True)
    fields = list(dict.fromkeys(k for row in rows for k in row))
    with (args.out / "policies.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    summaries = {}
    for key in (*CONTROLS, "old_initial_law_diagnostic_only"):
        group = [r for r in rows if r["control"] == key]
        summaries[key] = dict(tasks=len(group),
            cev_percent=100 * expm1(fmean(r["mean_utility_gain"] for r in group)),
            min_task_cev=min(r["consumption_equivalent_percent"] for r in group),
            max_task_cev=max(r["consumption_equivalent_percent"] for r in group),
            dismissed=sum(not r["in_office"] for r in group),
            rejected=sum(r["rejected"] for r in group),
            mean_employment=fmean(r["mean_employment"] for r in group),
            mean_training_grants=sum(r["training_grants_dollars"] for r in group) / len(group),
            mean_public_equity=sum(r["public_equity_dollars"] for r in group) / len(group),
            mean_no_provider_quarters=fmean(r["no_provider_quarters"] for r in group),
            outcome_changed_tasks=sum(abs(r["mean_utility_gain"]) > 1e-10 for r in group))
    # Lock one strong fixed reference on DEVELOPMENT seeds, pooled over all futures;
    # never pick the best policy separately for a held-out task.
    allowed = [k for k in CONTROLS if k != "uniform_40_transfer"]
    selected = max(allowed, key=lambda k: summaries[k]["cev_percent"])
    after = fingerprints()
    preserved = all(after.get(k) == v for k, v in before.items())
    if not preserved:
        raise AssertionError("Source or old experiment changed during validation")
    summary = dict(version=VERSION, cases=len(cases), external_seed_groups=len(DEVELOPMENT_SEEDS),
                   trajectories=len(rows), all_ledgers_audited=all(r["ledger_audited"] for r in rows),
                   original_files_and_source_unchanged=preserved, holdout_run=False,
                   controls=summaries, selected_fixed_reference=dict(name=selected, law=CONTROLS[selected]),
                   warning="Development controls only. Related regions/futures share seeds; do not count them as independent samples. No LLM score yet.")
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2), flush=True)


if __name__ == "__main__":
    main()
