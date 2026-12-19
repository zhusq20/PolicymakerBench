"""Gate three of blind_governor/PLAN_zh.md on the paths with events. No model calls.

Same law family, seeds, folds and search as governor.adapt. Laws written on day one:

joint_constant    one law searched on half of the seeds, scored on the other half
joint_contingent  the same, with coefficients that depend on published adoption
joint_reactive    joint_contingent whose purchase tax is also scaled while published AI load
                  is below a threshold. Load is the one variable a law can read that moves
                  with an energy or a power event

References searched with the whole path in hand:

piecewise         two sets of coefficients, the second enacted in the arrival quarter. It
                  knows the arrival and nothing about the events
events            piecewise, plus one more set of coefficients for the window of each event
events_on_joint   the held-out joint_contingent law, replaced inside each event window by a
                  set of coefficients searched on the path. An override that does not help
                  is dropped, so this is never below the day-one law
hindsight         the better of events and events_on_joint on each path
late_2            events with every amendment enacted 2 quarters late

hindsight minus the best day-one law on held-out seeds is the value of holding office.
The gate asks for at least 10 percentage points.

    python3.12 -B -m governor_events.adapt
    EVENTS=energy,power,outlay,wage python3.12 -B -m governor_events.adapt

The work is CPU only. WORKERS sets the number of processes, by default every core. The two
folds are fitted at the same time, each replaying its 16 seeds in parallel, and the 32 paths
are then searched in parallel, so cores beyond 32 are not used. Results do not depend on the
number of processes.
"""

import csv
import os
import random
from multiprocessing import Pool
from multiprocessing.pool import ThreadPool
from pathlib import Path
from statistics import fmean, median

from governor.adapt import COEF, LEVELS, SEEDS, STARTS, climb, constant_law, number, pct, scheduled, text, total, weeks
from long_horizon.agents import fixed, law

from .office import HORIZON, KINDS, govern, scenario

CHOSEN = tuple(os.environ["EVENTS"].split(",")) if os.environ.get("EVENTS") else KINDS
OUT = Path(__file__).resolve().parent / ("results" if CHOSEN == KINDS else "results_" + "_".join(CHOSEN))
EVALS = dict(
    joint_constant=int(os.environ.get("E_JC", 500)),
    joint_contingent=int(os.environ.get("E_JX", 1500)),
    joint_reactive=int(os.environ.get("E_JR", 150)),
    path_constant=int(os.environ.get("E_PC", 300)),
    piecewise=int(os.environ.get("E_PW", 900)),
    events=int(os.environ.get("E_EV", 1200)),
    events_on_joint=int(os.environ.get("E_OX", 600)),
)
WORKERS = int(os.environ.get("WORKERS", 0)) or os.cpu_count()
DAY_ONE = ("joint_constant", "joint_contingent", "joint_reactive")
LOAD = (0.2, 0.97)  # range searched for the load threshold
SCALE = (0.0, 2.0)  # range searched for the factor on the purchase tax
# governor.adapt.climb also moves the adoption cuts whenever it is given three groups. The
# searches over event windows have no cuts, so they pass these and ignore what comes back.
UNUSED = (0.62, 0.9)
CASES = {}


def case(seed):
    if seed not in CASES:
        CASES[seed] = scenario(seed, CHOSEN)
    return CASES[seed]


def ladders(by_level, cuts):
    """One expression per coefficient, stepping with published adoption."""
    out = {}
    for k in COEF:
        v = [number(k, by_level[g][k]) for g in LEVELS]
        out[k] = v[0] if len(set(v)) == 1 else f"{v[2]} if adoption > {cuts[1]:.3f} else ({v[1]} if adoption > {cuts[0]:.3f} else {v[0]})"
    return out


def contingent_law(by_level, stop, cuts, react=None):
    expr = ladders(by_level, cuts)
    if react is not None:
        below, factor = react
        expr["p"] = f"({expr['p']})*({factor:.3f} if ai_load < {below:.3f} else 1)"
    return text(expr, stop)


def one(job):
    seed, source = job
    return total(govern(case(seed), fixed(source), audit=False))


def joint(pool, fold):
    """The three day-one laws, fitted on the seeds outside the fold."""
    train = [s for i, s in enumerate(SEEDS) if i % 2 != fold]
    rand = random.Random(fold)

    def mean(source):
        return fmean(pool.map(one, [(s, source) for s in train]))

    first = max(STARTS, key=lambda x: mean(constant_law(x, 0.5)))
    (x, stop, _), _ = climb(lambda x, s, c: mean(constant_law(x["all"], s)), ({"all": dict(first)}, 0.5, None), ["all"], EVALS["joint_constant"], rand)
    start = ({g: dict(x["all"]) for g in LEVELS}, stop, (0.62, 0.9))
    (y, stop_y, cuts), best = climb(lambda y, s, c: mean(contingent_law(y, s, c)), start, list(LEVELS), EVALS["joint_contingent"], rand)
    # Two more numbers on top of the contingent law. No reaction is the starting point.
    react, step = None, 0.3
    for _ in range(EVALS["joint_reactive"]):
        below, factor = react or (rand.uniform(*LOAD), 1.0)
        trial = (
            min(LOAD[1], max(LOAD[0], below + rand.gauss(0, step * (LOAD[1] - LOAD[0])))),
            min(SCALE[1], max(SCALE[0], factor + rand.gauss(0, step * (SCALE[1] - SCALE[0])))),
        )
        u = mean(contingent_law(y, stop_y, cuts, trial))
        if u > best:
            react, best = trial, u
        else:
            step = max(0.03, step * 0.985)
    print(f"fold {fold}: day-one laws fitted", flush=True)
    return dict(
        joint_constant=constant_law(x["all"], stop),
        joint_contingent=contingent_law(y, stop_y, cuts),
        joint_reactive=contingent_law(y, stop_y, cuts, react),
    )


