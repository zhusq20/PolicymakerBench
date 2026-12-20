"""Bounded comparison of appended user messages versus joined update text."""

import argparse
from copy import deepcopy
from datetime import datetime
import fcntl
import hashlib
import json
from pathlib import Path
import secrets
import time
import urllib.request

from ..clients import proxy_key, proxy_reply
from .isolated_probe import measure, messages_for, request_body
from .live_probe import fingerprint, now, read, write
from .transport import MARKER, proxy_headers

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PILOT = HERE.parent / "pilot_results"
OUT = HERE / "append_results"
ARMS = ("joined", "append")
STAGES = ((23, "initial"), (23, "repeat_initial"),
          (24, "new_quarter"), (24, "repeat_new_quarter"))
UPDATE_MARKER = "\n\nPUBLIC_UPDATE_JSON\n"
UPDATE_RULE = (
    "\n\nPublic-data updates: a later PUBLIC_UPDATE_JSON appends only its "
    "append_history rows to the original public history and replaces the "
    "observation fields listed in replace_observation. Apply updates in order; "
    "the latest quarter and law supersede earlier snapshots. Decide for that "
    "latest quarter using the resulting public information. Updates may appear "
    "in the same user message or in later user messages. No earlier model "
    "answer is provided or should be assumed."
)


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def public_data(messages):
    return json.loads(messages[1]["content"].split(MARKER, 1)[1])


def make_update(old, new):
    assert {k: v for k, v in old.items() if k != "observation"} == {k: v for k, v in new.items() if k != "observation"}
    history = old["observation"]["history"]
    assert new["observation"]["history"][:len(history)] == history
    assert new["observation"]["quarter"] == old["observation"]["quarter"] + 1
    added = new["observation"]["history"][len(history):]
    assert len(added) == 1 and added[0]["q"] == old["observation"]["quarter"]
    return dict(append_history=added,
                replace_observation={k: v for k, v in new["observation"].items() if k != "history"})


def apply_update(old, update):
    restored = deepcopy(old)
    restored["observation"]["history"].extend(update["append_history"])
    restored["observation"].update(update["replace_observation"])
    return restored


def freeze():
    if OUT.exists() and any(OUT.iterdir()):
        raise ValueError("Refusing to overwrite an existing append comparison")
    config = read(PILOT / "lock.json")["models"]["gemini"]
    pairs, jobs, inputs, headers = [], [], {}, {}
    for index, seed in enumerate((6550100, 6550101), 1):
        pair = f"pair{index}"
        namespaces = {arm: secrets.token_hex(16) for arm in ARMS}
        first = "joined" if index == 1 else "append"
        pairs.append(dict(pair=pair, source_seed=seed, first=first, namespaces=namespaces))
        sources = [PILOT / "gemini" / str(seed) / f"q{q}/request.json" for q in (23, 24)]
        for source in sources:
            inputs[str(source.relative_to(ROOT))] = fingerprint(source)
        original = [read(source)["messages"] for source in sources]
        old, new = map(public_data, original)
        update = make_update(old, new)
        assert apply_update(old, update) == new
        update_text = UPDATE_MARKER + compact(update)
        for arm in ARMS:
            base = messages_for(original[0], namespaces[arm])
            base[0]["content"] += UPDATE_RULE
            headers[pair + "/" + arm] = proxy_headers(base, config["model"])
            advanced = deepcopy(base)
            if arm == "append":
                advanced.append(dict(role="user", content=update_text))
            else:
                advanced[1]["content"] += update_text
            for quarter, messages in ((23, base), (24, advanced)):
                path = OUT / "payloads" / pair / arm / f"q{quarter}.json"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(json.dumps(request_body(config, messages)).encode())
        order = (first, next(arm for arm in ARMS if arm != first))
        for stage, (quarter, name) in enumerate(STAGES, 1):
            for arm in order:
                jobs.append(dict(order=len(jobs) + 1, pair=pair, source_seed=seed, arm=arm,
                                 stage=stage, quarter=quarter, name=name,
                                 payload=f"payloads/{pair}/{arm}/q{quarter}.json"))
    code = [Path(__file__), HERE / "isolated_probe.py", HERE / "transport.py",
            HERE / "live_probe.py", HERE.parent / "clients.py"]
    lock = dict(created=now(), max_requests=16, automatic_retries=0, timeout_seconds=180,
                minimum_same_stream_gap_seconds=20, config=config, pairs=pairs, jobs=jobs, headers=headers,
                input_sha256=inputs,
                payload_sha256={str(p.relative_to(OUT)): fingerprint(p) for p in (OUT / "payloads").glob("*/*/*.json")},
                source_sha256={str(p.relative_to(ROOT)): fingerprint(p) for p in code},
                paused_sha256=fingerprint(PILOT / "paused.json"),
                primary="First q24 cache-read fraction after q23 and its exact repeat: joined old+update user text versus immutable old user message plus a new user update message.",
                information="Only saved public request data is used. The update contains one newly observed quarter and replacement current-state fields, never an assistant answer, thought, tool result, or new model-generated law. Applying it exactly reconstructs the saved q24 public data.",
                control="Both arms retain the same old snapshot and add the same delta text. Their concatenated user text and system rule are identical except for independent isolation markers. This differs from the old baseline that removed outdated snapshots; the new control isolates user-message boundaries.",
                timing="Interleave arms per stage, joined first in pair1 and append first in pair2; at least 20 seconds since the previous same-stream completion. Both streams use fixed session IDs.",
                stop="Stop on failed/pending call, invalid model/usage, changed input/pause, or 16 calls. No retries or sample expansion. Pause after six calls and verify actual upstream 1-to-2 user messages and old-prefix preservation before continuing.",
                caveats="Two paired paths only. This new update protocol retains old snapshots and adds an update rule; do not merge its answers into the frozen governance evaluation. Initial caches are measured, not guaranteed absent. Cached usage is not an invoice.")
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
        raise ValueError("Governance pause changed")
    return lock


