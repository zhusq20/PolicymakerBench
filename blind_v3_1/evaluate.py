"""Offline only. Build from a complete seal or reproduce in a temporary directory."""
import argparse
from collections import defaultdict
from gzip import GzipFile
from itertools import combinations
from pathlib import Path
from statistics import fmean
import tempfile

from env_v2.score import ranks
from env_v3.design import CURRENT, RULES
from env_v3_1.score import feedback
from .opportunity import opportunity
from replay_v3_1.common import save, simulate, encode, dump
from .trial import HERE, ROOT, TASKS, MODELS, PROFILE, SEEDS, check, read, sha, require
from .replay import (load_script, execute, describe_case, compile_error, state_test, swap_test,
                     stage_log)
from .stats import ARMS, STEPS, difference, summarize, slices

OUT = HERE / "results"
COMMON = ("current", "c3", "static_common", "auto_common")
BASES = (*COMMON, "static_local", "auto_local")


def controls(c, task, choices):
    x = TASKS[task]
    pool = choices[x["axis"] + "-" + x["shock"]][PROFILE]
    laws = dict(current=CURRENT.source, c3=RULES["c3_auto"].source)
    for name in BASES[2:]:
        laws[name] = pool[name.replace("local", x["side"])]["law"]
    return {name: simulate(c, src, PROFILE)[0] for name, src in laws.items()}


def score_task(task, c, base, scripts, tables, ledger):
    scores = {}
    for model in MODELS:
        meta = dict(model=model, task=task, **TASKS[task])
        opening, seq = scripts[task, model]
        run = {"O": execute(c, opening, 1), "H": execute(c, seq, 1),
               "S7": execute(c, seq, 7), "S12": execute(c, seq, 12), "S": execute(c, seq)}
        for earlier, later, cutoff in (("H", "S7", 7), ("S7", "S12", 12), ("S12", "S", 17)):
            for a, b in zip(run[earlier][1], run[later][1], strict=True):
                require(a["rows"][:cutoff-1] == b["rows"][:cutoff-1], "prefix changed")
        for arm, result in run.items():
            score, paths = result
            scores[model, arm] = score
            if arm not in ARMS:
                continue
            script = opening if arm == "O" else seq
            tables["tasks"].append(dict(**meta, arm=arm, initial_error=compile_error(script.opening),
                                        **describe_case(result)))
            for h, path in enumerate(paths):
                ledger.write((encode(dict(**meta, arm=arm, h=h, result=path))+"\n").encode())
                tables["paths"].append(dict(**meta, arm=arm, path=h, status=path["status"],
                    stop=path.get("q", 1 if not path["decisions"] else None),
                    reason=path.get("reason", ""), utility=path.get("utility"), bottom=path.get("bottom")))
            if arm in ("O", "H"):
                frozen = simulate(c, script.opening, PROFILE, freeze=5)[0]
                tables["automatic"].append(dict(**meta, arm=arm, frozen_feasible=int(bool(frozen)),
                    **feedback(score, frozen, base["static_local"], PROFILE)))
        tables["state"].append(dict(**meta, arm="S", **state_test(c, seq, run["S"], run["H"])))
        tables["reviews"].extend(dict(**meta, **info) for info in stage_log(seq, run["S"][1]))
        for a, b in STEPS:
            tables["pairs"].append(dict(**meta, contrast=a+"-"+b, **difference(run[a][0], run[b][0])))
    for arm in ARMS:
        rank = ranks({m: s and s["utility"] for (m, k), s in scores.items() if k == arm})
        for r in tables["tasks"][-len(ARMS)*len(MODELS):]:
            if r["arm"] == arm:
                r["rank"] = rank[r["model"]]
        for a, b in combinations(MODELS, 2):
            tables["head_to_head"].append(dict(task=task, seed=TASKS[task]["seed"], arm=arm, a=a, b=b,
                                                 **difference(scores[a, arm], scores[b, arm])))
    return scores


def local(cases, scripts, scores, base, tables):
    for seed in SEEDS:
        low, high = [t for t, meta in TASKS.items() if meta["seed"] == seed]
        ref = {k: (base[low][k], base[high][k]) for k in COMMON}
        for m in MODELS:
            for arm in ARMS:
                a, b = (scripts[t, m][int(arm != "O")] for t in (low, high))
                aa, bb = (scores[t][m, arm] for t in (low, high))
                observed = arm != "S" or (a.complete() and b.complete())
                until = 17 if arm == "S" else 1
                ab = execute(cases[low], b, until)[0] if observed else None
                ba = execute(cases[high], a, until)[0] if observed else None
                x = TASKS[low]
                tables["local"].append(dict(model=m, arm=arm, seed=seed, axis=x["axis"], shock=x["shock"],
                    low=low, high=high, **swap_test(aa, ab, ba, bb, ref, observed=observed)))


def subset(rows, **kw):
    return [r for r in rows if all(r[k] == v for k, v in kw.items())]


