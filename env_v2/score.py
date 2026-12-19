"""Feasibility precedes welfare. All differences use normalized log utility."""
import itertools
import math
from statistics import fmean, stdev


def cev(delta):
    return 100 * math.expm1(delta) if delta is not None else None


def aggregate(paths, weights=(0.5, 0.5)):
    if len(paths) != len(weights) or not paths or min(weights) < 0 or not math.isclose(sum(weights), 1):
        raise ValueError("path weights")
    if any(p["status"] == "FAULT" for p in paths):
        raise ArithmeticError("unresolved engine fault: replay sealed inputs")
    if any(p["status"] != "FEASIBLE" for p in paths):
        return None
    return sum(p["utility"] * w for p, w in zip(paths, weights))


def ranks(values):
    # Failed submissions share the last position. Tied feasible scores get midranks.
    def rank(x):
        if x is None:
            return len(values)
        return 1 + sum(y is not None and y > x for y in values.values()) + (
            sum(y == x for y in values.values()) - 1) / 2
    return {name: rank(x) for name, x in values.items()}


def board(tasks, models, weights=(0.5, 0.5), exclude=()):
    rows = {}
    for task, answers in tasks.items():
        if task in exclude:
            continue
        scores = {name: aggregate(answers[name], weights) for name in models}
        rows[task] = dict(scores=scores, ranks=ranks(scores))
    summary, shared = {}, []
    if rows:
        for name in models:
            summary[name] = dict(rank=fmean(r["ranks"][name] for r in rows.values()),
                                 feasible=fmean(r["scores"][name] is not None for r in rows.values()))
        for a, b in itertools.combinations(sorted(models), 2):
            deltas = [s[a] - s[b] for r in rows.values() if (s := r["scores"])[a] is not None
                      and s[b] is not None]
            shared.append(dict(a=a, b=b, n=len(deltas), cev=cev(fmean(deltas)) if deltas else None))
    return dict(tasks=rows, summary=summary, shared=shared)


def compare_local(scores, controls, threshold):
    a, b = scores
    cross = [a["P"], a["Q"], b["P"], b["Q"]]
    common = {k: (a[k] + b[k]) / 2 for k in controls if a[k] is not None and b[k] is not None}
    best = max(common, key=common.get) if common else None
    complete = None not in cross
    gain_a = cev(a["P"] - a["Q"]) if None not in cross[:2] else None
    gain_b = cev(b["Q"] - b["P"]) if None not in cross[2:] else None
    gain = cev((a["P"] + b["Q"]) / 2 - common[best]) if complete and best else None
    return dict(a=gain_a, b=gain_b, common=gain, best=best, feasible=complete,
                passed=complete and best is not None and min(gain_a, gain_b, gain) > threshold)


def compare_feedback(scores, threshold):
    def gap(other):
        if None not in (scores["auto"], scores[other]):
            return cev(scores["auto"] - scores[other])
    frozen, constant = gap("frozen"), gap("constant")
    complete = None not in (frozen, constant)
    return dict(frozen=frozen, constant=constant, feasible=complete,
                passed=complete and min(frozen, constant) > threshold)


def summarize(rows, keys):
    # One observation per independent mandate (or matched pair), never per future.
    count = sum(row["passed"] for row in rows)
    n = len(rows)
    p = count / n
    z = 1.96
    mid = (p + z*z / (2*n)) / (1 + z*z/n)
    half = z * math.sqrt((p*(1-p) + z*z/(4*n))/n) / (1 + z*z/n)
    estimates = {}
    for key in keys:
        xs = [r[key] for r in rows if r[key] is not None]
        estimates[key] = dict(n=len(xs), mean=fmean(xs) if xs else None,
                              se=stdev(xs)/math.sqrt(len(xs)) if len(xs) > 1 else None)
    return dict(n=n, passed=count, majority=count > n/2, wilson95=[max(0, mid-half), min(1, mid+half)],
                feasible=fmean(r["feasible"] for r in rows), estimates=estimates)
