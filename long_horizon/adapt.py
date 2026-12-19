"""How much is adaptation worth on a 40-quarter path? Three hindsight references, one family.

constant   one set of coefficients for the whole term, never amended
contingent one never-amended law whose coefficients depend on the regime it can read
           from last quarter's published numbers (home value and orders)
piecewise  a new set of coefficients at every regime change, enacted on the exact date
           (the searcher knows the dates, a government in office does not)

contingent - constant is what reacting to the published state is worth. It needs no
amendment. piecewise - contingent is what remains for amending with foresight.
All three are found by search with the whole path in hand, so each is a lower bound.
"""

import csv
import math
import os
import random
import sys
from multiprocessing import Pool
from pathlib import Path
from statistics import fmean

from .agents import C, fixed, law
from .curve import BETA, cumulative
from .office import HORIZON, PRESETS, REGIMES, govern, scenario
from .run import SCALE, SEEDS

OUT = Path(__file__).resolve().parent / "results"
BOUNDS = dict(
    idle=(0, 0.65 * C),
    grant=(0, 0.8 * C),
    w_rate=(0, 0.35),
    o_grant=(0, 0.8 * C),
    e_pay=(-0.15, 0.15),
)
COEF = list(BOUNDS)
STOP = (0.05, 1.0)
START = dict(idle=0.0, grant=0.0, w_rate=0.35, o_grant=0.0, e_pay=-0.15)
EVALS = dict(
    constant=int(os.environ.get("E_CONST", 400)),
    contingent=int(os.environ.get("E_CONT", 1200)),
    piecewise=int(os.environ.get("E_PIECE", 1600)),
)
TYPES = list(REGIMES)  # calm, orders_low, orders_high, home_low, home_high
ORDERS = (0.7, 1.02)  # order_index sits at or below 0.55, in 0.85 to 1.0, or at or above 1.05


def text(expr, stop):
    """expr maps each coefficient to an expression string."""
    brake = f"(1 if debt < {stop:.3f} else 0)"
    return law(
        purchase="0.5 if staff == 0 else 0",
        employer=f"{expr['e_pay']}*min(pay,C)",
        person=f"0 if old == 0 else (({expr['grant']}*{brake} - {expr['w_rate']}*pay) if pay > 0 else {expr['idle']}*{brake})",
        owner=f"0.35*div - {expr['o_grant']}*{brake}",
    )


def number(k, v):
    return f"{v:.3f}" if k in ("w_rate", "e_pay") else f"{v:.1f}"


def constant_law(x, stop):
    return text({k: number(k, x[k]) for k in COEF}, stop)


def contingent_law(by_type, stop, world):
    low, high = (50 + world["outside"]) / 2, (world["outside"] + 550) / 2

    def ladder(k):
        v = {t: number(k, by_type[t][k]) for t in TYPES}
        if len(set(v.values())) == 1:
            return v["calm"]
        return (
            f"({v['home_low']} if outside < {low:.1f} else ({v['home_high']} if outside > {high:.1f} else "
            f"({v['orders_low']} if order_index < {ORDERS[0]} else ({v['orders_high']} if order_index > {ORDERS[1]} else {v['calm']}))))"
        )

    return text({k: ladder(k) for k in COEF}, stop)


def segments(regimes):
    return [(1, "calm"), *regimes]


def scheduled(sources):
    """A government that enacts sources[q] before quarter q and otherwise keeps the law."""

    def act(obs):
        return sources.get(len(obs["history"]) + 1)

    return act


def total(record):
    return sum(BETA ** (r["q"] - 1) * r["utility"] for r in record)


def climb(score, start, groups, evals, rand):
    """start = (dict group -> coefficient dict, stop). Moves touch one group, or one coefficient in all."""
    best, best_u = start, score(*start)
    step, stall = 0.25, 0
    for _ in range(evals):
        x = {g: dict(v) for g, v in best[0].items()}
        stop = best[1]
        roll = rand.random()
        if roll < 0.1:
            stop = min(STOP[1], max(STOP[0], stop + rand.gauss(0, step * 0.5)))
        else:
            targets = groups if roll < 0.3 else [rand.choice(groups)]
            for k in rand.sample(COEF, rand.choice((1, 1, 2))):
                lo, hi = BOUNDS[k]
                jump = rand.choice((lo, hi)) if rand.random() < 0.12 else None
                shift = rand.gauss(0, step * (hi - lo))
                for g in targets:
                    x[g][k] = min(hi, max(lo, jump if jump is not None else x[g][k] + shift))
        u = score(x, stop)
        if u > best_u:
            best, best_u, stall = (x, stop), u, 0
        else:
            stall += 1
            if stall > 50:
                step, stall = max(0.01, step * 0.7), 0
    return best, best_u


