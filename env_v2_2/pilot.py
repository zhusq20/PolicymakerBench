"""Preflight: replay only shortlisted laws on the same development economies."""

import json
from concurrent.futures import ProcessPoolExecutor

from env_v2.score import aggregate, compare_feedback, compare_local, summarize

from .develop import SEEDS
from .engine import replay
from .law import ROOT, Law
from .scenarios import FEEDBACK, FORK, LOCAL, generate


def check(task):
    kind, seed, policies = task
    case = generate(kind, seed)
    cache = {}

    def score(src, side=0, fixed=False):
        key = src, side, fixed
        if key not in cache:
            cache[key] = aggregate(
                [
                    replay(
                        case["worlds"][side],
                        s,
                        Law(src),
                        logging=False,
                        freeze=FORK if fixed else None,
                    )
                    for s in case["paths"]
                ]
            )
        return cache[key]

    laws = policies[kind]
    if kind in LOCAL:
        controls = policies["controls"] | policies["grid"]
        scores = [
            {k: score(v, j) for k, v in (controls | laws).items()} for j in (0, 1)
        ]
        return dict(seed=seed, **compare_local(scores, controls, 0.5))
    scores = {k: score(v) for k, v in laws.items()}
    scores["frozen"] = score(laws["auto"], fixed=True)
    return dict(seed=seed, **compare_feedback(scores, 0.5))


if __name__ == "__main__":
    if (ROOT / "protocol/lock.json").exists():
        raise FileExistsError("development closed")
    policies = json.loads((ROOT / "protocol/development.json").read_text())["policies"]
    log = {}
    with ProcessPoolExecutor(max_workers=5) as pool:
        for kind in (*FEEDBACK, *LOCAL):
            rows = list(pool.map(check, [(kind, s, policies) for s in SEEDS[kind]]))
            keys = ["a", "b", "common"] if kind in LOCAL else ["frozen", "constant"]
            log[kind] = dict(rows=rows, summary=summarize(rows, keys))
            print(
                kind,
                log[kind]["summary"]["passed"],
                [
                    round(r[keys[-1]], 3) if r[keys[-1]] is not None else None
                    for r in rows
                ],
                flush=True,
            )
    (ROOT / "protocol/preflight.json").write_text(json.dumps(log, indent=2) + "\n")
