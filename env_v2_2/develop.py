"""Shared screen, independent equal-budget refinements, nested zero-change fallback."""

import json
import random
from concurrent.futures import ProcessPoolExecutor
from statistics import fmean, stdev
from time import perf_counter

from env_v2.score import aggregate, cev
from env_v2_1.develop import bundles

from .engine import replay
from .law import ROOT, Law, policy
from .scenarios import FEEDBACK, FORK, LOCAL, generate

KINDS = (*LOCAL, *FEEDBACK, "ordinary")
SEEDS = {k: list(range(52000 + i * 100, 52012 + i * 100)) for i, k in enumerate(KINDS)}
SHARED, EXTRA = 192, 96
BUDGET = SHARED + EXTRA
SIGNAL = dict(
    pay_cycle="wage < 900", outside_cycle="outside > 300", technology="rent < 1.0"
)
FIELDS = (
    "levy",
    "hire",
    "first",
    "repeat",
    "course",
    "tax",
    "benefit",
    "cutoff",
    "owner",
)
LEVELS = (
    (0, 0.35, 0.5),
    (0, 0.06, 0.12, 0.15),
    (0, 0.25, 0.55, 0.8),
    (0, 0.15, 0.4, 0.8),
    (0, 0.4, 0.8),
    (0, 0.10, 0.15, 0.20, 0.25, 0.30, 0.35),
    (0, 75, 150, 200, 250, 300, 350, 400),
    (0, 900, 1050, 1200),
    (0, 0.2, 0.35),
)


def grid():
    return [
        (levy, h, j, j, c, t, b, cut[0] if cut else 0, 0.35)
        for levy, h, j, c, t, b, *cut in bundles()
    ]


def terms(x):
    levy, hire, first, repeat, course, tax, benefit, cut, owner = x
    amount = f"({benefit} if old < {cut} else 0)" if cut and benefit else str(benefit)
    return (
        f"{levy}*(1-staff)",
        f"{hire}*hire*pay+({first} if first else {repeat})*invoice+{course}*course",
        f"{amount}*lost if pay==0 else -{tax}*pay",
        f"{owner}*div",
    )


def program(off, kind=None, on=None):
    if on is None or terms(off) == terms(on):
        return policy(*terms(off))
    return policy(
        *(f"({a}) if {SIGNAL[kind]} else ({b})" for a, b in zip(terms(on), terms(off)))
    )


def variants(kind, base, dynamic):
    """One-coordinate moves on each branch, targeted crosses, then joint random moves."""
    rng = random.Random(f"c3/{kind}/{dynamic}")
    seen = set() if dynamic else {terms(x) for x in grid()}
    pairs = []

    def add(off, on):
        a, b = terms(off), terms(on)
        key = (a, b) if dynamic else a
        if key in seen or (dynamic and a == b) or len(pairs) >= EXTRA:
            return
        seen.add(key)
        pairs.append((off, on))

    def change(x, i, v):
        return (*x[:i], v, *x[i + 1 :])

    for i, levels in enumerate(LEVELS):
        for v in levels:
            x = change(base, i, v)
            add(base if dynamic else x, x)
            if dynamic:
                add(x, base)
    if dynamic:
        for h in (0.06, 0.15):
            for b in (150, 250, 300):
                off = (0.5, h, 0, 0, 0.8, 0.25, b, 0, 0.35)
                for a, r in ((0.55, 0.55), (0.8, 0), (0.8, 0.15), (0, 0)):
                    on = (
                        (0.5, 0.15, a, r, 0.8, 0.25, 300, 0, 0.35)
                        if kind == "technology"
                        else (0.5, h, a, r, 0.8, 0.15, 0, 0, 0.35)
                    )
                    add(off, on)
    while len(pairs) < EXTRA:

        def mutate():
            return tuple(
                rng.choice(level) if rng.random() < 0.4 else v
                for level, v in zip(LEVELS, base)
            )

        x = mutate()
        add(x, mutate() if dynamic else x)
    return pairs


def evaluate(job):
    kind, seed, sources = job
    case = generate(kind, seed)
    scores = []
    for src in sources:
        law = Law(src)
        scores.append(
            [
                aggregate(
                    [replay(w, path, law, logging=False) for path in case["paths"]]
                )
                for w in case["worlds"]
            ]
        )
    return scores


def grade(results, side=None):
    table = []
    for sample in zip(*results, strict=True):
        values = [
            fmean(row) if side is None else row[side]
            for row in sample
            if None not in row
        ]
        table.append((len(values), fmean(values) if values else -1e9))
    return table