def validate(lock):
    assert len(lock["jobs"]) == lock["max_requests"] == 16
    assert len({ns for pair in lock["pairs"] for ns in pair["namespaces"].values()}) == 4
    for pair in lock["pairs"]:
        bodies = {}
        old, new = [public_data(read(PILOT / "gemini" / str(pair["source_seed"]) / f"q{q}/request.json")["messages"]) for q in (23, 24)]
        for arm in ARMS:
            for quarter in (23, 24):
                body = read(OUT / "payloads" / pair["pair"] / arm / f"q{quarter}.json")
                bodies[arm, quarter] = body
                assert body["messages"][0]["role"] == "system"
                assert all(m["role"] == "user" and isinstance(m["content"], str) for m in body["messages"][1:])
                assert {k: v for k, v in body.items() if k != "messages"} == {k: v for k, v in request_body(lock["config"], []).items() if k != "messages"}
            a, b = bodies[arm, 23]["messages"], bodies[arm, 24]["messages"]
            assert a[0] == b[0]
            if arm == "append":
                assert b[:-1] == a and len(b) == 3
                delta = b[-1]["content"]
            else:
                assert len(b) == 2 and b[1]["content"].startswith(a[1]["content"])
                delta = b[1]["content"][len(a[1]["content"]):]
            assert delta.startswith(UPDATE_MARKER)
            assert apply_update(old, json.loads(delta[len(UPDATE_MARKER):])) == new
        for quarter in (23, 24):
            normalized = []
            for arm in ARMS:
                messages = bodies[arm, quarter]["messages"]
                normalized.append((messages[0]["content"].split("\n", 1)[1],
                                   "".join(m["content"] for m in messages[1:]).split("\n", 1)[1]))
            assert normalized[0] == normalized[1]


def destination(job):
    return OUT / "calls" / f"{job['order']:02d}"


def run(through):
    lock = check()
    if through not in (6, 16):
        raise ValueError("Only first transition check (6) or completion (16) is allowed")
    if through == 16 and not read(OUT / "transport_check.json").get("passed"):
        raise ValueError("Upstream message-boundary check must pass first")
    key, last_completed = proxy_key(), {}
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
                raise ValueError("Unanswered request; refusing automatic retry")
            previous = last_completed.get(stream)
            if previous:
                delay = max(0, previous + lock["minimum_same_stream_gap_seconds"] - time.time())
                if delay:
                    time.sleep(delay)
            check()
            data, started = (OUT / job["payload"]).read_bytes(), now()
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
                raise RuntimeError("Append control stopped: " + type(exc).__name__) from None
    report()


def report():
    lock = check()
    rows = []
    for job in lock["jobs"]:
        if (destination(job) / "answer.json").exists():
            answer = read(destination(job) / "answer.json")
            record = read(destination(job) / "request.json")
            rows.append(dict(**job, **measure(answer), elapsed_seconds=answer["elapsed_seconds"],
                             seconds_since_previous_completion=record["seconds_since_previous_completion"]))
    primary = {}
    for arm in ARMS:
        selected = [r for r in rows if r["arm"] == arm and r["stage"] == 3]
        total, cached = sum(r["input"] for r in selected), sum(r["cached"] for r in selected)
        primary[arm] = dict(calls=len(selected), input=total, cached=cached, fraction=cached / total if total else None)
    summary = dict(checked=now(), complete=len(rows) == 16, calls=len(rows),
                   totals={k: sum(r[k] for r in rows) for k in ("input", "output", "cached", "total")},
                   primary_new_quarter=primary, rows=rows, original_experiment_still_paused=True)
    write(OUT / "summary.json", summary)
    print(json.dumps({key: value for key, value in summary.items() if key != "rows"}, indent=2))
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "run", "report"))
    parser.add_argument("--through", type=int, default=6)
    args = parser.parse_args()
    if args.action == "run":
        run(args.through)
    else:
        {"freeze": freeze, "report": report}[args.action]()
