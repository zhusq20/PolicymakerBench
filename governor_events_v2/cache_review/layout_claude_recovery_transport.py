"""Recovery adapter: original native layout with sanitized error/limit capture.

The CLI supplies its existing auth. Headers stay in memory and are forwarded
only to the fixed official Claude endpoint. Never save credentials, account
metadata, or thinking text. Dry runs use dummy auth and never forward traffic.
"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import re
from pathlib import Path
import signal
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from ..clients import claude_reply
from . import append_probe as p

MODEL = "claude-sonnet-5-5"
SENTINEL = "POLICYMAKER_LAYOUT_ADAPTER_SINGLE_REQUEST"
TARGET = "https://api.anthropic.com"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def safe_headers(headers):
    return {k.lower(): v for k, v in headers.items() if k.lower() in
            ("date", "retry-after", "request-id") or k.lower().startswith("anthropic-ratelimit-")}


def capture_error(exc, request_headers):
    raw = exc.read(65536).decode("utf-8", errors="replace")
    try:
        body = json.loads(raw)
        error = body.get("error", {})
        detail = {"type": error.get("type"), "message": error.get("message"),
                  "top_level_type": body.get("type")}
    except (ValueError, AttributeError):
        detail = {"message": raw[:3000], "body_was_json": False}
    # Only the service error fields and rate-limit headers are retained.
    encoded = json.dumps(detail, ensure_ascii=False)
    for key, value in request_headers.items():
        if key.lower() in ("authorization", "x-api-key"):
            for secret in (value, value.removeprefix("Bearer ")):
                if secret:
                    encoded = encoded.replace(secret, "[REDACTED]")
    encoded = re.sub(r"sk-[A-Za-z0-9_-]+", "[REDACTED]", encoded)
    encoded = re.sub(r"[A-Za-z0-9_.+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "[REDACTED_EMAIL]", encoded)
    return {"http_status": exc.code, "error": json.loads(encoded),
            "headers": safe_headers(exc.headers), "recorded": p.now()}


def invoke(fragment, destination, working_directory, live=False, existing_auth=False):
    destination, working_directory = Path(destination), Path(working_directory)
    destination.mkdir(parents=True, exist_ok=True)
    working_directory.mkdir(parents=True, exist_ok=True)
    state = dict(received=0, forwarded=0, blocked_other_requests=0, retry_requests=0)
    gate = threading.Lock()
    stop_cli = threading.Event()
    native = dict(usage={}, text="", response_id=None, model=None, stop_reason=None)

    def save_status():
        p.write(destination/"adapter_status.json",state)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def error(self, status, message):
            value=json.dumps({"type":"error","error":{"type":"invalid_request_error","message":message}}).encode()
            self.send_response(status)
            self.send_header("Content-Type","application/json")
            self.send_header("Content-Length",str(len(value)))
            self.end_headers()
            self.wfile.write(value)

        def do_POST(self):
            try:
                parts=urlsplit(self.path)
                if parts.path!="/v1/messages":
                    state["blocked_other_requests"]+=1
                    self.error(400,"Diagnostic adapter accepts only one messages request")
                    return
                body=json.loads(self.rfile.read(int(self.headers.get("Content-Length","0"))))
                texts="".join(x.get("text","") for m in body.get("messages",[]) for x in m.get("content",[]) if isinstance(x,dict))
                if body.get("model")!=MODEL or SENTINEL not in texts or body.get("tools"):
                    state["blocked_other_requests"]+=1
                    self.error(400,"Request outside the frozen diagnostic")
                    return
                with gate:
                    state["received"]+=1
                    if state["received"]>1:
                        state["retry_requests"]+=1
                        save_status()
                        self.error(409,"Automatic retry disabled for this diagnostic")
                        return
                state["authentication_present"]=any(k.lower() in ("authorization","x-api-key") for k in self.headers)
                payload=dict(model=MODEL,system=fragment["system"],messages=fragment["messages"],
                    tools=[],max_tokens=4096,thinking={"type":"adaptive"},
                    output_config={"effort":"medium"},stream=True)
                # CLI account metadata is retained in memory for the original service,
                # but excluded from every saved artifact.
                if "metadata" in body:
                    payload["metadata"]=body["metadata"]
                data=json.dumps(payload,ensure_ascii=False).encode()
                public={k:v for k,v in payload.items() if k!="metadata"}
                import hashlib
                p.write(destination/"actual_request.json",dict(body=public,
                    full_body_sha256=hashlib.sha256(data).hexdigest(),metadata_omitted_from_record="metadata" in payload,
                    fixed_target=TARGET+"/v1/messages",live_forwarding=live,
                    original_cli_parameters={k:body.get(k) for k in ("model","max_tokens","thinking","output_config","stream")}))
                if not live:
                    state["response_source"]="synthetic_dry_run_fixture"
                    save_status()
                    events=[
                        {"type":"message_start","message":{"id":"msg_layout_dry_run","type":"message","role":"assistant",
                            "content":[],"model":MODEL,"stop_reason":None,"stop_sequence":None,
                            "usage":{"input_tokens":0,"output_tokens":0}}},
                        {"type":"content_block_start","index":0,"content_block":{"type":"text","text":""}},
                        {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"DRY_RUN_NO_INFERENCE"}},
                        {"type":"content_block_stop","index":0},
                        {"type":"message_delta","delta":{"stop_reason":"end_turn","stop_sequence":None},"usage":{"output_tokens":1}},
                        {"type":"message_stop"}]
                    fixture="".join("event: "+event["type"]+"\ndata: "+json.dumps(event)+"\n\n" for event in events).encode()
                    self.send_response(200)
                    self.send_header("Content-Type","text/event-stream")
                    self.send_header("Content-Length",str(len(fixture)))
                    self.end_headers()
                    self.wfile.write(fixture)
                    return
                headers={k:v for k,v in self.headers.items() if k.lower() not in
                    ("host","content-length","connection","transfer-encoding","accept-encoding")}
                headers["Accept-Encoding"]="identity"
                assert any(k.lower() in ("authorization","x-api-key") for k in headers)
                endpoint=TARGET+"/v1/messages"+("?"+parts.query if parts.query else "")
                request=urllib.request.Request(endpoint,data=data,headers=headers)
                state["forwarded"]+=1
                save_status()
                opener=urllib.request.build_opener(NoRedirect())
                with opener.open(request,timeout=150) as response:
                    state["upstream_status"]=response.status
                    p.write(destination/"upstream_headers.json",safe_headers(response.headers))
                    self.send_response(response.status)
                    self.send_header("Content-Type",response.headers.get("Content-Type","text/event-stream"))
                    self.send_header("Connection","close")
                    self.end_headers()
                    self.close_connection=True
                    for line in response:
                        if line.startswith(b"data: "):
                            event=json.loads(line[6:])
                            kind=event.get("type")
                            if kind=="message_start":
                                message=event["message"]
                                native.update(response_id=message["id"],model=message["model"])
                                native["usage"].update(message.get("usage",{}))
                            elif kind=="content_block_start" and event["content_block"].get("type")=="text":
                                native["text"]+=event["content_block"].get("text","")
                            elif kind=="content_block_delta" and event["delta"].get("type")=="text_delta":
                                native["text"]+=event["delta"].get("text","")
                            elif kind=="message_delta":
                                native["usage"].update(event.get("usage",{}))
                                native["stop_reason"]=event["delta"].get("stop_reason",native["stop_reason"])
                            elif kind=="error":
                                state["upstream_stream_error"]=event.get("error",{}).get("type","unknown")
                            # Thinking/signature deltas are passed through but never saved.
                        self.wfile.write(line)
                        self.wfile.flush()
                p.write(destination/"native_response.json",native)
                save_status()
            except BaseException as exc:
                state["error_type"]=type(exc).__name__
                if isinstance(exc,urllib.error.HTTPError):
                    state["upstream_status"]=exc.code
                    p.write(destination/"upstream_error.json",capture_error(exc,dict(self.headers.items())))
                save_status()
                try:self.error(502,"Diagnostic forwarding stopped")
                except Exception:pass
                stop_cli.set()

    class Server(ThreadingHTTPServer):
        daemon_threads=True

    with tempfile.TemporaryDirectory(prefix="layout-claude-dry-auth-") as dummy:
        server=Server(("127.0.0.1",0),Handler)
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        env=dict(os.environ)
        env.update(ANTHROPIC_BASE_URL=f"http://127.0.0.1:{server.server_port}",
            CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",DISABLE_TELEMETRY="1",DISABLE_ERROR_REPORTING="1",
            CLAUDE_CODE_PROMPT_CACHE_TTL="5m",CLAUDE_CODE_MESSAGES_PROMPT_CACHE_TTL="5m")
        if not live and not existing_auth:
            for key in ("ANTHROPIC_AUTH_TOKEN","CLAUDE_CODE_OAUTH_TOKEN","ANTHROPIC_API_KEY"):
                env.pop(key,None)
            env.update(ANTHROPIC_API_KEY="dummy-not-a-credential",CLAUDE_CONFIG_DIR=dummy)
        args=["claude","--print","--safe-mode","--tools","","--disable-slash-commands",
            "--strict-mcp-config","--mcp-config",'{"mcpServers":{}}',"--setting-sources","",
            "--permission-mode","dontAsk","--no-session-persistence","--output-format","json",
            "--model",MODEL,"--effort","medium","--system-prompt",fragment["system"][0]["text"]]
        proc=subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
            text=True,env=env,cwd=working_directory,start_new_session=True)
        def halt_after_dry_capture_or_fatal_error():
            if stop_cli.wait(181) and proc.poll() is None:
                try:os.killpg(proc.pid,signal.SIGTERM)
                except ProcessLookupError:pass
        threading.Thread(target=halt_after_dry_capture_or_fatal_error,daemon=True).start()
        try:
            stdout,stderr=proc.communicate(SENTINEL,timeout=180 if live else 45)
        except BaseException:
            os.killpg(proc.pid,signal.SIGKILL)
            proc.wait()
            raise
        finally:
            server.shutdown()
            server.server_close()
        state["cli_exit_code"]=proc.returncode
        save_status()
        assert state["received"]==1 and state["retry_requests"]==0
        actual=p.read(destination/"actual_request.json")["body"]
        assert actual["system"]==fragment["system"] and actual["messages"]==fragment["messages"]
        if not live:
            assert state["forwarded"]==0
            return dict(passed=True,live=False,forwarded=0,received=1)
        if proc.returncode or state.get("error_type") or state.get("upstream_stream_error"):
            raise RuntimeError("Claude layout adapter failed; see sanitized adapter_status.json")
        result=claude_reply(json.loads(stdout),MODEL)
        assert state["forwarded"]==1 and state["upstream_status"]==200
        assert native["model"]==MODEL and native["stop_reason"]=="end_turn"
        assert result["output"].strip()==native["text"].strip()
        return dict(output=native["text"],model=native["model"],response_id=native["response_id"],
            usage=native["usage"],finish_reason=native["stop_reason"],cli_usage=result["usage"],
            completed=p.now(),transport="claude-cli-auth-loopback-native-layout")