def summary(tables, scores, base):
    for m in (*MODELS, "ALL"):
        pairs = subset(tables["pairs"], model=m) if m != "ALL" else tables["pairs"]
        for a, b in STEPS:
            contrast = a+"-"+b
            for name, group in slices(subset(pairs, contrast=contrast)):
                tables["comparisons"].append(dict(model=m, contrast=contrast, sample=name,
                                                 **summarize(group, ci=name == "all")))
        for kind in ("local", "state", "automatic"):
            items = subset(tables[kind], model=m) if m != "ALL" else tables[kind]
            for arm in dict.fromkeys(r["arm"] for r in items):
                for sample, g in slices(subset(items, arm=arm)):
                    row = dict(model=m, test=kind, arm=arm, sample=sample, n=len(g))
                    for key in ("own", "observed", "transfer_failure", "complete", "eligible", "reciprocal",
                                "comparable", "improved", "harmed", "passed"):
                        if key in g[0]:
                            row[key] = sum(r[key] for r in g)
                    if kind != "automatic":
                        valid = [r["match_cev"] for r in g if r["complete"]]
                        row["match_positive"] = sum(v > 0 for v in valid)
                        row["match_negative"] = sum(v < 0 for v in valid)
                    tables["diagnostics"].append(row)
        if m == "ALL":
            continue
        # Identical support across all three arms provides an additive decomposition in log units.
        common = [t for t in TASKS if all(scores[t][m, arm] for arm in ARMS)]
        for a, b in STEPS[:3]:
            g = [r for r in pairs if r["contrast"] == a+"-"+b and r["task"] in common]
            tables["intersection"].append(dict(model=m, contrast=a+"-"+b, n=len(g),
                **({k:v for k,v in summarize(g).items() if k != "n"} if g else {})))
        for arm in ARMS:
            g = subset(tables["tasks"], arm=arm, model=m)
            tables["ranking"].append(dict(arm=arm, model=m, n=len(g),
                rank=fmean(r["rank"] for r in g), first=sum(r["rank"] == 1 for r in g),
                feasible=sum(r["feasible"] for r in g), invalid_initial=sum(bool(r["initial_error"]) for r in g),
                all_three=len(common)))
            for k in BASES:
                pairs_base = [dict(seed=TASKS[t]["seed"], **difference(scores[t][m, arm], base[t][k]))
                              for t in TASKS]
                tables["baselines"].append(dict(arm=arm, model=m, reference=k, **summarize(pairs_base)))
    for arm in ARMS:
        for a, b in combinations(MODELS, 2):
            g = subset(tables["head_to_head"], arm=arm, a=a, b=b)
            tables["duels"].append(dict(arm=arm, a=a, b=b, **summarize(g, ci=True)))


def costs(tables):
    for m in MODELS:
        for arm in ("O", "S"):
            calls = sorted((HERE / "calls").glob(f"*-{m}-{arm}*.json"))
            records = [read(p) for p in calls]
            usage = [r["usage"] for r in records if r["usage"] is not None]
            totals = {k:sum(row[k] for row in usage) for k in
                      ("inputTokens", "cachedInputTokens", "outputTokens", "reasoningOutputTokens", "totalTokens")}
            tables["usage"].append(dict(model=m, arm=arm, calls=len(records), with_usage=len(usage),
                seconds=sum(r["elapsed"] for r in records), **totals))


def generate(output, cases):
    tables = defaultdict(list)
    choices = read(ROOT/"replay_v3_1/results/choices.json")
    scripts = {(t, m): tuple(load_script(t, m, arm) for arm in ("O", "S")) for t in TASKS for m in MODELS}
    base = {t: controls(cases[t], t, choices) for t in TASKS}
    scores = {}
    with (output/"ledger.jsonl.gz").open("wb") as stream:
        with GzipFile(filename="", fileobj=stream, mode="wb", mtime=0, compresslevel=3) as ledger:
            for t in TASKS:
                scores[t] = score_task(t, cases[t], base[t], scripts, tables, ledger)
    local(cases, scripts, scores, base, tables)
    summary(tables, scores, base)
    costs(tables)
    tables["opportunity"] = list(opportunity(cases, base, COMMON))
    require(len(tables["tasks"]) == 384 and len(tables["local"]) == 192, "coverage")
    require(len(tables["reviews"]) + 256 == sum(r["calls"] for r in tables["usage"]), "call count")
    for name, rows in tables.items():
        save(output/(name+".csv"), rows)
    dump(output/"controls.json", base)


def manifest(output):
    sources = [*HERE.glob("*.py"), HERE/"sample.json", HERE/"answers.json", HERE/"SUPPLEMENT_zh.md",
               *[ROOT/"replay_v3_1"/name for name in ("common.py","develop.py","calibrate.py","challenge.py")]]
    if (HERE/"interruptions.jsonl").exists():
        sources.append(HERE/"interruptions.jsonl")
    return dict(inputs={str(p.relative_to(ROOT)):sha(p) for p in sources},
                results={p.name:sha(p) for p in output.iterdir() if p.name != "manifest.json"})


def run(action):
    cases = check()
    if action == "build":
        OUT.mkdir()
        generate(OUT, cases)
        dump(OUT/"manifest.json", manifest(OUT))
    seal = read("results/manifest.json")
    require(manifest(OUT) == seal, "result or source changed")
    if action == "verify":
        with tempfile.TemporaryDirectory() as temp:
            generate(Path(temp), cases)
            require(manifest(Path(temp)) == seal, "reproduction mismatch")
    print("Verified", len(cases), "tasks,", len(read("answers.json")), "calls,", len(seal["results"]), "files")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("build", "check", "verify"))
    run(parser.parse_args().action)
