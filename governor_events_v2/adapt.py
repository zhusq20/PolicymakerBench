"""governor_events.adapt on the market with entry. No model calls.

Same events, law family, seeds, folds, search and budgets as governor_events.adapt. The one
change is the office loop: every provider that is closed when the new stage arrives is
replaced by an entrant, as in governor_v2. Each row also records how many providers were
closed in the quarter before arrival and the mean employment before and after it.

    python3.12 -B -m governor_events_v2.adapt
    EVENTS=energy,power,outlay,wage python3.12 -B -m governor_events_v2.adapt

The references and the reading of the gate are described in governor_events.adapt.
"""

import csv
import random
from multiprocessing import Pool
from multiprocessing.pool import ThreadPool
from pathlib import Path
from statistics import fmean, median

from governor.adapt import LEVELS, SEEDS, STARTS, climb, constant_law, pct, total, weeks
from governor_events.adapt import CHOSEN, DAY_ONE, EVALS, LOAD, SCALE, UNUSED, WORKERS, case, contingent_law, in_force, kept, timetable, two_stage
from long_horizon.agents import fixed, law

from .office import KINDS, govern

OUT = Path(__file__).resolve().parent / ("results" if CHOSEN == KINDS else "results_" + "_".join(CHOSEN))
EXTRA = ("in_office", "closed", "before", "after")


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

    def staged(v, s):
        return run(timetable(in_force(c, two_stage(c, z, s), [constant_law(v[n], s) for n in names])))

    start = ({n: dict(z["before" if e["start"] < c["arrival"] else "after"]) for n, e in zip(names, c["events"])}, stop_z, UNUSED)
    (v, stop_v, _), _ = climb(lambda v, s, _: staged(v, s), start, names, EVALS["events"], rand) if names else (start, None)
    over, _ = kept(run, c, two_stage(c, z, stop_v), [constant_law(v[n], stop_v) for n in names])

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
    seen = {}

    def watched(obs):
        seen["history"] = obs["history"]
        return agent(obs)

    record = govern(c, watched)
    t = c["arrival"]
    history = seen["history"]
    # A government that left office before arrival was not shown that quarter.
    closed = sum(p["closed"] for p in history[t - 2]["providers"]) if len(history) >= t - 1 else ""
    return seed, name, dict(
        utility=[r["utility"] for r in record],
        in_office=record[-1]["in_office"],
        closed=closed,
        before=fmean(r["employment"] for r in record[: t - 1]),
        after=fmean(r["employment"] for r in record[t - 1 :]),
    )


def main():
    OUT.mkdir(exist_ok=True)
    print(f"events {','.join(CHOSEN)} with entry at arrival, {WORKERS} processes, results in {OUT.name}/", flush=True)
    with Pool(WORKERS) as pool:
        with ThreadPool(2) as folds:
            laws = folds.map(lambda fold: joint(pool, fold), (0, 1))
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
        done = {(s, n): d for s, n, d in pool.imap_unordered(score, jobs, chunksize=4)}
    rows, events = [], []
    for i, s in enumerate(SEEDS):
        c = case(s)
        base = done[s, "current"]["utility"]
        row = dict(seed=s, arrival=c["arrival"], speed=c["speed"], fold=i % 2, events=" ".join(f"{e['kind']}:{e['start']}-{e['end']}:{e['level']:g}" for e in c["events"]))
        entries = [("current", "current")]
        entries += [(f"{name}_{label}", f"{name}@{fold}") for name in DAY_ONE for label, fold in (("held_out", i % 2), ("fitted", 1 - i % 2))]
        entries += [(n, n) for n in ("path_constant", "piecewise", "events", "events_on_joint", "late_2")]
        for label, key in entries:
            d = done[s, key]
            row[label] = weeks(d["utility"], base)
            row |= {f"{label}_{k}": d[k] for k in EXTRA}
        row["hindsight"] = max(row["events"], row["events_on_joint"])
        z, stop, over = found[s]["events"]
        row["piecewise_coefficients"] = repr({g: {k: round(x, 3) for k, x in z[g].items()} for g in z} | {"stop": round(stop, 3)})
        rows.append(row)
        for j, e in enumerate(c["events"]):
            events.append(dict(
                seed=s, arrival=c["arrival"], **e, kept=int(over[j] is not None), kept_on_joint=int(found[s]["events_on_joint"][j] is not None),
                worth=row["events"] - weeks(done[s, f"without_{j}"]["utility"], base), override=over[j] or "",
            ))
    save("adapt.csv", rows)
    save("events.csv", events)
    save("joint_laws.csv", [dict(fold=f, law=n, source=src) for f in (0, 1) for n, src in laws[f].items()])
    report(rows, events)


def report(rows, events):
    names = [k for k in rows[0] if k + "_in_office" in rows[0]]
    print(len(rows), "paths with events", ",".join(CHOSEN), "and entry at arrival - gain over current law in weeks of consumption (and consumption equivalent)")
    print("  %-28s %24s  %6s  %s" % ("", "", "out of", "no provider   employment"))
    print("  %-28s %24s  %6s  %s" % ("reference", "gain", "office", "at arrival    before  after"))
    for n in [*names, "hindsight"]:
        g = [r[n] for r in rows]
        line = "  %-28s %+7.1f weeks (%+5.1f%%)" % (n, fmean(g), pct(fmean(g)))
        if n != "hindsight":
            line += "  %6d  %10d    %6.1f %6.1f" % (
                sum(1 - int(r[n + "_in_office"]) for r in rows), sum(r[n + "_closed"] == 3 for r in rows),
                fmean(r[n + "_before"] for r in rows), fmean(r[n + "_after"] for r in rows))
        print(line)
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
