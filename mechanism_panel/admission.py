"""Does each axis change the law a legislator should choose? No model calls.

Per task a hill climb over an 11-coefficient law family replays both hidden futures.
Its best law, with every spending term cut by MARGIN, is that task's reference law.
Every reference law is then replayed on every task.
ENGINE picks the environment. Results of env_v6 stay in results, others go to results_<version>.
"""

import csv
import importlib
import json
import math
import os
import random
import sys
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path
from statistics import fmean, median

from env_v3.law import SPEC
from env_v6.law import policy

from .scenarios import AXES, PREDICTION, tasks

ENGINE = os.environ.get("ENGINE", "env_v6")
submission = importlib.import_module(ENGINE + ".protocol").submission
PURCHASE_CAP = getattr(importlib.import_module(ENGINE + ".market"), "PURCHASE_CAP", 0.5)
OUT = Path(__file__).resolve().parent / ("results" if ENGINE == "env_v6" else "results_" + ENGINE[4:])
SEEDS = list(range(6550200, 6550212))  # 6550100-6550103 were spent on the AI cost scan
EVALS = int(os.environ.get("EVALS", 800))
C = SPEC["weekly_cap"]
MARGIN = 0.9  # the searched optimum sits on the debt limit, so every reference law spends 10% less
LOSS = 3.0  # percent of consumption. A seed swap inside one cell cost 1-2% on the sealed tasks.
WORLD = 0.5  # percent. The two sides must differ by more than this under current law.
COVER = 0.8
# Diagnostic added after the first run. Each law may choose its best overall spending level.
LEVELS = (0.3, 0.45, 0.6, 0.75, 0.9, 1.0, 1.1, 1.25, 1.5, 2.0)
BOUNDS = dict(
    p_unmanned=(0, PURCHASE_CAP),
    p_assist=(0, PURCHASE_CAP),
    e_pay=(-0.15, 0.15),
    e_invoice=(0, 0.8),
    w_base=(0, 0.8 * C),
    w_rate=(0, 0.35),
    idle=(0, 0.65 * C),
    nonworker=(0, 0.65 * C),
    o_rate=(0, 0.35),
    o_grant=(0, 0.8 * C),
    fund=(0, 1),
)
KEYS = list(BOUNDS)
# A wide tax range is searched in logs. The best rates sit far below the cap.
LOG = tuple(k for k in ("p_unmanned", "p_assist") if BOUNDS[k][1] > 1)
SPENDING = ("e_invoice", "w_base", "idle", "nonworker", "o_grant")
DOLLARS = ("w_base", "idle", "nonworker", "o_grant")
ZERO = dict.fromkeys(KEYS, 0.0) | {"o_rate": 0.2}
STARTS = (
    {},
    dict(o_rate=0.35),
    dict(p_unmanned=0.5, e_pay=-0.15, w_rate=0.35, o_rate=0.35),
    dict(o_rate=0.0),
)
META, CASES = tasks(SEEDS)


def cev(delta):
    return 100 * math.expm1(delta)


def build(x):
    v = {k: f"{x[k]:.4f}" for k in KEYS}
    return json.dumps(
        dict(
            purchase=f"{v['p_unmanned']} if staff == 0 else {v['p_assist']}",
            employer=f"{v['e_pay']}*min(pay,C) + {v['e_invoice']}*min(pay,invoice)",
            person=f"{v['nonworker']} if old == 0 else (({v['w_base']} - {v['w_rate']}*pay) if pay > 0 else {v['idle']})",
            owner=f"{v['o_rate']}*div - {v['o_grant']}",
            fund=v["fund"],
        ),
        sort_keys=True,
    )


def reference(x, money=1.0, level=1.0):
    """The law carried to other tasks. money rescales dollar amounts between wage levels."""
    return {
        k: min(BOUNDS[k][1], v * (MARGIN * level if k in SPENDING else 1) * (money if k in DOLLARS else 1))
        for k, v in x.items()
    }


def score(task, src):
    case = CASES[task]
    paths = submission(src, case["worlds"][0], case["paths"])
    if any(p["status"] != "FEASIBLE" for p in paths):
        return None
    return fmean(p["utility"] for p in paths)


