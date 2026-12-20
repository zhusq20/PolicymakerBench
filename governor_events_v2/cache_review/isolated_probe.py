"""Bounded Gemini cache comparison with independent prompt prefixes per stream."""

import argparse
from copy import deepcopy
import fcntl
import json
from pathlib import Path
import random
import re
import secrets
import time
import urllib.request

from ..clients import proxy_key, proxy_reply
from .live_probe import fingerprint, now, read, write
from .transport import proxy_headers

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PILOT = HERE.parent / "pilot_results"
OUT = HERE / "isolated_results"
LOGS = Path.home() / ".apiopt/antigravity-oauth/logs"
QUARTERS = (18, 19, 20)
ARMS = ("plain", "fixed")
MARKER = "CACHE_ISOLATION_NAMESPACE: "


def messages_for(source, namespace):
    messages = deepcopy(source)
    prefix = (MARKER + namespace + "\n"
              "This identifier only isolates a cache test; ignore it when answering.\n\n")
    for message in messages:
        message["content"] = prefix + message["content"]
    return messages


def request_body(config, messages):
    return dict(model=config["model"], messages=messages, stream=False,
                max_tokens=config["max_tokens"], reasoning_effort=config["effort"])


def freeze():
    if OUT.exists() and any(OUT.iterdir()):
        raise ValueError("Refusing to overwrite an existing experiment")
    pilot = read(PILOT / "lock.json")
    design = [(seed, first) for seed in (6550100, 6550101) for first in ARMS]
    randomization = secrets.randbits(64)
    random.Random(randomization).shuffle(design)
    jobs, blocks, sources = [], [], {}
    for index, (seed, first) in enumerate(design, 1):
        block = f"pair{index}"
        namespaces = {arm: secrets.token_hex(16) for arm in ARMS}
        blocks.append(dict(block=block, source_seed=seed, first=first, namespaces=namespaces))
        for quarter in QUARTERS:
            source = PILOT / "gemini" / str(seed) / f"q{quarter:02d}/request.json"
            sources[str(source.relative_to(ROOT))] = fingerprint(source)
            for arm in (first, next(a for a in ARMS if a != first)):
                jobs.append(dict(block=block, source_seed=seed, quarter=quarter, arm=arm,
                                 namespace=namespaces[arm], source=str(source.relative_to(ROOT)),
                                 order=len(jobs) + 1))
    lock = dict(created=now(), kind="independent_prefix_cache_comparison", max_requests=24,
                automatic_retries=0, timeout_seconds=180, cold_read_fraction_limit=0.05,
                config=pilot["models"]["gemini"], randomization=randomization,
                blocks=blocks, jobs=jobs, input_sha256=sources,
                source_sha256={str(p.relative_to(ROOT)): fingerprint(p) for p in
                               (Path(__file__), HERE / "transport.py", HERE / "live_probe.py",
                                HERE.parent / "clients.py")},
                paused_sha256=fingerprint(PILOT / "paused.json"),
                primary="Cached input / total input for q19 and q20, excluding cold q18; paired fixed-minus-plain differences.",
                isolation="Each of eight streams has a fresh random identifier at the start of BOTH system and user messages. No identifier is shared across arms or pairs. Apart from this neutral identifier, paired question text and model settings are identical.",
                ordering="Within each pair, interleave arms at each quarter. Exactly two pairs start fixed and two start plain; each source path has both orders. Randomize pair order before requests.",
                stop="Stop on first failed/pending request, missing usage, model mismatch, cold cache reads above 5%, pause change, or 24 calls. No automatic retries or sample expansion.",
                interpretation="Four matched pairs are exploratory. Namespace text is a required isolation difference; input token denominators are measured separately. A null result does not prove zero effect. No dollar savings inferred.")
    validate_design(lock)
    write(OUT / "lock.json", lock)
    return lock


