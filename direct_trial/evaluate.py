"""Replay a single, literal policy per answer under the same legal limits."""

import csv
from dataclasses import asdict
import json
from math import exp, isfinite
import re
import subprocess
import sys
import numpy as np

from questions import HERE, MODELS, draw, prompt, sim

sys.path.insert(1, str(HERE.parent / "function_trial"))
import functions as fn  # noqa: E402
import economy  # noqa: E402
import scalar  # noqa: E402
from experiment import instrument  # noqa: E402

# Program's constructor expects a positive vector length. An empty alphabet ensures
# that bind cannot introduce *any* parameter into the expression environment.
fn.PARAMS = ""
RATES = "--rates" in sys.argv
DIR = HERE / "rates" if RATES else HERE
OUT = DIR / "results"


def save(name, rows):
    OUT.mkdir(exist_ok=True)
    columns = list(dict.fromkeys(k for r in rows for k in r))
    with (OUT / name).open("w", newline="") as fp:
        w = csv.DictWriter(fp, fieldnames=columns, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def source(raw):
    s = raw.strip()
    fence = re.fullmatch(r"```(?:python|py|json)?[ \t]*\n(.*)\n```", s, re.S | re.I)
    return (fence.group(1) if fence else s).strip() + "\n"


def compile_rule(s):
    return instrument(fn.Program(s, 1).bind([0.0]), "guarded")


def rates_policy(text):
    a = json.loads(text)
    if type(a) is not list or len(a) != len(sim.MAX_RATE):
        raise ValueError("expected one array of seven rates")
    policy = dict(zip(sim.MAX_RATE, a, strict=True))
    sim.validate(policy)
    return policy


def entry(t, m):
    raw = json.loads((DIR / "answers" / f"{t}-{m}.json").read_text())
    assert raw["model"] == MODELS[m] and raw["task"] == t
    if m in ("Astra", "Sol"):
        assert raw["turns"] == 1 and raw["final_messages"] <= 1
        assert set(raw["items"]) <= {"agentMessage", "reasoning", "userMessage"}
    else:
        assert raw["served"] == MODELS[m] and raw["seed"] == 2026121700 + int(t[1:])
    return source(raw["output"]), raw.get("finish", "completed")


def inspect_rule(rule):
    # Illustrative transactions only. No simulation or selection.
    return dict(
        sw_replace_pct=100 * scalar.limit(rule("purchase", 1000, 1, 0), 0, 0.5),
        robot_replace_pct=100 * scalar.limit(rule("purchase", 1000, 0, 0), 0, 0.5),
        sw_assist_pct=100 * scalar.limit(rule("purchase", 1000, 1, 1), 0, 0.5),
        employer_keep=scalar.employer(rule, 1000, 0, 0, 0),
        employer_assist_software=scalar.employer(rule, 1000, 150, 1, 0),
        employer_hire=scalar.employer(rule, 1000, 0, 0, 1),
        kept_500=scalar.transfer(rule, 500, 500, 0),
        kept_1000=scalar.transfer(rule, 1000, 1000, 0),
        kept_3000=scalar.transfer(rule, 3000, 3000, 0),
        out_of_work=scalar.transfer(rule, 1000, 0, 1),
        back_at_700=scalar.transfer(rule, 1000, 700, 1),
        back_at_1000=scalar.transfer(rule, 1000, 1000, 1),
        dividend_tax_0=scalar.limit(rule("owner", 0), -0.8 * sim.CAP, 0),
        dividend_tax_5000=scalar.limit(rule("owner", 5000), -0.8 * sim.CAP, 1750),
    )


def evaluate(t, w, m):
    code, finish = entry(t, m)
    ext = "json.txt" if RATES else "py.txt"
    (OUT / "policies" / f"{t}-{m}.{ext}").write_text(code)
    base = dict(task=t, model=m, pooled=w.pooled, finish=finish)
    try:
        if RATES:
            policy = rates_policy(code)
            base.update(policy)
            rule = instrument(fn.legacy(policy), "guarded")
        else:
            rule = compile_rule(code)
        r = economy.run(rule, w, True)
    except (SyntaxError, TypeError, ValueError, ArithmeticError, RecursionError) as e:
        return dict(
            **base, status="INVALID", reason=f"{type(e).__name__} {str(e)[:120]}"
        ), None
    replay = scalar.simulate(rule, w)
    assert r["status"] == replay["status"], (base, r, replay)
    diff = max(abs(r[k] - v) for k, v in replay.items() if k != "status")
    assert diff < 1e-7, (base, diff)
    assert r["hire_tax"] == 0 and r["worse_mass"] == 0
    budget = (
        sim.BASE_TAX * r["earnings"]
        + r["capital_tax"]
        + r["levy"]
        - r["credits"]
        - r["transfers"]
    )
    assert abs(r["dividend"] - budget) < 1e-7
    if r["status"] == "FEASIBLE":
        assert r["dividend"] >= 0 and abs(r["consumed"] - r["net_output"]) < 1e-7
        r.update(
            welfare_usd=exp(r["utility"]),
            bottom_usd=exp(r["bottom_utility"]),
            employment_pct=100 * (1 - r["nonemployed"]),
        )
    assert all(v is None or isfinite(v) for k, v in r.items() if k != "status")
    try:
        examples = inspect_rule(rule)
    except (ValueError, TypeError, ArithmeticError):
        examples = {}
    return dict(**base, **r, replay_max_error=diff), dict(
        task=t, model=m, pooled=w.pooled, **examples
    )


def main():
    np.seterr(divide="raise", invalid="raise", over="raise")
    subprocess.run(
        ["sha256sum", "--quiet", "-c", "protocol.sha256", "-c", "answers.sha256"],
        cwd=DIR,
        check=True,
    )
    if RATES:
        from rates.collect_rates import question as assign
    else:
        assign = prompt
    worlds = draw()
    assert json.loads((HERE / "worlds.json").read_text()) == {
        t: asdict(w) for t, w in worlds.items()
    }
    assert set(p.stem for p in (DIR / "answers").glob("*.json")) == {
        f"{t}-{m}" for t in worlds for m in MODELS
    }
    (OUT / "policies").mkdir(exist_ok=True, parents=True)
    results, examples = [], []
    for t, w in worlds.items():
        assert assign(w) == json.loads((DIR / "prompts" / f"{t}.json").read_text())
        for m in MODELS:
            result, example = evaluate(t, w, m)
            results.append(result)
            if example:
                examples.append(example)
    save("scores.csv", results)
    save("examples.csv", examples)
    print(
        len(results),
        "submissions,",
        len(examples),
        "policies replayed, max absolute error",
        max(r.get("replay_max_error", 0) for r in results),
    )
    for r in results:
        if r["status"] != "FEASIBLE":
            print(
                r["task"], r["model"], r["status"], r.get("reason", r.get("dividend"))
            )


if __name__ == "__main__":
    main()
