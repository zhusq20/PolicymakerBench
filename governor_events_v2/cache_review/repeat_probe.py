"""Eight-request exact-repeat control, separate from the paused governance run."""

import argparse
import fcntl
import hashlib
import json
from pathlib import Path
import re
import secrets
import time
import urllib.request
from datetime import datetime, timezone

from ..clients import proxy_key, proxy_reply
from .isolated_probe import LOGS, measure, messages_for, request_body
from .live_probe import fingerprint, now, read, write
from .transport import proxy_headers

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PILOT = HERE.parent / "pilot_results"
OUT = HERE / "repeat_results"
ARMS = ("fixed", "plain")
STAGES = ((18, "initial"), (18, "exact_repeat"),
          (19, "new_quarter"), (19, "exact_repeat_new_quarter"))


def freeze():
    if OUT.exists() and any(OUT.iterdir()):
        raise ValueError("Refusing to overwrite an existing repeat control")
    config = read(PILOT / "lock.json")["models"]["gemini"]
    namespaces = {arm: secrets.token_hex(16) for arm in ARMS}
    inputs, jobs = {}, []
    headers = {}
    for arm in ARMS:
        for quarter in (18, 19):
            source = PILOT / "gemini/6550100" / f"q{quarter:02d}/request.json"
            inputs[str(source.relative_to(ROOT))] = fingerprint(source)
            messages = messages_for(read(source)["messages"], namespaces[arm])
            path = OUT / "payloads" / arm / f"q{quarter:02d}.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(json.dumps(request_body(config, messages)).encode())
            expected = proxy_headers(messages, config["model"]) if arm == "fixed" else {}
            if arm in headers:
                assert headers[arm] == expected
            headers[arm] = expected
    for stage, (quarter, name) in enumerate(STAGES, 1):
        for arm in ARMS:
            jobs.append(dict(order=len(jobs) + 1, arm=arm, stage=stage, name=name,
                             quarter=quarter, payload=f"payloads/{arm}/q{quarter:02d}.json"))
    sources = [Path(__file__), HERE / "isolated_probe.py", HERE / "transport.py",
               HERE / "live_probe.py", HERE.parent / "clients.py"]
    lock = dict(created=now(), max_requests=8, automatic_retries=0, timeout_seconds=180,
                minimum_same_stream_gap_seconds=20, cold_read_fraction_limit=0.05,
                config=config, namespaces=namespaces, headers=headers, jobs=jobs,
                input_sha256=inputs,
                payload_sha256={str(p.relative_to(OUT)): fingerprint(p) for p in (OUT / "payloads").glob("*/*.json")},
                source_sha256={str(p.relative_to(ROOT)): fingerprint(p) for p in sources},
                paused_sha256=fingerprint(PILOT / "paused.json"),
                primary="For each stream compare cold q18, byte-identical q18 repeat, new q19, and byte-identical q19 repeat. Report cache-read tokens and fraction per call.",
                isolation="Two fresh independent prefixes, each unchanged throughout its stream. Fixed-header and no-header streams use different prefixes. Exact repeats reuse identical saved payload bytes and client headers; prior answers are never sent.",
                timing="Interleave fixed then plain for each of four stages, with at least 20 seconds after the previous completed request in the same stream before sending its next request.",
                stop="Stop on failure, unanswered request, invalid usage/model, pause change, initial cached fraction above 5%, or eight requests. No retries or expansion.",
                limitations="One source path, two streams, no estimate of population-level effects. Proxy-generated request identifiers can change; inspect upstream contents, session IDs, and usage. A hit on identical requests does not prove all partial-prefix reuse is impossible.")
    write(OUT / "lock.json", lock)
    validate(lock)
    return lock


def check():
    lock = read(OUT / "lock.json")
    for field, base in (("input_sha256", ROOT), ("source_sha256", ROOT), ("payload_sha256", OUT)):
        for name, digest in lock[field].items():
            if fingerprint(base / name) != digest:
                raise ValueError("Frozen file changed: " + name)
    if fingerprint(PILOT / "paused.json") != lock["paused_sha256"]:
        raise ValueError("Original experiment pause changed")
    return lock


