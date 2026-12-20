"""Read-only cache-routing audit of the eight saved GPT requests."""

import hashlib
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import urlsplit

import yaml

from . import codex_layout_probe as probe

p = probe.p
OUT = p.HERE / "codex_cache_route_diagnosis"
SOURCE = Path("/tmp/claude-1015/s/179264398812/scratchpad/dl_cliproxy/repo")
TAG = "v8.1.17"


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def headers(text):
    result = {}
    for line in text.splitlines():
        key, separator, value = line.strip().partition(":")
        if separator:
            result[key.strip().lower()] = value.strip()
    return result


def main():
    assert not OUT.exists(), "Preserve previous diagnosis"
    lock = probe.check()
    prior_hashes = {str(f.relative_to(probe.OUT)): p.fingerprint(f)
                    for f in probe.OUT.rglob("*") if f.is_file()}
    cfg = yaml.safe_load(Path(lock["proxy_config"]).read_text())
    rows, bodies, incoming_sessions = [], {}, {}
    for job in lock["jobs"]:
        dest = probe.OUT / "calls" / f"{job['order']:02d}"
        verification = p.read(dest / "verification.json")
        logfile = Path(verification["log"])
        text = logfile.read_text(errors="replace")
        incoming = headers(text.split("=== HEADERS ===", 1)[1].split("===", 1)[0])
        section = text.split("=== API REQUEST 1 ===", 1)[1].split("=== API RESPONSE", 1)[0]
        upstream_headers = headers(section.split("Headers:", 1)[1].split("Body:", 1)[0])
        body = json.loads(section.split("Body:", 1)[1].strip())
        endpoint = re.findall(r"https?://[^\s]+", section.split("Headers:", 1)[0])[0]
        parsed = urlsplit(endpoint)
        assert parsed.hostname == "chatgpt.com" and parsed.path == "/backend-api/codex/responses"
        raw_response = text.split("=== API RESPONSE 1 ===", 1)[1].split("=== RESPONSE ===", 1)[0].split("Body:", 1)[1]
        completed = None
        for line in raw_response.splitlines():
            if not line.startswith("data: "):
                continue
            try:
                event = json.loads(line[6:])
            except ValueError:
                continue
            if event.get("type") == "response.completed":
                completed = event["response"]
        assert completed and completed["id"] == p.read(dest / "answer.json")["response_id"]
        assert body["model"] == completed["model"] == probe.MODEL
        assert completed["usage"] == p.read(dest / "answer.json")["usage"]
        cache_key = completed["prompt_cache_key"]
        assert isinstance(cache_key, str) and cache_key
        incoming_sessions.setdefault(job["pair"], set()).add(incoming["x-session-id"])
        bodies[job["pair"], job["stage"]] = body
        rows.append(dict(**job, log=str(logfile), log_sha256=p.fingerprint(logfile),
            proxy_version=re.search(r"^Version: (.+)$", text, re.M).group(1),
            endpoint=f"https://{parsed.hostname}{parsed.path}",
            incoming_session_sha256=digest(incoming["x-session-id"]),
            upstream_session_headers={key: upstream_headers[key] for key in (
                "x-session-id", "session-id", "session_id", "conversation-id",
                "conversation_id", "x-client-request-id") if key in upstream_headers},
            upstream_cache_fields={key: value for key, value in body.items() if "cache" in key},
            returned_prompt_cache_key_sha256=digest(cache_key),
            returned_prompt_cache_retention=completed.get("prompt_cache_retention"),
            returned_cache_options=completed.get("prompt_cache_options"),
            account_fingerprint=verification["account_fingerprint"],
            upstream_account_header_sha256=digest(upstream_headers["chatgpt-account-id"]),
            routing_hint=upstream_headers.get("x-codex-routing-hint"),
            service_tier=completed.get("service_tier"),
            upstream_header_names=sorted(upstream_headers),
            upstream_nonsecret_headers_sha256=digest(p.compact({
                k: v for k, v in upstream_headers.items()
                if k not in ("authorization", "chatgpt-account-id", "cookie")})),
            upstream_attempts=len(re.findall(r"=== API REQUEST \d+ ===", text)),
            cached_tokens=completed["usage"]["input_tokens_details"]["cached_tokens"],
            cache_write_tokens=completed["usage"]["input_tokens_details"].get("cache_write_tokens")))
    assert all(len(values) == 1 for values in incoming_sessions.values())
    assert len({row["account_fingerprint"] for row in rows}) == 1
    assert len({row["returned_prompt_cache_key_sha256"] for row in rows}) == 8
    for pair in incoming_sessions:
        assert bodies[pair, 1] == bodies[pair, 2]
        assert bodies[pair, 3] == bodies[pair, 4]
    source_files = (
        "internal/runtime/executor/codex_executor_request.go",
        "internal/runtime/executor/codex_executor_execute.go",
        "internal/runtime/executor/helps/derived_session.go",
        "internal/translator/codex/openai/responses/codex_openai-responses_request.go",
        "sdk/cliproxy/auth/selector.go",
    )
    commit = subprocess.check_output(["git", "rev-parse", TAG+"^{commit}"], cwd=SOURCE, text=True).strip()
    sources = []
    for filename in source_files:
        data = subprocess.check_output(["git", "show", TAG+":"+filename], cwd=SOURCE)
        assert hashlib.sha256(data).hexdigest() == p.fingerprint(SOURCE / filename)
        sources.append(dict(file=filename, sha256=hashlib.sha256(data).hexdigest(),
            url=f"https://github.com/router-for-me/CLIProxyAPI/blob/{TAG}/{filename}"))
    result = dict(checked=p.now(), inference_calls_this_audit=0, model=probe.MODEL,
        live_config_changed=False, proxy_restarted=False, formal_resumed=False,
        source_tag=TAG, source_commit=commit, sources=sources,
        config_sha256=p.fingerprint(Path(lock["proxy_config"])),
        config_routing=cfg.get("routing"), config_requests=cfg.get("requests"),
        configured_payload_rules_present=bool(cfg.get("payload")),
        configured_model_aliases_present=bool(cfg.get("oauth-model-alias")),
        rows=rows,
        findings=dict(same_credential_all_calls=True, exact_repeats_same_upstream_body=True,
            same_incoming_session_within_each_path=True,
            upstream_cache_key_and_session_headers_absent=all(not r["upstream_cache_fields"] and not r["upstream_session_headers"] for r in rows),
            distinct_returned_cache_keys=8,
            hypothesis="Missing stable upstream cache identity is the leading explanation; a fixed-key controlled request is still needed to establish causality.",
            boundary="ChatGPT Codex subscription backend is not the public Responses API; API cache-key and retention documentation alone does not prove backend behavior."))
    probe.check()
    assert prior_hashes == {str(f.relative_to(probe.OUT)): p.fingerprint(f)
                           for f in probe.OUT.rglob("*") if f.is_file()}
    result["previous_cache_results_and_paused_files_unchanged"] = True
    p.write(OUT / "observations.json", result)
    p.write(OUT / "proposed_probe.json", dict(
        status="not_executed", model=probe.MODEL, reasoning_effort="medium",
        maximum_requests=2, original_layout_and_public_data_unchanged=True,
        change="Add a fresh, fixed prompt_cache_key to both identical full-input requests; retain the existing per-path X-Session-Id.",
        required_checks=["actual upstream prompt_cache_key equals requested value",
                         "actual upstream Session-Id equals requested value",
                         "both response cache keys equal requested value",
                         "record cached_tokens and cache_write_tokens without assuming a hit"],
        stop="No automatic retry; stop on first failed or unexpectedly transformed request; no governance continuation.",
        excluded_changes=["model", "prompt layout", "instructions location", "TTL", "cache breakpoints", "live proxy configuration"]))
    print(json.dumps(dict(saved=str(OUT), inference_calls=0, distinct_returned_cache_keys=8,
                          same_credential=True, protected_files_unchanged=True), indent=2))


if __name__ == "__main__":
    main()
