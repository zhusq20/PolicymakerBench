"""Check vectorized fiscal extension against original L01 and separate scalar accounting."""

from collections import Counter
import json
from multiprocessing import Pool
from functions import (
    ROOT,
    OUT,
    HERE,
    sim,
    legacy,
    LEGACY,
    legacy_policy,
    Program,
    spec,
    MODELS,
    WORLDS,
    REF,
    ALL,
)
from economy import run
from scalar import simulate
from experiment import rule_for, BUDGET
from collect_functions import prompt
from replay import load


def match(x, y):
    assert x["status"] == y["status"], (x, y)
    d = max(abs(x[k] - v) for k, v in y.items() if k != "status")
    assert d < 1e-7, (x, y, d)
    return d


def old_run(job):
    path, w = job
    p = sim.parse(path.read_bytes())
    return match(run(legacy(p), w), sim.simulate(p, w))


def new_run(path):
    row = json.loads(path.read_text())
    assert (
        sum(row["counts"].values()) == BUDGET and row["counts"].get("INVALID", 0) == 0
    )
    f, t, x = row["family"], row["task"], row["params"]

    w = sim.WORLDS[WORLDS[t]]
    rule = rule_for(f, x, row["mode"])
    r = run(rule, w, True)
    assert abs(r["credits"] - (r["employer_grant"] - r["employer_tax"])) < 1e-8
    assert abs(r["transfers"] - (r["person_grant"] - r["person_tax"])) < 1e-8
    assert (
        abs(
            r["capital_tax"]
            - (r["pretax_profits"] * sim.BASE_TAX + r["owner_tax"] - r["owner_grant"])
        )
        < 1e-8
    )
    assert (
        abs(
            r["dividend"]
            + r["transfers"]
            + r["credits"]
            - r["capital_tax"]
            - r["levy"]
            - sim.BASE_TAX * r["earnings"]
        )
        < 1e-8
    )
    if row["mode"] != "main":
        assert r["hire_tax"] == 0
    if row["mode"] == "guarded":
        assert r["worse_mass"] == 0
    if row["mode"] == "no_employer_tax":
        assert r["employer_tax"] == 0
    if f in LEGACY:
        match(r, sim.simulate(legacy_policy(f, x), w))
    check = simulate(rule, w)
    for metric, field in [("cev_pct", "utility"), ("bottom_cev_pct", "bottom_utility")]:
        assert (
            abs(sim.welfare_change(check[field], REF[t][field]) - row["result"][metric])
            < 1e-7
        )
    return match(row["result"], check)


def frozen(job):
    family, w = job
    rule = load(OUT / "policies" / f"A-{family}.json")
    return match(run(rule, w), simulate(rule, w))


def main():
    assert json.loads((HERE / "prompt.json").read_text()) == prompt()
    for f in MODELS:
        raw = json.loads((HERE / "answers" / f"{f}.json").read_text())
        assert raw["turns"] == raw["final_messages"] == 1
        Program(*spec(f))
    for attack in [
        "div.__class__",
        '__import__("sys")',
        "max.__call__(1,2)",
        "a[0]",
        "u",
        "a**100",
    ]:
        try:
            Program(spec("Flat")[0].replace("0.35 * g * div", attack), 8)
        except ValueError:
            continue
        raise AssertionError(attack)
    files = [
        path
        for folder in [
            "examples",
            "policy_trial/policies",
            "policy_trial/results",
            "design_trial/results/policies",
            "design_trial/results/vary_tax/policies",
        ]
        for path in (ROOT / folder).glob("*.json")
    ]
    jobs = [(p, w) for p in files for w in [*sim.WORLDS.values(), sim.CONTROL]]
    paths = sorted(OUT.glob("*/runs/*.json"))
    with Pool(12) as pool:
        old = pool.map(old_run, jobs)
        print(
            len(files),
            len(old),
            "old policies/runs, max abs error",
            max(old),
            flush=True,
        )
        new = pool.map(new_run, paths)
        assert len(paths) == 441
        checks = pool.map(frozen, [(f, w) for f in ALL for w in sim.WORLDS.values()])
        print(len(checks), "frozen replays against scalar evaluator", max(checks))
        print(
            Counter(p.parent.parent.name for p in paths),
            len(new),
            "scalar checks, max abs error",
            max(new),
        )


if __name__ == "__main__":
    main()
