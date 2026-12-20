"""Offline audit of the frozen layout run stopped by Claude HTTP 429.

No inference, retry, or changes to the original runner or frozen plan.
Claude's missing cache measurement is explicitly unknown, never zero.
"""

import hashlib
import json

from . import layout_probe as probe


def verify():
    lock = probe.check()
    p, out, layout = probe.p, probe.OUT, probe.layout
    summaries = {model: probe.report(model) for model in probe.MODELS}
    assert summaries["gemini"]["complete"]
    assert summaries["claude"]["verified_calls"] == 0
    assert summaries["claude"]["requests_attempted"] == 1
    transitions = []
    for pair in lock["pairs"]:
        previous = None
        for quarter in (31, 32):
            logical = p.read(out / "payloads" / pair["pair"] / f"q{quarter}_logical.json")
            source = p.read(p.PILOT / "gemini" / str(pair["source_seed"]) / f"q{quarter}/request.json")["messages"]
            assert layout.reconstruct(logical) == p.public_data(source)
            if previous is not None:
                assert logical[:len(previous)-1] == previous[:-1]
            previous = logical
            fragment = p.read(out / "payloads" / pair["pair"] / f"q{quarter}_claude.json")
            assert fragment == layout.claude_fragment(logical)
            messages = fragment["messages"]
            markers = [i for i, message in enumerate(messages) if "cache_control" in message["content"][0]]
            stable = [i for i, message in enumerate(messages[:-1]) if message["role"] == "user"]
            assert markers == stable[-2:]
            assert all(messages[i]["content"][0]["cache_control"] == {"type": "ephemeral", "ttl": "5m"} for i in markers)
            assert "cache_control" not in messages[-1]["content"][0]

    actual = {}
    for job in lock["jobs"]:
        dest = probe.destination("gemini", job)
        answer, saved = p.read(dest / "answer.json"), p.read(dest / "verification.json")
        data = (out / "payloads" / job["pair"] / f"q{job['quarter']}_gemini.json").read_bytes()
        assert probe.gemini_verify(job, lock, data, answer, saved["log"]) == saved
        record = p.read(dest / "request.json")
        assert record["payload_sha256"] == hashlib.sha256(data).hexdigest()
        if job["stage"] > 1:
            assert record["seconds_since_previous_completion"] >= 20
        actual[job["pair"], job["stage"]] = probe.c.load_log(saved["log"])[2]["request"]

    for pair in lock["pairs"]:
        old, new = [actual[pair["pair"], stage] for stage in (2, 3)]
        assert old["systemInstruction"] == new["systemInstruction"]
        before, after = old["contents"], new["contents"]
        assert after[:len(before)-1] == before[:-1]
        assert before[-1]["parts"][0]["text"].startswith(layout.CURRENT)
        assert after[-1]["parts"][0]["text"].startswith(layout.CURRENT)
        assert sum(m["parts"][0]["text"].startswith(layout.CURRENT) for m in after) == 1
        assert all(m["parts"] == [{"text": "收到"}] for m in after if m["role"] == "model")
        transitions.append(dict(pair=pair["pair"], old_messages=len(before), new_messages=len(after),
                                stable_prefix_messages=len(before)-1, actual_stable_prefix_exact=True))

    job = lock["jobs"][0]
    dest = probe.destination("claude", job)
    status = p.read(dest / "adapter_status.json")
    assert status["received"] == status["forwarded"] == 1
    assert status["retry_requests"] == status["blocked_other_requests"] == 0
    assert status["upstream_status"] == 429 and status["error_type"] == "HTTPError"
    assert not (dest / "answer.json").exists() and not (dest / "native_response.json").exists()
    fragment = p.read(out / "payloads" / job["pair"] / "q31_claude.json")
    expected = dict(model=probe.claude.MODEL, system=fragment["system"], messages=fragment["messages"],
                    tools=[], max_tokens=4096, thinking={"type": "adaptive"},
                    output_config={"effort": "medium"}, stream=True)
    captured = p.read(dest / "actual_request.json")
    assert captured["body"] == expected and captured["live_forwarding"]
    assert captured["fixed_target"] == "https://api.anthropic.com/v1/messages"
    assert p.read(dest / "request.json")["payload_sha256"] == p.fingerprint(out / "payloads" / job["pair"] / "q31_claude.json")
    assert len(list((out / "claude" / "calls").glob("*/request.json"))) == 1

    result = dict(
        checked=p.now(), audit_passed=True, experiment_complete=False,
        actual_upstream_attempts=9, successful_responses=8, failed_requests=1,
        gemini=dict(complete=True, actual_messages_and_usage_verified=True,
                    first_new_quarter=summaries["gemini"]["first_new_quarter"], transitions=transitions),
        claude=dict(complete=False, upstream_status=429, retries=0, cache_fraction=None,
                    q31_forwarded_body_and_two_5m_markers_verified=True,
                    q32_frozen_payload_markers_verified_offline_only=True,
                    service_acceptance_of_layout_and_cache_behavior_verified=False,
                    error_body_and_retry_after_not_recorded=True),
        known_usage_totals=summaries["gemini"]["totals"], failed_claude_request_usage=None,
        all_frozen_public_inputs_reconstruct_exactly=True,
        original_frozen_files_and_pause_unchanged=True, excluded_from_governance=True,
        interpretation="This audits the partial result without relaxing the frozen stop rule. Claude's 429 is not a cache miss; its cache behavior remains unmeasured.")
    p.write(out / "partial_verification.json", result)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    verify()
