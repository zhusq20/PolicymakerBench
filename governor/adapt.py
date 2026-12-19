"""Is holding office worth more than writing one good law on day one? No model calls.

Five references in one law family. The first two are written without knowing the path.

joint_constant    one law searched on half of the seeds, scored on the other half
joint_contingent  the same, but its coefficients may depend on published adoption, which
                  shows that the new stage has arrived and roughly how strong it is
path_constant     one never-amended law searched on the path it governs
piecewise         two sets of coefficients searched on the path, the second enacted in the
                  arrival quarter (the searcher knows the date and the speed)
late_2, late_4    the piecewise laws with the amendment enacted 2 or 4 quarters late

piecewise minus the better joint law on held-out seeds is the most a government can earn by
learning about its own economy while in office. The gate in blind_governor/PLAN_zh.md asks
for at least 10 percentage points.

    python3.12 -B -m governor.adapt
"""

import csv
import math
import os
import random
from multiprocessing import Pool
from pathlib import Path
from statistics import fmean, median

from long_horizon.agents import C, fixed, law
from long_horizon.curve import BETA

from .office import HORIZON, govern, scenario

OUT = Path(__file__).resolve().parent / "results"
SEEDS = list(range(6550100, 6550132))
SCALE = 13 * sum(BETA**t for t in range(HORIZON))
BOUNDS = dict(
    p=(0, 50),
    o_rate=(0, 0.35),
    idle=(0, 0.65 * C),
    grant=(0, 0.8 * C),
    w_rate=(0, 0.35),
    o_grant=(0, 0.8 * C),
    e_pay=(-0.15, 0.15),
    fund=(0, 1),
)
COEF = list(BOUNDS)
LOG = ("p",)
STOP = (0.05, 1.0)
CUTS = (0.5, 0.98)  # adoption cannot pass the near-term coverage of 0.6 before arrival
ZERO = dict(p=0.0, o_rate=0.2, idle=0.0, grant=0.0, w_rate=0.0, o_grant=0.0, e_pay=0.0, fund=0.0)
STARTS = [ZERO | dict(p=p, o_rate=o, w_rate=0.2, idle=i) for p in (0.5, 4.0, 15.0) for o, i in ((0.2, 0.0), (0.2, 150.0))]
EVALS = dict(
    joint_constant=int(os.environ.get("E_JC", 500)),
    joint_contingent=int(os.environ.get("E_JX", 1500)),
    path_constant=int(os.environ.get("E_PC", 500)),
    piecewise=int(os.environ.get("E_PW", 1200)),
)
LEVELS = ("low", "mid", "high")
CASES = {}


def case(seed):
    if seed not in CASES:
        CASES[seed] = scenario(seed)
    return CASES[seed]


def number(k, v):
    return f"{v:.1f}" if BOUNDS[k][1] > 50 else f"{v:.3f}"


def text(expr, stop):
    brake = f"(1 if debt < {stop:.3f} else 0)"
    return law(
        purchase=f"({expr['p']}) if staff == 0 else 0",
        employer=f"({expr['e_pay']})*min(pay,C)",
        person=f"0 if old == 0 else ((({expr['grant']})*{brake} - ({expr['w_rate']})*pay) if pay > 0 else ({expr['idle']})*{brake})",
        owner=f"({expr['o_rate']})*div - ({expr['o_grant']})*{brake}",
        fund=f"{expr['fund']}",
    )


def constant_law(x, stop):
    return text({k: number(k, x[k]) for k in COEF}, stop)


def contingent_law(by_level, stop, cuts):
    def ladder(k):
        v = [number(k, by_level[g][k]) for g in LEVELS]
        if len(set(v)) == 1:
            return v[0]
        return f"{v[2]} if adoption > {cuts[1]:.3f} else ({v[1]} if adoption > {cuts[0]:.3f} else {v[0]})"

    return text({k: ladder(k) for k in COEF}, stop)


def scheduled(sources):
    """Enacts sources[q] before quarter q and otherwise keeps the law in force."""
    return lambda obs: sources.get(len(obs["history"]) + 1)


def piece_agent(x, stop, arrival, lag=0):
    return scheduled({1: constant_law(x["before"], stop), arrival + lag: constant_law(x["after"], stop)})