def best(table):
    return max(range(len(table)), key=table.__getitem__)


def search():
    if (ROOT / "protocol/lock.json").exists():
        raise FileExistsError("development closed")
    start = perf_counter()
    policies, shortlist, logs, noise = {}, {}, {}, {}
    initial = grid()
    with ProcessPoolExecutor(max_workers=8) as pool:
        for kind in KINDS:

            def score(pairs):
                sources = [program(a, kind, b).source for a, b in pairs]
                return list(
                    pool.map(evaluate, [(kind, s, sources) for s in SEEDS[kind]])
                )

            shared = score([(x, x) for x in initial])
            leader = best(grade(shared))
            base = initial[leader]
            fixed = variants(kind, base, False)
            extra = score(fixed)
            bundles_all = initial + [a for a, b in fixed]
            static = [program(x) for x in bundles_all]
            raw = [x + y for x, y in zip(shared, extra)]
            trial = logs[kind] = dict(leader=leader, fixed=bundles_all)

            def pick(label, side=None):
                table = grade(raw, side)
                i = best(table)
                trial[label] = dict(scores=table, best=i)
                return static[i].source

            common = shortlist[kind] = pick("pooled")
            if kind in LOCAL:
                policies[kind] = dict(P=pick("P", 0), Q=pick("Q", 1))
                shortlist[kind + "_P"], shortlist[kind + "_Q"] = policies[kind].values()
            elif kind in FEEDBACK:
                dynamic = variants(kind, base, True)
                dyn = score(dynamic)
                # Both searches get the same shared scores and 96 independent proposals.
                # Reuse every constant score as an exact zero-change option at selection.
                table = grade(raw) + grade(dyn)
                laws = static + [program(a, kind, b) for a, b in dynamic]
                rejected = []
                cases = [generate(kind, s) for s in SEEDS[kind]]
                for i in sorted(range(len(table)), key=table.__getitem__, reverse=True):
                    if all(
                        aggregate(
                            [
                                replay(
                                    c["worlds"][0],
                                    path,
                                    laws[i],
                                    freeze=FORK,
                                    logging=False,
                                )
                                for path in c["paths"]
                            ]
                        )
                        is not None
                        for c in cases
                    ):
                        break
                    rejected.append(i)
                else:
                    raise ValueError("no feasible frozen control")
                trial.update(
                    dynamic=dynamic,
                    auto=dict(scores=table, best=i),
                    infeasible_frozen=rejected,
                )
                policies[kind] = dict(auto=laws[i].source, constant=common)
                diffs = []
                for c in cases:
                    deltas = []
                    for path in c["paths"]:
                        w = c["worlds"][0]
                        a = replay(w, path, laws[i])
                        if a != replay(w, path, laws[i]):
                            raise ArithmeticError("replay noise")
                        b = replay(w, path, Law(common))
                        if "utility" in a and "utility" in b:
                            deltas.append(cev(a["utility"] - b["utility"]))
                    if len(deltas) == 2:
                        diffs.append(deltas[0] - deltas[1])
                noise[kind] = dict(
                    repeated=2 * len(cases),
                    max_error=0,
                    n=len(diffs),
                    scenario_sd=stdev(diffs) if len(diffs) > 1 else None,
                )
            else:
                policies["controls"] = dict(
                    current=policy().source,
                    uniform=policy(person="-0.15*pay", owner="0.15*div").source,
                    optimized=common,
                    simple=policy(
                        ".45*(1-staff)",
                        ".12*hire*pay+.5*course",
                        "-(.15 if u < .2 else .35)*pay",
                        "0.35*div",
                    ).source,
                )
            print(
                kind,
                round(perf_counter() - start, 1),
                {k: v["best"] for k, v in trial.items() if isinstance(v, dict)},
                flush=True,
            )
    old = json.loads((ROOT.parent / "env_v2/protocol/lock.json").read_text())[
        "policies"
    ]
    policies["grid"] = old["grid"] | shortlist
    data = dict(
        seeds=SEEDS,
        budget=BUDGET,
        shared=SHARED,
        fields=FIELDS,
        signal=SIGNAL,
        trials=logs,
        policies=policies,
        noise=noise,
        paths=24
        * (BUDGET * (2 * len(LOCAL) + len(FEEDBACK) + 1) + EXTRA * len(FEEDBACK)),
    )
    (ROOT / "protocol/development.json").write_text(
        json.dumps(data, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    search()
