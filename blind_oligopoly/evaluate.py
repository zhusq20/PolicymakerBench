"""Verify the complete response seal before evaluating any submitted policy."""

import argparse
import csv
import math
import random
import tempfile
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path
from statistics import fmean, quantiles

from env_v2.score import ranks
from env_v3.law import policy
from env_v3_1.score import evaluate
from env_v5_1.oligopoly.protocol import conduct, submission
from . import trial as t

OUT = t.HERE / "results"
MODES = ("O", "S", "H")


def score(case, paths):
    t.require(
        len(paths) == 2 and paths[0]["rows"][:5] == paths[1]["rows"][:5], "prefix"
    )
    scores = evaluate(case["worlds"][0], paths, t.PROFILE)
    errors = [
        (r.get("q", 1), i, r["status"])
        for i, r in enumerate(paths)
        if r["status"] != "FEASIBLE"
    ]
    detail = {
        "path0": paths[0]["status"],
        "path1": paths[1]["status"],
        "failure": min(errors)[2] if errors else "",
    }
    if not scores:
        return dict(detail, utility=None, bottom=None, jobs=None, exits=None)
    t.require(not errors and all(len(r["rows"]) == 20 for r in paths), "incomplete")
    return dict(
        detail,
        utility=scores["utility"],
        bottom=scores["bottom"],
        jobs=fmean(p["employment"] for p in paths),
        exits=fmean(
            sum(a["exit"] for row in p["rows"] for a in row["ai"]["providers"])
            for p in paths
        ),
    )


def replay(task, case, model, arm):
    if arm == "base":
        raw = policy().source
    elif arm == "H":
        raw = t.decode(t.read(f"calls/{task}-{model}-S.json")["output"])
    else:

        def respond(msg):
            # Match the exact prompt, including the branch-specific history.
            key = t.digest(msg)
            t.require(key in answers, "unsealed revision", task, model)
            return answers[key].pop(0)

        answers = defaultdict(list)
        for suffix in [""] + [f"-{h}-{q}" for h in range(2) for q in (7, 12, 17)]:
            path = t.HERE / f"calls/{task}-{model}-{arm}{suffix}.json"
            if path.exists():
                r = t.read(path)
                answers[r["prompt"]].append(r["output"])
        run = conduct(
            case, t.PROFILE, t.TASKS[task]["shock"], respond, sequential=arm == "S"
        )
        t.require(not any(answers.values()), task, model, "extra replies")
        return score(case, run["paths"])
    return score(case, submission(raw, case["worlds"][0], case["paths"]))


@lru_cache
def draws():
    groups = defaultdict(list)
    for s, axis, shock, _ in t.panel(t.SEEDS):
        groups[axis, shock].append(s)
    t.require(len(groups) == 4 and all(len(g) == 4 for g in groups.values()), "strata")
    rand = random.Random(6530116)
    return [
        tuple(rand.choice(g) for g in groups.values() for _ in g) for _ in range(5000)
    ]


def contrast(a, b, ci=True):
    t.require(a.keys() == b.keys(), "paired comparison")
    common = [k for k in a if not a[k]["failure"] and not b[k]["failure"]]
    out = {
        "n": len(a),
        "common": len(common),
        "gained": sum(not a[k]["failure"] and bool(b[k]["failure"]) for k in a),
        "lost": sum(not b[k]["failure"] and bool(a[k]["failure"]) for k in a),
    }
    out["both_failed"] = len(a) - out["common"] - out["gained"] - out["lost"]
    for k, metric in (("utility", "cev"), ("bottom", "bottom_cev")):
        diff = {task: a[task][k] - b[task][k] for task in common}
        out[metric] = 100 * math.expm1(fmean(diff.values())) if diff else None
        if k == "utility":
            out["win"] = sum(d > 0 for d in diff.values())
            out["loss"] = sum(d < 0 for d in diff.values())
            out["tie"] = sum(d == 0 for d in diff.values())
        if ci:
            grouped = defaultdict(list)
            for task, d in diff.items():
                grouped[t.TASKS[task]["seed"]].append(d)
            values = []
            for draw in draws():
                sample = [d for s in draw for d in grouped[s]]
                if sample:
                    values.append(100 * math.expm1(fmean(sample)))
            out["bootstrap_nonempty"] = len(values)
            cuts = quantiles(values, n=40, method="inclusive") if values else [None]
            out[metric + "_lo"], out[metric + "_hi"] = cuts[0], cuts[-1]
    return out