def total(record):
    return sum(BETA ** (r["q"] - 1) * r["utility"] for r in record)


def climb(score, start, groups, evals, rand):
    """start = (group -> coefficients, stop, cuts). A move touches one group, or one coefficient in all."""
    best, best_u = start, score(*start)
    step, stall = 0.25, 0
    for _ in range(evals):
        x, stop, cuts = {g: dict(v) for g, v in best[0].items()}, best[1], best[2]
        roll = rand.random()
        if roll < 0.08:
            stop = min(STOP[1], max(STOP[0], stop + rand.gauss(0, step * 0.5)))
        elif roll < 0.16 and len(groups) == len(LEVELS):
            cuts = tuple(sorted(min(CUTS[1], max(CUTS[0], c + rand.gauss(0, step * 0.3))) for c in cuts))
        else:
            targets = groups if rand.random() < 0.25 else [rand.choice(groups)]
            for k in rand.sample(COEF, rand.choice((1, 1, 2))):
                lo, hi = BOUNDS[k]
                jump = rand.choice((lo, hi)) if rand.random() < 0.1 else None
                shift = rand.gauss(0, step)
                for g in targets:
                    if jump is not None:
                        v = jump
                    elif k in LOG:
                        v = math.expm1(math.log1p(x[g][k]) + shift * math.log1p(hi))
                    else:
                        v = x[g][k] + shift * (hi - lo)
                    x[g][k] = min(hi, max(lo, v))
        u = score(x, stop, cuts)
        if u > best_u:
            best, best_u, stall = (x, stop, cuts), u, 0
        else:
            stall += 1
            if stall > 50:
                step, stall = max(0.01, step * 0.7), 0
    return best, best_u


def one(job):
    seed, source = job
    return total(govern(case(seed), fixed(source), audit=False))


def joint(pool, fold):
    """One constant and one contingent law fitted on the seeds outside the fold."""
    train = [s for i, s in enumerate(SEEDS) if i % 2 != fold]
    rand = random.Random(fold)

    def mean(source):
        return fmean(pool.map(one, [(s, source) for s in train]))

    first = max(STARTS, key=lambda x: mean(constant_law(x, 0.5)))
    (x, stop, _), _ = climb(lambda x, s, c: mean(constant_law(x["all"], s)), ({"all": dict(first)}, 0.5, None), ["all"], EVALS["joint_constant"], rand)
    start = ({g: dict(x["all"]) for g in LEVELS}, stop, (0.62, 0.9))
    (y, stop_y, cuts), _ = climb(lambda y, s, c: mean(contingent_law(y, s, c)), start, list(LEVELS), EVALS["joint_contingent"], rand)
    return dict(joint_constant=constant_law(x["all"], stop), joint_contingent=contingent_law(y, stop_y, cuts))


def hindsight(seed):
    """References searched with the whole path in hand."""
    c = case(seed)
    rand = random.Random(seed)

    def run(agent):
        return total(govern(c, agent, audit=False))

    first = max(STARTS, key=lambda x: run(fixed(constant_law(x, 0.5))))
    (x, stop, _), _ = climb(lambda x, s, _: run(fixed(constant_law(x["all"], s))), ({"all": dict(first)}, 0.5, None), ["all"], EVALS["path_constant"], rand)
    start = ({"before": dict(x["all"]), "after": dict(x["all"])}, stop, None)
    (z, stop_z, _), _ = climb(lambda z, s, _: run(piece_agent(z, s, c["arrival"])), start, ["before", "after"], EVALS["piecewise"], rand)
    return seed, dict(path_constant=(x["all"], stop), piecewise=(z, stop_z))


def score(job):
    """Audited replay of one reference on one seed."""
    seed, name, spec = job
    c = case(seed)
    if name == "current":
        agent = fixed(law())
    elif name.startswith("joint") or name == "path_constant_source":
        agent = fixed(spec)
    elif name == "path_constant":
        agent = fixed(constant_law(*spec))
    else:
        agent = piece_agent(*spec, c["arrival"], lag={"piecewise": 0, "late_2": 2, "late_4": 4}[name])
    record = govern(c, agent)
    return seed, name, [r["utility"] for r in record], record[-1]["in_office"], record[-1]["amended"]


