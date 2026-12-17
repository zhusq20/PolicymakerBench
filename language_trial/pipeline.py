"""Blind translation, with at most one clarification from each author."""

import argparse
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from time import sleep
from pathlib import Path
import subprocess

from protocol import HERE, MODELS, WORLDS, followup, save
from translate import AGENT, EFFORT, translation
from client import ask

ordered = sorted(
    (hashlib.sha256(("blind-1217/" + t + m).encode()).hexdigest(), t, m)
    for t in WORLDS
    for m in MODELS
)
KEYS = {f"P{i:02d}": (t, m) for i, (_, t, m) in enumerate(ordered, 1)}


def origin(key):
    t, m = KEYS[key]
    return HERE / "policies" / f"{t}-{m}.json"


def target(key, stage):
    return (
        HERE / ("clarify" if stage == "reply" else "translated") / f"{key}-{stage}.json"
    )


def text(p):
    return json.loads(Path(p).read_text())["output"].strip()


def first(key):
    return text(target(key, "first"))


def inputs(key, stage, note=None):
    t, m = KEYS[key]
    proposal = text(origin(key))
    question = reply = None
    if stage == "reply":
        assert first(key).startswith("ASK ")
        return m, followup(t, proposal, first(key)[4:])
    if stage != "first" and target(key, "reply").exists():
        question, reply = first(key)[4:], text(target(key, "reply"))
    return AGENT, translation(proposal, question, reply, note)


def process(job):
    key, stage, note = job
    dest = target(key, stage)
    if dest.exists():
        return
    model, p = inputs(key, stage, note)
    effort = EFFORT if model == AGENT else "medium"
    try:
        r = ask(model, p, effort, 2026121700 + int(KEYS[key][0][1:]))
    except Exception as e:
        print("NO RESPONSE", key, stage, type(e).__name__, str(e)[:80], flush=True)
        return
    digest = hashlib.sha256(json.dumps(p, ensure_ascii=False).encode()).hexdigest()
    save(dest, dict(**r, prompt_sha256=digest, note=note))
    print(key, stage, r["elapsed"], r["output"][:4], flush=True)


def run(stage, keys, workers):
    jobs = []
    if stage == "first":
        todo = set(KEYS) - {k for k in KEYS if target(k, "first").exists()}
        with ThreadPoolExecutor(workers) as pool:
            futures = []
            for _ in range(230):
                for key in sorted(todo):
                    if origin(key).exists() and origin(key).stat().st_size:
                        futures.append(pool.submit(process, (key, "first", None)))
                        todo.remove(key)
                if not todo:
                    break
                sleep(3)
            for f in futures:
                f.result()
        return
    if stage == "ask":

        def clarify(k):
            process((k, "reply", None))
            if target(k, "reply").exists():
                process((k, "second", None))

        with ThreadPoolExecutor(workers) as pool:
            list(pool.map(clarify, keys))
        return
    notes = json.loads((HERE / "audit" / (stage + ".json")).read_text())
    jobs = [(key, stage, note) for key, note in notes.items()]
    with ThreadPoolExecutor(workers) as pool:
        list(pool.map(process, jobs))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("stage")
    ap.add_argument("keys", nargs="*")
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()
    subprocess.run(
        ["sha256sum", "--quiet", "-c", "protocol.sha256", "-c", "translator.sha256"],
        check=True,
        cwd=HERE,
    )
    run(args.stage, args.keys, args.workers)
