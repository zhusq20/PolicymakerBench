"""Bounded full-public-input GPT cache diagnostic; never advance governance."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import secrets
import time

from .. import cli_proxy_client as client
from . import prompt_layout_candidate as layout
from .codex_route_verify import protected_files

p = layout.p
OUT = p.HERE / "layout_codex_proxy_results"
LOGS = Path("/home/siqizhu4/.apiopt/codex-oauth/logs")
MODEL = "gpt-6.3-astra"
STAGES = ((31, "initial"), (31, "repeat_initial"),
          (32, "new_quarter"), (32, "repeat_new_quarter"))


def payload(messages):
    return dict(model=MODEL, instructions=messages[0]["content"],
                input=[dict(role=m["role"], content=[dict(
                    type="output_text" if m["role"] == "assistant" else "input_text",
                    text=m["content"])]) for m in messages[1:]],
                reasoning={"effort": "medium"}, max_output_tokens=4096,
                tools=[], store=False, stream=False)


def freeze():
    assert not OUT.exists(), "Do not overwrite an existing batch"
    assert p.read(p.PILOT / "paused.json")["collectors_stopped"]
    assert not (p.HERE.parent / "formal_results").exists()
    route, config, _, base = client.connection("codex")
    assert route["model"] == MODEL
    assert MODEL in [m["id"] for m in client.models("codex")]
    assert not config.get("oauth-model-alias")
    inputs, payloads, jobs, pairs = {}, {}, [], []
    for n, seed in enumerate((6550100, 6550101), 1):
        pair, namespace = f"pair{n}", secrets.token_hex(16)
        pairs.append(dict(pair=pair, source_seed=seed, namespace=namespace,
                          session_id="policymaker-gpt-layout-" + namespace))
        previous = None
        for q in (31, 32):
            source = p.PILOT / "gemini" / str(seed) / f"q{q}/request.json"
            original = p.read(source)["messages"]
            logical = layout.build(original)
            logical[0]["content"] = ("CACHE_LAYOUT_NAMESPACE: " + namespace
                + "\nIgnore this cache-test identifier when deciding.\n\n"
                + logical[0]["content"])
            assert layout.reconstruct(logical) == p.public_data(original)
            assert logical[1]["content"].split(layout.FIELD, 1)[0] == original[1]["content"].split(p.MARKER, 1)[0]
            if previous:
                assert logical[:len(previous)-1] == previous[:-1]
            previous = logical
            inputs[str(source.relative_to(p.ROOT))] = p.fingerprint(source)
            for kind, data in (("logical", logical), ("codex", payload(logical))):
                path = OUT / "payloads" / pair / f"q{q}_{kind}.json"
                p.write(path, data)
                payloads[str(path.relative_to(OUT))] = p.fingerprint(path)
        for stage, (q, name) in enumerate(STAGES, 1):
            jobs.append(dict(order=len(jobs)+1, pair=pair, source_seed=seed,
                             stage=stage, quarter=q, name=name))
    sources = [Path(__file__), Path(layout.__file__), Path(client.__file__),
               client.ROUTES, p.HERE / "codex_route_verify.py"]
    lock = dict(created=p.now(), model=MODEL, reasoning_effort="medium",
        max_output_tokens=4096, max_requests=8, automatic_retries=0,
        minimum_same_pair_gap_seconds=20, endpoint=base+route["endpoint"],
        proxy_config=str(route["config"]), proxy_config_sha256=p.fingerprint(Path(route["config"])),
        source_sha256={str(f.relative_to(p.ROOT)): p.fingerprint(f) for f in sources},
        input_sha256=inputs, payload_sha256=payloads, protected_files=protected_files(),
        jobs=jobs, pairs=pairs,
        primary="Cached input fraction on the first q32 request, after q31 and one exact q31 repeat; per path and input-weighted aggregate.",
        source="Saved Gemini public requests on development seeds 6550100 and 6550101, same quarters as prior provider layout checks. These are not GPT-generated trajectories.",
        information="Complete economic rules and exactly reconstructable public input. Stable public history plus fixed assistant receipts, one changing current-state tail. No real prior answers, tools, previous_response_id, or economic simulation.",
        cache="Stable per-path namespace and X-Session-Id. No explicit cache marker, prompt_cache_key, retention override, or prior response continuation. Record actual upstream changes.",
        stop="Stop at first failed/pending request, transport verification failure, changed model/input/config/protected file, or eight requests. No retry or sample expansion.",
        limitations="New message-layout diagnostic, not the frozen governance protocol. Two paths, short gaps, q31 warmed once by repetition; no cold-cache guarantee, no full-term or billing claim.",
        excluded_from_governance=True)
    p.write(OUT / "lock.json", lock)
    check()
    print(json.dumps(dict(frozen=True, max_requests=8, model=MODEL)))


def check():
    lock = p.read(OUT / "lock.json")
    for key, base in (("source_sha256", p.ROOT), ("input_sha256", p.ROOT), ("payload_sha256", OUT)):
        for name, digest in lock[key].items():
            assert p.fingerprint(base / name) == digest, name
    assert protected_files() == lock["protected_files"]
    assert p.fingerprint(Path(lock["proxy_config"])) == lock["proxy_config_sha256"]
    assert not (p.HERE.parent / "formal_results").exists()
    assert len(list((OUT / "calls").glob("*/request.json"))) <= 8
    return lock


def metrics(answer):
    u = answer["usage"]
    inputs, outputs = u["input_tokens"], u["output_tokens"]
    cached = u["input_tokens_details"]["cached_tokens"]
    assert inputs > 0 and 0 <= cached <= inputs and outputs > 0
    assert u["total_tokens"] == inputs + outputs
    return dict(input=inputs, output=outputs, total=inputs+outputs,
                cached=cached, fraction=cached/inputs)


def audit(body, answer, saved_log=None):
    selected = None
    for _ in range(20):
        files = [Path(saved_log)] if saved_log else sorted(
            LOGS.glob("*responses*.log"), key=lambda f: f.stat().st_mtime, reverse=True)[:40]
        for f in files:
            text = f.read_text(errors="replace")
            if answer["response_id"] in text and "=== API RESPONSE 1 ===" in text:
                selected = f
                break
        if selected:
            break
        time.sleep(.25)
    assert selected, "No matching upstream log"
    assert json.loads(text.split("=== REQUEST BODY ===", 1)[1].split("===", 1)[0].strip()) == body
    assert len(re.findall(r"=== API REQUEST \d+ ===", text)) == 1
    section = text.split("=== API REQUEST 1 ===", 1)[1].split("=== API RESPONSE", 1)[0]
    up = json.loads(section.split("Body:", 1)[1].strip())
    for key in ("model", "instructions", "input", "reasoning", "max_output_tokens", "store"):
        assert up[key] == body[key], "Upstream changed " + key
    assert not up.get("tools") and not up.get("previous_response_id")
    assert up["model"] == answer["model"] == MODEL
    response = text.split("=== API RESPONSE 1 ===", 1)[1].split("=== RESPONSE ===", 1)[0]
    raw = response.split("Body:", 1)[1].strip()
    native = None
    if raw.startswith("{"):
        native = json.loads(raw)
    else:
        for line in raw.splitlines():
            if not line.startswith("data: "):
                continue
            try:
                event = json.loads(line[6:])
            except ValueError:
                continue
            if event.get("type") == "response.completed":
                native = event["response"]
    assert native, "No completed upstream response"
    visible = client.visible_response("codex", native)
    for key in ("output", "model", "response_id", "usage", "finish_reason"):
        assert visible[key] == answer[key], "Upstream response mismatch: " + key
    auth = re.search(r"auth_id=([^,\n]+)", section)
    public = {key: up[key] for key in (
        "model", "instructions", "input", "reasoning", "max_output_tokens", "tools",
        "stream", "store", "include", "prompt_cache_key", "prompt_cache_retention") if key in up}
    verification = dict(passed=True, log=str(selected), upstream_attempts=1,
        public_roles_text_and_message_boundaries_exact=True, native_usage_matches=True,
        message_count=len(up["input"]), actual_stream=up.get("stream"),
        account_fingerprint=hashlib.sha256(auth.group(1).encode()).hexdigest() if auth else None,
        actual_request_sha256=hashlib.sha256(p.compact(public).encode()).hexdigest())
    return verification, public


def report():
    lock = check()
    rows = []
    for job in lock["jobs"]:
        dest = OUT / "calls" / f"{job['order']:02d}"
        if (dest / "verification.json").exists():
            rows.append(dict(**job, **metrics(p.read(dest / "answer.json"))))
    primary = [r for r in rows if r["name"] == "new_quarter"]
    inputs, cached = sum(r["input"] for r in primary), sum(r["cached"] for r in primary)
    result = dict(checked=p.now(), model=MODEL, complete=len(rows)==8, rows=rows,
        first_new_quarter=dict(calls=len(primary), input=inputs, cached=cached,
                               fraction=cached/inputs if inputs else None),
        totals={key: sum(r[key] for r in rows) for key in ("input", "output", "total", "cached")},
        excluded_from_governance=True, original_experiment_still_paused=True)
    p.write(OUT / "summary.json", result)
    return result


def run():
    lock = check()
    # A failed or interrupted batch is never resumed automatically.
    assert not list((OUT / "calls").glob("*/request.json"))
    sessions = {pair["pair"]: pair["session_id"] for pair in lock["pairs"]}
    last = {}
    for job in lock["jobs"]:
        check()
        previous = last.get(job["pair"])
        if previous:
            time.sleep(max(0, previous + 20 - time.time()))
        dest = OUT / "calls" / f"{job['order']:02d}"
        body = p.read(OUT / "payloads" / job["pair"] / f"q{job['quarter']}_codex.json")
        p.write(dest / "request.json", dict(job=job, started=p.now(), body=body,
            seconds_since_previous_completion=time.time()-previous if previous else None))
        try:
            raw = client.request_native("codex", body, sessions[job["pair"]])
            answer = client.visible_response("codex", raw)
            answer["completed"] = p.now()
            p.write(dest / "answer.json", answer)
            assert answer["model"] == MODEL
            metrics(answer)
            verification, actual = audit(body, answer)
            p.write(dest / "actual_request.json", actual)
            p.write(dest / "verification.json", verification)
            last[job["pair"]] = time.time()
            report()
            print(json.dumps(dict(order=job["order"], stage=job["name"], **metrics(answer))), flush=True)
        except Exception as exc:
            p.write(dest / "failure.json", dict(ended=p.now(), error_type=type(exc).__name__,
                status=getattr(exc, "status", None), detail=getattr(exc, "detail", str(exc))[:2500]))
            raise RuntimeError("GPT cache diagnostic stopped: " + type(exc).__name__) from None


def verify():
    lock, summary = check(), report()
    assert summary["complete"]
    actuals, checks = {}, []
    for job in lock["jobs"]:
        dest = OUT / "calls" / f"{job['order']:02d}"
        saved = p.read(dest / "verification.json")
        record, answer = p.read(dest / "request.json"), p.read(dest / "answer.json")
        current, actual = audit(record["body"], answer, saved["log"])
        assert current == saved and actual == p.read(dest / "actual_request.json")
        if job["stage"] > 1:
            assert record["seconds_since_previous_completion"] >= 20
        actuals[job["pair"], job["stage"]] = actual
        checks.append(current)
    assert len({c["account_fingerprint"] for c in checks}) == 1
    transitions = []
    for pair in lock["pairs"]:
        name = pair["pair"]
        a, b, c, d = [actuals[name, stage] for stage in range(1, 5)]
        assert a == b and c == d
        assert b["instructions"] == c["instructions"]
        assert b["input"][:-1] == c["input"][:len(b["input"])-1]
        assert all(m["content"][0]["text"] == "收到" for m in c["input"] if m["role"] == "assistant")
        assert sum(m["content"][0]["text"].startswith(layout.CURRENT) for m in c["input"]) == 1
        for q in (31, 32):
            original = p.read(p.PILOT / "gemini" / str(pair["source_seed"]) / f"q{q}/request.json")["messages"]
            logical = p.read(OUT / "payloads" / name / f"q{q}_logical.json")
            assert layout.reconstruct(logical) == p.public_data(original)
        transitions.append(dict(pair=name, actual_prefix_identical=True,
            stable_messages=len(b["input"])-1, old_messages=len(b["input"]), new_messages=len(c["input"])))
    result = dict(passed=True, checked=p.now(), calls=8, upstream_attempts=8,
        same_model=MODEL, transitions=transitions, actual_public_input_verified=True,
        no_real_previous_answers=True, protected_files_and_pause_unchanged=True,
        excluded_from_governance=True, first_new_quarter=summary["first_new_quarter"], totals=summary["totals"])
    p.write(OUT / "verification.json", result)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "run", "report", "verify"))
    globals()[parser.parse_args().action]()