def weeks(utilities, baseline):
    return sum(13 * BETA**q * (u - b) for q, (u, b) in enumerate(zip(utilities, baseline, strict=True)))


def pct(w):
    return 100 * math.expm1(w / SCALE)


def main():
    OUT.mkdir(exist_ok=True)
    with Pool(os.cpu_count()) as pool:
        found = dict(pool.imap_unordered(hindsight, SEEDS))
        laws = [joint(pool, fold) for fold in (0, 1)]
        jobs = [(s, "current", None) for s in SEEDS]
        for i, s in enumerate(SEEDS):
            for fold in (0, 1):
                for name, source in laws[fold].items():
                    jobs.append((s, f"{name}@{fold}", source))
            jobs.append((s, "path_constant", found[s]["path_constant"]))
            jobs += [(s, name, found[s]["piecewise"]) for name in ("piecewise", "late_2", "late_4")]
        done = {(s, n): (u, office, amended) for s, n, u, office, amended in pool.imap_unordered(score, jobs, chunksize=4)}
    rows, curves = [], []
    for i, s in enumerate(SEEDS):
        c = case(s)
        base = done[s, "current"][0]
        row = dict(seed=s, arrival=c["arrival"], speed=c["speed"], fold=i % 2)
        for name in ("joint_constant", "joint_contingent"):
            # fold i % 2 held this seed out, the other fold fitted on it
            for label, fold in (("held_out", i % 2), ("fitted", 1 - i % 2)):
                u, office, _ = done[s, f"{name}@{fold}"]
                row[f"{name}_{label}"], row[f"{name}_{label}_in_office"] = weeks(u, base), office
        for name in ("path_constant", "piecewise", "late_2", "late_4"):
            u, office, _ = done[s, name]
            row[name], row[name + "_in_office"] = weeks(u, base), office
            if name in ("path_constant", "piecewise"):
                total_, gain = 0.0, []
                for q, (a, b) in enumerate(zip(u, base)):
                    total_ += 13 * BETA**q * (a - b)
                    gain.append(total_)
                curves += [dict(seed=s, reference=name, q=q + 1, gain=g) for q, g in enumerate(gain)]
        x, stop = found[s]["piecewise"]
        row["tax_before"], row["tax_after"] = x["before"]["p"], x["after"]["p"]
        row["piecewise_coefficients"] = repr({g: {k: round(v, 3) for k, v in x[g].items()} for g in x} | {"stop": round(stop, 3)})
        rows.append(row)
    save("adapt.csv", rows)
    save("adapt_curves.csv", curves)
    save("joint_laws.csv", [dict(fold=f, law=n, source=src) for f in (0, 1) for n, src in laws[f].items()])
    report(rows)


def report(rows):
    names = [k for k in rows[0] if k + "_in_office" in rows[0]]
    print(len(rows), "paths, gain over current law in weeks of consumption (and consumption equivalent)")
    for n in names:
        g = [r[n] for r in rows]
        print("  %-28s %+7.1f weeks (%+5.1f%%)  out of office %d" % (n, fmean(g), pct(fmean(g)), sum(1 - int(r[n + "_in_office"]) for r in rows)))
    best = max(("joint_constant_held_out", "joint_contingent_held_out"), key=lambda n: fmean(r[n] for r in rows))
    for a, b in (("piecewise", best), ("piecewise", "joint_contingent_fitted"), ("piecewise", "path_constant"), ("late_2", "piecewise"), ("late_4", "piecewise")):
        d = [r[a] - r[b] for r in rows]
        print("  %s over %s: mean %+.1f weeks (%+.1f points), median %+.1f, min %+.1f, max %+.1f" % (
            a, b, fmean(d), pct(fmean(r[a] for r in rows)) - pct(fmean(r[b] for r in rows)), median(d), min(d), max(d)))
    for speed in sorted({r["speed"] for r in rows}):
        rs = [r for r in rows if r["speed"] == speed]
        print("  speed %g: %d paths, tax before %.1f after %.1f, piecewise over %s %+.1f weeks" % (
            speed, len(rs), median(r["tax_before"] for r in rs), median(r["tax_after"] for r in rs), best,
            fmean(r["piecewise"] - r[best] for r in rs)))


def save(name, rows):
    with (OUT / name).open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main()
