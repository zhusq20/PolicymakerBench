"""Two live calls: identical minimal task through adapter then direct CLI."""

import argparse
import json
import os
from pathlib import Path
import time

from . import claude_cli_minimal_probe as direct
from . import layout_claude_recovery as recovery
from . import layout_claude_recovery_transport as adapter

p = recovery.p
OUT = p.HERE / "claude_same_prompt_results"
SYSTEM = "You are a helpful assistant."
PROMPT = "Reply with exactly OK."
FRAGMENT = {"system": [{"type": "text", "text": SYSTEM}],
            "messages": [{"role": "user", "content": [{"type": "text", "text": PROMPT}]}]}
ENV = {"CLAUDE_CODE_MAX_OUTPUT_TOKENS": "4096", "CLAUDE_CODE_PROMPT_CACHE_TTL": "5m",
       "CLAUDE_CODE_MESSAGES_PROMPT_CACHE_TTL": "5m", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
       "DISABLE_TELEMETRY": "1", "DISABLE_ERROR_REPORTING": "1"}


def configure():
    recovery.activate()
    recovery.check()
    assert not os.environ.get("ANTHROPIC_BASE_URL")
    os.environ.update(ENV)
    direct.OUT = OUT / "direct"


def freeze():
    configure()
    assert not (OUT / "lock.json").exists()
    # Zero external forwards. The original CLI's captured core parameters
    # establish that the output-limit environment setting is effective.
    if not (OUT / "preflight/adapter_status.json").exists():
        adapter.invoke(FRAGMENT, OUT / "preflight", direct.OUT / "workdir", live=False, existing_auth=True)
    dry = p.read(OUT / "preflight/adapter_status.json")
    assert dry["received"] == 1 and dry["forwarded"] == 0 and dry["cli_exit_code"] == 0
    cli = p.read(OUT / "preflight/actual_request.json")["original_cli_parameters"]
    assert cli["model"] == adapter.MODEL and cli["max_tokens"] == 4096
    assert cli["thinking"]["type"] == "adaptive"
    assert cli["output_config"] == {"effort": "medium"} and cli["stream"] is True
    sources = [Path(__file__), Path(direct.__file__), Path(adapter.__file__)]
    old = p.HERE / "claude_cli_minimal_results"
    lock = dict(created=p.now(), max_live_cli_invocations=2, order=["adapter", "direct"],
                system=SYSTEM, user=PROMPT, model=adapter.MODEL, effort="medium", env=ENV,
                fragment=FRAGMENT, original_cli_core_parameters=cli,
                code_sha256={str(f.relative_to(p.ROOT)): p.fingerprint(f) for f in sources},
                previous_minimal_result_sha256={str(f.relative_to(p.ROOT)): p.fingerprint(f) for f in old.glob("*.json")},
                excluded_from_governance=True,
                limits="Same supplied task, model, effort and output cap; CLI's native wrapper and adapter's body rewrite differ. Two calls cannot isolate every wire field or timing effect. No retries, extra samples or cache experiment resumption.")
    p.write(OUT / "lock.json", lock)
    check()
    print(json.dumps(dict(frozen=True, live_calls_planned=2, preflight_forwards=0)))


def check():
    recovery.check()
    lock = p.read(OUT / "lock.json")
    for field in ("code_sha256", "previous_minimal_result_sha256"):
        for path, digest in lock[field].items():
            assert p.fingerprint(p.ROOT / path) == digest
    return lock


def run():
    configure()
    check()
    assert not (OUT / "adapter/request.json").exists() and not (OUT / "direct/request.json").exists()
    p.write(OUT / "adapter/request.json", dict(started=p.now(), fragment=FRAGMENT, excluded_from_governance=True))
    start = time.monotonic()
    try:
        answer = adapter.invoke(FRAGMENT, OUT / "adapter", direct.OUT / "workdir", live=True)
        p.write(OUT / "adapter/answer.json", answer)
        outcome = "success"
    except Exception as exc:
        p.write(OUT / "adapter/failure.json", dict(completed=p.now(), error_type=type(exc).__name__))
        outcome = "failure"
    p.write(OUT / "adapter/completion.json", dict(completed=p.now(), outcome=outcome, elapsed_seconds=time.monotonic()-start))
    print(json.dumps(dict(path="adapter", outcome=outcome)), flush=True)
    # Continue to the independent direct control even if the adapter failed.
    # No repeat of the failed adapter request.
    check()
    direct.main()
    verify()


def verify():
    configure()
    lock = check()
    first = p.read(OUT / "adapter/actual_request.json")
    body = first["body"]
    assert body["system"] == FRAGMENT["system"] and body["messages"] == FRAGMENT["messages"]
    for key in ("model", "max_tokens", "output_config", "stream"):
        assert body[key] == lock["original_cli_core_parameters"][key]
    assert body["thinking"]["type"] == lock["original_cli_core_parameters"]["thinking"]["type"] == "adaptive"
    assert first["original_cli_parameters"] == lock["original_cli_core_parameters"]
    status = p.read(OUT / "adapter/adapter_status.json")
    assert status["received"] == status["forwarded"] == 1 and status["retry_requests"] == 0
    request = p.read(OUT / "direct/request.json")
    assert request["user_prompt"] == PROMPT
    assert request["args"][request["args"].index("--system-prompt")+1] == SYSTEM
    assert not request["adapter_used"] and not request["endpoint_override"]
    result = p.read(OUT / "direct/result.json")
    direct_success = result.get("subtype") == "success" and result.get("is_error") is False and result["exit_code"] == 0
    if direct_success:
        assert list(result["modelUsage"]) == [adapter.MODEL]
        assert result["num_turns"] == 1 and not result["permission_denials"]
        assert result["modelUsage"][adapter.MODEL]["maxOutputTokens"] == 4096
    answer = OUT / "adapter/answer.json"
    error = OUT / "adapter/upstream_error.json"
    verification = dict(checked=p.now(), passed=True, same_supplied_system_and_user=True,
                        same_model_effort_and_output_limit_verified=True, output_limit=4096,
                        order=["adapter", "direct"], live_cli_invocations=2,
                        adapter_upstream_attempts=1, adapter_status=status.get("upstream_status"),
                        adapter_success=answer.exists(),
                        adapter_error=p.read(error)["error"] if error.exists() else None,
                        direct_success=direct_success, direct_output=result.get("result"),
                        direct_elapsed_seconds=result["elapsed_seconds"],
                        direct_upstream_attempts_independently_observed=False,
                        full_native_bodies_identical=False,
                        original_cli_thinking=first["original_cli_parameters"]["thinking"],
                        adapter_forwarded_thinking=body["thinking"],
                        previous_results_and_formal_files_unchanged=True, excluded_from_governance=True)
    p.write(OUT / "verification.json", verification)
    print(json.dumps(verification, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "run", "verify"))
    {"freeze": freeze, "run": run, "verify": verify}[parser.parse_args().action]()
