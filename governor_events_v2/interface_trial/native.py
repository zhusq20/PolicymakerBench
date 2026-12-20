"""Native tool-call extraction; persist only public text, calls and usage."""

import json
import subprocess
import sys
import time

from .. import study_layout as layout
from .library import TOOL_NAME, schema

MODELS = {
    "gpt": dict(provider="codex", model="gpt-6.3-astra", effort="medium", max_tokens=4096),
    "claude": dict(provider="claude", model="claude-sonnet-5-5", effort="medium", max_tokens=4096),
    "gemini": dict(provider="antigravity", model="gemini-3-flash", effort="medium", max_tokens=4096),
}


def payload(config, messages, identity, arm):
    logical = layout.build(messages)
    provider = config["provider"]
    description = "Submit one complete policy using the existing instrument library. No trial execution or additional model turn."
    if provider == "codex":
        body = dict(model=config["model"], instructions=logical[0]["content"],
            input=[dict(role=m["role"], content=[dict(type="output_text" if m["role"] == "assistant" else "input_text", text=m["content"])]) for m in logical[1:]],
            reasoning=dict(effort=config["effort"]), max_output_tokens=config["max_tokens"],
            tools=[], store=False, stream=False, prompt_cache_key=identity)
        if arm == "tools":
            body["tools"] = [dict(type="function", name=TOOL_NAME, description=description, parameters=schema(), strict=False)]
            body["tool_choice"] = "auto"
    elif provider == "claude":
        body = layout.claude_fragment(logical)
        body.update(model=config["model"], max_tokens=config["max_tokens"], tools=[], stream=False,
            thinking=dict(type="adaptive"), output_config=dict(effort=config["effort"]), prompt_cache_options=dict(mode="explicit"))
        if arm == "tools":
            body["tools"] = [dict(name=TOOL_NAME, description=description, input_schema=schema())]
            body["tool_choice"] = dict(type="auto")
    else:
        body = layout.antigravity_fragment(logical)
        body["generationConfig"] = dict(maxOutputTokens=config["max_tokens"], thinkingConfig=dict(includeThoughts=True, thinkingLevel="MEDIUM"))
        if arm == "tools":
            body["tools"] = [dict(functionDeclarations=[dict(name=TOOL_NAME, description=description, parametersJsonSchema=schema())])]
            body["toolConfig"] = dict(functionCallingConfig=dict(mode="AUTO"))
    return body


def visible(provider, raw):
    calls, texts = [], []
    if provider == "codex":
        for item in raw.get("output", []):
            if item.get("type") == "message":
                texts.extend(p.get("text", "") for p in item.get("content", []) if p.get("type") == "output_text")
            elif item.get("type") == "function_call":
                calls.append(dict(name=item.get("name"), arguments=item.get("arguments")))
        model, finish, usage = raw.get("model"), raw.get("status"), raw.get("usage", {})
        inputs, outputs = usage.get("input_tokens", 0), usage.get("output_tokens", 0)
        cached = usage.get("input_tokens_details", {}).get("cached_tokens", 0)
    elif provider == "claude":
        for item in raw.get("content", []):
            if item.get("type") == "text":
                texts.append(item.get("text", ""))
            elif item.get("type") == "tool_use":
                calls.append(dict(name=item.get("name"), arguments=item.get("input")))
        model, finish, usage = raw.get("model"), raw.get("stop_reason"), raw.get("usage", {})
        inputs = sum(usage.get(k, 0) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
        outputs, cached = usage.get("output_tokens", 0), usage.get("cache_read_input_tokens", 0)
    else:
        candidates = raw.get("candidates", [])
        candidate = candidates[0] if len(candidates) == 1 else {}
        for item in candidate.get("content", {}).get("parts", []):
            if item.get("thought"):
                continue
            if "text" in item:
                texts.append(item["text"])
            if "functionCall" in item:
                call = item["functionCall"]
                calls.append(dict(name=call.get("name"), arguments=call.get("args")))
        model, finish, usage = raw.get("modelVersion"), candidate.get("finishReason"), raw.get("usageMetadata", {})
        inputs = usage.get("promptTokenCount", 0)
        outputs = usage.get("candidatesTokenCount", 0) + usage.get("thoughtsTokenCount", 0)
        cached = usage.get("cachedContentTokenCount", 0)
    return dict(output="".join(texts), calls=calls, served=model, finish=finish, usage=usage,
        tokens=dict(input=inputs, output=outputs, cached=cached, total=inputs+outputs))


def request(config, body, session):
    proc = subprocess.run(["python3", "-B", "-m", "governor_events_v2.interface_trial.native"],
        input=json.dumps(dict(config=config, body=body, session=session)),
        capture_output=True, text=True, timeout=900)
    if proc.returncode:
        raise RuntimeError(proc.stdout.strip()[:2000] or "Native proxy worker failed")
    return json.loads(proc.stdout)


if __name__ == "__main__":
    from ..cli_proxy_client import request_native
    try:
        args = json.load(sys.stdin)
        start = time.monotonic()
        raw = request_native(args["config"]["provider"], args["body"], args["session"], timeout=840)
        result = visible(args["config"]["provider"], raw)
        result["elapsed_seconds"] = time.monotonic() - start
        result["transport"] = "CLIProxyAPI-native"
        print(json.dumps(result))
    except Exception as exc:
        print(json.dumps(dict(error_type=type(exc).__name__, status=getattr(exc, "status", None),
            detail=getattr(exc, "detail", str(exc))[:1500])))
        sys.exit(1)
