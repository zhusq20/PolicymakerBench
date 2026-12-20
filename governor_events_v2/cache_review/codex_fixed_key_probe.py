"""Two identical full prompts; only add a fixed cache key to the saved request."""

import argparse
import json
from pathlib import Path
import time
import uuid

from .. import cli_proxy_client as client
from . import codex_layout_probe as old
from .codex_cache_route_audit import headers

p = old.p
OUT = p.HERE / "codex_fixed_key_results"


def previous_files():
    return {str(f.relative_to(p.ROOT)): p.fingerprint(f)
            for directory in (old.OUT, p.HERE / "codex_cache_route_diagnosis")
            for f in directory.rglob("*") if f.is_file()}


def freeze():
    lock = old.check()
    assert not OUT.exists(), "Never overwrite a recorded probe"
    original = p.read(old.OUT / "payloads/pair1/q31_codex.json")
    assert "prompt_cache_key" not in original and original["model"] == old.MODEL
    body = dict(original, prompt_cache_key=str(uuid.uuid4()))
    p.write(OUT / "payload.json", body)
    sources = [Path(__file__), Path(client.__file__), p.HERE / "codex_cache_route_audit.py"]
    frozen = dict(created=p.now(), max_requests=2, automatic_retries=0,
        source_seed=6550100, quarter=31, model=old.MODEL,
        session_id=lock["pairs"][0]["session_id"],
        only_added_body_field="prompt_cache_key", original_payload="payloads/pair1/q31_codex.json",
        minimum_gap_seconds=20, payload_sha256=p.fingerprint(OUT / "payload.json"),
        previous_sha256=previous_files(),
        source_sha256={str(f.relative_to(p.ROOT)): p.fingerprint(f) for f in sources},
        protocol="Reuse the exact prior full prompt, namespace, X-Session-Id and parameters; add one fresh key and use the identical body for both requests. Stop on failure or unexpected transformation. No governance simulation.",
        primary="Confirm requested/upstream/returned keys are identical, then measure second-call cached input.",
        limitation="One old-quarter repeat pair. Not a cross-quarter or randomized concurrent control test.")
    p.write(OUT / "lock.json", frozen)
    check()
    print(json.dumps(dict(frozen=True, max_requests=2, model=old.MODEL)))


def check():
    old.check()
    lock = p.read(OUT / "lock.json")
    assert previous_files() == lock["previous_sha256"]
    for f, fingerprint in lock["source_sha256"].items():
        assert p.fingerprint(p.ROOT / f) == fingerprint
    assert p.fingerprint(OUT / "payload.json") == lock["payload_sha256"]
    body = p.read(OUT / "payload.json")
    assert {k: v for k, v in body.items() if k != "prompt_cache_key"} == p.read(old.OUT / lock["original_payload"])
    assert len(list((OUT / "calls").glob("*/request.json"))) <= 2
    return lock


def audit(body, answer, lock, saved_log=None):
    verified, actual = old.audit(body, answer, saved_log)
    assert actual["prompt_cache_key"] == body["prompt_cache_key"]
    previous_actual = p.read(old.OUT / "calls/01/actual_request.json")
    assert {k: v for k, v in actual.items() if k != "prompt_cache_key"} == previous_actual
    assert verified["account_fingerprint"] == p.read(old.OUT / "calls/01/verification.json")["account_fingerprint"]
    text = Path(verified["log"]).read_text(errors="replace")
    incoming = headers(text.split("=== HEADERS ===", 1)[1].split("===", 1)[0])
    section = text.split("=== API REQUEST 1 ===", 1)[1].split("=== API RESPONSE", 1)[0]
    outgoing = headers(section.split("Headers:", 1)[1].split("Body:", 1)[0])
    assert incoming["x-session-id"] == lock["session_id"]
    assert outgoing["session-id"] == body["prompt_cache_key"]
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
    assert completed and completed["prompt_cache_key"] == body["prompt_cache_key"]
    assert answer["returned_prompt_cache_key"] == completed["prompt_cache_key"]
    assert answer["returned_prompt_cache_retention"] == completed.get("prompt_cache_retention")
    verified.update(upstream_key_matches=True, upstream_session_id_matches=True,
        returned_key_matches=True, incoming_session_unchanged=True,
        previous_body_unchanged_except_cache_key=True, same_previous_account=True,
        returned_prompt_cache_key=completed["prompt_cache_key"],
        returned_prompt_cache_retention=completed.get("prompt_cache_retention"))
    return verified, actual


