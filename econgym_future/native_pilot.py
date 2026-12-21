"""Small matched real-provider pilot from inherited EconGym initial settings."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict
import hashlib
import importlib.metadata
import json
import subprocess
import sys
import threading
import time

from native_common import HERE, ROOT, UPSTREAM, build, NativePolicy
from governor_events_v2.study_client import MODELS
from governor_us_10k.comparison.run import Journal, write, read, now, digest
from verify import UPSTREAM_COMMIT

TASK = HERE / "NATIVE_TASK_en.md"
OUT = HERE / "native_pilot_results"
CONTROLS = {
    "keep_original": NativePolicy(),
    "fixed_no_new_ai": NativePolicy(1., 0., 0.),
    "fixed_transition": NativePolicy(1.2, .25, .25),
}


def parse_policy(text):
    plain = True
    stripped = text.strip()
    if stripped.startswith("```") and stripped.endswith("```"):
        lines = stripped.splitlines()
        if lines[0].strip() not in ("```", "```json"):
            raise ValueError("Unsupported code fence")
        stripped, plain = "\n".join(lines[1:-1]), False
    def no_duplicates(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate policy key")
            result[key] = value
        return result
    value = json.loads(stripped, object_pairs_hook=no_duplicates)
    if not isinstance(value, dict) or set(value) != set(asdict(NativePolicy())):
        raise ValueError("Return exactly the three policy fields")
    return NativePolicy(**value), plain


def opening_digest(env):
    parts = [env.households.at, env.households.age, env.households.e,
             env.market.Kt, env.market.Zt]
    return hashlib.sha256(b"".join(x.tobytes() for x in parts)
                          + repr((env.debt, env.main_gov.GDP)).encode()).hexdigest()


def verify_sources(design):
    for rel, expected in design["source_sha256"].items():
        if digest(ROOT / rel) != expected:
            raise RuntimeError(f"Frozen source changed: {rel}")
    for rel, expected in design["upstream_file_sha256"].items():
        if digest(UPSTREAM / rel) != expected:
            raise RuntimeError(f"Upstream changed: {rel}")


def experiment(case, controller, responder=None):
    env = build(case["seed"], case["scenario"], horizon=18)
    signature = opening_digest(env)
    opening = env.observe()
    messages = [dict(role="system", content="You are the government decision-maker in the supplied simulated economy. Follow its stated objective and return only the requested policy JSON. Do not provide private deliberation."),
                dict(role="user", content=TASK.read_text() + "\n\nINITIAL_OBSERVATION\n" + json.dumps(opening)
                     + "\nDecide now for periods 1-3.")]
    active = NativePolicy()
    decisions = []
    for decision in range(6):
        if controller in CONTROLS:
            active = CONTROLS[controller]
            raw, valid, plain, error = None, True, True, None
        else:
            raw = responder(messages)
            try:
                active, plain = parse_policy(raw)
                valid, error = True, None
            except (ValueError, TypeError, OverflowError) as exc:
                valid, plain, error = False, False, str(exc)
        decisions.append(dict(decision=decision+1, first_period=3*decision+1,
                              valid=valid, plain_json=plain, error=error, active_policy=asdict(active),
                              public_answer=raw))
        block = []
        for _ in range(3):
            env.step(active)
            block.append(env.observe())
        if decision < 5 and controller not in CONTROLS:
            messages.extend([dict(role="assistant", content=raw),
                             dict(role="user", content=json.dumps({
                                 "previous_submission_accepted": valid, "validation_error": error,
                                 "executed_policy": asdict(active), "realized_observations": block,
                                 "next_decision_for_periods": [3*decision+4, 3*decision+6]}, ensure_ascii=False))])
    rows = list(env.history)
    env.done = False
    env.episode_length = 24
    for _ in range(6):
        env.step(NativePolicy())
    return dict(controller=controller, case_id=case["id"], opening_digest=signature,
                initial_observation=opening, decisions=decisions, rows=rows,
                continuation_rows=env.history[18:],
                score=sum(r["government_reward"] for r in rows)/len(rows),
                mean_utility=sum(r["mean_household_utility"] for r in rows)/len(rows),
                mean_consumption=sum(r["consumption_per_household"] for r in rows)/len(rows),
                mean_gdp=sum(r["gdp_per_household"] for r in rows)/len(rows),
                mean_unfilled_hours=sum(r["unfilled_desired_hours_share"] for r in rows)/len(rows),
                final_debt_to_gdp=rows[-1]["debt_to_gdp"],
                continuation_score=sum(r["government_reward"] for r in env.history)/24,
                invalid_decisions=sum(not r["valid"] for r in decisions))


def prepare(out):
    if out.exists():
        raise RuntimeError("Output already exists; do not replace the frozen experiment")
    commit = subprocess.check_output(["git", "-C", str(UPSTREAM), "rev-parse", "HEAD"], text=True).strip()
    if commit != UPSTREAM_COMMIT:
        raise RuntimeError("Unexpected upstream version")
    subprocess.run(["git", "-C", str(UPSTREAM), "diff", "--exit-code", "HEAD", "--",
                    "entities", "env", "cfg", "agents", "utils/config.py"], check=True)
    source_files = [HERE/x for x in ["native_start.py", "native_common.py", "native_pilot.py", "settled.py", "NATIVE_TASK_en.md", "verify.py"]]
    source_files += [ROOT/x for x in ["governor_events_v2/study_client.py", "governor_events_v2/study_layout.py",
                                    "governor_events_v2/cli_proxy_client.py", "governor_us_10k/comparison/run.py"]]
    upstream_files = ["cfg/technology.yaml", "cfg/base_config.yaml", "entities/households.py", "entities/government.py",
                      "entities/market.py", "entities/bank.py", "env/env_core.py", "env/set_observation.py",
                      "utils/config.py", "agents/behavior_cloning/bc_agent.py", "agents/rl/models.py",
                      "agents/behavior_cloning/trained_models/OLG_bc_net.pt", "agents/data/advanced_scfp2022_1110.csv"]
    scenarios = read(HERE / "experiment_v2.json")["scenarios"]
    cases = [dict(id=f"seed{seed}_{s['name']}", seed=seed, scenario=s) for seed in [211, 212] for s in scenarios]
    design = dict(created=now(), upstream_commit=commit, models=MODELS, cases=cases,
                  max_paid_calls=108, model_trajectories=18, periods=18, decisions_per_model_case=6,
                  continuation_periods=6, common_initial_policy=asdict(NativePolicy()),
                  controls={k:asdict(v) for k,v in CONTROLS.items()},
                  objective="original EconGym technology task GDP reward; household welfare is secondary",
                  shared_conditions=dict(households_at_start=1000, household_controller="upstream pretrained OLG bc",
                      warmup_periods=0, native_effort="medium", max_output_tokens=4096, tools=False,
                      sampling="provider defaults; not equal compute or sampling distributions",
                      paired_seeds=True, repetitions_per_model_case=1,
                      format="same JSON; enclosing fence accepted for all, no semantic repair",
                      malformed="retain last valid policy and count the rejection",
                      transport="stop the case on unresolved transport error; do not score it as a decision failure"),
                  source_sha256={str(p.relative_to(ROOT)):digest(p) for p in source_files},
                  upstream_file_sha256={p:digest(UPSTREAM/p) for p in upstream_files},
                  packages={k:importlib.metadata.version(k) for k in ["numpy","pandas","scipy","torch","mpmath","gymnasium","omegaconf"]},
                  differences_from_upstream=[
                      "audited pooled-capital settlement and explicit depreciation losses",
                      "original gross rental income replaces unsupported bank interest creation",
                      "pension flows have a fiscal counterpart; retirement precedes production",
                      "inheritance uses actual deceased indices and conserves assets",
                      "newborn ability arrays are initialized consistently",
                      "two-task AI production, paid construction, hiring floor and paid retraining",
                      "cash constraint blocks unsecured household borrowing",
                      "18-period pilot instead of the 300-period training task; no new training"],
                  limitations=["two population seeds and one model sample per case; exploratory, not a leaderboard",
                               "BC household policy takes wealth/education/age, not tax/wages directly",
                               "synthetic future parameters and wage floor remain uncalibrated",
                               "short horizon and original GDP reward can differ from welfare objectives"])
    write(out / "design.json", design)
    for case in cases:
        for controller in CONTROLS:
            result = experiment(case, controller)
            write(out / "controls" / case["id"] / (controller+".json"), result)
        print(json.dumps(dict(prepared_case=case["id"])), flush=True)
    write(out / "status.json", dict(status="prepared", max_paid_calls=108, at=now()))
    return design


def run_one(out, controller, case_id):
    design = read(out / "design.json")
    verify_sources(design)
    case = next(c for c in design["cases"] if c["id"] == case_id)
    folder = out / "runs" / controller / case_id
    if (folder / "verification.json").exists():
        return
    journal = Journal(folder, controller)
    result = experiment(case, controller, journal)
    write(folder / "result.json", result)
    replay = experiment(case, controller, Journal(folder, controller, replay=True))
    if result != replay:
        raise AssertionError("Saved public-answer replay differs")
    control = read(out / "controls" / case_id / "keep_original.json")
    if result["opening_digest"] != control["opening_digest"]:
        raise AssertionError("Model and fixed control do not share initial state")
    verify_sources(design)
    write(folder / "verification.json", dict(exact_replay=True, same_opening_as_control=True,
        accounting_steps=24, requests=6, invalid_decisions=result["invalid_decisions"],
        result_sha256=digest(folder / "result.json"), finished=now()))


def run_all(out):
    design = read(out / "design.json")
    verify_sources(design)
    limits = {m:threading.Semaphore(2) for m in MODELS}
    def worker(model, case):
        folder = out / "runs" / model / case["id"]
        folder.mkdir(parents=True, exist_ok=True)
        with limits[model], (folder / "worker.log").open("a") as log:
            result = subprocess.run([sys.executable, "-B", "-u", str(__file__), "--out", str(out),
                                     "--model", model, "--case", case["id"]], cwd=ROOT,
                                    stdout=log, stderr=log)
        if result.returncode:
            raise RuntimeError(f"Worker exited {result.returncode}; see {folder / 'worker.log'}")
        return dict(model=model, case=case["id"])
    completed, errors = [], []
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = {pool.submit(worker, m, case):(m,case["id"]) for case in design["cases"] for m in MODELS}
        for future in as_completed(futures):
            model, case_id = futures[future]
            try:
                completed.append(future.result())
            except Exception as exc:
                errors.append(dict(model=model, case=case_id, error=str(exc)))
            status = dict(status="running", completed=len(completed), expected=18, errors=errors, at=now())
            write(out / "status.json", status)
            print(json.dumps(status), flush=True)
    write(out / "status.json", dict(status="complete" if not errors else "incomplete",
                                     completed=len(completed), expected=18, errors=errors, at=now()))
    if errors:
        raise RuntimeError("Some trajectories need transport review")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=type(OUT), default=OUT)
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--model", choices=list(MODELS))
    parser.add_argument("--case")
    args = parser.parse_args()
    if args.prepare:
        prepare(args.out)
    elif args.model:
        run_one(args.out, args.model, args.case)
    else:
        run_all(args.out)