def validate(lock):
    assert lock["max_requests"] == len(lock["jobs"]) == 8
    assert len(set(lock["namespaces"].values())) == 2
    for arm in ARMS:
        jobs = [j for j in lock["jobs"] if j["arm"] == arm]
        assert jobs[0]["payload"] == jobs[1]["payload"]
        assert jobs[2]["payload"] == jobs[3]["payload"]
        assert jobs[0]["payload"] != jobs[2]["payload"]
    for quarter in (18, 19):
        a, b = [read(OUT / f"payloads/{arm}/q{quarter}.json") for arm in ARMS]
        assert {k: v for k, v in a.items() if k != "messages"} == {k: v for k, v in b.items() if k != "messages"}
        for left, right in zip(a["messages"], b["messages"]):
            assert left["role"] == right["role"]
            assert left["content"].split("\n", 1)[1] == right["content"].split("\n", 1)[1]


def destination(job):
    return OUT / "calls" / f"{job['order']:02d}"


def run():
    lock = check()
    key = proxy_key()
    last_completed = {}
    with (OUT / "running.lock").open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for job in lock["jobs"]:
            check()
            dest = destination(job)
            if (dest / "answer.json").exists():
                answer = read(dest / "answer.json")
                if job["stage"] == 1 and measure(answer)["fraction"] > lock["cold_read_fraction_limit"]:
                    raise ValueError("Initial cache contamination; experiment remains stopped")
                last_completed[job["arm"]] = datetime.fromisoformat(answer["completed"]).timestamp()
                continue
            if (dest / "request.json").exists():
                raise ValueError("Unanswered request: no automatic retry")
            previous = last_completed.get(job["arm"])
            if previous is not None:
                delay = max(0, previous + lock["minimum_same_stream_gap_seconds"] - time.time())
                if delay:
                    time.sleep(delay)
            check()
            data = (OUT / job["payload"]).read_bytes()
            started = now()
            write(dest / "request.json", dict(job=job, payload_sha256=hashlib.sha256(data).hexdigest(),
                                               routing_headers=lock["headers"][job["arm"]], started=started,
                                               seconds_since_previous_completion=time.time() - previous if previous else None))
            write(dest / "attempt.json", dict(state="pending", started=started))
            request = urllib.request.Request(lock["config"]["base_url"] + "/chat/completions", data=data,
                headers={"Authorization": "Bearer " + key, "Content-Type": "application/json",
                         **lock["headers"][job["arm"]]})
            start = time.monotonic()
            try:
                with urllib.request.urlopen(request, timeout=lock["timeout_seconds"]) as response:
                    answer = proxy_reply(json.load(response), lock["config"]["model"])
                    trace = response.headers.get("X-Cpa-Trace-Id")
                answer.update(completed=now(), elapsed_seconds=time.monotonic() - start, proxy_trace_id=trace)
                metrics = measure(answer)
                write(dest / "answer.json", answer)
                last_completed[job["arm"]] = datetime.fromisoformat(answer["completed"]).timestamp()
                write(dest / "attempt.json", dict(state="saved", completed=answer["completed"]))
                print(f"{job['order']}/8 {job['arm']} {job['name']} q{job['quarter']}: "
                      f"cached {metrics['cached']}/{metrics['input']} ({metrics['fraction']:.2%})", flush=True)
                if job["stage"] == 1 and metrics["fraction"] > lock["cold_read_fraction_limit"]:
                    raise ValueError("Initial cache contamination above 5%")
            except BaseException as exc:
                write(dest / "attempt.json", dict(state="stopped", ended=now(), error_type=type(exc).__name__))
                raise RuntimeError("Control stopped; error type: " + type(exc).__name__) from None
    report()


def report():
    lock = check()
    rows = []
    for job in lock["jobs"]:
        path = destination(job) / "answer.json"
        if path.exists():
            answer = read(path)
            request = read(path.parent / "request.json")
            rows.append(dict(**job, **measure(answer), elapsed_seconds=answer["elapsed_seconds"],
                             seconds_since_previous_completion=request["seconds_since_previous_completion"]))
    summary = dict(checked=now(), complete=len(rows) == 8, calls=len(rows),
                   totals={k: sum(r[k] for r in rows) for k in ("input", "output", "cached", "total")},
                   rows=rows, original_experiment_still_paused=True)
    write(OUT / "summary.json", summary)
    print(json.dumps(summary, indent=2))
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "run", "report"))
    args = parser.parse_args()
    {"freeze": freeze, "run": run, "report": report}[args.action]()
