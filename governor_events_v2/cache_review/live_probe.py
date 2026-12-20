"""Bounded real cache transport experiment; never resumes economic simulation."""

import argparse
from contextlib import nullcontext
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from unittest.mock import patch

from .. import clients
from . import client as cached
from .transport import proxy_headers

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PILOT = HERE.parent / "pilot_results"
OUT = HERE / "live_results"
SEEDS = (6550100, 6550101)
QUARTERS = (18, 19, 20)


def read(p):
    return json.loads(p.read_text())


def write(p, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n")
    tmp.replace(p)


def fingerprint(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat()


def jobs():
    return [dict(seed=seed, arm=arm, quarter=q)
            for i, seed in enumerate(SEEDS)
            for arm in (("original", "optimized") if i == 0 else ("optimized", "original"))
            for q in QUARTERS]


def freeze():
    if OUT.exists() and any(OUT.iterdir()):
        raise ValueError("Refusing to replace a live cache test")
    pilot = read(PILOT / "lock.json")
    configs = {name: pilot["models"][name] for name in ("claude", "gemini")}
    configs["claude"] = configs["claude"] | dict(model="claude-sonnet-5-5")
    paths = [PILOT / model / str(seed) / f"q{q:02d}/request.json"
             for model in configs for seed in SEEDS for q in QUARTERS]
    for p in paths:
        if not p.exists() or not (p.parent / "answer.json").exists():
            raise ValueError("Only completed saved development prompts may be used")
    source_files = [Path(clients.__file__), Path(cached.__file__), HERE / "transport.py", Path(__file__)]
    lock = dict(created=now(), kind="cache_transport_only", max_requests=24,
                per_request_timeout_seconds=180, automatic_retries=0,
                model_configs=configs, jobs_per_model=jobs(),
                input_sha256={str(p.relative_to(ROOT)): fingerprint(p) for p in paths},
                source_sha256={str(p.relative_to(ROOT)): fingerprint(p) for p in source_files},
                original_experiment_paused_sha256=fingerprint(PILOT / "paused.json"),
                claude_contrast="Explicit 1h versus 5m cache TTL; same CLI, model, effort and prompt. Fresh process each request. Matched arms use the same empty working directory for each seed/quarter so the CLI-visible path is identical; different quarters retain different directories.",
                gemini_contrast="Identical JSON body; optimized arm adds only stable X-Session-Id routing header.",
                ordering="Each arm runs quarters 18,19,20 consecutively. Seed 6550100 original first; seed 6550101 optimized first.",
                outcome="Cache read/write tokens, input tariff, total reported list cost and latency. No policy scoring or advancement of economic state.",
                caveats=["Same prompts repeat across arms; cache carryover is not eliminated by counterbalancing.",
                         "Two seed blocks cannot establish a reliable service-wide routing effect.",
                         "Claude input cost is separated from stochastic output length; reported list price is not a subscription invoice.",
                         "No reliable billed amount is exposed for Gemini through this proxy; report cache reads and input processing, not invented dollars."],
                stop="Stop a provider on first failed or unanswered recorded request; no automatic resampling. End after at most 24 requests.")
    write(OUT / "lock.json", lock)
    return lock


def check():
    lock = read(OUT / "lock.json")
    for key in ("input_sha256", "source_sha256"):
        for name, value in lock[key].items():
            if fingerprint(ROOT / name) != value:
                raise ValueError("Changed frozen cache-test input or source: " + name)
    if fingerprint(PILOT / "paused.json") != lock["original_experiment_paused_sha256"]:
        raise ValueError("Original experiment pause state changed")
    return lock


def worker(payload):
    config, messages, arm = payload["config"], payload["messages"], payload["arm"]
    directory = Path(payload["cwd"])
    directory.mkdir(parents=True, exist_ok=True)
    # This affects only local process launch. Both arms retain fresh conversations.
    with patch.object(clients.tempfile, "TemporaryDirectory", return_value=nullcontext(str(directory))):
        if config["provider"] == "claude":
            for key in ("CLAUDE_CODE_PROMPT_CACHE_TTL", "CLAUDE_CODE_MESSAGES_PROMPT_CACHE_TTL"):
                os.environ[key] = "1h"
        return (cached.call if arm == "optimized" else clients.call)(config, messages)


def invoke(payload, timeout):
    proc = subprocess.Popen([sys.executable, "-B", "-m", "governor_events_v2.cache_review.live_probe", "worker"],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, cwd=ROOT, start_new_session=True)
    try:
        stdout, stderr = proc.communicate(json.dumps(payload), timeout=timeout)
    except BaseException:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.wait()
        raise
    if proc.returncode:
        raise RuntimeError(f"Client exited {proc.returncode}: {stderr[-1000:]}")
    return json.loads(stdout)


def run(model):
    lock = check()
    config = lock["model_configs"][model]
    directory = OUT / model
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / "running.lock").open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for index, job in enumerate(lock["jobs_per_model"], 1):
            seed, q, arm = job["seed"], job["quarter"], job["arm"]
            dest = directory / str(seed) / arm / f"q{q:02d}"
            if (dest / "answer.json").exists():
                continue
            if (dest / "request.json").exists():
                raise ValueError("Unanswered request exists; no automatic retry")
            source = PILOT / model / str(seed) / f"q{q:02d}/request.json"
            messages = read(source)["messages"]
            payload = dict(config=config, messages=messages, arm=arm,
                           cwd=str(OUT / "workdirs" / model / str(seed) / f"q{q:02d}"))
            write(dest / "request.json", payload | dict(order=index, source=str(source.relative_to(ROOT)),
                                                        routing_headers=proxy_headers(messages, config["model"]) if model == "gemini" and arm == "optimized" else {}))
            start = time.monotonic()
            write(dest / "attempt.json", dict(started=now(), state="pending"))
            try:
                result = invoke(payload, lock["per_request_timeout_seconds"])
                if result["served"] != config["model"]:
                    raise ValueError("Served model changed")
                result.update(elapsed_seconds=time.monotonic()-start, completed=now(), **job)
                write(dest / "answer.json", result)
                write(dest / "attempt.json", dict(state="saved", completed=now()))
                print(f"{model} {index}/12 {seed} {arm} q{q}: {result['elapsed_seconds']:.1f}s", flush=True)
            except BaseException as exc:
                write(dest / "attempt.json", dict(state="interrupted_or_failed", ended=now(), error=str(exc)))
                raise


def normalized(model, answer):
    u = answer["usage"]
    if model == "claude":
        creation = u.get("cache_creation", {})
        w5, w1 = creation.get("ephemeral_5m_input_tokens", 0), creation.get("ephemeral_1h_input_tokens", 0)
        total_w = u.get("cache_creation_input_tokens", 0)
        if w5 + w1 != total_w:
            raise ValueError("Cache-write TTL accounting incomplete")
        plain, cached, output = u["input_tokens"], u.get("cache_read_input_tokens", 0), u["output_tokens"]
        input_cost = (2*plain + 2.5*w5 + 4*w1 + .1*cached)/1e6
        return dict(input=plain+cached+w5+w1, output=output, cached=cached, write_5m=w5, write_1h=w1,
                    input_list_usd=input_cost, output_list_usd=10*output/1e6,
                    reported_list_usd=answer["cost_usd"], seconds=answer["elapsed_seconds"])
    return dict(input=u["prompt_tokens"], output=u["completion_tokens"],
                cached=u.get("prompt_tokens_details", {}).get("cached_tokens", 0),
                seconds=answer["elapsed_seconds"])


def report():
    lock = check()
    rows = []
    for model in lock["model_configs"]:
        for job in lock["jobs_per_model"]:
            p = OUT / model / str(job["seed"]) / job["arm"] / f"q{job['quarter']:02d}/answer.json"
            if p.exists():
                rows.append(dict(model=model, **job, **normalized(model, read(p))))
    def group(selected):
        if not selected:
            return dict(calls=0)
        keys = [k for k in selected[0] if k not in ("model", "seed", "quarter", "arm")]
        sums = {key: sum(row[key] for row in selected) for key in keys}
        sums.update(calls=len(selected), read_fraction=sums["cached"]/sums["input"],
                    total_tokens=sums["input"]+sums["output"])
        return sums
    groups = {model: {arm: group([r for r in rows if r["model"] == model and r["arm"] == arm])
                      for arm in ("original", "optimized")} for model in lock["model_configs"]}
    blocks = {model: {str(seed): {arm: group([r for r in rows if r["model"] == model and r["seed"] == seed and r["arm"] == arm])
                                 for arm in ("original", "optimized")} for seed in SEEDS}
              for model in lock["model_configs"]}
    result = dict(checked=now(), completed_calls=len(rows), maximum_calls=24,
                  experiment_still_paused=True, groups=groups, seed_blocks=blocks, rows=rows,
                  caveats=lock["caveats"])
    write(OUT / "summary.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "run", "worker", "report"))
    parser.add_argument("--model", choices=("claude", "gemini"))
    args = parser.parse_args()
    if args.action == "worker":
        print(json.dumps(worker(json.load(sys.stdin))))
    elif args.action == "freeze":
        freeze()
        print("Frozen bounded cache test: at most 24 requests")
    elif args.action == "run":
        if not args.model:
            parser.error("run requires --model")
        run(args.model)
    else:
        result = report()
        print(json.dumps({k: v for k, v in result.items() if k not in ("rows", "caveats")}, indent=2))


if __name__ == "__main__":
    main()
