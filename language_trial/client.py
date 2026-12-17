"""Text-only inference. Do not supply the translator with the author, scenario or outcomes."""

import tempfile
import time
import json
import urllib.request
from protocol import MODELS
from collect import PORTS
from text_client import Client


def ask(model, p, effort="medium", seed=0):
    start = time.time()
    name = MODELS.get(model, model)
    if model in PORTS:
        body = dict(
            model=name,
            messages=p,
            max_tokens=1024,
            temperature=0.7,
            seed=seed,
            stream=False,
        )
        req = urllib.request.Request(
            f"http://127.0.0.1:{PORTS[model]}/v1/chat/completions",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=900) as resp:
            r = json.load(resp)
        assert r["model"] == name
        c = r["choices"][0]
        result = dict(
            output=c["message"]["content"] or "",
            usage=r["usage"],
            finish=c["finish_reason"],
            seed=seed,
            served=r["model"],
        )
    else:
        with tempfile.TemporaryDirectory() as tmp:
            c = Client(tmp)
            try:
                tid = c.start(name, effort, p)
                result = c.answer(tid, p, effort)
                result.update(effort=effort)
            finally:
                c.close()
    return dict(
        **result, model=name, start=start, elapsed=round(time.time() - start, 2)
    )
