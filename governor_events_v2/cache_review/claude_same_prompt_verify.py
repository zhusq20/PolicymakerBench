"""Offline audit; do not infer the live request cap from modelUsage metadata."""

from datetime import datetime
import json

from . import claude_same_prompt_probe as probe


def main():
    probe.configure()
    lock = probe.check()
    p, out = probe.p, probe.OUT
    first = p.read(out / "adapter/actual_request.json")
    body = first["body"]
    assert body["system"] == probe.FRAGMENT["system"] and body["messages"] == probe.FRAGMENT["messages"]
    assert first["original_cli_parameters"] == lock["original_cli_core_parameters"]
    for key in ("model", "max_tokens", "output_config", "stream"):
        assert body[key] == lock["original_cli_core_parameters"][key]
    assert body["thinking"]["type"] == first["original_cli_parameters"]["thinking"]["type"] == "adaptive"
    status = p.read(out / "adapter/adapter_status.json")
    assert status["received"] == status["forwarded"] == 1 and status["retry_requests"] == 0
    assert status["upstream_status"] == 429 and not (out / "adapter/answer.json").exists()
    error = p.read(out / "adapter/upstream_error.json")
    assert error["error"]["type"] == "rate_limit_error"
    request = p.read(out / "direct/request.json")
    args = request["args"]
    assert request["user_prompt"] == probe.PROMPT
    assert args[args.index("--system-prompt")+1] == probe.SYSTEM
    assert args[args.index("--model")+1] == body["model"]
    assert args[args.index("--effort")+1] == body["output_config"]["effort"]
    assert not request["adapter_used"] and not request["endpoint_override"]
    direct = p.read(out / "direct/result.json")
    assert direct["exit_code"] == 0 and not direct["is_error"] and direct["subtype"] == "success"
    assert direct["result"] == "OK" and direct["num_turns"] == 1 and not direct["permission_denials"]
    assert list(direct["modelUsage"]) == [body["model"]]
    dry = p.read(out / "preflight/adapter_status.json")
    assert dry["forwarded"] == 0 and dry["response_source"] == "synthetic_dry_run_fixture"
    assert p.read(out / "preflight/actual_request.json")["original_cli_parameters"]["max_tokens"] == 4096
    completion = p.read(out / "adapter/completion.json")
    gap = (datetime.fromisoformat(request["started"])-datetime.fromisoformat(completion["completed"])).total_seconds()
    usage = direct["usage"]
    total = sum(usage[k] for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens"))
    result = dict(
        checked=p.now(), audit_passed=True, same_supplied_system_and_user_verified=True,
        same_model_and_effort_verified=True, live_cli_invocations=2, order=["adapter", "direct"],
        adapter_status=429, adapter_upstream_attempts=1, adapter_error=error["error"],
        direct_success=True, direct_output="OK", direct_elapsed_seconds=direct["elapsed_seconds"],
        seconds_between_adapter_completion_and_direct_start=gap,
        requested_output_limit=4096, original_cli_limit_verified_in_local_capture=True,
        direct_live_request_intercepted=False, direct_reported_model_maxOutputTokens=direct["modelUsage"][body["model"]]["maxOutputTokens"],
        live_wire_output_limits_independently_verified_equal=False,
        original_cli_thinking=first["original_cli_parameters"]["thinking"],
        adapter_forwarded_thinking=body["thinking"],
        full_native_bodies_identical=False, known_successful_usage_tokens=total,
        adapter_failed_request_usage=None, previous_results_and_formal_files_unchanged=True,
        excluded_from_governance=True,
        verifier_amendment="The frozen verifier incorrectly equated modelUsage.maxOutputTokens with the request max_tokens. Local capture is 4096, but direct response metadata is 128000. Keep this distinction explicit; no rerun or modification of frozen code.",
        conclusion="The same minimal supplied task fails via the adapter and succeeds immediately via direct CLI. This points to the adapter path as a whole; body wrapping, parameter/header/transport differences and timing have not been isolated individually.")
    p.write(out / "verification_offline.json", result)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
