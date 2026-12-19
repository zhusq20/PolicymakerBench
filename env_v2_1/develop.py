"""Search only on the development set. Every arm uses the same two futures per seed."""

import json
import random
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from statistics import fmean, stdev
from time import perf_counter

from env_v2.score import aggregate, cev

from .engine import replay
from .law import ROOT, policy
from .scenarios import FEEDBACK, FORK, LOCAL, generate

KINDS = (*LOCAL, *FEEDBACK, "ordinary")
SEEDS = {kind: list(range(31000 + 100 * i, 31012 + 100 * i)) for i, kind in enumerate(KINDS)}
BUDGET = 192
SIGNAL = dict(pay_cycle="wage < 900", outside_cycle="outside > 300", technology="rent < 1.0")


def bundles():
    """Structured corners, followed by a deterministic space-filling sample without replacement."""
    rng = random.Random(8371)
    grid = []
    for tax in (0, 0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.35):
        for levy, hire, joint, course, benefit in [
            (0.45, 0.12, 0, 0, 0),
            (0.50, 0.12, 0.3, 0.8, 0),
            (0.50, 0.06, 0, 0.8, 0),
            (0.35, 0.06, 0.3, 0.8, 0),
            (0.50, 0.12, 0.3, 0.8, 150),
            (0.50, 0.06, 0, 0.8, 250),
        ]:
            grid.append((levy, hire, joint, course, tax, benefit))
    while len(grid) < 96:
        v = tuple(
            rng.choice(levels)
            for levels in [
                (0, 0.15, 0.30, 0.4, 0.5),
                (0, 0.06, 0.12, 0.15),
                (0, 0.15, 0.35, 0.6),
                (0, 0.4, 0.8),
                (0, 0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.35),
                (0, 75, 150, 250, 375),
            ]
        )
        if v not in grid:
            grid.append(v)
    # Second block explores interior transfer amounts and joint-use support.
    for hire, joint, tax, benefit in product(
        (0.06, 0.15), (0, 0.55), (0.15, 0.25, 0.35), (50, 125, 200, 300)
    ):
        grid.append((0.50, hire, joint, 0.8, tax, benefit))
    # Targeted insurance for lower reference wages. Narrow eligibility keeps a tax base in recessions.
    for cutoff, tax, benefit, joint in product(
        (900, 1050), (0.15, 0.25, 0.35), (100, 175, 250, 350), (0, 0.4)
    ):
        grid.append((0.5, 0.06, joint, 0.8, tax, benefit, cutoff))
    assert len(set(grid)) == BUDGET
    return grid


def program(bundle, kind=None, index=0):
    def terms(choice):
        levy, hire, joint, course, tax, benefit, *limit = choice
        if limit:
            benefit = f"({benefit} if old < {limit[0]} else 0)"
        return [
            f"{levy}*(1-staff)",
            f"{hire}*hire*pay+{joint}*invoice+{course}*course",
            f"{benefit}*lost if pay==0 else -{tax}*pay",
        ]

    values = terms(bundle)
    if kind:
        # The inactive and active branches are fixed before any path is read.
        base = (0.5, 0.06, 0, 0.8, 0.35, 0)
        if kind == "technology":
            off = base if index < 48 else (0.4, 0.12, 0, 0.8, 0.35, 150)
            on = bundle
        else:
            off = base if index < 48 else (0.50, 0.12, 0.15, 0.8, 0.25, 150)
            on = bundle
        if 96 <= index < 144:
            _, hire, joint, _, tax, benefit = bundle
            if kind == "technology":
                off = (0.5, 0.06, 0, 0.8, 0.25, 200)
            else:
                off = (0.5, 0.06, 0, 0.8, tax, benefit)
                on = (0.5, hire, joint, 0.8, 0.15, 0)
        if index >= 144:
            if kind == "technology":
                off = (0.5, 0.06, 0, 0.8, 0.25, 250)
                on = (0.5, 0.15, bundle[2], 0.8, bundle[4], bundle[5])
                if bundle[6] == 1050:
                    on = (*on, bundle[6])
            else:
                off = bundle
                on = (0.5, 0.06, 0, 0.8, 0.15, 0)
        values = [f"({a}) if {SIGNAL[kind]} else ({b})" for a, b in zip(terms(on), terms(off))]
    return policy(*values, "0.35*div")


def candidates(kind):
    fixed = [program(b) for b in bundles()]
    arms = {"static": fixed}
    if kind in FEEDBACK:
        arms["auto"] = [program(b, kind, i) for i, b in enumerate(bundles())]
    return arms


def evaluate(job):
    kind, seed = job
    case = generate(kind, seed)
    results = {}
    for arm, laws in candidates(kind).items():
        results[arm] = []
        for law in laws:
            scores = []
            for w in case["worlds"]:
                pair = [
                    replay(w, shocks, law, logging=False, path=f"{kind}/{seed}/{arm}/{law.digest}")
                    for shocks in case["paths"]
                ]
                scores.append(aggregate(pair))
            results[arm].append(scores)
    return results


