"""A blind fidelity check can surface an omitted question before any scoring."""

import sys
from concurrent.futures import ThreadPoolExecutor
from pipeline import target, origin, text
from protocol import save, followup, HERE
from pipeline import KEYS
from translate import translation, AGENT, EFFORT
from client import ask
from hashlib import sha256
import json


def question_input(key, note):
    p = translation(text(origin(key)))
    p[1]["content"] += (
        "\n校对时发现如下歧义。请只就原案未明确之处输出 ASK 和中立问题，不得提出备选办法或修改建议。如果条款已经明确，请依规则输出法条译文或 FAIL。\n"
        + note
    )
    return p


def handle(key, note):
    assert not text(target(key, "first")).startswith("ASK")
    t, m = KEYS[key]

    def step(stage, model, p):
        dest = target(key, stage)
        if not dest.exists():
            r = ask(
                model,
                p,
                EFFORT if model == AGENT else "medium",
                2026121700 + int(t[1:]),
            )
            digest = sha256(json.dumps(p, ensure_ascii=False).encode()).hexdigest()
            save(
                dest,
                dict(
                    **r, prompt_sha256=digest, note=note if stage == "query" else None
                ),
            )
        print(key, stage, text(dest)[:90], flush=True)
        return text(dest)

    q = step("query", AGENT, question_input(key, note))
    if q.startswith("ASK "):
        p = text(origin(key))
        reply = step("reply", m, followup(t, p, q[4:]))
        step("second", AGENT, translation(p, q[4:], reply))


if __name__ == "__main__":
    with ThreadPoolExecutor(5) as pool:
        futures = [
            pool.submit(handle, k, v)
            for k, v in json.loads((HERE / "audit" / sys.argv[1]).read_text()).items()
        ]
        for job in futures:
            job.result()
