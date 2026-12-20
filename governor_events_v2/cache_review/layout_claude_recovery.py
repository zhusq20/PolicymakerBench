"""User-authorized Claude recovery batch; old failed batch stays immutable."""

import argparse
import copy
import io
import json
from pathlib import Path
import secrets
import urllib.error

from . import layout_probe as probe
from . import layout_claude_recovery_transport as transport

p = probe.p
ORIGINAL = probe.OUT
OUT = p.HERE / "layout_claude_recovery_results"
base_check = probe.check


def check():
    lock = base_check()
    assert len(list((OUT / "claude/calls").glob("*/request.json"))) <= 8
    for name, digest in lock["previous_result_sha256"].items():
        assert p.fingerprint(ORIGINAL / name) == digest
    return lock


def activate():
    probe.OUT = OUT
    probe.claude = transport
    probe.check = check


def freeze():
    old = base_check()
    assert not (OUT / "lock.json").exists()
    lock = copy.deepcopy(old)
    lock.update(created=p.now(), max_requests=8, providers=["claude"],
                authorization="User explicitly requested inspecting the concrete Claude error and completing the isolated cache comparison if recovered.",
                stop="The first q31 call checks availability and is part of the 8-call batch. Continue only on verified success. Stop on any failure; no automatic retries.",
                previous_result_sha256={str(f.relative_to(ORIGINAL)): p.fingerprint(f)
                                        for f in ORIGINAL.rglob("*.json")},
                payload_sha256={}, headers={})
    for pair in lock["pairs"]:
        old_namespace = pair["namespace"]
        pair["namespace"] = secrets.token_hex(16)
        for quarter in (31, 32):
            logical = p.read(ORIGINAL / "payloads" / pair["pair"] / f"q{quarter}_logical.json")
            logical[0]["content"] = logical[0]["content"].replace(old_namespace, pair["namespace"], 1)
            for suffix, body in (("logical", logical), ("claude", probe.layout.claude_fragment(logical))):
                path = OUT / "payloads" / pair["pair"] / f"q{quarter}_{suffix}.json"
                p.write(path, body)
                lock["payload_sha256"][str(path.relative_to(OUT))] = p.fingerprint(path)
    for source in (Path(__file__), Path(transport.__file__)):
        lock["source_sha256"][str(source.relative_to(p.ROOT))] = p.fingerprint(source)
    p.write(OUT / "lock.json", lock)
    activate()
    check()
    print(json.dumps(dict(frozen=True, max_requests=8, old_results_preserved=True)))


def verify():
    lock = check()
    summary = probe.report("claude")
    assert summary["complete"]
    transitions = []
    actual = {}
    for job in lock["jobs"]:
        dest = probe.destination("claude", job)
        fragment = p.read(OUT / "payloads" / job["pair"] / f"q{job['quarter']}_claude.json")
        answer = p.read(dest / "answer.json")
        assert probe.claude_verify(job, fragment, answer) == p.read(dest / "verification.json")
        record = p.read(dest / "request.json")
        assert record["payload_sha256"] == p.fingerprint(OUT / "payloads" / job["pair"] / f"q{job['quarter']}_claude.json")
        if job["stage"] > 1:
            assert record["seconds_since_previous_completion"] >= 20
        actual[job["pair"], job["stage"]] = p.read(dest / "actual_request.json")["body"]
    for pair in lock["pairs"]:
        for quarter in (31, 32):
            logical = p.read(OUT / "payloads" / pair["pair"] / f"q{quarter}_logical.json")
            source = p.read(p.PILOT / "gemini" / str(pair["source_seed"]) / f"q{quarter}/request.json")["messages"]
            assert probe.layout.reconstruct(logical) == p.public_data(source)
        before, after = [actual[pair["pair"], stage] for stage in (2, 3)]
        assert before["system"] == after["system"]
        visible = lambda value: [(m["role"], m["content"][0]["text"]) for m in value["messages"]]
        old, new = visible(before), visible(after)
        assert new[:len(old)-1] == old[:-1]
        assert sum(text.startswith(probe.layout.CURRENT) for _, text in new) == 1
        assert all(text == "收到" for role, text in new if role == "assistant")
        transitions.append(dict(pair=pair["pair"], stable_prefix_messages=len(old)-1,
                                old_messages=len(old), new_messages=len(new), actual_prefix_exact=True))
    result = dict(passed=True, checked=p.now(), completed_calls=8, transitions=transitions,
                  first_new_quarter=summary["first_new_quarter"], totals=summary["totals"],
                  actual_content_and_markers_verified=True, old_results_and_formal_files_unchanged=True,
                  excluded_from_governance=True)
    p.write(OUT / "verification.json", result)
    print(json.dumps(result, ensure_ascii=False, indent=2))


def test_error_capture():
    raw = json.dumps({"type": "error", "error": {"type": "rate_limit_error",
                     "message": "quota secret-test someone@example.com"}}).encode()
    exc = urllib.error.HTTPError("https://api.anthropic.com/v1/messages", 429, "limited",
                                {"Retry-After": "10", "Set-Cookie": "private"}, io.BytesIO(raw))
    value = transport.capture_error(exc, {"Authorization": "Bearer secret-test"})
    assert value["headers"] == {"retry-after": "10"}
    assert "secret-test" not in json.dumps(value) and "someone@example.com" not in json.dumps(value)
    print("Offline error capture/redaction check passed; no network request.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "run", "verify", "check", "test"))
    action = parser.parse_args().action
    if action == "freeze":
        freeze()
    elif action == "test":
        test_error_capture()
    else:
        activate()
        if action == "run":
            probe.run("claude")
        elif action == "verify":
            verify()
        else:
            check()
            print("Frozen recovery and original results unchanged.")
