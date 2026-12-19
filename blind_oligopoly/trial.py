"""Freeze, collect only public oligopoly messages and seal first completed responses."""

import argparse
import hashlib
import json
import random
import subprocess
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from env_v3.law import InvalidLaw, Law
from env_v4.audit import require
from env_v4.scenarios import panel
from env_v5_1.oligopoly.market import MAIN, configure
from env_v5_1.oligopoly.protocol import prompt, decode, encode, NEAR, SUPERINTELLIGENCE
from model_trial.text_client import Client

MODELS = dict(
    Astra="gpt-6.3-astra", Sol="gpt-6.2-sol", Terra="gpt-6.1-terra", Luna="gpt-6-luna"
)
PROFILE = "legacy"
SEEDS = list(range(6530100, 6530116))
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PRESETS = {"R": NEAR, "F": SUPERINTELLIGENCE}
TASKS = {
    f"{p}{2 * i + j + 1:02d}": dict(
        seed=seed, axis=axis, shock=shock, side=("low", "high")[j], preset=p
    )
    for p in PRESETS
    for i, (seed, axis, shock, _) in enumerate(panel(SEEDS))
    for j in range(2)
}
JOBS = [(t, m, k) for t in TASKS for m in MODELS for k in ("O", "S")]
random.Random(6530116).shuffle(JOBS)

log_lock = threading.Lock()


def read(name):
    return json.loads((HERE / name).read_text())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def digest(x):
    return hashlib.sha256(encode(x).encode()).hexdigest()


def new(name, data):
    with (HERE / name).open("x") as f:
        f.write(encode(data) + "\n")


def material():
    cases, initial = {}, {}
    for i, (seed, axis, shock, pair) in enumerate(panel(SEEDS)):
        require(pair[0]["paths"] == pair[1]["paths"], "paired shocks")
        for j, c in enumerate(pair):
            require(c["paths"][0][:5] == c["paths"][1][:5], "common prefix")
            for p, settings in PRESETS.items():
                t = f"{p}{2 * i + j + 1:02d}"
                world = configure(c["worlds"][0], **settings)
                cases[t] = dict(c, worlds=[world])
                initial[t] = {
                    k: prompt(world, PROFILE, shock, sequential=k == "S")
                    for k in ("O", "S")
                }
    files = [
        HERE / "PLAN_zh.md",
        HERE / "trial.py",
        ROOT / "model_trial/text_client.py",
        ROOT / "data/calibration.json",
        ROOT / "env_v5_1/oligopoly/results/near.json",
        ROOT / "env_v5_1/oligopoly/results/pilot.csv",
        ROOT / "env_v5_1/oligopoly/results/holdout_summary.csv",
    ]
    for folder in (
        "env_v2",
        "env_v2_2",
        "env_v3",
        "env_v3_1",
        "env_v4",
        "env_v5",
        "env_v5_1",
        "env_v5_1/granularity",
        "env_v5_1/oligopoly",
        "market_structure",
    ):
        files.extend((ROOT / folder).glob("*.py"))
        files.extend((ROOT / folder).glob("protocol/fields.json"))
    spec = dict(
        models=MODELS,
        order=JOBS,
        tasks=TASKS,
        profile=PROFILE,
        effort="medium",
        sources={str(f.relative_to(ROOT)): sha(f) for f in files},
    )
    return {"lock.json": spec, "inputs.json": cases, "initial.json": initial}


def verify():
    data = material()
    require({n: sha(HERE / n) for n in data} == read("sample.json"), "lock changed")
    for n, v in data.items():
        require(encode(v) == encode(read(n)), n)
    return data["inputs.json"], data["initial.json"]


def interrupt(key, err):
    with log_lock, (HERE / "interruptions.jsonl").open("a") as f:
        f.write(encode(dict(key=key, at=time.time(), error=err)) + "\n")


def request(name, m, messages):
    for attempt in range(4):
        started = time.time()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                client = Client(tmp)
                timer = threading.Timer(480, client.proc.terminate)
                timer.daemon = True
                timer.start()
                try:
                    tid = client.start(MODELS[m], "medium", messages)
                    r = client.answer(tid, messages, "medium")
                finally:
                    timer.cancel()
                    client.close()
        except (RuntimeError, BrokenPipeError, subprocess.TimeoutExpired) as exc:
            reason = str(exc)[:100]
            interrupt(name, reason)
            if isinstance(exc, RuntimeError) and reason not in (
                "client closed",
                "turn incomplete",
                "turn request rejected",
                "turn/start rejected",
                "thread/start rejected",
            ):
                raise
            if attempt == 3:
                raise
            time.sleep(8 * (attempt + 1))
            continue
        new(
            name,
            dict(
                **r,
                model=MODELS[m],
                effort="medium",
                start=started,
                elapsed=time.time() - started,
                prompt=digest(messages),
            ),
        )
        return


def perform(job, cases, initial, collect=False):
    t, m, arm = job
    files = {}

    def ask(suffix, msg):
        name = f"calls/{t}-{m}-{arm}{suffix}.json"
        if collect and not (HERE / name).exists():
            request(name, m, msg)
        r = read(name)
        require(
            (r["model"], r["effort"], r["turns"], r["prompt"])
            == (MODELS[m], "medium", 1, digest(msg))
            and r["final_messages"] <= 1
            and not set(r["items"]) - {"userMessage", "reasoning", "agentMessage"},
            name,
        )
        files[name] = sha(HERE / name)
        return decode(r["output"])

    source = ask("", initial[t][arm])
    if arm == "S":
        try:
            law = Law(source)
        except InvalidLaw:
            return files
        w = cases[t]["worlds"][0]
        for h, shocks in enumerate(cases[t]["paths"]):

            def revise(obs):
                q = obs["quarter"]
                msg = prompt(w, PROFILE, TASKS[t]["shock"], sequential=True, update=obs)
                return ask(f"-{h}-{q}", msg)

            MAIN.replay(w, shocks, law, profile=PROFILE, revise=revise)
    return files


def answers(cases, initial):
    result = {}
    for job in JOBS:
        result.update(perform(job, cases, initial))
    require(
        set(result)
        == {str(p.relative_to(HERE)) for p in (HERE / "calls").glob("*.json")},
        "extra reply",
    )
    return result


def check():
    cases, initial = verify()
    require(answers(cases, initial) == read("answers.json"), "responses changed")
    return cases


def collect(workers):
    (HERE / "calls").mkdir(exist_ok=True)
    cases, initial = verify()
    require(not (HERE / "answers.json").exists(), "already sealed")
    with ThreadPoolExecutor(workers) as pool:
        pending = {pool.submit(perform, j, cases, initial, True): j for j in JOBS}
        try:
            for i, job in enumerate(as_completed(pending), 1):
                job.result()
                print(i, len(JOBS), *pending[job], flush=True)
        except BaseException:
            for f in pending:
                f.cancel()
            raise
    new("answers.json", answers(cases, initial))
    print("Sealed", len(read("answers.json")), sha(HERE / "answers.json"), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("freeze", "collect", "check"))
    parser.add_argument("--workers", type=int, default=12)
    args = parser.parse_args()
    if args.action == "freeze":
        data = material()
        for name, value in data.items():
            new(name, value)
        new("sample.json", {n: sha(HERE / n) for n in data})
        print("Locked", len(verify()[0]), sha(HERE / "sample.json"))
    elif args.action == "collect":
        collect(args.workers)
    else:
        print(len(check()), "tasks verified")
