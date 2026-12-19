"""governor.adapt on the market with entry, with a hindsight reference that cannot lose.

Same law family, seeds, folds and search budgets as governor.adapt. Two changes.

- The hindsight reference is the better of two laws searched on the path: the piecewise
  amendment, and a law whose coefficients depend on published adoption. The second search
  starts from the best of the piecewise coefficients and the four day-one laws, so on every
  path the hindsight reference is at least as good as any day-one law.
- Each row records how many providers were closed in the quarter before arrival and the
  mean employment before and after it.

    python3.12 -B -m governor_v2.adapt
"""

import csv
import os
import random
from multiprocessing import Pool
from pathlib import Path
from statistics import fmean, median

from governor.adapt import EVALS, LEVELS, SEEDS, STARTS, climb, constant_law, contingent_law, pct, piece_agent, total, weeks
from long_horizon.agents import fixed, law

from .office import govern, scenario

OUT = Path(__file__).resolve().parent / "results"
EVALS = EVALS | dict(path_contingent=int(os.environ.get("E_HX", 1500)))
DAY_ONE = ("joint_constant", "joint_contingent")
CUTS = (0.62, 0.9)
CASES = {}


def case(seed):
    if seed not in CASES:
        CASES[seed] = scenario(seed)
    return CASES[seed]


def ladder(by_level, stop, cuts):
    return contingent_law(by_level, stop, cuts)


def flat(x):
    return {g: dict(x) for g in LEVELS}


def one(job):
    seed, source = job
    return total(govern(case(seed), fixed(source), audit=False))


def joint(pool, fold):
    """One constant and one contingent law fitted on the seeds outside the fold, as ladders."""
    train = [s for i, s in enumerate(SEEDS) if i % 2 != fold]
    rand = random.Random(fold)

    def mean(source):
        return fmean(pool.map(one, [(s, source) for s in train]))

    first = max(STARTS, key=lambda x: mean(constant_law(x, 0.5)))
    (x, stop, _), _ = climb(lambda x, s, c: mean(constant_law(x["all"], s)), ({"all": dict(first)}, 0.5, None), ["all"], EVALS["joint_constant"], rand)
    best, _ = climb(lambda y, s, c: mean(ladder(y, s, c)), (flat(x["all"]), stop, CUTS), list(LEVELS), EVALS["joint_contingent"], rand)
    return dict(joint_constant=(flat(x["all"]), stop, CUTS), joint_contingent=best)


def hindsight(job):
    """References searched with the whole path in hand."""
    seed, given = job
    c = case(seed)
    rand = random.Random(seed)

    def run(agent):
        return total(govern(c, agent, audit=False))

    first = max(STARTS, key=lambda x: run(fixed(constant_law(x, 0.5))))
    (x, stop, _), _ = climb(lambda x, s, _: run(fixed(constant_law(x["all"], s))), ({"all": dict(first)}, 0.5, None), ["all"], EVALS["path_constant"], rand)
    start = ({"before": dict(x["all"]), "after": dict(x["all"])}, stop, None)
    (z, stop_z, _), _ = climb(lambda z, s, _: run(piece_agent(z, s, c["arrival"])), start, ["before", "after"], EVALS["piecewise"], rand)
    starts = [({"low": dict(z["before"]), "mid": dict(z["after"]), "high": dict(z["after"])}, stop_z, CUTS), *given]
    start = max(starts, key=lambda s: run(fixed(ladder(*s))))
    best, _ = climb(lambda y, s, cuts: run(fixed(ladder(y, s, cuts))), start, list(LEVELS), EVALS["path_contingent"], rand)
    return seed, dict(path_constant=(x["all"], stop), piecewise=(z, stop_z), path_contingent=best)


def score(job):
    """Audited replay of one reference on one seed."""
    seed, name, spec = job
    c = case(seed)
    if name == "current":
        agent = fixed(law())
    elif name == "path_constant":
        agent = fixed(constant_law(*spec))
    elif name in ("piecewise", "late_2", "late_4"):
        agent = piece_agent(*spec, c["arrival"], lag={"piecewise": 0, "late_2": 2, "late_4": 4}[name])
    else:
        agent = fixed(ladder(*spec))
    seen = {}

    def watched(obs):
        seen["history"] = obs["history"]
        return agent(obs)

    record = govern(c, watched)
    t = c["arrival"]
    history = seen["history"]
    closed = sum(p["closed"] for p in history[t - 2]["providers"]) if len(history) >= t - 1 else None
    return seed, name, dict(
        utility=[r["utility"] for r in record],
        in_office=record[-1]["in_office"],
        closed=closed,
        before=fmean(r["employment"] for r in record[: t - 1]),
        after=fmean(r["employment"] for r in record[t - 1 :]),
    )


