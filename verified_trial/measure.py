"""Offline replay. No network requests. The final step is determined from the verification records."""

import csv
import subprocess
from collections import Counter, defaultdict
from statistics import median
from math import isclose
import numpy as np
from roles import HERE, OLD, KEYS, record, origin, read, text, target, code, ev
from collect_verified import chain, path
import controls
import pilot
from language_trial import verify as previous_check
from score import ranking, MODELS, WORLDS
from probes import compare, vector

OUT = HERE / "results"
BRANCHES = {"initial": OUT / "initial", "final": OUT}


def readcsv(p):
    with p.open() as fp:
        return list(csv.DictReader(fp))


def save(name, rows):
    ev.OUT = OUT
    ev.save(name, rows)


def verify_inputs():
    np.seterr(divide="raise", invalid="raise", over="raise")
    assert not ev.RATES and ev.fn.PARAMS == ""
    subprocess.run(
        [
            "sha256sum",
            "--quiet",
            "-c",
            "protocol.sha256",
            "-c",
            "controls.sha256",
            "-c",
            "responses.sha256",
        ],
        cwd=HERE,
        check=True,
    )
    subprocess.run(
        [
            "sha256sum",
            "--quiet",
            "-c",
            "protocol.sha256",
            "-c",
            "answers.sha256",
            "-c",
            "translator.sha256",
            "-c",
            "results.sha256",
        ],
        cwd=OLD,
        check=True,
    )
    assert len(KEYS) == 72 and sum("原答复" in record(k) for k in KEYS) == 14
    assert len(WORLDS) == 18 and len(MODELS) == 4
    pilot.check()
    ledger = {k: chain(k, True) for k in KEYS}
    assert {
        path(k, role, r["step"]) for k, x in ledger.items() for r in x for role in "tv"
    } == set((HERE / "calls").glob("*.json"))
    assert all(all(not d["passed"] for d in x[:-1]) for x in ledger.values())
    save("ledger.csv", [r for x in ledger.values() for r in x])
    return ledger


def result(x, branch):
    if branch == "initial":
        return x[0]
    if x[-1]["passed"]:
        return x[-1]
    return dict(
        **{**x[-1], "kind": "UNRESOLVED", "draft": "UNRESOLVED " + x[-1]["verdict"]}
    )


def simulate(ledger, branch):
    folder = BRANCHES[branch]
    ev.OUT = ranking.OUT = folder
    (folder / "policies").mkdir(exist_ok=True, parents=True)
    scores = []
    samples = []
    for t, w in WORLDS.items():
        for m in MODELS:
            k = next(k for k, pair in KEYS.items() if pair == (t, m))
            d = result(ledger[k], branch)
            finish = read(origin(k)).get("finish", "completed")
            if d["kind"] == "OK":
                source = code(d["draft"])
                ev.entry = lambda task, model: (source, finish)
                r, sample = ev.evaluate(t, w, m)
                assert r["status"] != "INVALID" and sample
                samples.append(sample)
            else:
                r = dict(
                    task=t,
                    model=m,
                    pooled=w.pooled,
                    finish=finish,
                    status="INVALID",
                    reason=d["draft"],
                )
            r.update(key=k, step=d["step"], translation=d["kind"])
            scores.append(r)
    ev.save("scores.csv", scores)
    ev.save("examples.csv", samples)
    ranking.main()
    previous_check.check(folder)
    print(
        branch,
        len(samples),
        "simulated. Max difference",
        max(r.get("replay_max_error", 0) for r in scores),
    )


def controls_report():
    saved = {j: controls.run_one(j, True) for j in controls.JOBS}
    rows = []
    for i, (p, good, bad) in enumerate(controls.TESTS):
        assert compare(good, bad)[0] not in ("both_fail", "grid_equal")
        row = dict(test=i, policy=p, gold=good, mutant=bad)
        for role in ("terra", "sol", "pass", "reject"):
            s = saved[i, role]
            row[role] = s
            if role == "pass":
                ok = s == "PASS"
            elif role == "reject":
                ok = s.startswith("REJECT ")
            else:
                ok = compare(good, s)[0] in ("both_fail", "grid_equal")
            row[role + "_correct"] = int(ok)
        rows.append(row)
    save("controls.csv", rows)
    print(
        "controls",
        {k: sum(r[k] for r in rows) for k in rows[0] if k.endswith("_correct")},
    )


def usage():
    stats = defaultdict(list)
    for d in ("calls", "controls", "pilot"):
        for f in sorted((HERE / d).glob("*.json")):
            r = read(f)
            kind = "translation" if f.stem.split("-")[-1][0] == "t" else "verification"
            label = (
                d
                if d != "calls"
                else kind + ("_initial" if f.stem.endswith("0") else "_repeat")
            )
            stats[label, r["model"], r["effort"]].append(r)
    rows = []
    for (stage, m, e), rs in stats.items():
        u = [r["usage"] for r in rs]
        n = sum(x["inputTokens"] for x in u)
        c = sum(x["cachedInputTokens"] for x in u)
        o = sum(x["outputTokens"] for x in u)
        assert sum(x["totalTokens"] for x in u) == n + o and c <= n
        rows.append(
            dict(
                stage=stage,
                model=m,
                effort=e,
                calls=len(u),
                input=n,
                cached=c,
                uncached=n - c,
                output=o,
                total=n + o,
                median_seconds=median(r["elapsed"] for r in rs),
            )
        )
    save("usage.csv", rows)
    print(
        "formal calls only",
        {
            k: sum(r[k] for r in rows if r["stage"] not in ["pilot", "controls"])
            for k in list(rows[0])[3:-1]
        },
    )


