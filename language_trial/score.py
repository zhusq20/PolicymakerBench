"""Replay the natural-language submissions with the unchanged direct trial."""

import subprocess
import numpy as np
from collections import Counter
from lock import check, load
from pipeline import HERE, WORLDS, MODELS, KEYS, origin, target, text
from enact import code, ev
import ranking

OUT = HERE / "results"
BRANCHES = {"first": OUT / "first", "automatic": OUT / "automatic", "reviewed": OUT}
IDENTITY = {v: k for k, v in KEYS.items()}


def replay(stage, ledger):
    folder = BRANCHES[stage]
    ev.OUT = ranking.OUT = folder
    (folder / "policies").mkdir(exist_ok=True, parents=True)
    scores, examples = [], []
    for t, w in WORLDS.items():
        for m in MODELS:
            key = IDENTITY[t, m]
            row = ledger[key]
            version = "first" if stage == "first" else row[stage]
            kind = row[stage + "_type"]
            raw = text(target(key, version))
            finish = load(origin(key)).get("finish", "completed")
            if kind == "OK":
                src = code(raw)
                ev.entry = lambda task, model: (src, finish)
                score, example = ev.evaluate(t, w, m)
                assert example and score["status"] != "INVALID", (t, m, score)
                examples.append(example)
            else:
                reason = raw
                if kind == "SYNTAX":
                    try:
                        code(raw)
                    except (SyntaxError, ValueError, TypeError) as e:
                        reason = str(e)
                score = dict(
                    task=t,
                    model=m,
                    pooled=w.pooled,
                    finish=finish,
                    status="INVALID",
                    reason=reason,
                )
            score.update(key=key, version=version, translation=kind)
            scores.append(score)
    ev.save("scores.csv", scores)
    ev.save("examples.csv", examples)
    ranking.main()
    print(
        stage,
        Counter(r["status"] for r in scores),
        len(examples),
        "balanced accounts, largest error",
        max(r.get("replay_max_error", 0) for r in scores),
    )


def main():
    np.seterr(divide="raise", invalid="raise", over="raise")
    subprocess.run(
        [
            "sha256sum",
            "--quiet",
            "-c",
            "protocol.sha256",
            "-c",
            "translator.sha256",
            "-c",
            "answers.sha256",
        ],
        cwd=HERE,
        check=True,
    )
    assert not ev.RATES and ev.fn.PARAMS == ""
    ledger = check()
    for stage in BRANCHES:
        replay(stage, ledger)


if __name__ == "__main__":
    main()
