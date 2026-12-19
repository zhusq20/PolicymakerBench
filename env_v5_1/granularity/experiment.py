"""Paired v5.1 service-quantity resolution study under the same fixed law."""

import csv
from collections import defaultdict
from itertools import pairwise
from math import isclose, log, sqrt
from pathlib import Path
from statistics import fmean, stdev

from env_v3.law import policy
from env_v3_1.score import BASELINE
from env_v5.experiment import metrics
from env_v5_1 import engine
from env_v5_1.audit import require
from env_v5_1.experiment import FRESH, REGIMES, SEEDS
from env_v5_1.scenarios import generate

from .model import replay

OUT = Path(__file__).with_name("results")
ARMS = (1, 5, 40)
GROUPS = {k: SEEDS for k in REGIMES} | {"fresh_near": FRESH, "fresh_frontier": FRESH}


def save(name, rows):
    OUT.mkdir(exist_ok=True)
    with (OUT / name).open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def means(rows, keys):
    grouped = defaultdict(list)
    for r in rows:
        grouped[tuple(r[k] for k in keys)].append(r)
    for key, data in grouped.items():
        record = dict(zip(keys, key, strict=True))
        for k in data[0]:
            if k not in keys and k != "seed":
                record[k] = fmean(r[k] for r in data)
        yield record


def stability(rows):
    """Mean absolute changes. Relative changes use a fixed within-path denominator."""
    ai = [r["ai"] for r in rows]

    def swing(xs, relative=False):
        delta = fmean(abs(y - x) for x, y in pairwise(xs))
        return 100 * delta / fmean(xs) if relative and sum(xs) else delta

    def supplier_change(fn):
        return fmean(
            swing([fn(a, a["providers"][i]) for a in ai])
            for i in range(len(ai[0]["providers"]))
        )

    def growth_sd(xs):
        return 100 * stdev(log(y / x) for x, y in pairwise(xs))

    return {
        "sd_output_pct": growth_sd([r["net_output"] for r in rows]),
        "sd_price_pct": growth_sd([a["fee"] for a in ai]),
        "d_output_pct": swing([r["net_output"] for r in rows], True),
        "d_consumption_pct": swing([r["consumption"] for r in rows], True),
        "d_jobs": swing([r["employment"] for r in rows]),
        "d_price_pct": swing([a["fee"] for a in ai], True),
        "d_investment": swing([a["investment"] / 100 for a in ai]),
        "d_investment_pct": swing([a["investment"] for a in ai], True),
        "d_load_pp": swing([100 * a["used"] / a["capacity"] for a in ai]),
        "d_supplier_share_pp": supplier_change(
            lambda a, p: 100 * p["used"] / a["used"]
        ),
        "d_supplier_investment": supplier_change(lambda a, p: p["investment"] / 100),
    }


def quarter(row):
    a = row["ai"]
    continuous = min(
        a["opening"]["compute"] * a["algorithm"], a["electricity"] / a["per_week"]
    )
    extra = 0
    for j in row["order_book"]:
        if j["machine"]:
            window = 10 if j["late"] else 13
            extra += j["weeks"] - min(
                window, round(j["cap"] * window / 13) / j["ai_week"]
            )
    return {
        "rounding_loss": continuous - a["capacity"],
        "extra": extra,
        "used": a["used"],
        "capacity": a["capacity"],
        "price": a["fee"] / 100,
        "jobs": row["employment"],
        "net_per_person": row["net_output"] / 2200,
        "consumption": row["consumption"] / 2200,
        "investment": a["investment"] / 100,
        "profit": a["profit"] / 100,
        "machines": row["machines"],
        "energy": a["energy_used"],
    }


def measure(r, quarters):
    rows = r["rows"]
    panel = [p for x in rows[:-1] for p in x["ai"]["providers"]]
    # Exact decomposition of baseline log welfare, including terminal settlement.
    weights = [BASELINE.beta**t for t in range(len(rows))]
    mean_log = dispersion = 0
    for x, weight in zip(rows, weights, strict=True):
        cs = [(p["consumption"] + p["settlement"]) / 1300 for p in x["households"]]
        u = log(fmean(cs))
        mean_log += weight * u
        dispersion += weight * (u - fmean(map(log, cs)))
    m = metrics(r)
    m["log_mean_c"] = mean_log / sum(weights)
    m["log_inequality"] = dispersion / sum(weights)
    m["nonconsumption"] = r["utility"] - m["log_mean_c"] + m["log_inequality"]
    m.update(
        rounding_loss=fmean(x["rounding_loss"] for x in quarters),
        extra=fmean(x["extra"] for x in quarters),
        loss_pct=100 * fmean(p["profit"] < 0 for p in panel),
        zero_sales_pct=100 * fmean(p["used"] == 0 for p in panel),
        zero_job_path_pct=100 * int(m["zero"] > 0),
        q_end_capacity=quarters[-1]["capacity"],
    )
    m["extra_pct"] = 100 * m["extra"] / m["used"]
    return (
        m
        | stability(rows[5:-1])
        | {"full_" + k: v for k, v in stability(rows[:-1]).items()}
    )


