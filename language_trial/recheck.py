"""Re-translate with the actual question even if a question arose at review."""

import sys, json
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pipeline import (
    HERE,
    KEYS,
    text,
    origin,
    target,
    save,
    translation,
    AGENT,
    EFFORT,
    ask,
)


def question(k):
    if target(k, "reply").exists():
        s = text(target(k, "query" if target(k, "query").exists() else "first"))
        assert s.startswith("ASK ")
        return s[4:]


def reread(k, note):
    q = question(k)
    return translation(
        text(origin(k)), q, text(target(k, "reply")) if q else None, note
    )


def retry(k, s, note):
    p = reread(k, note)
    dest = target(k, s)
    if not dest.exists():
        r = ask(AGENT, p, EFFORT, 2026121700 + int(KEYS[k][0][1:]))
        digest = sha256(json.dumps(p, ensure_ascii=False).encode()).hexdigest()
        save(dest, dict(**r, prompt_sha256=digest, note=note))
    print(k, text(dest), flush=True)


if __name__ == "__main__":
    stage = sys.argv[1]
    with ThreadPoolExecutor(4) as pool:
        tasks = [
            pool.submit(retry, k, stage, note)
            for k, note in json.loads(
                (HERE / "audit" / (stage + ".json")).read_text()
            ).items()
        ]
        for task in tasks:
            task.result()