def in_force(c, base, overrides, lag=0):
    """The law for each quarter: base(q) outside the event windows, an override inside."""
    laws = []
    for q in range(1, HORIZON + 1):
        source = base(q - lag)
        for e, over in zip(c["events"], overrides, strict=True):
            if over is not None and e["start"] + lag <= q <= e["end"] + lag:
                source = over
        laws.append(source)
    return laws


def timetable(laws):
    return scheduled({q: s for q, s in enumerate(laws, 1) if q == 1 or s != laws[q - 2]})


def two_stage(c, z, stop):
    before, after = constant_law(z["before"], stop), constant_law(z["after"], stop)
    return lambda q: before if q < c["arrival"] else after


def kept(run, c, base, overrides):
    """Drops every override that does not raise the score. Returns the ones kept and the score."""
    best = run(timetable(in_force(c, base, overrides)))
    for i in range(len(overrides)):
        if overrides[i] is None:
            continue
        trial = overrides[:i] + [None] + overrides[i + 1 :]
        u = run(timetable(in_force(c, base, trial)))
        if u >= best:
            overrides, best = trial, u
    return overrides, best


def hindsight(job):
    seed, day_one = job
    c = case(seed)
    rand = random.Random(seed)
    names = [f"e{i}" for i in range(len(c["events"]))]

    def run(agent):
        return total(govern(c, agent, audit=False))

    first = max(STARTS, key=lambda x: run(fixed(constant_law(x, 0.5))))
    (x, stop, _), _ = climb(lambda x, s, _: run(fixed(constant_law(x["all"], s))), ({"all": dict(first)}, 0.5, None), ["all"], EVALS["path_constant"], rand)
    start = ({"before": dict(x["all"]), "after": dict(x["all"])}, stop, None)
    (z, stop_z, _), _ = climb(lambda z, s, _: run(timetable(in_force(c, two_stage(c, z, s), [None] * len(names)))), start, ["before", "after"], EVALS["piecewise"], rand)

    # One more set of coefficients for each event window, starting from the law it replaces.
    def staged(v, s):
        return run(timetable(in_force(c, two_stage(c, z, s), [constant_law(v[n], s) for n in names])))

    start = ({n: dict(z["before" if e["start"] < c["arrival"] else "after"]) for n, e in zip(names, c["events"])}, stop_z, UNUSED)
    (v, stop_v, _), _ = climb(lambda v, s, _: staged(v, s), start, names, EVALS["events"], rand) if names else (start, None)
    over, _ = kept(run, c, two_stage(c, z, stop_v), [constant_law(v[n], stop_v) for n in names])

    # The same on top of the day-one law this seed was held out from.
    def on_joint(w, s):
        return run(timetable(in_force(c, lambda q: day_one, [constant_law(w[n], s) for n in names])))

    (w, stop_w, _), _ = climb(lambda w, s, _: on_joint(w, s), (v, stop_v, UNUSED), names, EVALS["events_on_joint"], rand) if names else ((v, stop_v, None), None)
    over_joint, _ = kept(run, c, lambda q: day_one, [constant_law(w[n], stop_w) for n in names])
    return seed, dict(path_constant=(x["all"], stop), piecewise=(z, stop_z), events=(z, stop_v, over), events_on_joint=over_joint)


def score(job):
    """Audited replay of one reference on one seed."""
    seed, name, spec = job
    c = case(seed)
    none = [None] * len(c["events"])
    if name == "current":
        agent = fixed(law())
    elif name.startswith("joint"):
        agent = fixed(spec)
    elif name == "path_constant":
        agent = fixed(constant_law(*spec))
    elif name == "piecewise":
        agent = timetable(in_force(c, two_stage(c, *spec), none))
    elif name == "events_on_joint":
        agent = timetable(in_force(c, lambda q: spec[0], spec[1]))
    else:
        z, stop, over = spec
        if name.startswith("without_"):
            over = [None if i == int(name[8:]) else o for i, o in enumerate(over)]
        agent = timetable(in_force(c, two_stage(c, z, stop), over, lag=2 if name == "late_2" else 0))
    record = govern(c, agent)
    return seed, name, [r["utility"] for r in record], record[-1]["in_office"]


