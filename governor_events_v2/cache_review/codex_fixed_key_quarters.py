"""Eight isolated fixed-key GPT requests across two saved quarter transitions."""

import argparse
import json
from pathlib import Path
import time
import uuid

from .. import cli_proxy_client as client
from . import codex_fixed_key_probe as fixed
from . import codex_layout_probe as old
from .codex_cache_route_audit import headers

p = old.p
OUT = p.HERE / "codex_fixed_key_quarters_results"


def previous_files():
    return {**fixed.previous_files(), **{
        str(f.relative_to(p.ROOT)): p.fingerprint(f)
        for f in fixed.OUT.rglob("*") if f.is_file()}}


def freeze():
    fixed.check()
    original_lock = old.check()
    assert not OUT.exists(), "Never overwrite an existing batch"
    pairs, payload_hashes = [], {}
    for original in original_lock["pairs"]:
        pair = dict(original, prompt_cache_key=str(uuid.uuid4()))
        pairs.append(pair)
        for quarter in (31, 32):
            source = old.OUT / "payloads" / pair["pair"] / f"q{quarter}_codex.json"
            body = p.read(source)
            assert "prompt_cache_key" not in body and body["model"] == old.MODEL
            body["prompt_cache_key"] = pair["prompt_cache_key"]
            path = OUT / "payloads" / pair["pair"] / f"q{quarter}.json"
            p.write(path, body)
            payload_hashes[str(path.relative_to(OUT))] = p.fingerprint(path)
    sources = [Path(__file__), Path(fixed.__file__), Path(client.__file__),
               p.HERE / "codex_cache_route_audit.py"]
    p.write(OUT / "lock.json", dict(created=p.now(), model=old.MODEL,
        max_requests=8, automatic_retries=0, minimum_same_pair_gap_seconds=20,
        pairs=pairs, jobs=original_lock["jobs"],
        source_sha256={str(f.relative_to(p.ROOT)): p.fingerprint(f) for f in sources},
        previous_sha256=previous_files(), payload_sha256=payload_hashes,
        only_added_body_field="prompt_cache_key",
        protocol="Same saved full q31/q32 public inputs, namespaces, X-Session-Id, model, medium effort and 4096 output limit as the original eight-call GPT batch. One fresh key per path, constant for its four calls. q31 first/repeat, q32 first/repeat. Existing CLIProxyAPI only.",
        primary="Cached-input fraction on first q32, per path and input-weighted aggregate; verify actual upstream body key, Session-Id and returned key.",
        stop="At most eight requests; no automatic retries or resume. Stop on failed/pending call, unexpected transformation or changed frozen files.",
        limitation="Two saved Gemini development trajectories, short gaps, q31 repeated once. No full-term or randomized concurrent control claim.",
        excluded_from_governance=True))
    check()
    print(json.dumps(dict(frozen=True, maximum_requests=8, model=old.MODEL)))


def check():
    fixed.check()
    lock = p.read(OUT / "lock.json")
    assert previous_files() == lock["previous_sha256"]
    for name, value in lock["source_sha256"].items():
        assert p.fingerprint(p.ROOT / name) == value
    for name, value in lock["payload_sha256"].items():
        assert p.fingerprint(OUT / name) == value
    assert len({pair["prompt_cache_key"] for pair in lock["pairs"]}) == 2
    for pair in lock["pairs"]:
        for q in (31, 32):
            body = p.read(OUT / "payloads" / pair["pair"] / f"q{q}.json")
            assert body["prompt_cache_key"] == pair["prompt_cache_key"]
            assert {k: v for k, v in body.items() if k != "prompt_cache_key"} == p.read(
                old.OUT / "payloads" / pair["pair"] / f"q{q}_codex.json")
    assert len(list((OUT / "calls").glob("*/request.json"))) <= 8
    return lock


def audit(job, body, answer, pair, saved_log=None):
    verified, actual = old.audit(body, answer, saved_log)
    previous = old.OUT / "calls" / f"{job['order']:02d}"
    assert {k: v for k, v in actual.items() if k != "prompt_cache_key"} == p.read(previous / "actual_request.json")
    assert verified["account_fingerprint"] == p.read(previous / "verification.json")["account_fingerprint"]
    text = Path(verified["log"]).read_text(errors="replace")
    incoming = headers(text.split("=== HEADERS ===", 1)[1].split("===", 1)[0])
    section = text.split("=== API REQUEST 1 ===", 1)[1].split("=== API RESPONSE", 1)[0]
    outgoing = headers(section.split("Headers:", 1)[1].split("Body:", 1)[0])
    assert incoming["x-session-id"] == pair["session_id"]
    key = pair["prompt_cache_key"]
    assert body["prompt_cache_key"] == actual["prompt_cache_key"] == outgoing["session-id"] == key
    completed = None
    response = text.split("=== API RESPONSE 1 ===", 1)[1].split("=== RESPONSE ===", 1)[0].split("Body:", 1)[1]
    for line in response.splitlines():
        if not line.startswith("data: "):
            continue
        try:
            event = json.loads(line[6:])
        except ValueError:
            continue
        if event.get("type") == "response.completed":
            completed = event["response"]
    assert completed and completed["prompt_cache_key"] == answer["returned_prompt_cache_key"] == key
    assert completed.get("prompt_cache_retention") == answer["returned_prompt_cache_retention"]
    verified.update(upstream_and_returned_keys_match=True, upstream_session_id_matches=True,
        previous_body_unchanged_except_cache_key=True, previous_account_and_incoming_session_unchanged=True,
        returned_prompt_cache_key=key, returned_prompt_cache_retention=completed.get("prompt_cache_retention"))
    return verified, actual