def perkey(p):
    return {r["key"]: r for r in readcsv(p / "scores.csv")}


def differences(a, b):
    if a["status"] != b["status"]:
        return "status"
    if a["status"] == "INVALID":
        return "both_unavailable"
    for col in [
        "net_output",
        "earnings",
        "pretax_profits",
        "levy",
        "credits",
        "transfers",
        "capital_tax",
        "dividend",
        "displaced",
        "assisted",
        "rehired",
        "nonemployed",
        "utility",
        "bottom_utility",
        "welfare_usd",
        "bottom_usd",
        "employment_pct",
    ]:
        if a[col] or b[col]:
            if not isclose(float(a[col]), float(b[col]), abs_tol=1e-8, rel_tol=0):
                return "numbers"
    return "unchanged"


def diagnose(ledger):
    folders = {
        "old_auto": OLD / "results/automatic",
        "old_review": OLD / "results",
        **BRANCHES,
    }
    scores = {s: perkey(d) for s, d in folders.items()}
    ranks = {
        s: {x["task"]: x for x in readcsv(d / "ranked.csv")} for s, d in folders.items()
    }
    rounds = [
        dict(
            stage=s,
            **{
                k: r[k]
                for k in (
                    "model",
                    "n",
                    "feasible",
                    "invalid",
                    "deficit",
                    "nonpositive",
                    "sole_first",
                    "joint_first",
                    "mean_rank",
                )
            },
        )
        for s, d in folders.items()
        for r in readcsv(d / "summary.csv")
        if r["group"] == "all"
    ]
    save("rounds.csv", rounds)
    cases = []
    tests = []
    transitions = []
    winners = []
    for k, x in ledger.items():
        t, m = KEYS[k]
        initial, final = x[0], result(x, "final")
        a, b = scores["initial"][k], scores["final"][k]
        cases.append(
            dict(
                task=t,
                model=m,
                key=k,
                passes_first=initial["passed"],
                checks=len(x),
                resolved=x[-1]["passed"],
                first_verdict=initial["verdict"],
                last_verdict=x[-1]["verdict"],
                initial_kind=initial["kind"],
                final_kind=final["kind"],
                initial_status=a["status"],
                final_status=b["status"],
                initial_welfare=a["welfare_usd"],
                final_welfare=b["welfare_usd"],
                initial_balance=a["dividend"],
                final_balance=b["dividend"],
                change=differences(a, b),
                final_reason=b["reason"],
            )
        )
        scripts = {
            s: text(target(k, scores[s][k]["version"]))
            for s in ["old_auto", "old_review"]
        }
        scripts.update(initial=initial["draft"], final=final["draft"])
        for left, right in [
            ("initial", "final"),
            ("old_auto", "old_review"),
            ("old_review", "initial"),
            ("old_review", "final"),
        ]:
            u = scores[left][k]
            v = scores[right][k]
            meta = dict(left=left, right=right, task=t, model=m, key=k)
            if "UNRESOLVED" in [u["translation"], v["translation"]]:
                state, diffs = "unresolved", []
            else:
                state, diffs = compare(scripts[left], scripts[right])
            tests.extend(dict(**meta, **e) for e in diffs)
            transitions.append(
                dict(
                    **meta,
                    rule=state,
                    outcome=differences(u, v),
                    from_state=u["status"],
                    to_state=v["status"],
                    fields=" ".join(e["field"] for e in diffs),
                )
            )
    save("cases.csv", sorted(cases, key=lambda r: (r["task"], r["model"])))
    save("transitions.csv", transitions)
    save("counterexamples.csv", tests)
    for t in WORLDS:
        row = dict(task=t, **{s: r[t]["first"] for s, r in ranks.items()})
        row.update(
            changed_order=int(
                any(
                    ranks["initial"][t][m + "_rank"] != ranks["final"][t][m + "_rank"]
                    for m in MODELS
                )
            )
        )
        winners.append(row)
    save("winners.csv", winners)
    print(
        "grid outputs per executable rule",
        sum(a.size for a in vector(controls.TESTS[0][1]).values()),
    )
    print(
        "agreement by attempt",
        Counter((len(x), x[-1]["passed"]) for x in ledger.values()),
    )
    print("winners", Counter((r["initial"], r["final"]) for r in winners))
    stats = []
    for a, b in dict.fromkeys((x["left"], x["right"]) for x in transitions):
        for m in ["all", *MODELS]:
            subset = [
                x
                for x in transitions
                if x["left"] == a and x["right"] == b and m in ("all", x["model"])
            ]
            nr = Counter(r["rule"] for r in subset)
            ny = Counter(r["outcome"] for r in subset)
            row = dict(
                left=a,
                right=b,
                model=m,
                n=len(subset),
                **{
                    s: nr[s]
                    for s in [
                        "both_fail",
                        "grid_equal",
                        "numeric_change",
                        "delivery_change",
                        "unresolved",
                    ]
                },
                **{
                    s: ny[s]
                    for s in ["status", "numbers", "both_unavailable", "unchanged"]
                },
            )
            stats.append(row)
            if m == "all":
                print(row)
    save("reliability.csv", stats)
    disputed = {r["task"] for r in cases if not r["resolved"]}
    group = ranking.by_task(list(scores["final"].values()))
    clear = {t: g for t, g in group.items() if t not in disputed}
    save("without_disputes.csv", ranking.summarize(clear, "resolved_cases"))
    save("without_disputes_pairs.csv", ranking.pair_table(clear))
    return cases


def main():
    ledger = verify_inputs()
    controls_report()
    usage()
    for branch in BRANCHES:
        simulate(ledger, branch)
    diagnose(ledger)


if __name__ == "__main__":
    main()
