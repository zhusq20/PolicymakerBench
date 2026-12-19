"""Identical shocks and resources for weekly controls, fine markets and two bridges."""

import csv
from math import isclose, sqrt
from pathlib import Path
from statistics import fmean, stdev

from env_v3.law import policy
from env_v3_1.score import BASELINE
from env_v4 import engine as old
from env_v4.scenarios import generate
from env_v5_1.audit import require
from env_v5_1.granularity.experiment import GROUPS, REGIMES, means, measure, quarter
from env_v5_1.granularity.experiment import OUT as ARCHIVE

from .model import Economy, v4, v51

OUT = Path(__file__).with_name("results")
ARMS = {
    "v4_week": Economy("v4", 1),
    "v51_week": Economy("v51", 1),
    "v4": v4,
    "solo": Economy("solo"),
    "independent": Economy("independent"),
    "v51": v51,
}
PAIRS = {
    "weekly": ("v51_week", "v4_week"),
    "fine": ("v51", "v4"),
    "rules": ("solo", "v4"),
    "split": ("independent", "solo"),
    "discount": ("v51", "independent"),
    "structure": ("v51", "solo"),
    "v4_grid": ("v4", "v4_week"),
    "v51_grid": ("v51", "v51_week"),
}


def save(name, rows):
    OUT.mkdir(exist_ok=True)
    with (OUT / name).open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def verify_v4(w, path, r, law):
    ref = old.replay(w, path, law)
    require(ref["status"] == r["status"] == "FEASIBLE", "weekly v4 feasibility")
    for x, y in zip(ref["rows"], r["rows"], strict=True):
        for key, value in x.items():
            if key not in ("ai", "order_book"):
                require(y[key] == value, x["q"], key, "v4 quarterly record")
        for j, b in zip(x["order_book"], y["order_book"], strict=True):
            require(all(v == b[k] for k, v in j.items()), x["q"], "v4 invoice")
        (account,) = y["ai"]["providers"]
        for key, value in x["ai"].items():
            if key in ("opening", "closing"):
                require(
                    all(v == account[key][k] for k, v in value.items()), x["q"], key
                )
            else:
                require(
                    value == account.get(key, y["ai"].get(key)),
                    x["q"],
                    key,
                    "v4 supplier",
                )


def record(r, qs):
    m = measure(r, qs)
    rows = r["rows"]
    m["price_equal"] = fmean(q["price"] for q in qs)
    m["effective"] = m["used"] - m["extra"]
    for k in ("profit", "cost", "payout", "revenue", "depreciation", "subscription"):
        m[k] = sum(x["ai"][k] for x in rows) / 100
    for k in ("stock", "cash"):
        m["end_" + k] = rows[-1]["ai"]["closing"][k] / 100
    m["wages"] = fmean(x["groups"]["firms"]["wages"] for x in rows) / 100
    m["downstream_profit"] = fmean(x["groups"]["firms"]["profit"] for x in rows) / 100
    m["total_investment"] = sum(x["invest"] for x in rows) / 100
    for group, start, end in (("workers", 0, 20), ("owners", 20, 22)):
        m[group + "_consumption"] = fmean(
            p["consumption"] / 100 for x in rows for p in x["households"][start:end]
        )
    require(
        isclose(
            m["investment"],
            m["revenue"] - m["cost"] - m["payout"] - m["end_cash"] + m["subscription"],
            abs_tol=1e-7,
        ),
        "AI cash bridge",
    )
    return m


def contrasts(paths, groups=GROUPS, pairs=PAIRS):
    data = {(r["group"], r["seed"], r["side"], r["arm"]): r for r in paths}
    for group, seeds in groups.items():
        for label, (lhs, rhs) in pairs.items():
            for k in paths[0]:
                if k in ("group", "arm", "seed", "side"):
                    continue
                utility = k in ("utility", "bottom")
                effects = []
                for s in seeds:
                    pair = []
                    for b in (0, 1):
                        d = data[group, s, b, lhs][k] - data[group, s, b, rhs][k]
                        pair.append(BASELINE.cev(d) if utility else d)
                    effects.append(fmean(pair))
                delta = fmean(effects)
                radius = 2.040 * stdev(effects) / sqrt(len(seeds))
                yield {
                    "group": group,
                    "contrast": label,
                    "lhs": lhs,
                    "rhs": rhs,
                    "metric": k + ("_cev_pct" if utility else ""),
                    "mean": delta,
                    "lo": delta - radius,
                    "hi": delta + radius,
                    "n": len(seeds),
                    "up": sum(x > 0 for x in effects),
                    "down": sum(x < 0 for x in effects),
                }


def main():
    with (ARCHIVE / "paths.csv").open() as f:
        prior = {
            (a["group"], int(a["seed"]), int(a["side"]), float(a["unit"])): a
            for a in csv.DictReader(f)
        }
    paths = []
    series = []
    law = policy()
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
            for arm, model in ARMS.items():
                for side, path in enumerate(c["paths"]):
                    r = model.replay(w, path, law)
                    require(
                        r["status"] == "FEASIBLE" and len(r["rows"]) == 20,
                        group,
                        seed,
                        arm,
                        side,
                    )
                    if side == 0:
                        prefix = r["rows"][:5]
                    else:
                        require(prefix == r["rows"][:5], arm, seed, "common history")
                    if arm == "v4_week":
                        verify_v4(w, path, r, law)
                    ids = {"group": group, "arm": arm, "seed": seed, "side": side}
                    qs = [quarter(x) for x in r["rows"]]
                    m = record(r, qs)
                    if arm in ("v51", "v51_week"):
                        archive = prior[group, seed, side, 1 / model.ticks]
                        for k, v in archive.items():
                            if k not in ("group", "seed", "side", "unit"):
                                require(
                                    isclose(
                                        float(v), m[k], rel_tol=1e-12, abs_tol=1e-10
                                    ),
                                    arm,
                                    seed,
                                    k,
                                )
                    paths.append(ids | m)
                    series.extend(ids | {"quarter": q} | x for q, x in enumerate(qs, 1))
        print(group, len(paths), "verified paths", flush=True)
    save("paths.csv", paths)
    save(
        "summary.csv",
        list(
            means(
                [{k: v for k, v in r.items() if k != "side"} for r in paths],
                ("group", "arm"),
            )
        ),
    )
    save("by_side.csv", list(means(paths, ("group", "arm", "side"))))
    save("quarters.csv", list(means(series, ("group", "arm", "side", "quarter"))))
    save("paired.csv", list(contrasts(paths)))


if __name__ == "__main__":
    main()
