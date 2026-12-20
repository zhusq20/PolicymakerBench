"""Sixteen-request text-block comparison with lossless prompt slicing."""

import argparse
from copy import deepcopy
from datetime import datetime
import fcntl
import hashlib
import json
from pathlib import Path
import time
import urllib.request

from ..clients import proxy_key, proxy_reply
from .isolated_probe import measure, messages_for, request_body
from .live_probe import fingerprint, now, read, write
from .transport import proxy_headers, user_chunks

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PILOT = HERE.parent / "pilot_results"
OUT = HERE / "blocks_results"
ARMS = ("whole", "blocks")
STAGES = ((21, "initial"), (21, "repeat_initial"),
          (22, "new_quarter"), (22, "repeat_new_quarter"))


def flatten(body):
    result = deepcopy(body)
    for message in result["messages"]:
        if isinstance(message["content"], list):
            assert all(part["type"] == "text" for part in message["content"])
            message["content"] = "".join(part["text"] for part in message["content"])
    return result


def freeze():
    if OUT.exists() and any(OUT.iterdir()):
        raise ValueError("Refusing to overwrite an existing block comparison")
    config = read(PILOT / "lock.json")["models"]["gemini"]
    previous_file = HERE / "isolated_results/lock.json"
    previous = read(previous_file)
    pairs, jobs, sources = [], [], {}
    headers = {}
    for index, seed in enumerate((6550100, 6550101), 1):
        prior = next(b for b in previous["blocks"] if b["source_seed"] == seed)
        pair = f"pair{index}"
        mapping = {"whole": "plain", "blocks": "fixed"} if index == 1 else {"whole": "fixed", "blocks": "plain"}
        namespaces = {arm: prior["namespaces"][mapping[arm]] for arm in ARMS}
        first = "whole" if index == 1 else "blocks"
        pairs.append(dict(pair=pair, source_seed=seed, prior_pair=prior["block"], first=first, namespaces=namespaces))
        for arm in ARMS:
            for quarter in (21, 22):
                source = PILOT / "gemini" / str(seed) / f"q{quarter}/request.json"
                sources[str(source.relative_to(ROOT))] = fingerprint(source)
                messages = messages_for(read(source)["messages"], namespaces[arm])
                header = proxy_headers(messages, config["model"])
                stream = pair + "/" + arm
                if stream in headers:
                    assert headers[stream] == header
                headers[stream] = header
                body = request_body(config, messages)
                if arm == "blocks":
                    body["messages"][1]["content"] = [dict(type="text", text=chunk)
                        for chunk in user_chunks(messages[1]["content"])]
                path = OUT / "payloads" / pair / arm / f"q{quarter}.json"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(json.dumps(body).encode())
        order = (first, next(arm for arm in ARMS if arm != first))
        for stage, (quarter, name) in enumerate(STAGES, 1):
            for arm in order:
                jobs.append(dict(order=len(jobs) + 1, pair=pair, source_seed=seed, arm=arm,
                                 stage=stage, quarter=quarter, name=name,
                                 payload=f"payloads/{pair}/{arm}/q{quarter}.json"))
    code = [Path(__file__), HERE / "transport.py", HERE / "isolated_probe.py",
            HERE / "live_probe.py", HERE.parent / "clients.py"]
    lock = dict(created=now(), max_requests=16, automatic_retries=0, timeout_seconds=180,
                minimum_same_stream_gap_seconds=20, config=config, pairs=pairs, jobs=jobs, headers=headers,
                input_sha256=sources,
                prior_namespace_source=dict(path=str(previous_file.relative_to(ROOT)), sha256=fingerprint(previous_file)),
                payload_sha256={str(p.relative_to(OUT)): fingerprint(p) for p in (OUT / "payloads").glob("*/*/*.json")},
                source_sha256={str(p.relative_to(ROOT)): fingerprint(p) for p in code},
                paused_sha256=fingerprint(PILOT / "paused.json"),
                primary="Cache-read fraction on the first q22 request after q21 and its exact repeat, comparing whole-text and lossless text-block arms within each pair.",
                representation="System message unchanged. User content is either one string or a text array: fixed pre-history prefix, one block per historical quarter, current-state suffix. No character, whitespace, punctuation, role, or model setting changes.",
                isolation="Reuse four independent namespace prefixes from the earlier isolated test, each previously used through q20 only. No new marker wording is introduced. Q21 and q22 are new for these namespaces. Arms differ in the pre-existing namespace, as necessary to avoid cross-arm warming; after removing that first line, paired texts are identical.",
                timing="Both arms use fixed session headers. Interleave arms per stage; whole first in pair1, blocks first in pair2. At least 20 seconds after the previous completion in the same stream.",
                initial_caveat="Previously used prefixes are retained, so initial calls are not assumed cold and initial hits are not treated as contamination. Main outcome is cross-quarter reuse after the same within-test warming schedule.",
                stop="Stop on request failure, missing answer, invalid usage/model, changed frozen input/pause, or sixteen calls. No retries or expansion. Inspect actual upstream block preservation after the first two calls before continuing.",
                limits="Two paired source paths. Splitting preserves concatenated characters, not necessarily backend tokenization or inference behavior. Report actual input token counts and upstream parts, without policy scoring or claims about untested cache mechanisms.")
    write(OUT / "lock.json", lock)
    validate(lock)
    return lock


