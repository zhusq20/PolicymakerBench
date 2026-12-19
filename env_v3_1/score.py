"""The four old task IDs label the same curvature and leisure weights as before."""
from statistics import fmean

from env_v3.welfare import Preferences, weighted

PROFILES = {
    "legacy": Preferences(penalty=0),
    "time": Preferences(alpha=.24, penalty=0),
    "crra_two": Preferences(sigma=2, penalty=0),
    "time_equal": Preferences(sigma=2, alpha=.24, penalty=0),
}
BASELINE = PROFILES["legacy"]
THRESHOLD = .5  # percent, strict inequality


def evaluate(world, paths, profile="legacy", *, liquidation=True):
    """Both complete futures required, even if just one was feasible."""
    if len(paths) != 2:
        raise ValueError("two futures required")
    for path in paths:
        if path["status"] not in ("FEASIBLE", "INVALID", "DEBT_LIMIT", "NO_CONSUMPTION"):
            raise ArithmeticError("unexpected engine status")
    pref = PROFILES[profile]
    return weighted([pref.evaluate(world, r, liquidation=liquidation) for r in paths], (.5, .5))


def effect(a, b, profile, group="utility"):
    if not a or not b:
        return None
    moment = {"utility": "moment", "bottom": "bottom_moment"}[group]
    return PROFILES[profile].cev(a[group]-b[group], b[moment])


def pooled(values):
    """Pool comparable outcomes within one profile, including reference moments."""
    return {key: fmean(v[key] for v in values)
            for key in ("utility", "moment", "bottom", "bottom_moment")}


def local_pair(a, b, controls, profile, threshold=THRESHOLD):
    """a=(P in A, Q in A), b=(P in B, Q in B). Include P and Q in the common pool."""
    aa, ab = a
    ba, bb = b
    valid = all((aa, ab, ba, bb))
    left, right = effect(aa, ab, profile), effect(bb, ba, profile)
    pool = {**controls, "A": (aa, ba), "B": (ab, bb)}
    shared = {k: pooled(v) for k, v in pool.items() if all(v)}
    best = max(shared, key=lambda k: shared[k]["utility"], default=None)
    delta = effect(pooled((aa, bb)), shared[best], profile) if aa and bb and best else None
    both = valid and all(x is not None and x > threshold for x in (left, right))
    return dict(aa=int(bool(aa)), ab=int(bool(ab)), ba=int(bool(ba)), bb=int(bool(bb)),
                complete=int(valid), left_cev=left, right_cev=right, best=best, shared_cev=delta,
                reciprocal=int(both), passed=int(both and delta is not None and delta > threshold))


def feedback(normal, frozen, static, profile, threshold=THRESHOLD):
    """A gain versus the law's own frozen form alone need not beat a strong static law."""
    a = effect(normal, frozen, profile)
    b = effect(normal, static, profile)
    return dict(freeze_cev=a, static_cev=b, comparable=int(bool(normal and frozen and static)),
                improved=int(a is not None and a > threshold),
                harmed=int(a is not None and a < -threshold),
                passed=int(all(x is not None and x > threshold for x in (a, b))))
