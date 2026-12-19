"""Remove only a single unmatched final brace on frozen opening laws. No new calls."""

import csv
import json
from math import expm1
from statistics import fmean

from blind_oligopoly import trial as t
from env_v3.law import InvalidLaw, Law
from env_v3_1.score import evaluate
from env_v5_1.oligopoly.protocol import submission

from .replay import save


def main():
    cases, _ = t.verify()
    refs = {
        (r["task"], r["model"], r["mode"]): r
        for r in csv.DictReader((t.HERE / "results/tasks.csv").open())
    }
    ans = t.read("answers.json")
    out = []
    for task, c in cases.items():
        for m in t.MODELS:
            ref = refs[task, m, "H"]
            if ref["failure"] != "INVALID":
                continue
            name = f"calls/{task}-{m}-S.json"
            t.require(t.sha(t.HERE / name) == ans[name], name)
            raw = t.read(name)["output"].strip()
            try:
                _, end = json.JSONDecoder().raw_decode(raw)
                if raw[end:].strip() != "}":
                    continue
                law = Law(t.decode(raw[:end]))
            except (ValueError, InvalidLaw):
                continue
            paths = submission(law.source, c["worlds"][0], c["paths"])
            score = evaluate(c["worlds"][0], paths)
            base = float(refs[task, "current", "base"]["utility"])
            out.append(
                dict(
                    task=task,
                    model=m,
                    path0=paths[0]["status"],
                    path1=paths[1]["status"],
                    du=score["utility"] - base if score else None,
                )
            )
    save("format_check.csv", out)
    for s in "RF":
        group = [r for r in out if r["task"][0] == s]
        values = [r["du"] for r in group if r["du"] is not None]
        print(
            s,
            len(group),
            len(values),
            sum(x > 0 for x in values),
            100 * expm1(fmean(values)),
        )


if __name__ == "__main__":
    main()
