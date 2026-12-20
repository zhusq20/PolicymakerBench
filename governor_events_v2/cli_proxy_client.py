"""Native HTTP client for the user's existing CLIProxyAPI instances.

No local forwarding server, direct model-service requests, or CLI fallback.
Payloads are passed as supplied; callers own provider-native formatting.
"""

import json
from pathlib import Path
import re
import urllib.error
import urllib.request
import yaml

ROUTES = Path(__file__).with_name("cli_proxy_routes.json")


class ProxyError(RuntimeError):
    def __init__(self, status, detail):
        self.status, self.detail = status, detail
        super().__init__(f"CLIProxyAPI returned HTTP {status}")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def connection(provider):
    route = json.loads(ROUTES.read_text())["routes"][provider]
    config = yaml.safe_load(Path(route["config"]).read_text())
    server = config.get("server", config)
    assert server["host"] in ("127.0.0.1", "localhost") and server["port"] == route["port"]
    key = config.get("access", config)["api-keys"][0]
    return route, config, key, f"http://127.0.0.1:{route['port']}"


def models(provider):
    _, _, key, base = connection(provider)
    request = urllib.request.Request(base + "/v1/models", headers={"Authorization": "Bearer " + key})
    with urllib.request.build_opener(NoRedirect()).open(request, timeout=15) as response:
        return json.load(response)["data"]


def request_native(provider, body, session_id=None, timeout=180):
    route, _, key, base = connection(provider)
    assert not body.get("stream"), "This client expects a non-streaming native response"
    headers = {"Authorization": "Bearer " + key, "Content-Type": "application/json"}
    if provider == "claude":
        headers["anthropic-version"] = "2023-06-01"
    if session_id:
        headers["X-Session-Id"] = session_id
    data = json.dumps(body, ensure_ascii=False).encode()
    request = urllib.request.Request(base + route["endpoint"], data=data, headers=headers)
    try:
        with urllib.request.build_opener(NoRedirect()).open(request, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        value = exc.read(32768).decode(errors="replace").replace(key, "[REDACTED]")
        value = re.sub(r"sk-[A-Za-z0-9_-]+", "[REDACTED]", value)
        value = re.sub(r"Bearer\s+[^\s\"']+", "Bearer [REDACTED]", value, flags=re.I)
        raise ProxyError(exc.code, value[:2500]) from None


def visible_response(provider, raw):
    """Select final visible text and native usage; never persist reasoning."""
    if provider == "claude":
        assert raw.get("type") == "message" and raw.get("role") == "assistant"
        assert all(part.get("type") != "tool_use" for part in raw.get("content", []))
        return dict(output="".join(p.get("text", "") for p in raw["content"] if p.get("type") == "text"),
                    model=raw["model"], response_id=raw["id"], usage=raw["usage"], finish_reason=raw.get("stop_reason"))
    if provider == "codex":
        assert raw.get("status") == "completed"
        assert all(item.get("type") in ("message", "reasoning") for item in raw.get("output", []))
        return dict(output="".join(part.get("text", "") for item in raw["output"] if item.get("type") == "message"
                                   for part in item.get("content", []) if part.get("type") == "output_text"),
                    model=raw["model"], response_id=raw["id"], usage=raw["usage"], finish_reason=raw["status"])
    assert provider == "antigravity" and len(raw["candidates"]) == 1
    candidate = raw["candidates"][0]
    assert all("functionCall" not in part for part in candidate["content"]["parts"])
    return dict(output="".join(part.get("text", "") for part in candidate["content"]["parts"] if not part.get("thought")),
                model=raw["modelVersion"], response_id=raw["responseId"], usage=raw["usageMetadata"],
                finish_reason=candidate.get("finishReason"))