def tables(cases):
    results = defaultdict(list)
    for label in t.PRESETS:
        tasks = [k for k in sorted(cases) if k[0] == label]
        t.require(len(tasks) == 32, "scenario")
        scores = {}
        for task in tasks:
            c = cases[task]
            scores[task, "current", "base"] = replay(task, c, "current", "base")
            for mode in MODES:
                for m in t.MODELS:
                    scores[task, m, mode] = replay(task, c, m, mode)
                pos = ranks({m: scores[task, m, mode]["utility"] for m in t.MODELS})
                for m in t.MODELS:
                    scores[task, m, mode]["rank"] = pos[m]
        for (task, m, mode), r in scores.items():
            results["tasks"].append(
                dict(
                    task=task,
                    model=m,
                    mode=mode,
                    **t.TASKS[task],
                    **({"rank": None} | r),
                )
            )
        base = {k: scores[k, "current", "base"] for k in tasks}
        t.require(all(not r["failure"] for r in base.values()), "infeasible baseline")
        for mode in MODES:
            common = [
                k
                for k in tasks
                if all(not scores[k, m, mode]["failure"] for m in t.MODELS)
            ]
            for m in t.MODELS:
                a = {k: scores[k, m, mode] for k in tasks}
                errors = Counter(r["failure"] for r in a.values())
                joint = contrast(
                    {k: a[k] for k in common}, {k: base[k] for k in common}, False
                )
                meta = dict(scenario=label, mode=mode, model=m)
                results["ranking"].append(
                    dict(
                        **meta,
                        rank=fmean(r["rank"] for r in a.values()),
                        first=sum(r["rank"] == 1 for r in a.values()),
                        feasible=errors[""],
                        invalid=errors["INVALID"],
                        debt=errors["DEBT_LIMIT"],
                        consumption=errors["NO_CONSUMPTION"],
                        **contrast(a, base),
                        all_n=len(common),
                        all_cev=joint["cev"],
                        all_bottom_cev=joint["bottom_cev"],
                    )
                )
                if mode == "S":
                    results["revisions"].append(
                        dict(
                            **meta,
                            against="H",
                            **contrast(a, {k: scores[k, m, "H"] for k in tasks}),
                        )
                    )
    t.require(
        len(results["tasks"]) == 832 and len(results["ranking"]) == 24, "table size"
    )
    return results


def generate(dest, cases):
    for name, rows in tables(cases).items():
        with (dest / f"{name}.csv").open("x", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    return {
        "inputs": {
            p.name: t.sha(p)
            for p in [Path(__file__), t.HERE / "sample.json", t.HERE / "answers.json"]
        },
        "tables": {p.name: t.sha(p) for p in dest.glob("*.csv")},
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["build", "verify"])
    action = p.parse_args().action
    t.require((t.HERE / "answers.json").is_file(), "awaiting complete answer seal")
    cases = t.check()
    with tempfile.TemporaryDirectory(dir=t.HERE) as tmp:
        path = Path(tmp)
        manifest = generate(path, cases)
        if action == "verify":
            t.require(
                manifest == t.read("results/manifest.json")
                and manifest["tables"] == {p.name: t.sha(p) for p in OUT.glob("*.csv")},
                "table mismatch",
            )
        else:
            t.require(not OUT.exists(), "results already exist")
            (path / "manifest.json").write_text(t.encode(manifest) + "\n")
            path.rename(OUT)
    print(action, "verified", len(cases), "tasks", manifest["tables"])


if __name__ == "__main__":
    main()
