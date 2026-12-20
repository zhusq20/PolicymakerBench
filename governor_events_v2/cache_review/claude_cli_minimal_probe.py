"""One original Claude CLI invocation, without the layout adapter."""

import json
import os
from pathlib import Path
import re
import signal
import subprocess
import time

from . import layout_claude_recovery as recovery

p = recovery.p
OUT = p.HERE / "claude_cli_minimal_results"


def sanitize(value):
    value = re.sub(r"sk-[A-Za-z0-9_-]+", "[REDACTED]", value)
    value = re.sub(r"Bearer\s+[^\s\"']+", "Bearer [REDACTED]", value, flags=re.I)
    return re.sub(r"[A-Za-z0-9_.+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "[REDACTED_EMAIL]", value)


def main():
    recovery.activate()
    recovery.check()
    assert not (OUT / "request.json").exists(), "This one-call check must not be replayed"
    # Use the same CLI options as clients.py; no local proxy, body rewriting,
    # additional cache controls, or changed account/model.
    model = "claude-sonnet-5-5"
    system, prompt = "You are a helpful assistant.", "Reply with exactly OK."
    args = ["claude", "--print", "--safe-mode", "--tools", "",
            "--disable-slash-commands", "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}',
            "--setting-sources", "", "--permission-mode", "dontAsk", "--no-session-persistence",
            "--output-format", "json", "--model", model, "--effort", "medium",
            "--system-prompt", system]
    env = dict(os.environ)
    assert not env.get("ANTHROPIC_BASE_URL"), "Unexpected endpoint override; stop"
    assert not any(env.get(key) for key in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN")), "Unexpected alternative authentication; stop"
    cwd = OUT / "workdir"
    cwd.mkdir(parents=True, exist_ok=True)
    p.write(OUT / "request.json", dict(started=p.now(), args=args, user_prompt=prompt,
            inference_cli_invocations=1, adapter_used=False, endpoint_override=False,
            existing_cli_login=True, timeout_seconds=90, source_sha256=p.fingerprint(Path(__file__)),
            excluded_from_governance=True, comparison="Same model/effort and old CLI options; much shorter prompt. Not a controlled isolation of adapter versus prompt size/layout."))
    started = time.monotonic()
    proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, cwd=cwd, env=env, start_new_session=True)
    timed_out = False
    try:
        stdout, stderr = proc.communicate(prompt, timeout=90)
    except subprocess.TimeoutExpired:
        timed_out = True
        os.killpg(proc.pid, signal.SIGKILL)
        stdout, stderr = proc.communicate()
    record = dict(completed=p.now(), elapsed_seconds=time.monotonic()-started, exit_code=proc.returncode,
                  timed_out=timed_out, adapter_used=False, inference_cli_invocations=1,
                  upstream_attempt_count=None, excluded_from_governance=True)
    try:
        raw = json.loads(stdout)
        # Keep the public final answer and usage only; never store thinking.
        for key in ("type", "subtype", "is_error", "result", "num_turns", "stop_reason",
                    "usage", "modelUsage", "total_cost_usd", "permission_denials"):
            if key in raw:
                record[key] = raw[key]
        if "errors" in raw:
            record["errors"] = raw["errors"]
        record = json.loads(sanitize(json.dumps(record, ensure_ascii=False)))
    except ValueError:
        record["unparsed_stdout_excerpt"] = sanitize(stdout[-2000:])
    record["stderr_excerpt"] = sanitize(stderr[-2000:])
    recovery.check()
    record["original_results_and_formal_files_unchanged"] = True
    p.write(OUT / "result.json", record)
    print(json.dumps(record, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