def report():
    check()
    rows = []
    for order in (1, 2):
        d = OUT / "calls" / f"{order:02d}"
        if (d / "verification.json").exists():
            answer = p.read(d / "answer.json")
            rows.append(dict(order=order, **old.metrics(answer),
                cache_write_tokens=answer["usage"]["input_tokens_details"].get("cache_write_tokens"),
                keys_match=True))
    result = dict(checked=p.now(), complete=len(rows)==2, model=old.MODEL, rows=rows,
        totals={key: sum(r[key] for r in rows) for key in ("input", "output", "total", "cached")},
        excluded_from_governance=True, original_experiment_still_paused=True)
    p.write(OUT / "summary.json", result)
    return result


def run():
    lock = check()
    assert not list((OUT / "calls").glob("*/request.json")), "No automatic resume or retries"
    body = p.read(OUT / "payload.json")
    previous = None
    for order in (1, 2):
        check()
        if previous:
            time.sleep(max(0, previous+20-time.time()))
        dest = OUT / "calls" / f"{order:02d}"
        p.write(dest / "request.json", dict(order=order, started=p.now(), body=body,
            seconds_since_previous_completion=time.time()-previous if previous else None))
        try:
            raw = client.request_native("codex", body, lock["session_id"])
            answer = client.visible_response("codex", raw)
            answer.update(completed=p.now(), returned_prompt_cache_key=raw.get("prompt_cache_key"),
                          returned_prompt_cache_retention=raw.get("prompt_cache_retention"))
            p.write(dest / "answer.json", answer)
            verified, actual = audit(body, answer, lock)
            p.write(dest / "actual_request.json", actual)
            p.write(dest / "verification.json", verified)
            previous = time.time()
            report()
            print(json.dumps(dict(order=order, keys_match=True, **old.metrics(answer))), flush=True)
        except Exception as exc:
            p.write(dest / "failure.json", dict(ended=p.now(), error_type=type(exc).__name__,
                status=getattr(exc, "status", None), detail=getattr(exc, "detail", str(exc))[:2500]))
            raise RuntimeError("Fixed-key probe stopped: " + type(exc).__name__) from None


def verify():
    lock, summary = check(), report()
    assert summary["complete"]
    actuals = []
    for order in (1, 2):
        dest = OUT / "calls" / f"{order:02d}"
        saved = p.read(dest / "verification.json")
        request = p.read(dest / "request.json")
        assert request["body"] == p.read(OUT / "payload.json")
        if order == 2:
            assert request["seconds_since_previous_completion"] >= 20
        verified, actual = audit(request["body"], p.read(dest / "answer.json"), lock, saved["log"])
        assert verified == saved and actual == p.read(dest / "actual_request.json")
        actuals.append(actual)
    assert actuals[0] == actuals[1]
    result = dict(passed=True, checked=p.now(), model=old.MODEL, requests=2, upstream_attempts=2,
        requested_upstream_and_returned_keys_match=True, two_upstream_bodies_identical=True,
        only_original_body_change="prompt_cache_key", same_previous_account=True,
        previous_results_and_frozen_files_unchanged=True, excluded_from_governance=True,
        second_request=summary["rows"][1], totals=summary["totals"])
    p.write(OUT / "verification.json", result)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "run", "verify", "report"))
    globals()[parser.parse_args().action]()