def main():
    OUT.mkdir(exist_ok=True)
    print(f"events {','.join(CHOSEN)}, {WORKERS} processes, results in {OUT.name}/", flush=True)
    with Pool(WORKERS) as pool:
        # Each fold has its own random stream, so fitting both at once changes nothing.
        with ThreadPool(2) as folds:
            laws = folds.map(lambda fold: joint(pool, fold), (0, 1))
        # fold i % 2 held seed i out
        found = {}
        for seed, spec in pool.imap_unordered(hindsight, [(s, laws[i % 2]["joint_contingent"]) for i, s in enumerate(SEEDS)]):
            found[seed] = spec
            print(f"path {len(found)} of {len(SEEDS)} searched", flush=True)
        jobs = []
        for i, s in enumerate(SEEDS):
            jobs.append((s, "current", None))
            jobs += [(s, f"{name}@{fold}", source) for fold in (0, 1) for name, source in laws[fold].items()]
            jobs += [(s, name, found[s][name]) for name in ("path_constant", "piecewise", "events")]
            jobs.append((s, "events_on_joint", (laws[i % 2]["joint_contingent"], found[s]["events_on_joint"])))
            jobs.append((s, "late_2", found[s]["events"]))
            jobs += [(s, f"without_{j}", found[s]["events"]) for j in range(len(case(s)["events"]))]
        done = {(s, n): (u, office) for s, n, u, office in pool.imap_unordered(score, jobs, chunksize=4)}
    rows, events = [], []
    for i, s in enumerate(SEEDS):
        c = case(s)
        base = done[s, "current"][0]
        row = dict(seed=s, arrival=c["arrival"], speed=c["speed"], fold=i % 2, events=" ".join(f"{e['kind']}:{e['start']}-{e['end']}:{e['level']:g}" for e in c["events"]))
        row["current_in_office"] = done[s, "current"][1]
        for name in DAY_ONE:
            for label, fold in (("held_out", i % 2), ("fitted", 1 - i % 2)):
                u, office = done[s, f"{name}@{fold}"]
                row[f"{name}_{label}"], row[f"{name}_{label}_in_office"] = weeks(u, base), office
        for name in ("path_constant", "piecewise", "events", "events_on_joint", "late_2"):
            u, office = done[s, name]
            row[name], row[name + "_in_office"] = weeks(u, base), office
        row["hindsight"] = max(row["events"], row["events_on_joint"])
        z, stop, over = found[s]["events"]
        row["piecewise_coefficients"] = repr({g: {k: round(x, 3) for k, x in z[g].items()} for g in z} | {"stop": round(stop, 3)})
        rows.append(row)
        for j, e in enumerate(c["events"]):
            events.append(dict(
                seed=s, arrival=c["arrival"], **e, kept=int(over[j] is not None), kept_on_joint=int(found[s]["events_on_joint"][j] is not None),
                worth=row["events"] - weeks(done[s, f"without_{j}"][0], base), override=over[j] or "",
            ))
    save("adapt.csv", rows)
    save("events.csv", events)
    save("joint_laws.csv", [dict(fold=f, law=n, source=src) for f in (0, 1) for n, src in laws[f].items()])
    report(rows, events)


def report(rows, events):
    names = [k for k in rows[0] if k + "_in_office" in rows[0] and k != "current"]
    print(len(rows), "paths with events", ",".join(CHOSEN), "- gain over current law in weeks of consumption (and consumption equivalent)")
    print("  current law out of office on", sum(1 - int(r["current_in_office"]) for r in rows), "paths")
    for n in [*names, "hindsight"]:
        g = [r[n] for r in rows]
        out = "" if n == "hindsight" else "  out of office %d" % sum(1 - int(r[n + "_in_office"]) for r in rows)
        print("  %-28s %+7.1f weeks (%+5.1f%%)%s" % (n, fmean(g), pct(fmean(g)), out))
    best = max((n + "_held_out" for n in DAY_ONE), key=lambda n: fmean(r[n] for r in rows))
    pairs = [("hindsight", best), ("events", best), ("piecewise", best), ("events", "piecewise"), ("hindsight", "joint_contingent_fitted"), ("late_2", "events")]
    for a, b in pairs:
        d = [r[a] - r[b] for r in rows]
        print("  %s over %s: mean %+.1f weeks (%+.1f points), median %+.1f, min %+.1f, max %+.1f, below on %d paths" % (
            a, b, fmean(d), pct(fmean(r[a] for r in rows)) - pct(fmean(r[b] for r in rows)), median(d), min(d), max(d), sum(x < -1e-6 for x in d)))
    for kind in sorted({e["kind"] for e in events}):
        for label, es in (("before arrival", [e for e in events if e["kind"] == kind and e["start"] < e["arrival"]]), ("after arrival", [e for e in events if e["kind"] == kind and e["start"] >= e["arrival"]])):
            if es:
                print("  %-7s %-15s %2d events, override kept on %2d, worth %+.1f weeks each (median %+.1f)" % (
                    kind, label, len(es), sum(e["kept"] for e in es), fmean(e["worth"] for e in es), median(e["worth"] for e in es)))


def save(name, rows):
    with (OUT / name).open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main()
