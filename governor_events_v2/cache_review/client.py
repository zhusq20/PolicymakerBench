"""Opt-in transport candidate. Not connected to the paused experiment runner."""

import json
import os
import sys
import urllib.error
import urllib.request

from ..clients import call as original_call, proxy_key, proxy_reply
from .transport import proxy_headers


def proxy_request(config, messages, key):
    # Deliberately byte-identical body construction to the pilot client.
    body = dict(model=config["model"], messages=messages, stream=False,
                max_tokens=config["max_tokens"], reasoning_effort=config["effort"])
    headers = {"Authorization": "Bearer " + key, "Content-Type": "application/json"}
    headers.update(proxy_headers(messages, config["model"]))
    return urllib.request.Request(config["base_url"] + "/chat/completions",
                                  data=json.dumps(body).encode(), headers=headers)


def call(config, messages):
    if config["provider"] == "claude":
        keys = ("CLAUDE_CODE_PROMPT_CACHE_TTL", "CLAUDE_CODE_MESSAGES_PROMPT_CACHE_TTL")
        prior = {key: os.environ.get(key) for key in keys}
        try:
            for key in keys:
                os.environ[key] = "5m"
            return original_call(config, messages)
        finally:
            for key, value in prior.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
    if config["provider"] == "cliproxyapi":
        req = proxy_request(config, messages, proxy_key())
        try:
            with urllib.request.urlopen(req, timeout=840) as response:
                return proxy_reply(json.load(response), config["model"])
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"CLIProxyAPI returned HTTP {exc.code}") from None
    return original_call(config, messages)


if __name__ == "__main__":
    # No batch entry point: invoking this requires an explicit request on stdin.
    payload = json.load(sys.stdin)
    print(json.dumps(call(payload["config"], payload["messages"])))
