"""Inspect CLI request construction against a local stub, without model calls.

The stub never forwards traffic and returns an intentional HTTP 400. A dummy
API key and isolated config directory prevent use of the real subscription.
Only request bodies, never headers or credentials, are saved.
"""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading


def capture(messages, output, blocks=None, cwd=None, ttl=None, disable_cache=False):
    captured = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            data = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            if self.path.split("?", 1)[0] == "/v1/messages":
                captured.append(json.loads(data))
            body = b'{"type":"error","error":{"type":"invalid_request_error","message":"Local capture only; no inference performed."}}'
            self.send_response(400)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    with tempfile.TemporaryDirectory(prefix="cache-capture-") as tmp:
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        env = dict(os.environ)
        for name in ("ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY"):
            env.pop(name, None)
        env.update(ANTHROPIC_API_KEY="local-capture-dummy-not-a-credential",
                   ANTHROPIC_BASE_URL=f"http://127.0.0.1:{server.server_port}",
                   CLAUDE_CONFIG_DIR=tmp, CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",
                   DISABLE_TELEMETRY="1", DISABLE_ERROR_REPORTING="1")
        if ttl:
            env.update(CLAUDE_CODE_PROMPT_CACHE_TTL=ttl,
                       CLAUDE_CODE_MESSAGES_PROMPT_CACHE_TTL=ttl)
        if disable_cache:
            env["DISABLE_PROMPT_CACHING"] = "1"
        cmd = ["claude", "--print", "--safe-mode", "--tools", "",
               "--disable-slash-commands", "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}',
               "--setting-sources", "", "--permission-mode", "dontAsk", "--no-session-persistence",
               "--output-format", "json", "--model", "claude-sonnet-5-5", "--effort", "medium",
               "--system-prompt", messages[0]["content"]]
        stdin = messages[1]["content"]
        if blocks is not None:
            cmd[cmd.index("--output-format") + 1] = "stream-json"
            cmd += ["--input-format", "stream-json", "--verbose"]
            stdin = json.dumps(dict(type="user", message=dict(role="user", content=blocks))) + "\n"
        try:
            done = subprocess.run(cmd, input=stdin, capture_output=True, text=True,
                                  env=env, cwd=cwd or tmp, timeout=45)
        finally:
            server.shutdown()
            server.server_close()
        candidates = [body for body in captured if messages[1]["content"] in "".join(
            block.get("text", "") for msg in body.get("messages", [])
            for block in msg.get("content", []) if isinstance(block, dict))]
        if not candidates:
            raise RuntimeError(f"No task request intercepted ({len(captured)} total); CLI exit {done.returncode}: {done.stderr[-600:]}")
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(candidates[0], indent=2) + "\n")
        return candidates[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--blocks", type=Path)
    parser.add_argument("--cwd", type=Path)
    parser.add_argument("--ttl", choices=("5m", "1h"))
    args = parser.parse_args()
    body = capture(json.loads(args.request.read_text())["messages"], args.output,
                   json.loads(args.blocks.read_text()) if args.blocks else None,
                   args.cwd, args.ttl)
    print(json.dumps(dict(saved=str(args.output), model=body["model"],
                          system_blocks=len(body.get("system", [])),
                          user_blocks=[len(m["content"]) for m in body["messages"]],
                          tools=len(body.get("tools", [])))))


if __name__ == "__main__":
    main()
