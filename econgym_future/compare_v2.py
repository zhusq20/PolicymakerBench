"""Frozen fixed-policy comparison, development-only selection, held-out seeds."""
import argparse
import contextlib
import copy
from dataclasses import asdict, replace
import hashlib
import importlib.metadata
import itertools
import json
from pathlib import Path
import subprocess
import sys
import time

import numpy as np

HERE = Path(__file__).resolve().parent
UPSTREAM = HERE.parents[1] / "EconGym-upstream"
sys.path.insert(0, str(UPSTREAM))
from verify import config, UPSTREAM_COMMIT
from settled import Policy, Scenario, Parameters, SettledEconomicSociety


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def feedback(observation, manifest):
    settings = manifest["feedback_policy"]
    active = observation["unfilled_desired_hours_share"] > settings["unfilled_hours_trigger"]
    return Policy(**settings["displacement" if active else "normal"])


def run(base, state, scenario, policy_id, policy, manifest, seed, floor_override=None):
    env = copy.deepcopy(base)
    if floor_override is not None:
        env.parameters = replace(env.parameters, wage_floor_ratio=floor_override)
    horizon = manifest["evaluation_periods"]
    env.start_future(scenario, horizon)
    np.random.set_state(state)
    for _ in range(horizon):
        action = feedback(env.observe(), manifest) if policy is None else policy
        env.step(action)
    first = copy.deepcopy(env.history)
    terminal = {"household_assets": float(env.assets.sum()), "debt": env.debt,
                "productive_assets": env.capital + env.ai_capital + sum(v for _, v in env.pipeline)}
    # Every treatment gets the same post-experiment policy and the realized
    # frontier stops changing. A finite common continuation checks endpoint bias.
    env.done = False
    env.episode_length = horizon + 20
    env.scenario = replace(scenario, onset=0, ramp=1)
    for _ in range(20):
        env.step(Policy(.30, .25, .40))
    all_rows = env.history
    def score(rows):
        weights = manifest["discount_factor"] ** np.arange(len(rows))
        return float(np.average([r["mean_utility"] for r in rows], weights=weights))
    return {
        "seed": seed, "scenario": scenario.name, "policy_id": policy_id,
        "score": score(first), "score_with_common_continuation": score(all_rows),
        "terminal": terminal, "rows": all_rows,
        "mean_consumption": float(np.mean([r["consumption_per_household"] for r in first])),
        "mean_unfilled_hours": float(np.mean([r["unfilled_desired_hours_share"] for r in first])),
        "training_starts": sum(r["training_starts"] for r in first),
        "total_ai_investment": sum(r["ai_investment"] for r in first),
    }


def mean_score(runs, policy_id, scenario=None, metric="score"):
    return float(np.mean([r[metric] for r in runs if r["policy_id"] == policy_id
                          and (scenario is None or r["scenario"] == scenario)]))


def paired_interval(values):
    values = np.asarray(values, dtype=float)
    rng = np.random.default_rng(20261220)
    means = values[rng.integers(0, len(values), size=(10000, len(values)))].mean(axis=1)
    return {"mean": float(values.mean()), "lower_95": float(np.quantile(means, .025)),
            "upper_95": float(np.quantile(means, .975)), "positive_seeds": int(np.sum(values > 1e-10)),
            "seeds": len(values), "paired_differences": values.tolist()}