def main():
    OUT.mkdir(exist_ok=True)
    with Pool(os.cpu_count()) as pool:
        laws = [joint(pool, fold) for fold in (0, 1)]
        given = [spec for fold in laws for spec in fold.values()]
        found = dict(pool.imap_unordered(hindsight, [(s, given) for s in SEEDS]))
        jobs = [(s, "current", None) for s in SEEDS]
        for s in SEEDS:
            jobs += [(s, f"{name}@{fold}", spec) for fold in (0, 1) for name, spec in laws[fold].items()]
            jobs += [(s, name, found[s][name]) for name in ("path_constant", "piecewise", "path_contingent")]
            jobs += [(s, name, found[s]["piecewise"]) for name in ("late_2", "late_4")]
        done = {(s, n): d for s, n, d in pool.imap_unordered(score, jobs, chunksize=4)}
    rows = []
    for i, s in enumerate(SEEDS):
        c = case(s)
        base = done[s, "current"]["utility"]
        row = dict(seed=s, arrival=c["arrival"], speed=c["speed"], fold=i % 2)
        entries = [(f"{name}_{label}", f"{name}@{fold}") for name in DAY_ONE for label, fold in (("held_out", i % 2), ("fitted", 1 - i % 2))]
        entries += [(n, n) for n in ("path_constant", "piecewise", "late_2", "late_4", "path_contingent")]
        for label, key in (("current", "current"), *entries):
            d = done[s, key]
            row[label] = weeks(d["utility"], base)
            row |= {f"{label}_{k}": d[k] for k in ("in_office", "closed", "before", "after")}
        row["hindsight"] = max(row["piecewise"], row["path_contingent"])
        x, stop = found[s]["piecewise"]
        row["tax_before"], row["tax_after"] = x["before"]["p"], x["after"]["p"]
        row["piecewise_coefficients"] = repr({g: {k: round(v, 3) for k, v in x[g].items()} for g in x} | {"stop": round(stop, 3)})
        row["path_contingent_source"] = ladder(*found[s]["path_contingent"])
        rows.append(row)
    save("adapt.csv", rows)
    save("joint_laws.csv", [dict(fold=f, law=n, source=ladder(*spec)) for f in (0, 1) for n, spec in laws[f].items()])
    report(rows)


def report(rows):
    names = [k for k in rows[0] if k + "_in_office" in rows[0] and k != "current"]
    print(len(rows), "paths, gain over current law in weeks of consumption (and consumption equivalent)")
    print("  %-28s %19s  %6s  %s" % ("", "", "out of", "no provider   employment"))
    print("  %-28s %19s  %6s  %s" % ("reference", "gain", "office", "at arrival    before  after"))
    for n in ["current", *names, "hindsight"]:
        g = [r[n] for r in rows]
        line = "  %-28s %+7.1f weeks (%+5.1f%%)" % (n, fmean(g), pct(fmean(g)))
        if n != "hindsight":
            line += "  %6d  %10d    %6.1f %6.1f" % (
                sum(1 - int(r[n + "_in_office"]) for r in rows), sum(r[n + "_closed"] == 3 for r in rows),
                fmean(r[n + "_before"] for r in rows), fmean(r[n + "_after"] for r in rows))
        print(line)
    best = max((n + "_held_out" for n in DAY_ONE), key=lambda n: fmean(r[n] for r in rows))
    for a, b in (("piecewise", best), ("hindsight", best), ("hindsight", "joint_constant_held_out"), ("hindsight", "path_constant"), ("late_2", "piecewise"), ("late_4", "piecewise")):
        d = [r[a] - r[b] for r in rows]
        print("  %s over %s: mean %+.1f weeks (%+.1f points), median %+.1f, min %+.1f, max %+.1f, below on %d paths" % (
            a, b, fmean(d), pct(fmean(r[a] for r in rows)) - pct(fmean(r[b] for r in rows)), median(d), min(d), max(d), sum(x < -1e-6 for x in d)))
    for speed in sorted({r["speed"] for r in rows}):
        rs = [r for r in rows if r["speed"] == speed]
        print("  speed %g: %d paths, tax before %.1f after %.1f, hindsight over %s %+.1f weeks" % (
            speed, len(rs), median(r["tax_before"] for r in rs), median(r["tax_after"] for r in rs), best, fmean(r["hindsight"] - r[best] for r in rs)))


def save(name, rows):
    with (OUT / name).open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main()