def rank(values):
    ok = [x for x in values if x is not None]
    return len(ok), fmean(ok) if ok else -1e9


def search():
    dest = ROOT / "protocol/development.json"
    if (ROOT / "protocol/lock.json").exists():
        raise FileExistsError("development is closed")
    candidates_all = bundles()
    policies, logs, noise, shortlist = {}, {}, {}, {}
    with ProcessPoolExecutor(max_workers=5) as pool:
        for kind in KINDS:
            arms = candidates(kind)
            results = list(pool.map(evaluate, [(kind, s) for s in SEEDS[kind]]))
            trials = {}

            def grades(arm, side=None):
                def value(pair):
                    if None in pair:
                        return None
                    return fmean(pair) if side is None else pair[side]

                return [rank([value(row[arm][i]) for row in results]) for i in range(BUDGET)]

            def pick(label, arm, side=None):
                table = grades(arm, side)
                winner = max(range(BUDGET), key=table.__getitem__)
                if arm == "auto":
                    # Feasibility screen for the required frozen-input comparison.
                    # Infeasible frozen controls cannot supply a welfare difference.
                    rejected = []
                    for i in sorted(range(BUDGET), key=table.__getitem__, reverse=True):
                        if all(
                            aggregate(
                                [
                                    replay(
                                        c["worlds"][0],
                                        path,
                                        arms[arm][i],
                                        freeze=FORK,
                                        logging=False,
                                    )
                                    for path in c["paths"]
                                ]
                            )
                            is not None
                            for c in (generate(kind, s) for s in SEEDS[kind])
                        ):
                            winner = i
                            break
                        rejected.append(i)
                    if len(rejected) == BUDGET:
                        raise ValueError("no feasible frozen control")
                    trials["infeasible_frozen"] = rejected
                trials[label] = dict(best=winner, scores=table)
                return winner

            static = pick("pooled", "static")
            common = arms["static"][static]
            shortlist[kind] = common.source
            if kind in LOCAL:
                p, q = [pick(label, "static", s) for s, label in enumerate(("P", "Q"))]
                policies[kind] = dict(P=arms["static"][p].source, Q=arms["static"][q].source)
                shortlist[kind + "_P"], shortlist[kind + "_Q"] = policies[kind].values()
            elif kind in FEEDBACK:
                auto = pick("auto", "auto")
                policies[kind] = dict(auto=arms["auto"][auto].source, constant=common.source)
                diffs, repeated = [], 0
                for seed in SEEDS[kind]:
                    c = generate(kind, seed)
                    deltas = []
                    for path in c["paths"]:
                        a = replay(c["worlds"][0], path, arms["auto"][auto])
                        if a != replay(c["worlds"][0], path, arms["auto"][auto]):
                            raise ArithmeticError("replay noise")
                        repeated += 1
                        b = replay(c["worlds"][0], path, common)
                        if "utility" in a and "utility" in b:
                            deltas.append(cev(a["utility"] - b["utility"]))
                    if len(deltas) == 2:
                        diffs.append(deltas[0] - deltas[1])
                noise[kind] = dict(
                    repeated=repeated,
                    max_error=0,
                    n=len(diffs),
                    scenario_sd=stdev(diffs) if len(diffs) > 1 else None,
                )
            else:
                policies["controls"] = dict(
                    current=policy().source,
                    uniform=policy(person="-0.15*pay", owner="0.15*div").source,
                    optimized=common.source,
                    simple=policy(
                        ".45*(1-staff)",
                        ".12*hire*pay+.5*course",
                        "-(.15 if u < .2 else .35)*pay",
                        "0.35*div",
                    ).source,
                )
            logs[kind] = trials
            print(
                kind,
                {
                    k: (v["best"], candidates_all[v["best"]], v["scores"][v["best"]])
                    for k, v in trials.items()
                    if isinstance(v, dict)
                },
                flush=True,
            )

    # c1's eight original tax controls plus all fitted fixed winners and pooled controls.
    old = json.loads((ROOT.parent / "env_v2/protocol/lock.json").read_text())["policies"]
    policies["grid"] = old["grid"] | shortlist
    data = dict(
        seeds=SEEDS,
        budget=BUDGET,
        grid=candidates_all,
        signal=SIGNAL,
        trials=logs,
        policies=policies,
        noise=noise,
        paths=BUDGET * 12 * 2 * (2 * len(LOCAL) + 2 * len(FEEDBACK) + 1),
    )
    dest.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
    return data


if __name__ == "__main__":
    start = perf_counter()
    data = search()
    print(data["paths"], "search paths", round(perf_counter() - start, 2), "seconds")