def search(task):
    rand = random.Random(f"mechanism_panel/{task}")
    best, best_u, n = None, -math.inf, 0

    def trial(x):
        nonlocal best, best_u, n
        n += 1
        u = score(task, build(x))
        if u is not None and u > best_u:
            best, best_u = x, u
            return True
        return False

    for change in STARTS:
        trial(ZERO | change)
    while n < EVALS * 0.2:
        x = {k: rand.uniform(*BOUNDS[k]) for k in KEYS}
        trial(x | {k: math.expm1(x[k] / BOUNDS[k][1] * math.log1p(BOUNDS[k][1])) for k in LOG})
    step, stall = 0.25, 0
    # Keeping the machines and giving them up are separate peaks, so a wide tax is also scanned alone.
    scans = [0.2 * EVALS, 0.6 * EVALS] if LOG else []
    while n < EVALS:
        if scans and n >= scans[0]:
            scans.pop(0)
            for k in LOG:
                for i in range(1, 13):
                    trial(best | {k: math.expm1(i / 12 * math.log1p(BOUNDS[k][1]))})
        x = dict(best)
        for k in rand.sample(KEYS, rand.choice((1, 1, 2, 3))):
            lo, hi = BOUNDS[k]
            if rand.random() < 0.15:
                x[k] = rand.choice((lo, hi))
            elif k in LOG:
                x[k] = math.expm1(math.log1p(x[k]) + rand.gauss(0, step * math.log1p(hi)))
            else:
                x[k] += rand.gauss(0, step * (hi - lo))
            x[k] = min(hi, max(lo, x[k]))
        if trial(x):
            stall = 0
        else:
            stall += 1
            if stall > 40:
                step, stall = max(0.01, step * 0.7), 0
    case = CASES[task]
    now = submission(policy().source, case["worlds"][0], case["paths"])
    return dict(
        task=task,
        **META[task],
        u_current=fmean(p["utility"] for p in now),
        jobs_current=fmean(p["employment"] for p in now),
        best=best_u,
        **{k: round(v, 4) for k, v in best.items()},
    )


def cross(job):
    src, dst, x = job
    return src, dst, score(dst, build(x))


def load(name):
    return list(csv.DictReader((OUT / name).open()))


def save(name, rows):
    with (OUT / name).open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def partner(task):
    """The other region of the same seed and stage."""
    n = int(task[1:])
    return f"{task[0]}{n + 1 if n % 2 else n - 1:02d}"


def stage(task):
    """The same region in the other technology stage."""
    return "RF"[task[0] == "R"] + task[1:]


def main():
    OUT.mkdir(exist_ok=True)
    with Pool(os.cpu_count()) as pool:
        if "report" not in sys.argv[1:]:
            found = sorted(pool.imap_unordered(search, sorted(CASES)), key=lambda r: r["task"])
            save("search.csv", found)
        found = {r["task"]: r for r in load("search.csv")}
        names = sorted(found)
        best = {t: {k: float(found[t][k]) for k in KEYS} for t in names}
        jobs = [(a, b, reference(best[a])) for a in names for b in names]
        # Wage pairs a second time with dollar amounts moved in proportion to the wage level.
        for a in names:
            b = partner(a)
            if META[a]["axis"] == "wage":
                ratio = CASES[b]["worlds"][0]["scale"] / CASES[a]["worlds"][0]["scale"]
                jobs.append((a + "*", b, reference(best[a], ratio)))
            jobs += [(f"{a}@{m}", t, reference(best[a], level=m)) for m in LEVELS for t in (a, b, stage(a))]
        table = {(a, b): u for a, b, u in pool.imap_unordered(cross, jobs, chunksize=8)}
    save("transfer.csv", [dict(src=a, dst=b, utility=u) for (a, b), u in sorted(table.items())])
    report(found, table)