def summarize(test, selected, manifest, policy_ids):
    summary = {"selected": selected, "scenarios": {}, "all_fixed_policy_means": {}}
    global_id = selected["global_fixed"]
    for scene in manifest["scenarios"]:
        name = scene["name"]
        local_id = selected["by_scenario"][name]
        data = {(r["policy_id"], r["seed"]): r for r in test if r["scenario"] == name}
        summary["scenarios"][name] = {}
        for metric in ["score", "score_with_common_continuation"]:
            summary["scenarios"][name][metric] = {
                "global_fixed_mean": mean_score(test, global_id, name, metric),
                "scenario_selected_mean": mean_score(test, local_id, name, metric),
                "feedback_mean": mean_score(test, "feedback", name, metric),
                "scenario_vs_global": paired_interval([
                    data[local_id, seed][metric] - data[global_id, seed][metric]
                    for seed in manifest["test_seeds"]]),
                "feedback_vs_global": paired_interval([
                    data["feedback", seed][metric] - data[global_id, seed][metric]
                    for seed in manifest["test_seeds"]]),
            }
        summary["all_fixed_policy_means"][name] = {
            key: mean_score(test, key, name) for key in policy_ids}
    for comparator in ["by_scenario", "feedback"]:
        values = []
        for seed in manifest["test_seeds"]:
            deltas = []
            for scene in manifest["scenarios"]:
                name = scene["name"]
                lookup = {r["policy_id"]: r for r in test if r["seed"] == seed and r["scenario"] == name}
                chosen = selected["by_scenario"][name] if comparator == "by_scenario" else "feedback"
                deltas.append(lookup[chosen]["score"] - lookup[global_id]["score"])
            values.append(np.mean(deltas))
        summary[comparator + "_vs_global_pooled"] = paired_interval(values)
    rows = [row for run in test for row in run["rows"]]
    summary["accounting"] = {
        "steps": len(rows), "max_relative_error": max(r["max_relative_accounting_error"] for r in rows),
        "max_absolute_errors": {key: max(abs(r["accounting_errors"][key]) for r in rows)
                                for key in rows[0]["accounting_errors"]},
        "max_rationing_share": max(r["goods_rationing_share"] for r in rows),
        "runs_with_training": sum(r["training_starts"] > 0 for r in test),
        "runs_with_ai_investment": int(sum(r["total_ai_investment"] > 1e-6 for r in test)),
    }
    return summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=HERE / "results_v2")
    parser.add_argument("--summarize-only", action="store_true")
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if args.summarize_only:
        manifest = json.loads((out / "manifest.json").read_text())
        selected = json.loads((out / "selection.json").read_text())
        test = json.loads((out / "test.json").read_text())
        sensitivity = json.loads((out / "no_wage_floor.json").read_text())
        summary = summarize(test, selected, manifest, list(manifest["policies"]))
        summary["no_wage_floor_selected_policy_difference"] = {}
        for scene in manifest["scenarios"]:
            name = scene["name"]
            lookup = {(r["policy_id"], r["seed"]): r for r in sensitivity if r["scenario"] == name}
            summary["no_wage_floor_selected_policy_difference"][name] = paired_interval([
                lookup[selected["by_scenario"][name], seed]["score"]
                - lookup[selected["global_fixed"], seed]["score"] for seed in manifest["test_seeds"]])
        summary["postprocessing"] = {
            "note": "Recovered from all completed raw trajectories after fixing numpy integer JSON serialization. No simulation, policy selection, or score formula changed.",
            "source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        }
        save(out / "summary.json", summary)
        print(json.dumps({"output": str(out / "summary.json"), "accounting": summary["accounting"]}), flush=True)
        return
    if (out / "manifest.json").exists():
        raise RuntimeError("Output already exists; use another --out to preserve the frozen run")
    manifest = json.loads((HERE / "experiment_v2.json").read_text())
    commit = subprocess.check_output(["git", "-C", str(UPSTREAM), "rev-parse", "HEAD"], text=True).strip()
    if commit != UPSTREAM_COMMIT:
        raise RuntimeError("Unexpected upstream commit")
    subprocess.run(["git", "-C", str(UPSTREAM), "diff", "--exit-code", "HEAD", "--",
                    "entities", "env", "cfg", "utils/config.py", "agents/data", "agents/saez.py"], check=True)
    policies = {}
    for tax, cap, training in itertools.product(manifest["tax_rates"], manifest["ai_investment_caps"],
                                                manifest["training_budget_shares"]):
        key = f"T{round(100*tax):02d}-A{round(100*cap):02d}-R{round(100*training):02d}"
        policies[key] = Policy(tax, cap, training)
    manifest.update({"upstream_commit": commit, "parameters": asdict(Parameters()),
                     "policies": {k: asdict(v) for k, v in policies.items()},
                     "source_sha256": {name: hashlib.sha256((HERE / name).read_bytes()).hexdigest()
                                       for name in ["settled.py", "compare_v2.py", "experiment_v2.json", "verify.py"]},
                     "packages": {name: importlib.metadata.version(name)
                                  for name in ["numpy", "scipy", "pandas", "gymnasium", "omegaconf"]},
                     "python": sys.version,
                     "floor_sensitivity": "rerun development-selected global/scenario policies on the same test seeds with wage_floor_ratio=0"})
    save(out / "manifest.json", manifest)  # before any policy comparisons
    scenarios = [Scenario(**x) for x in manifest["scenarios"]]
    bases = {}
    started = time.monotonic()
    with contextlib.chdir(UPSTREAM):
        for seed in manifest["development_seeds"] + manifest["test_seeds"]:
            np.random.seed(seed)
            base = SettledEconomicSociety(config(manifest["households"], 10000))
            for _ in range(manifest["warmup_periods"]):
                base.step(Policy())
            bases[seed] = (base, np.random.get_state())
        for split, seeds in [("development", manifest["development_seeds"]), ("test", manifest["test_seeds"])]:
            runs = []
            for seed in seeds:
                base, state = bases[seed]
                for scenario in scenarios:
                    for key, policy in list(policies.items()) + [("feedback", None)]:
                        runs.append(run(base, state, scenario, key, policy, manifest, seed))
                print(json.dumps({"split": split, "completed_seed": seed, "runs": len(runs),
                                  "elapsed_seconds": round(time.monotonic() - started, 1)}), flush=True)
            save(out / (split + ".json"), runs)
            if split == "development":
                selected = {
                    "global_fixed": max(policies, key=lambda key: mean_score(runs, key)),
                    "by_scenario": {s.name: max(policies, key=lambda key: mean_score(runs, key, s.name)) for s in scenarios},
                    "development_global_means": {key: mean_score(runs, key) for key in policies},
                    "selection_uses_test_seeds": False,
                }
                save(out / "selection.json", selected)  # fixed before test outcomes
                print(json.dumps({"selected": selected}), flush=True)
            else:
                test = runs
        summary = summarize(test, selected, manifest, list(policies))
        sensitivity = []
        for seed in manifest["test_seeds"]:
            base, state = bases[seed]
            for scenario in scenarios:
                for key in dict.fromkeys([selected["global_fixed"], selected["by_scenario"][scenario.name]]):
                    sensitivity.append(run(base, state, scenario, key, policies[key], manifest, seed, floor_override=0.0))
            print(json.dumps({"sensitivity": "no_wage_floor", "completed_seed": seed}), flush=True)
        save(out / "no_wage_floor.json", sensitivity)
        summary["no_wage_floor_selected_policy_difference"] = {}
        for scenario in scenarios:
            lookup = {(r["policy_id"], r["seed"]): r for r in sensitivity if r["scenario"] == scenario.name}
            summary["no_wage_floor_selected_policy_difference"][scenario.name] = paired_interval([
                lookup[selected["by_scenario"][scenario.name], seed]["score"]
                - lookup[selected["global_fixed"], seed]["score"] for seed in manifest["test_seeds"]])
        summary["elapsed_seconds"] = time.monotonic() - started
        save(out / "summary.json", summary)
        print(json.dumps({"output": str(out), "summary": summary}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