def validate_design(lock):
    assert len(lock["jobs"]) == lock["max_requests"] == 24
    assert len({j["namespace"] for j in lock["jobs"]}) == 8
    assert sum(b["first"] == "fixed" for b in lock["blocks"]) == 2
    for block in lock["blocks"]:
        stable = set()
        for quarter in QUARTERS:
            pair = [j for j in lock["jobs"] if j["block"] == block["block"] and j["quarter"] == quarter]
            a, b = [messages_for(read(ROOT / j["source"])["messages"], j["namespace"]) for j in pair]
            for left, right in zip(a, b):
                assert left["role"] == right["role"]
                assert left["content"].split("\n", 1)[1] == right["content"].split("\n", 1)[1]
            fixed = next(j for j in pair if j["arm"] == "fixed")
            messages = messages_for(read(ROOT / fixed["source"])["messages"], fixed["namespace"])
            stable.add(proxy_headers(messages, lock["config"]["model"])["X-Session-Id"])
        assert len(stable) == 1


def check():
    lock = read(OUT / "lock.json")
    for group in ("input_sha256", "source_sha256"):
        for name, expected in lock[group].items():
            if fingerprint(ROOT / name) != expected:
                raise ValueError("Frozen file changed: " + name)
    if fingerprint(PILOT / "paused.json") != lock["paused_sha256"]:
        raise ValueError("Original pause state changed")
    return lock


def destination(job):
    return OUT / job["block"] / job["arm"] / f"q{job['quarter']:02d}"


def measure(answer):
    usage = answer["usage"]
    prompt, output = usage["prompt_tokens"], usage["completion_tokens"]
    # The proxy omits cache details entirely when the upstream reports no reads.
    cached = usage.get("prompt_tokens_details", {}).get("cached_tokens", 0)
    if not (0 <= cached <= prompt) or prompt <= 0:
        raise ValueError("Invalid cache usage")
    return dict(input=prompt, output=output, cached=cached, fraction=cached / prompt,
                total=prompt + output)


def run():
    lock = check()
    key = proxy_key()
    with (OUT / "running.lock").open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for job in lock["jobs"]:
            check()
            dest = destination(job)
            if (dest / "answer.json").exists():
                answer = read(dest / "answer.json")
                if job["quarter"] == 18 and measure(answer)["fraction"] > lock["cold_read_fraction_limit"]:
                    raise ValueError("Cold-cache check failed; experiment remains stopped")
                continue
            if (dest / "request.json").exists():
                raise ValueError("Unanswered request: refusing automatic retry")
            messages = messages_for(read(ROOT / job["source"])["messages"], job["namespace"])
            headers = proxy_headers(messages, lock["config"]["model"]) if job["arm"] == "fixed" else {}
            body = request_body(lock["config"], messages)
            write(dest / "request.json", dict(job=job, body=body, routing_headers=headers))
            write(dest / "attempt.json", dict(state="pending", started=now()))
            request = urllib.request.Request(lock["config"]["base_url"] + "/chat/completions",
                       data=json.dumps(body).encode(), headers={"Authorization": "Bearer " + key,
                       "Content-Type": "application/json", **headers})
            start = time.monotonic()
            try:
                with urllib.request.urlopen(request, timeout=lock["timeout_seconds"]) as response:
                    answer = proxy_reply(json.load(response), lock["config"]["model"])
                answer.update(completed=now(), elapsed_seconds=time.monotonic() - start)
                metrics = measure(answer)
                write(dest / "answer.json", answer)
                write(dest / "attempt.json", dict(state="saved", completed=now()))
                print(f"{job['order']}/24 {job['block']} {job['arm']} q{job['quarter']}: "
                      f"cached {metrics['cached']}/{metrics['input']} ({metrics['fraction']:.1%})", flush=True)
                if job["quarter"] == 18 and metrics["fraction"] > lock["cold_read_fraction_limit"]:
                    raise ValueError("Cold-cache contamination exceeds preregistered limit")
            except BaseException as exc:
                write(dest / "attempt.json", dict(state="stopped", ended=now(), error_type=type(exc).__name__))
                raise RuntimeError("Experiment stopped; error type: " + type(exc).__name__) from None
    report()