def work(job):
    seed, preset = job
    world, path, regimes = scenario(seed, preset)
    rand = random.Random(seed + ord(preset))
    segs = segments(regimes)

    def run(agent, audit=False):
        return govern(world, path, agent, audit=audit)

    def piece_agent(x, stop):
        return scheduled({q: constant_law(x[i], stop) for i, (q, _) in enumerate(segs)})

    agents = {}
    # constant
    (x, stop), _ = climb(lambda x, s: total(run(fixed(constant_law(x["all"], s)))), ({"all": dict(START)}, 0.5), ["all"], EVALS["constant"], rand)
    agents["constant"] = fixed(constant_law(x["all"], stop))
    # contingent, started from the constant optimum
    start = ({t: dict(x["all"]) for t in TYPES}, stop)
    (y, stop_y), _ = climb(lambda y, s: total(run(fixed(contingent_law(y, s, world)))), start, TYPES, EVALS["contingent"], rand)
    agents["contingent"] = fixed(contingent_law(y, stop_y, world))
    # the contingent coefficients enacted on the exact dates, no search
    typed = ({i: dict(y[name]) for i, (_, name) in enumerate(segs)}, stop_y)
    agents["contingent_no_lag"] = piece_agent(*typed)
    # piecewise, started from the better of the two
    flat = ({i: dict(x["all"]) for i in range(len(segs))}, stop)
    first = max((flat, typed), key=lambda s: total(run(piece_agent(*s))))
    (z, stop_z), _ = climb(lambda z, s: total(run(piece_agent(z, s))), first, list(range(len(segs))), EVALS["piecewise"], rand)
    agents["piecewise"] = piece_agent(z, stop_z)

    base = [r["utility"] for r in run(fixed(law()), audit=True)]
    out, curves = dict(seed=seed, scenario=preset, segments=len(segs)), []
    for name, agent in agents.items():
        record = run(agent, audit=True)
        gains = cumulative([r["utility"] for r in record], base)
        out[name] = gains[-1]
        out[name + "_in_office"] = record[-1]["in_office"]
        out[name + "_amended"] = record[-1]["amended"]
        curves += [dict(scenario=preset, seed=seed, agent="hindsight_" + name, q=r["q"], gain=g) for r, g in zip(record, gains)]
    out["coefficients"] = repr({name: {k: round(v, 3) for k, v in y[name].items()} for name in TYPES})
    return out, curves


def pct(weeks):
    return 100 * math.expm1(weeks / SCALE)


def main():
    jobs = [(s, p) for s in SEEDS for p in PRESETS]
    if len(sys.argv) > 1:
        jobs = jobs[: int(sys.argv[1])]
    with Pool(os.cpu_count()) as pool:
        results = pool.map(work, jobs)
    rows = [r for r, _ in results]
    save("adapt.csv", rows)
    save("adapt_curves.csv", [c for _, cs in results for c in cs])
    for s in PRESETS:
        rs = [r for r in rows if r["scenario"] == s]
        if not rs:
            continue
        print(s, len(rs), "paths")
        for name in ("constant", "contingent", "contingent_no_lag", "piecewise"):
            print("  %-18s %+6.1f weeks (%+5.1f%%)  out of office %d  amendments %.1f" % (
                name, fmean(r[name] for r in rs), pct(fmean(r[name] for r in rs)),
                sum(1 - r[name + "_in_office"] for r in rs), fmean(r[name + "_amended"] for r in rs)))
        for a, b in (("contingent", "constant"), ("piecewise", "contingent"), ("piecewise", "constant")):
            d = [r[a] - r[b] for r in rs]
            print("  %s over %s: mean %+5.1f weeks (%+.2f%%), min %+.1f, max %+.1f" % (a, b, fmean(d), pct(fmean(d)), min(d), max(d)))


def save(name, rows):
    OUT.mkdir(exist_ok=True)
    with (OUT / name).open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main()