def verify(w, path, r, archive):
    original = engine.replay(w, path, policy())
    for row in original["rows"]:
        for p in row["ai"]["providers"]:
            del p["old_test"], p["old_need"]
    require(r == original, "weekly replay mismatch")
    for k, v in metrics(r).items():
        require(isclose(float(archive[k]), v, abs_tol=1e-9), k, "archive mismatch")


def contrasts(paths):
    # The two paths share their seed and first five quarters. Pair within a
    # path, then cluster by seed for descriptive 95% t intervals (df=31).
    for group, seeds in GROUPS.items():
        data = {
            (r["unit"], r["seed"], r["side"]): r for r in paths if r["group"] == group
        }
        for coarse, fine in [(1, 0.2), (0.2, 0.025), (1, 0.025)]:
            for k in next(iter(data.values())):
                if k in ("group", "seed", "unit", "side"):
                    continue

                pairs = []
                for seed in seeds:
                    pair = []
                    for side in (0, 1):
                        d = data[fine, seed, side][k] - data[coarse, seed, side][k]
                        pair.append(
                            BASELINE.cev(d) if k in ("utility", "bottom") else d
                        )
                    pairs.append(pair)
                diffs = list(map(fmean, pairs))
                center = fmean(diffs)
                radius = 2.040 * stdev(diffs) / sqrt(len(seeds))
                yield {
                    "group": group,
                    "coarse": coarse,
                    "fine": fine,
                    "metric": k + ("_cev_pct" if k in ("utility", "bottom") else ""),
                    "mean": center,
                    "lo": center - radius,
                    "hi": center + radius,
                    "abs_path": fmean(abs(x) for p in pairs for x in p),
                    "up": sum(x > 0 for x in diffs),
                    "down": sum(x < 0 for x in diffs),
                    "n": len(seeds),
                }


def main(*, buyers=False):
    with (OUT.parent.parent / "results/paths.csv").open() as f:
        archive = {
            (a["group"], int(a["seed"]), int(a["side"])): a
            for a in csv.DictReader(f)
            if a["arm"] == "both"
        }
    paths = []
    series = []
    for group, seeds in GROUPS.items():
        for seed in seeds:
            c = generate(
                "technology",
                seed,
                pooled=0,
                ai_pooled=0,
                **REGIMES[group.removeprefix("fresh_")],
            )
            w = c["worlds"][0]
            for d in ARMS:
                for side, path in enumerate(c["paths"]):
                    r = replay(w, path, policy(), 40 if buyers else d, order_ticks=d)
                    require(
                        r["status"] == "FEASIBLE" and len(r["rows"]) == 20,
                        group,
                        seed,
                        d,
                        side,
                    )
                    if side == 0:
                        prefix = r["rows"][:5]
                    else:
                        require(prefix == r["rows"][:5], group, seed, d, "prefix")
                    if d == 1 and not buyers:
                        verify(w, path, r, archive[group, seed, side])
                    ids = {"group": group, "unit": 1 / d, "seed": seed, "side": side}
                    qs = [quarter(x) for x in r["rows"]]
                    paths.append(ids | measure(r, qs))
                    if not buyers:
                        series.extend(
                            ids | {"quarter": q} | x for q, x in enumerate(qs, 1)
                        )
        print(group, len(paths), "audited paths so far", flush=True)
    prefix = "buyers_" if buyers else ""
    save("buyers.csv" if buyers else "paths.csv", paths)
    combined = [{k: v for k, v in p.items() if k != "side"} for p in paths]
    save(prefix + "summary.csv", list(means(combined, ("group", "unit"))))
    save(prefix + "paired.csv", list(contrasts(paths)))
    if not buyers:
        save("by_side.csv", list(means(paths, ("group", "unit", "side"))))
        save("quarters.csv", list(means(series, ("group", "unit", "side", "quarter"))))


if __name__ == "__main__":
    main()