def check():
    lock = read(OUT / "lock.json")
    for field, base in (("input_sha256", ROOT), ("source_sha256", ROOT), ("payload_sha256", OUT)):
        for name, expected in lock[field].items():
            if fingerprint(base / name) != expected:
                raise ValueError("Frozen file changed: " + name)
    prior = lock["prior_namespace_source"]
    if fingerprint(ROOT / prior["path"]) != prior["sha256"]:
        raise ValueError("Prior namespace record changed")
    if fingerprint(PILOT / "paused.json") != lock["paused_sha256"]:
        raise ValueError("Governance pause changed")
    return lock


def validate(lock):
    assert len(lock["jobs"]) == lock["max_requests"] == 16
    for pair in lock["pairs"]:
        for quarter in (21, 22):
            original = read(PILOT / "gemini" / str(pair["source_seed"]) / f"q{quarter}/request.json")["messages"]
            normalized = []
            for arm in ARMS:
                body = read(OUT / "payloads" / pair["pair"] / arm / f"q{quarter}.json")
                expected = request_body(lock["config"], messages_for(original, pair["namespaces"][arm]))
                assert flatten(body) == expected
                normalized.append(flatten(body))
                for message in normalized[-1]["messages"]:
                    message["content"] = message["content"].split("\n", 1)[1]
            assert normalized[0] == normalized[1]
        old, new = [read(OUT / "payloads" / pair["pair"] / "blocks" / f"q{q}.json")["messages"][1]["content"] for q in (21, 22)]
        assert len(old) == 22 and len(new) == 23
        assert old[:-1] == new[:len(old) - 1]


def destination(job):
    return OUT / "calls" / f"{job['order']:02d}"


def run(through):
    lock = check()
    if through not in (2, 16):
        raise ValueError("Only initial transport check (2) or completion (16) is allowed")
    if through == 16:
        verification = read(OUT / "transport_check.json")
        if not verification.get("passed"):
            raise ValueError("Actual upstream block preservation must pass first")
    key = proxy_key()
    last_completed = {}
    with (OUT / "running.lock").open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for job in lock["jobs"][:through]:
            check()
            stream = job["pair"] + "/" + job["arm"]
            dest = destination(job)
            if (dest / "answer.json").exists():
                last_completed[stream] = datetime.fromisoformat(read(dest / "answer.json")["completed"]).timestamp()
                continue
            if (dest / "request.json").exists():
                raise ValueError("Unanswered request: no automatic retry")
            previous = last_completed.get(stream)
            if previous:
                delay = max(0, previous + lock["minimum_same_stream_gap_seconds"] - time.time())
                if delay:
                    time.sleep(delay)
            check()
            data = (OUT / job["payload"]).read_bytes()
            started = now()
            write(dest / "request.json", dict(job=job, started=started,
                payload_sha256=hashlib.sha256(data).hexdigest(), routing_headers=lock["headers"][stream],
                seconds_since_previous_completion=time.time() - previous if previous else None))
            write(dest / "attempt.json", dict(state="pending", started=started))
            request = urllib.request.Request(lock["config"]["base_url"] + "/chat/completions", data=data,
                headers={"Authorization": "Bearer " + key, "Content-Type": "application/json", **lock["headers"][stream]})
            start = time.monotonic()
            try:
                with urllib.request.urlopen(request, timeout=lock["timeout_seconds"]) as response:
                    answer = proxy_reply(json.load(response), lock["config"]["model"])
                answer.update(completed=now(), elapsed_seconds=time.monotonic() - start)
                metrics = measure(answer)
                write(dest / "answer.json", answer)
                last_completed[stream] = datetime.fromisoformat(answer["completed"]).timestamp()
                write(dest / "attempt.json", dict(state="saved", completed=answer["completed"]))
                print(f"{job['order']}/16 {job['pair']} {job['arm']} {job['name']}: "
                      f"cached {metrics['cached']}/{metrics['input']} ({metrics['fraction']:.2%})", flush=True)
            except BaseException as exc:
                write(dest / "attempt.json", dict(state="stopped", ended=now(), error_type=type(exc).__name__))
                raise RuntimeError("Block comparison stopped: " + type(exc).__name__) from None
    report()


def report():
    lock = check()
    rows = []
    for job in lock["jobs"]:
        if (destination(job) / "answer.json").exists():
            answer = read(destination(job) / "answer.json")
            request = read(destination(job) / "request.json")
            rows.append(dict(**job, **measure(answer), elapsed_seconds=answer["elapsed_seconds"],
                             seconds_since_previous_completion=request["seconds_since_previous_completion"]))
    primary = {}
    for arm in ARMS:
        selected = [r for r in rows if r["arm"] == arm and r["stage"] == 3]
        n, c = sum(r["input"] for r in selected), sum(r["cached"] for r in selected)
        primary[arm] = dict(calls=len(selected), input=n, cached=c, fraction=c/n if n else None)
    summary = dict(checked=now(), complete=len(rows) == 16, calls=len(rows),
                   totals={k: sum(r[k] for r in rows) for k in ("input", "output", "cached", "total")},
                   primary_new_quarter=primary, rows=rows, original_experiment_still_paused=True)
    write(OUT / "summary.json", summary)
    print(json.dumps({key: value for key, value in summary.items() if key != "rows"}, indent=2))
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "run", "report"))
    parser.add_argument("--through", type=int, default=2)
    args = parser.parse_args()
    if args.action == "run":
        run(args.through)
    else:
        {"freeze": freeze, "report": report}[args.action]()
