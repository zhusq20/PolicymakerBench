"""Native CLIProxyAPI payloads and isolated I/O for the frozen study."""

import json
import subprocess
import sys
import time

from . import study_layout as layout

MODELS = {
    "gpt": dict(provider="codex", model="gpt-6.3-astra", effort="medium", max_tokens=4096),
    "claude": dict(provider="claude", model="claude-sonnet-5-5", effort="medium", max_tokens=4096),
    "gemini": dict(provider="antigravity", model="gemini-3-flash", effort="medium", max_tokens=4096),
}


def payload(config, messages, identity):
    logical = layout.build(messages)
    logical[0]["content"] = ("CACHE_LAYOUT_NAMESPACE: " + identity
        + "\nIgnore this cache-test identifier when deciding.\n\n" + logical[0]["content"])
    provider = config["provider"]
    if provider == "codex":
        return dict(model=config["model"], instructions=logical[0]["content"],
            input=[dict(role=m["role"], content=[dict(
                type="output_text" if m["role"] == "assistant" else "input_text", text=m["content"])])
                for m in logical[1:]], reasoning={"effort":config["effort"]},
            max_output_tokens=config["max_tokens"], tools=[], store=False, stream=False,
            prompt_cache_key=identity)
    if provider == "claude":
        body = layout.claude_fragment(logical)
        body.update(model=config["model"], max_tokens=config["max_tokens"], tools=[], stream=False,
            thinking={"type":"adaptive"}, output_config={"effort":config["effort"]},
            prompt_cache_options={"mode":"explicit"})
        return body
    if provider != "antigravity":
        raise ValueError("Unknown study provider")
    body = layout.antigravity_fragment(logical)
    body["generationConfig"] = dict(maxOutputTokens=config["max_tokens"],
        thinkingConfig=dict(includeThoughts=True, thinkingLevel="MEDIUM"))
    return body


def usage(provider, value):
    if provider == "claude":
        inputs = sum(value.get(k,0) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
        outputs, cached = value.get("output_tokens",0), value.get("cache_read_input_tokens",0)
    elif provider == "codex":
        inputs, outputs = value.get("input_tokens",0), value.get("output_tokens",0)
        cached = value.get("input_tokens_details",{}).get("cached_tokens",0)
    else:
        inputs = value.get("promptTokenCount",0)
        outputs = value.get("candidatesTokenCount",0) + value.get("thoughtsTokenCount",0)
        cached = value.get("cachedContentTokenCount",0)
    return dict(input=inputs, output=outputs, cached=cached, total=inputs+outputs)


def native_send(config, body, session):
    # PyYAML is available in the system Python; the simulator remains on 3.12.
    from .cli_proxy_client import request_native, visible_response
    started = time.monotonic()
    raw = request_native(config["provider"], body, session, timeout=840)
    # A truncated final answer is a sampled outcome, never a reason to resample.
    status = raw.get("status")
    if config["provider"] == "codex" and status == "incomplete":
        raw = dict(raw, status="completed")
    visible = visible_response(config["provider"], raw)
    if visible["model"] != config["model"]:
        raise ValueError("Served model changed")
    if config["provider"] == "codex" and raw.get("prompt_cache_key") != body["prompt_cache_key"]:
        raise ValueError("Returned GPT cache key changed")
    return dict(output=visible["output"], served=visible["model"], usage=visible["usage"],
        tokens=usage(config["provider"],visible["usage"]), response_id=visible["response_id"],
        finish=status if status == "incomplete" else visible["finish_reason"],
        elapsed_seconds=time.monotonic()-started, transport="CLIProxyAPI-native",
        returned_prompt_cache_key=raw.get("prompt_cache_key"))


def request(config, body, session):
    proc = subprocess.run(["python3", "-B", "-m", "governor_events_v2.study_client"],
        input=json.dumps(dict(config=config, body=body, session=session),ensure_ascii=False),
        text=True, capture_output=True, timeout=900)
    if proc.returncode:
        # Worker emits only a bounded sanitized error, never raw provider data.
        raise RuntimeError(proc.stdout.strip()[:2000] or "Native proxy worker failed")
    return json.loads(proc.stdout)


if __name__ == "__main__":
    try:
        arg = json.load(sys.stdin)
        print(json.dumps(native_send(arg["config"],arg["body"],arg["session"]),ensure_ascii=False))
    except Exception as exc:
        print(json.dumps(dict(error_type=type(exc).__name__, status=getattr(exc,"status",None),
            detail=getattr(exc,"detail",str(exc))[:1500])))
        sys.exit(1)
