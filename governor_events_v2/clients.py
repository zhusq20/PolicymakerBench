"""Isolated, text-only model calls. Never persist private reasoning blocks."""

import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

from model_trial.text_client import Client


def proxy_key():
    if os.environ.get("CLIPROXYAPI_KEY"):
        return os.environ["CLIPROXYAPI_KEY"]
    path = os.environ.get("CLIPROXYAPI_CONFIG")
    if not path:
        raise RuntimeError("Set CLIPROXYAPI_KEY or CLIPROXYAPI_CONFIG locally")
    # The system Python supplies PyYAML; credentials are captured, never logged.
    code = "import sys,yaml; c=yaml.safe_load(open(sys.argv[1])); print(c.get('access',c)['api-keys'][0],end='')"
    proc = subprocess.run(["python3", "-c", code, path], capture_output=True, text=True)
    if proc.returncode:
        raise RuntimeError("Could not read the local CLIProxyAPI credential config")
    return proc.stdout


def proxy_reply(raw, model):
    if raw.get("model") != model:
        raise RuntimeError("CLIProxyAPI returned a different model identifier")
    choices = raw.get("choices", [])
    if len(choices) != 1:
        raise RuntimeError("Expected one model response")
    choice = choices[0]
    message = choice["message"]
    if message.get("tool_calls") or message.get("function_call"):
        raise RuntimeError("Unexpected tool call")
    # Truncated/empty replies remain model outcomes; do not silently resample.
    return dict(output=message.get("content") or "", served=raw["model"],
                usage=raw.get("usage"), finish=choice.get("finish_reason"),
                response_id=raw.get("id"), transport="cliproxyapi-chat-completions")


def claude_reply(raw, model):
    if raw.get("is_error") or raw.get("subtype") != "success":
        raise RuntimeError("Claude request did not complete successfully")
    used = list(raw.get("modelUsage", {}))
    if len(used) != 1:
        raise RuntimeError("Expected exactly one served Claude model")
    if model.startswith("claude-") and used != [model]:
        raise RuntimeError("Claude served a different model")
    if not isinstance(raw.get("result"), str):
        raise RuntimeError("Claude did not return text")
    if raw.get("num_turns") != 1 or raw.get("permission_denials"):
        raise RuntimeError("Unexpected Claude tool activity or extra turn")
    return dict(output=raw["result"], served=used[0], usage=raw.get("usage"),
                model_usage=raw["modelUsage"], cost_usd=raw.get("total_cost_usd"),
                turns=raw["num_turns"], transport="claude-cli")


def call(config, messages):
    # The parent bounds the entire worker, including all child CLI processes.
    with tempfile.TemporaryDirectory(prefix="policymaker-text-") as tmp:
        if config["provider"] == "cliproxyapi":
            body = dict(model=config["model"], messages=messages, stream=False,
                        max_tokens=config["max_tokens"], reasoning_effort=config["effort"])
            req = urllib.request.Request(config["base_url"] + "/chat/completions",
                                         data=json.dumps(body).encode(),
                                         headers={"Authorization": "Bearer " + proxy_key(),
                                                  "Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=840) as response:
                    return proxy_reply(json.load(response), config["model"])
            except urllib.error.HTTPError as exc:
                # Provider error bodies may include credentials; do not log them.
                raise RuntimeError(f"CLIProxyAPI returned HTTP {exc.code}") from None
        if config["provider"] == "codex":
            # Global AGENTS.md must not become an extra experiment instruction.
            auth = Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex"))) / "auth.json"
            isolated = Path(tmp) / "codex-home"
            isolated.mkdir()
            if not auth.is_file():
                raise RuntimeError("Existing Codex login is unavailable")
            (isolated / "auth.json").symlink_to(auth)
            os.environ["CODEX_HOME"] = str(isolated)
            client = Client(tmp)
            try:
                tid = client.start(config["model"], config["effort"], messages)
                result = client.answer(tid, messages, config["effort"])
                return result | dict(served=config["model"], transport="codex-app-server")
            finally:
                client.close()
        if config["provider"] == "claude":
            args = ["claude", "--print", "--safe-mode", "--tools", "",
                    "--disable-slash-commands", "--strict-mcp-config",
                    "--mcp-config", '{"mcpServers":{}}', "--setting-sources", "",
                    "--permission-mode", "dontAsk", "--no-session-persistence",
                    "--output-format", "json", "--model", config["model"],
                    "--effort", config["effort"], "--system-prompt", messages[0]["content"]]
            done = subprocess.run(args, input=messages[1]["content"], text=True,
                                  capture_output=True, cwd=tmp)
            if done.returncode:
                raise RuntimeError(f"Claude CLI failed with exit code {done.returncode}")
            return claude_reply(json.loads(done.stdout), config["model"])
        raise ValueError("Unsupported provider")


def request(config, messages, timeout=900):
    """Kill the full process group on timeout; never retry a sampled response."""
    start = time.time()
    worker = subprocess.Popen([sys.executable, "-B", "-m", __name__, "--worker"],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True, start_new_session=True,
                              cwd=Path(__file__).resolve().parents[1])
    try:
        stdout, stderr = worker.communicate(json.dumps(dict(config=config, messages=messages)),
                                            timeout=timeout)
    except BaseException:
        os.killpg(worker.pid, signal.SIGKILL)
        worker.wait()
        raise
    if worker.returncode:
        raise RuntimeError(f"Text client failed (exit {worker.returncode}): {stderr[-1000:]}")
    return json.loads(stdout) | dict(start_unix=start, elapsed_seconds=time.time() - start)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", action="store_true", required=True)
    parser.parse_args()
    payload = json.load(sys.stdin)
    print(json.dumps(call(payload["config"], payload["messages"])))


if __name__ == "__main__":
    main()