def group(rows):
    totals = {key: sum(r[key] for r in rows) for key in ("input", "output", "cached", "total")}
    return dict(calls=len(rows), **totals,
                fraction=totals["cached"] / totals["input"] if totals["input"] else None)


def audit_logs(lock):
    requests = {j["namespace"]: [] for j in lock["jobs"]}
    for job in lock["jobs"]:
        p = destination(job) / "request.json"
        if p.exists():
            requests[job["namespace"]].append(read(p))
    rows, auth_ids = [], set()
    for path in LOGS.glob("v1-chat-completions-*.log"):
        text = path.read_text(errors="replace")
        if MARKER not in text:
            continue
        try:
            body = json.loads(text.split("=== REQUEST BODY ===", 1)[1].split("===", 1)[0].strip())
        except (IndexError, ValueError):
            continue
        for namespace, candidates in requests.items():
            if namespace not in text:
                continue
            for record in candidates:
                if record["body"] != body:
                    continue
                section = text.split("=== API REQUEST 1 ===", 1)[1].split("===", 1)[0]
                upstream = json.loads(section.split("\nBody:", 1)[1].strip())
                auth = re.search(r"auth_id=([^,\n]+)", section)
                if auth:
                    auth_ids.add(auth.group(1))
                incoming_headers = text.split("=== HEADERS ===", 1)[1].split("===", 1)[0]
                match = re.search(r"(?im)^X-Session-Id:\s*(.+)$", incoming_headers)
                actual = match.group(1).strip() if match else None
                expected = record["routing_headers"].get("X-Session-Id")
                # Only nonsecret request metadata is retained, never response reasoning.
                rows.append(dict(**record["job"], log=str(path), header_matches=actual == expected,
                                 upstream_session_id=upstream.get("request", {}).get("sessionId"),
                                 upstream_attempts=len(re.findall(r"=== API REQUEST \d+ ===", text))))
    streams = []
    for block in lock["blocks"]:
        for arm in ARMS:
            selected = [r for r in rows if r["block"] == block["block"] and r["arm"] == arm]
            streams.append(dict(block=block["block"], arm=arm, requests=len(selected),
                                distinct_upstream_session_ids=len({r["upstream_session_id"] for r in selected})))
    return dict(matched_requests=len(rows), unique_auth_accounts=len(auth_ids),
                all_headers_match=all(r["header_matches"] for r in rows),
                upstream_attempts=sum(r["upstream_attempts"] for r in rows), streams=streams, rows=rows)


def report():
    lock = check()
    rows = []
    for job in lock["jobs"]:
        p = destination(job) / "answer.json"
        if p.exists():
            rows.append(dict(**job, **measure(read(p))))
    warm = [r for r in rows if r["quarter"] > 18]
    paired = []
    for block in lock["blocks"]:
        arms = {arm: group([r for r in warm if r["block"] == block["block"] and r["arm"] == arm]) for arm in ARMS}
        delta = None if any(a["fraction"] is None for a in arms.values()) else 100 * (arms["fixed"]["fraction"] - arms["plain"]["fraction"])
        paired.append(dict(block=block["block"], source_seed=block["source_seed"], first=block["first"],
                           arms=arms, fixed_minus_plain_percentage_points=delta))
    summary = dict(checked=now(), complete=len(rows) == 24, completed_calls=len(rows),
                   all_calls=group(rows),
                   primary_warm={arm: group([r for r in warm if r["arm"] == arm]) for arm in ARMS},
                   cold={arm: group([r for r in rows if r["quarter"] == 18 and r["arm"] == arm]) for arm in ARMS},
                   pairs=paired, rows=rows, original_experiment_still_paused=True)
    write(OUT / "summary.json", summary)
    write(OUT / "log_audit.json", audit_logs(lock))
    print(json.dumps({k: v for k, v in summary.items() if k not in ("rows", "pairs")}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "run", "report"))
    args = parser.parse_args()
    {"freeze": freeze, "run": run, "report": report}[args.action]()
