"""Paired statistics for the single log profile. All CEV fields are percentages."""
import math
import random
from collections import defaultdict
from functools import lru_cache
from statistics import fmean, quantiles

from env_v3_1.score import THRESHOLD
from .trial import SEEDS, TASKS, PROFILE, require

STRATA = {x["seed"]: (x["axis"], x["shock"]) for x in TASKS.values()}
ARMS = ("O", "H", "S")
STEPS = (("S", "H"), ("S", "O"), ("H", "O"), ("S7", "H"), ("S12", "S7"), ("S", "S12"))


def cev(delta):
    require(PROFILE == "legacy", "log profile required")
    return 100 * math.expm1(delta)


def difference(a, b):
    """a/b are either score dictionaries or None. Positive favors a."""
    common = bool(a and b)
    out = dict(gained=int(bool(a) and not b), lost=int(bool(b) and not a),
               failed=int(not (a or b)), common=int(common))
    for key, name in (("utility", "du"), ("bottom", "db")):
        out[name] = a[key] - b[key] if common else None
    d = out["du"]
    out.update(cev=cev(d) if common else None, bottom_cev=cev(out["db"]) if common else None,
               win=int(common and d > 0), tie=int(common and d == 0), loss=int(common and d < 0))
    out["up"] = int(common and out["cev"] > THRESHOLD)
    out["down"] = int(common and out["cev"] < -THRESHOLD)
    out["net"] = out["gained"] - out["lost"] + out["win"] - out["loss"]
    return out


@lru_cache
def draws():
    """Identical indices across models, arms, and both localities."""
    rng = random.Random(3176116)
    cells = defaultdict(list)
    for s in SEEDS:
        cells[STRATA[s]].append(s)
    require(len(cells) == 4 and all(len(v) == 4 for v in cells.values()), "strata")
    return tuple(tuple(rng.choice(v) for v in cells.values() for _ in v) for _ in range(5000))


def bounds(values):
    if not values:
        return None, None
    q = quantiles(values, n=40, method="inclusive") if len(values) > 1 else values * 39
    return q[0], q[-1]


def bootstrap(rows):
    group = defaultdict(list)
    for r in rows:
        group[r["seed"]].append(r)
    require(set(group) == set(SEEDS) and len(set(map(len, group.values()))) == 1, "unbalanced")
    sums = {k: {s: sum(x[k] or 0 for x in g) for s, g in group.items()}
            for k in ("common", "net", "du", "db", "gained", "lost")}
    series = defaultdict(list)
    for ids in draws():
        n, net, u, b, gain, loss = (sum(map(v.__getitem__, ids)) for v in sums.values())
        series["net"].append(net / len(rows))
        series["feasibility_pp"].append(100 * (gain - loss) / len(rows))
        if n:
            series["cev"].append(cev(u / n))
            series["bottom_cev"].append(cev(b / n))
    out = {"reps_common": len(series["cev"])}
    for k in ("cev", "bottom_cev", "net", "feasibility_pp"):
        out[k + "_lo"], out[k + "_hi"] = bounds(series[k])
    return out


def summarize(rows, ci=False):
    require(len(rows) > 0, "empty contrast")
    out = dict(n=len(rows))
    for k in ("gained", "lost", "failed", "common", "win", "tie", "loss", "up", "down"):
        out[k] = sum(r[k] for r in rows)
    require(out["win"] + out["tie"] + out["loss"] == out["common"] and
            out["gained"] + out["lost"] + out["failed"] + out["common"] == len(rows), "partition")
    out["net"] = fmean(r["net"] for r in rows)
    out["feasibility_pp"] = 100 * (out["gained"] - out["lost"]) / len(rows)
    matched = [r for r in rows if r["common"]]
    out["common_seeds"] = len({r["seed"] for r in matched})
    out["cev"] = cev(fmean(r["du"] for r in matched)) if matched else None
    out["bottom_cev"] = cev(fmean(r["db"] for r in matched)) if matched else None
    if ci:
        out.update(bootstrap(rows))
    return out


def slices(rows):
    yield "all", rows
    for field in ("axis", "shock"):
        for value in sorted({r[field] for r in rows}):
            yield value, [r for r in rows if r[field] == value]
