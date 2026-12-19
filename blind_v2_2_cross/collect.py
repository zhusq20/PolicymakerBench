"""Local one-turn inference. Store final answer and usage, never private reasoning."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import urllib.request
import urllib.error
from .registry import (
    HERE,
    ADDED,
    WEIGHTS,
    ARCHIVE,
    DRAW,
    inventory,
    check,
    sha,
    require,
    request,
    encode,
    digest,
    raw,
    body_hash,
    answers,
    notes,
    new,
    response_check,
)

N = 4
PORT = 29443
LOCAL = f"http://127.0.0.1:{PORT}"


def flags(m):
    return [
        "--host",
        "127.0.0.1",
        "--port",
        str(PORT),
        "--alias",
        ADDED[m],
        "--no-webui",
        "--jinja",
        "--reasoning-effort",
        "medium",
        "--reasoning",
        "on",
        "--reasoning-format",
        "deepseek",
        "--parallel",
        str(N),
        "-c",
        str(N * 12288),
        "--no-context-shift",
        "-ctk",
        "q8_0",
        "-ctv",
        "q8_0",
        "-fa",
        "on",
        "--cache-ram",
        "0",
        "--no-cache-prompt",
        "--no-mmproj",
        "-ngl",
        "all",
        "-t",
        "4",
    ]


def api(endpoint, data=None, timeout=3600):
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(
        LOCAL + endpoint,
        data=encode(data).encode() if data else None,
        headers={"Content-Type": "application/json"},
    )
    with op.open(req, timeout=timeout) as resp:
        return json.load(resp)


def send(b, m, backend):
    file = raw(b, m)
    if file.exists():
        return
    p = request(b, m)
    for attempt in range(3):
        start = time.time()
        try:
            reply = api("/v1/chat/completions", p)
        except (OSError, urllib.error.URLError) as exc:
            with (HERE / "interruptions.jsonl").open("a") as f:
                print(
                    encode(dict(case=b, model=m, error=str(exc)[:160], start=start)),
                    file=f,
                )
            if isinstance(exc, urllib.error.HTTPError) or attempt == 2:
                raise
            time.sleep(4)
            continue
        require(reply["model"] == ADDED[m] and len(reply["choices"]) == 1, "reroute")
        final = reply["choices"][0]
        msg = final["message"]
        require(
            msg["role"] == "assistant" and not msg.get("tool_calls"), "unexpected tool"
        )
        new(
            file,
            dict(
                model=reply["model"],
                request=body_hash(b, m),
                prompt=digest(encode(p["messages"]).encode()),
                output=msg.get("content") or "",
                usage=reply["usage"],
                finish=final["finish_reason"],
                start=start,
                elapsed=time.time() - start,
                weight_sha256=WEIGHTS[m][1],
                backend=backend,
                turns=1,
                effort="medium",
            ),
        )
        print(b, "saved", flush=True)
        return


def launch(m, folder, smoke):
    model = folder / (m + ".gguf")
    binary = folder / "llama-b13435" / "llama-server"
    require(
        sha(folder / "llama.tar.gz") == ARCHIVE and sha(model) == WEIGHTS[m][1],
        "archive or weights",
    )
    with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryFile() as log:
        with subprocess.Popen(
            [str(binary), "-m", str(model), *flags(m)], cwd=tmp, stdout=log, stderr=log
        ) as proc:
            try:
                for _ in range(300):
                    if proc.poll() is not None:
                        log.seek(0)
                        print(log.read().decode(errors="replace")[-1800:])
                        raise RuntimeError("could not load model")
                    try:
                        api("/health", timeout=1)
                        break
                    except OSError:
                        time.sleep(1)
                else:
                    raise RuntimeError("startup timeout")
                info = api("/v1/models")
                require(ADDED[m] in {x["id"] for x in info["data"]}, "wrong server")
                print("ready", m, flush=True)
                if smoke:
                    result = api(
                        "/v1/chat/completions",
                        dict(
                            model=ADDED[m],
                            reasoning_effort="medium",
                            stream=False,
                            messages=[
                                dict(role="system", content="只输出指定的词。"),
                                dict(role="user", content="请输出 OK"),
                            ],
                        ),
                    )
                    print(
                        result["model"],
                        result["usage"],
                        result["choices"][0]["finish_reason"],
                        bool(result["choices"][0]["message"].get("content")),
                    )
                    return
                backend = dict(build="b13435", executable=sha(binary), flags=flags(m))
                with ThreadPoolExecutor(N) as pool:
                    list(pool.map(lambda b: send(b, m, backend), DRAW))
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        proc.kill()


def main(args):
    action = args[0]
    if action == "lock":
        require(not list((HERE / "calls").glob("*")), "not fresh")
        new("lock.json", inventory())
        print(sha(HERE / "lock.json"))
    elif action in ("smoke", "collect"):
        if action == "collect":
            check()
            require(not (HERE / "answers.json").exists(), "sealed")
        launch(args[1], Path(args[2]).resolve(), action == "smoke")
    elif action == "seal":
        check()
        new("answers.json", answers())
        new("notes.json", notes())
    elif action == "check":
        response_check()
        print("Verified 96 original + 48 new")
    else:
        raise ValueError(action)


if __name__ == "__main__":
    main(sys.argv[1:])