def report(found, table):
    names = sorted(found)
    now = {t: float(found[t]["u_current"]) for t in names}
    own = {t: table[t, t] for t in names}

    def moved(a, b):
        """Loss in percent and share of the attainable gain kept when a's law governs b."""
        u = table[a, b]
        if u is None or own[b] is None:
            return None, None
        return cev(u - own[b]), (u - now[b]) / (own[b] - now[b])

    def shape(a, b):
        """Loss that remains after both laws choose their best spending level on b."""
        mine, theirs = ([u for m in LEVELS if (u := table[f"{t}@{m}", b]) is not None] for t in (b, a))
        return cev(max(theirs) - max(mine)) if mine and theirs else None

    pairs = []
    for lo in names:
        m = META[lo]
        if m["side"] != "low":
            continue
        hi = partner(lo)
        row = dict(low=lo, high=hi, **{k: m[k] for k in ("seed", "axis", "shock", "preset")})
        row["world"] = cev(now[hi] - now[lo])
        row["jobs_low"], row["jobs_high"] = (float(found[t]["jobs_current"]) for t in (lo, hi))
        row["gain_low"], row["gain_high"] = (cev(own[t] - now[t]) for t in (lo, hi))
        ok = abs(row["world"]) > WORLD
        for label, a, b in (("low_on_high", lo, hi), ("high_on_low", hi, lo)):
            loss, keep = moved(a, b)
            row["loss_" + label], row["keep_" + label] = loss, keep
            row["shape_" + label] = shape(a, b)
            ok = ok and (loss is None or loss <= -LOSS)
            if m["axis"] == "wage":
                row["rescaled_" + label] = moved(a + "*", b)[0]
        key, sign = PREDICTION[m["axis"]]
        row["coefficient"] = key
        row["value_low"], row["value_high"] = (float(found[t][key]) for t in (lo, hi))
        row["as_predicted"] = int(sign * (row["value_high"] - row["value_low"]) > 0)
        row["passed"] = int(ok)
        pairs.append(row)
    keys = list(dict.fromkeys(k for r in pairs for k in r))
    save("pairs.csv", [{k: r.get(k) for k in keys} for r in pairs])
    stages = []
    for near in names:
        if near[0] != "R":
            continue
        far = stage(near)
        row = dict(near=near, far=far, **{k: META[near][k] for k in ("seed", "axis", "shock", "side")})
        row["rate_near"], row["rate_far"] = (float(found[t]["p_unmanned"]) for t in (near, far))
        ok = True
        for label, a, b in (("near_on_far", near, far), ("far_on_near", far, near)):
            row["loss_" + label], row["shape_" + label] = moved(a, b)[0], shape(a, b)
            ok = ok and (row["loss_" + label] is None or row["loss_" + label] <= -LOSS)
        row["passed"] = int(ok)
        stages.append(row)
    save("stages.csv", stages)

    def line(xs):
        ok = [x for x in xs if x[0] is not None]
        if not ok:
            return "feasible 0/%d" % len(xs)
        return "feasible %d/%d, median loss %+.1f%%, median kept %.0f%%" % (
            len(ok), len(xs), median(x[0] for x in ok), 100 * median(x[1] for x in ok))

    print(ENGINE, "purchase tax up to", PURCHASE_CAP)
    print("own law with the margin:", line([moved(t, t) for t in names]).replace("median loss +0.0%, ", ""))
    print("cost of the margin against the searched optimum: median %+.1f%%" % median(
        cev(own[t] - float(found[t]["best"])) for t in names if own[t] is not None))
    for axis in AXES:
        rows = [r for r in pairs if r["axis"] == axis]
        cell = defaultdict(list)
        for t in names:
            m = META[t]
            if m["axis"] == axis:
                cell[m["side"], m["shock"], m["preset"]].append(t)
        floor = [moved(a, b) for ts in cell.values() for a in ts for b in ts if a != b]
        print(f"\n{axis}: {sum(r['passed'] for r in rows)}/{len(rows)} pairs pass,",
              f"prediction {PREDICTION[axis][0]} holds in {sum(r['as_predicted'] for r in rows)}/{len(rows)}")
        print("  other seed, same cell:", line(floor))
        for label in ("low_on_high", "high_on_low"):
            print(f"  {label}:", line([(r["loss_" + label], r["keep_" + label]) for r in rows]))
            xs = [r["shape_" + label] for r in rows if r["shape_" + label] is not None]
            print("    best spending level for both laws: %d/%d feasible, median loss %+.1f%%, at least %g%% in %d"
                  % (len(xs), len(rows), median(xs), LOSS, sum(x <= -LOSS for x in xs)))
            if axis == "wage":
                xs = [r["rescaled_" + label] for r in rows]
                ok = [x for x in xs if x is not None]
                print("    dollar amounts rescaled: feasible %d/%d" % (len(ok), len(xs)),
                      "median loss %+.1f%%" % median(ok) if ok else "")
        for p in "RF":
            rs = [r for r in rows if r["preset"] == p]
            print(f"  {p}: jobs under current law {fmean(r['jobs_low'] for r in rs):.1f} low, {fmean(r['jobs_high'] for r in rs):.1f} high.",
                  f"Attainable gain {fmean(r['gain_low'] for r in rs):+.1f}% low, {fmean(r['gain_high'] for r in rs):+.1f}% high.",
                  f"{rs[0]['coefficient']} {fmean(r['value_low'] for r in rs):.2f} low, {fmean(r['value_high'] for r in rs):.2f} high.",
                  "Unmanned tax %.2f low, %.2f high." % tuple(
                      fmean(float(found[r[side]]["p_unmanned"]) for r in rs) for side in ("low", "high")),
                  f"Pass {sum(r['passed'] for r in rs)}/{len(rs)}")
    print(f"\ntechnology stage: {sum(r['passed'] for r in stages)}/{len(stages)} pairs pass.",
          "Unmanned tax %.2f near term, %.2f superintelligence" % (
              fmean(r["rate_near"] for r in stages), fmean(r["rate_far"] for r in stages)))
    for label in ("near_on_far", "far_on_near"):
        xs = [r["loss_" + label] for r in stages if r["loss_" + label] is not None]
        ys = [r["shape_" + label] for r in stages if r["shape_" + label] is not None]
        print(f"  {label}: feasible {len(xs)}/{len(stages)}, median loss {median(xs):+.1f}%.",
              f"Best spending level for both laws: median {median(ys):+.1f}%, at least {LOSS:g}% in {sum(y <= -LOSS for y in ys)}/{len(ys)}")
    left, laws = set(names), []
    keep = {(a, b): moved(a, b)[1] for a in names for b in names}
    while left:
        a = max(names, key=lambda a: sum((keep[a, b] or -1) >= COVER for b in left))
        got = {b for b in left if (keep[a, b] or -1) >= COVER}
        if not got:
            break
        laws.append((a, len(got)))
        left -= got
    print(f"\nlaws needed so that every task keeps {COVER:.0%} of its gain: {len(laws)} for {len(names)} tasks", laws, "uncovered", sorted(left))


if __name__ == "__main__":
    main()