def report():
    lock, rows = check(), []
    for job in lock["jobs"]:
        d = OUT / "calls" / f"{job['order']:02d}"
        if (d / "verification.json").exists():
            answer = p.read(d / "answer.json")
            rows.append(dict(**job, **old.metrics(answer),
                cache_write_tokens=answer["usage"]["input_tokens_details"].get("cache_write_tokens"), keys_match=True))
    primary = [r for r in rows if r["name"] == "new_quarter"]
    inputs, cached = sum(r["input"] for r in primary), sum(r["cached"] for r in primary)
    result = dict(checked=p.now(), model=old.MODEL, complete=len(rows)==8, rows=rows,
        first_new_quarter=dict(calls=len(primary), input=inputs, cached=cached,
                               fraction=cached/inputs if inputs else None),
        totals={k: sum(r[k] for r in rows) for k in ("input", "output", "total", "cached")},
        excluded_from_governance=True, original_experiment_still_paused=True)
    p.write(OUT / "summary.json", result)
    return result


def run():
    lock = check()
    assert not list((OUT / "calls").glob("*/request.json")), "No retries or automatic resume"
    pairs = {pair["pair"]: pair for pair in lock["pairs"]}
    last = {}
    for job in lock["jobs"]:
        check()
        pair = pairs[job["pair"]]
        previous = last.get(job["pair"])
        if previous:
            time.sleep(max(0, previous+20-time.time()))
        body = p.read(OUT / "payloads" / job["pair"] / f"q{job['quarter']}.json")
        dest = OUT / "calls" / f"{job['order']:02d}"
        p.write(dest / "request.json", dict(job=job, started=p.now(), body=body,
            seconds_since_previous_completion=time.time()-previous if previous else None))
        try:
            raw = client.request_native("codex", body, pair["session_id"])
            answer = client.visible_response("codex", raw)
            answer.update(completed=p.now(), returned_prompt_cache_key=raw.get("prompt_cache_key"),
                          returned_prompt_cache_retention=raw.get("prompt_cache_retention"))
            p.write(dest / "answer.json", answer)
            verified, actual = audit(job, body, answer, pair)
            p.write(dest / "actual_request.json", actual)
            p.write(dest / "verification.json", verified)
            last[job["pair"]] = time.time()
            report()
            print(json.dumps(dict(order=job["order"], stage=job["name"], keys_match=True, **old.metrics(answer))), flush=True)
        except Exception as exc:
            p.write(dest / "failure.json", dict(ended=p.now(), error_type=type(exc).__name__,
                status=getattr(exc, "status", None), detail=getattr(exc, "detail", str(exc))[:2500]))
            raise RuntimeError("Fixed-key quarter test stopped: " + type(exc).__name__) from None


def verify():
    lock, summary = check(), report()
    assert summary["complete"]
    pairs = {pair["pair"]: pair for pair in lock["pairs"]}
    actuals, transitions = {}, []
    for job in lock["jobs"]:
        dest = OUT / "calls" / f"{job['order']:02d}"
        record, saved = p.read(dest / "request.json"), p.read(dest / "verification.json")
        assert record["body"] == p.read(OUT / "payloads" / job["pair"] / f"q{job['quarter']}.json")
        if job["stage"] > 1:
            assert record["seconds_since_previous_completion"] >= 20
        verified, actual = audit(job, record["body"], p.read(dest / "answer.json"), pairs[job["pair"]], saved["log"])
        assert verified == saved and actual == p.read(dest / "actual_request.json")
        actuals[job["pair"], job["stage"]] = actual
    for name, pair in pairs.items():
        a, b, c, d = [actuals[name, stage] for stage in range(1, 5)]
        assert a == b and c == d
        assert a["prompt_cache_key"] == c["prompt_cache_key"] == pair["prompt_cache_key"]
        assert b["instructions"] == c["instructions"]
        assert b["input"][:-1] == c["input"][:len(b["input"])-1]
        assert sum(m["content"][0]["text"].startswith(old.layout.CURRENT) for m in c["input"]) == 1
        assert all(m["content"][0]["text"] == "收到" for m in c["input"] if m["role"] == "assistant")
        transitions.append(dict(pair=name, stable_prefix_messages=len(b["input"])-1,
                                actual_prefix_identical=True, same_key_across_quarters=True))
    result = dict(passed=True, checked=p.now(), model=old.MODEL, requests=8, upstream_attempts=8,
        transitions=transitions, upstream_and_response_keys_verified=True,
        public_content_unchanged_except_new_quarter_data=True, previous_results_and_frozen_files_unchanged=True,
        excluded_from_governance=True, first_new_quarter=summary["first_new_quarter"], totals=summary["totals"])
    p.write(OUT / "verification.json", result)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "run", "report", "verify"))
    globals()[parser.parse_args().action]()
