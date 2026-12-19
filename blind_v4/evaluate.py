"""Offline replay and paired comparisons, conditional on both complete seals."""

import argparse
import tempfile
from collections import defaultdict
from itertools import combinations
from pathlib import Path
from statistics import fmean

from blind_v3_1.stats import ARMS, bounds, difference, draws, summarize
from env_v2.score import ranks
from env_v3.law import SPEC, policy
from env_v3_1 import engine as old_engine
from env_v3_1.audit import audit as old_audit
from env_v3_1.score import evaluate, pooled
from env_v4 import engine
from env_v4.audit import audit, require
from replay_v3_1.common import dump, save

from . import trial
from .trial import HERE, MODELS, PROFILE, ROOT, previous, sha

OUT = HERE / "results"
VERSIONS = {"N": "v3.1", "R": "near", "F": "super"}
TASKS = previous.TASKS
INDICATORS = (
    "jobs",
    "unmatched",
    "net_per_capita",
    "peak_debt_pct",
    "dividend_tax_pct",
)


def replay(case, source, old=False, revision=None):
    market, audit_fn = (old_engine, old_audit) if old else (engine, audit)
    w = case["worlds"][0]
    paths = []
    for h, shocks in enumerate(case["paths"]):

        def revise(obs, h=h):
            return revision(h, obs["quarter"])

        try:
            law = trial.Law(source)
        except trial.InvalidLaw:
            paths = market.submission(source, w, case["paths"], profile=PROFILE)
            break
        paths.append(
            market.replay(
                w, shocks, law, profile=PROFILE, revise=revise if revision else None
            )
        )
    for r in paths:
        audit_fn(w, r, PROFILE)
    require(paths[0]["rows"][:5] == paths[1]["rows"][:5], "fork")
    score = evaluate(w, paths, PROFILE)
    details = {}
    for h, r in enumerate(paths):
        details[f"path{h}"] = r["status"]
        details[f"stop{h}"] = r.get("q", 1 if not r["decisions"] else None)
        details[f"error{h}"] = r.get("reason", "")
    if not score:
        q, h, status = min(
            (r.get("q", 1), i, r["status"])
            for i, r in enumerate(paths)
            if r["status"] != "FEASIBLE"
        )
        return None, dict(details, failed_at=q, failure=status)
    require(
        all(len(r["rows"]) == 20 for r in paths) and pooled(paths) == score, "ledger"
    )
    rows = [x for r in paths for x in r["rows"]]
    people = [p for x in rows for p in x["households"]]
    dividends = sum(p["dividend"] for p in people)
    limit = SPEC["debt_quarters"] * 1300 * w["scale"] * 22
    return score, dict(
        details,
        failed_at=None,
        failure="",
        jobs=fmean(x["employment"] for x in rows),
        unmatched=fmean(x["failed"] for x in rows),
        net_per_capita=fmean(x["net_output"] / 2200 for x in rows),
        peak_debt_pct=100
        * max(x["budget"]["debt"] + x["budget"]["due"] for x in rows)
        / limit,
        dividend_tax_pct=100 * sum(p["dividend_tax"] for p in people) / dividends
        if dividends
        else None,
    )


def source(t, m, arm, suffix=""):
    run = previous if t.startswith("N") else trial
    answer = run.read(f"calls/{t}-{m}-{arm}{suffix}.json")
    return run.decode(answer["output"])


def one_case(t, c):
    old = t.startswith("N")
    results = {("current", "base"): replay(c, policy().source, old)}
    for m in MODELS:

        def revise(h, q, m=m):
            return source(t, m, "S", f"-{h}-{q}")

        opening = source(t, m, "S")
        results[m, "O"] = replay(c, source(t, m, "O"), old)
        results[m, "H"] = replay(c, opening, old)
        results[m, "S"] = replay(c, opening, old, revise)
        if not old:
            for v in VERSIONS:
                if v != t[0]:
                    results[m, v] = replay(c, source(v + t[1:], m, "O"))
    return results


def paired(a, b):
    return [dict(seed=TASKS[t]["seed"], **difference(a[t], b[t])) for t in TASKS]


def relative(scores, base):
    # Difference of these log gains gives a paired ratio of welfare multipliers.
    return {
        t: {k: s[k] - base[t][k] for k in ("utility", "bottom")}
        if s and base[t]
        else None
        for t, s in scores.items()
    }


def rank_change(a, b):
    grouped = defaultdict(list)
    for t in TASKS:
        grouped[TASKS[t]["seed"]].append(a[t] - b[t])
    means = {k: fmean(v) for k, v in grouped.items()}
    lo, hi = bounds([fmean(map(means.__getitem__, d)) for d in draws()])
    return {"rank_change": fmean(means.values()), "rank_lo": lo, "rank_hi": hi}


