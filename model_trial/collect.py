"""Two rounds per trial. Does not send previous free text, scores only."""

from concurrent.futures import ThreadPoolExecutor
import json
import tempfile
import time
import urllib.request
import sys
from trial import MODELS, WORLDS, prompts, HERE
from text_client import Client

PORTS = {"Qwen": 29381, "Gemma": 29382}


def request(m, p, seed):
    model = MODELS[m]
    if m in PORTS:
        body = dict(
            model=model,
            messages=p,
            max_tokens=1024,
            temperature=0.7,
            seed=seed,
            stream=False,
        )
        req = urllib.request.Request(
            f"http://127.0.0.1:{PORTS[m]}/v1/chat/completions",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=280) as resp:
            r = json.load(resp)
        choice = r["choices"][0]
        return dict(
            output=choice["message"]["content"] or "",
            usage=r["usage"],
            finish=choice["finish_reason"],
            seed=seed,
            served=r["model"],
        )
    with tempfile.TemporaryDirectory() as tmp:
        c = Client(tmp)
        try:
            tid = c.start(model, "medium", p)
            return c.answer(tid, p, "medium")
        finally:
            c.close()


def dump(path, obj):
    with path.open("x") as f:
        print(json.dumps(obj, ensure_ascii=False, indent=2), file=f)


def collect(job):
    m, t, i = job
    path = HERE / "answers" / m / f"{t}{i}"
    path.mkdir(exist_ok=True, parents=True)
    prev = None
    for j in (1, 2):
        out = path / f"answer{j}.json"
        inp = path / f"prompt{j}.json"
        p = prompts(t, prev)
        if out.exists():
            assert p == json.loads(inp.read_text())
            prev = json.loads(out.read_text())["output"]
            continue
        if inp.exists():
            print("pending", m, t, i, j, flush=True)
            return
        dump(inp, p)
        start = time.time()
        try:
            r = request(m, p, 20261200 + 10 * i + j)
        except Exception as exc:
            print(
                "interrupted",
                m,
                t,
                i,
                j,
                type(exc).__name__,
                str(exc)[:120],
                flush=True,
            )
            return
        r.update(model=MODELS[m], start=start, elapsed=round(time.time() - start, 2))
        dump(out, r)
        prev = r["output"]
        print(m, t, i, j, r["elapsed"], len(prev), flush=True)


if __name__ == "__main__":
    with ThreadPoolExecutor(int(sys.argv[1])) as pool:
        list(
            pool.map(
                collect,
                [(m, t, i) for i in range(1, 4) for t in WORLDS for m in sys.argv[2:]],
            )
        )