def groups(scores, details, version, tables):
    def subset(model, arm):
        return {t: scores[t][model, arm] for t in TASKS}

    base = subset("current", "base")
    ranks_by_arm = {}
    for arm in ARMS:
        rank = {
            t: ranks({m: s[m, arm] and s[m, arm]["utility"] for m in MODELS})
            for t, s in scores.items()
        }
        common = [
            t for t in TASKS if base[t] and all(scores[t][m, arm] for m in MODELS)
        ]
        by_model = {}
        for m in MODELS:
            meta = {"version": version, "arm": arm, "model": m}
            own = by_model[m] = subset(m, arm)
            contrasts = paired(own, base)
            pos = ranks_by_arm[m, arm] = {t: rank[t][m] for t in TASKS}
            errors = [d[m, arm]["failure"] for d in details.values()]
            failures = {
                k: errors.count(k) for k in ("INVALID", "DEBT_LIMIT", "NO_CONSUMPTION")
            }
            require(
                len(TASKS) - sum(failures.values())
                == sum(bool(s) for s in own.values()),
                "failures",
            )
            joint = [r for t, r in zip(TASKS, contrasts, strict=True) if t in common]
            balanced = summarize(joint) if joint else {}
            tables["ranking"].append(
                dict(
                    **meta,
                    rank=fmean(pos.values()),
                    first=sum(x == 1 for x in pos.values()),
                    feasible=errors.count(""),
                    **failures,
                    **summarize(contrasts, ci=True),
                    all_n=len(common),
                    all_cev=balanced.get("cev"),
                    all_bottom=balanced.get("bottom_cev"),
                )
            )
            outcomes = dict(meta)
            for field in INDICATORS:
                obs = [
                    (
                        details[t][m, arm].get(field),
                        details[t]["current", "base"].get(field),
                    )
                    for t in TASKS
                ]
                valid = [(a, b) for a, b in obs if a is not None and b is not None]
                outcomes[field] = fmean(a for a, b in valid) if valid else None
                outcomes[field + "_delta"] = (
                    fmean(a - b for a, b in valid) if valid else None
                )
                outcomes[field + "_n"] = len(valid)
            tables["outcomes"].append(outcomes)
            if arm == "S":
                for ref in ("H", "O"):
                    rows = paired(own, subset(m, ref))
                    tables["revisions"].append(
                        dict(**meta, against=ref, **summarize(rows, ci=True))
                    )
            if version != "v3.1" and arm == "O":
                for v, name in VERSIONS.items():
                    if version != name:
                        rows = paired(own, subset(m, v))
                        tables["transfer"].append(
                            dict(**meta, origin=name, **summarize(rows, ci=True))
                        )
        for a, b in combinations(MODELS, 2):
            tables["duels"].append(
                dict(
                    version=version,
                    arm=arm,
                    a=a,
                    b=b,
                    **summarize(paired(by_model[a], by_model[b]), ci=True),
                )
            )
    for t, values in scores.items():
        for (m, arm), s in values.items():
            if arm in ARMS or arm == "base":
                name, target = "tasks", arm
            else:
                name, target = "transplants", VERSIONS[arm]
            tables[name].append(
                dict(
                    version=version,
                    original=t,
                    **TASKS[t],
                    arm=target,
                    model=m,
                    rank=ranks_by_arm[m, arm][t] if arm in ARMS else None,
                    utility=s and s["utility"],
                    bottom=s and s["bottom"],
                    **details[t][m, arm],
                    **difference(s, base[t]),
                )
            )
    return ranks_by_arm


def generate(out, cases):
    tables = defaultdict(list)
    scores, positions = {}, {}
    for v, version in VERSIONS.items():
        values, details = {}, {}
        for t in TASKS:
            key = v + t[1:]
            result = one_case(key, cases[key])
            values[t] = {k: r[0] for k, r in result.items()}
            details[t] = {k: r[1] for k, r in result.items()}
        positions[v] = groups(values, details, version, tables)
        scores[v] = values
    for v, ref in (("R", "N"), ("F", "N"), ("F", "R")):
        for m in MODELS:
            for arm in ARMS:

                def gains(x, m=m, arm=arm):
                    values = scores[x]
                    return relative(
                        {t: s[m, arm] for t, s in values.items()},
                        {t: s["current", "base"] for t, s in values.items()},
                    )

                rows = paired(gains(v), gains(ref))
                feasibility = [
                    difference(scores[v][t][m, arm], scores[ref][t][m, arm])
                    for t in TASKS
                ]
                change = sum(r["gained"] - r["lost"] for r in feasibility)
                tables["change"].append(
                    dict(
                        version=VERSIONS[v],
                        ref=VERSIONS[ref],
                        model=m,
                        arm=arm,
                        feasible_change=change,
                        **rank_change(positions[v][m, arm], positions[ref][m, arm]),
                        **summarize(rows, ci=True),
                    )
                )
    require(
        len(tables["tasks"]) == 96 * 13 and len(tables["transplants"]) == 64 * 8,
        "coverage",
    )
    for name, rows in tables.items():
        save(out / (name + ".csv"), rows)


def manifest(out):
    paths = [
        HERE / "evaluate.py",
        HERE / "SUPPLEMENT_zh.md",
        previous.HERE / "stats.py",
        ROOT / "replay_v3_1/common.py",
    ]
    for folder in (HERE, previous.HERE):
        if (folder / "interruptions.jsonl").exists():
            paths.append(folder / "interruptions.jsonl")
        paths.extend(
            folder / name for name in ("sample.json", "answers.json", "lock.json")
        )
    return {
        "inputs": {str(p.relative_to(ROOT)): sha(p) for p in paths},
        "results": {p.name: sha(p) for p in out.glob("*.csv")},
    }


def run(action):
    cases = previous.check() | trial.check()
    if action == "build":
        OUT.mkdir()
        generate(OUT, cases)
        dump(OUT / "manifest.json", manifest(OUT))
    seal = trial.read("results/manifest.json")
    require(manifest(OUT) == seal, "analysis files changed")
    if action == "verify":
        with tempfile.TemporaryDirectory() as tmp:
            generate(Path(tmp), cases)
            require(manifest(Path(tmp)) == seal, "replay mismatch")
    print(
        "Verified",
        len(cases),
        "tasks across three environments,",
        len(seal["results"]),
        "tables",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("build", "check", "verify"))
    run(parser.parse_args().action)
