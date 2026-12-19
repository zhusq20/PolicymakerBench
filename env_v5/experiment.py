"""Paired market-structure experiment with fixed law and identical shocks."""

import csv
from math import floor, sqrt
from pathlib import Path
from statistics import fmean, stdev

from env_v3.law import policy
from env_v3_1.score import BASELINE
from env_v4 import audit as old_audit
from env_v4 import engine as old
from env_v4 import scenarios

from . import engine
from .audit import audit, require
from .scenarios import NEAR, SUPERINTELLIGENCE, configure

OUT = Path(__file__).with_name("results")
SEEDS = range(5900100, 5900132)
REGIMES = {
    "near": NEAR,
    "frontier": SUPERINTELLIGENCE,
    "slack": SUPERINTELLIGENCE | {"initial_weeks": 104, "energy_weeks": 156},
    "tight": SUPERINTELLIGENCE | {"energy_weeks": 26, "grid_factor": 1},
}
ARMS = {
    "v4": None,
    "one": {"providers": 1},
    "independent": {"response": 0},
    "three": {},
    "strong": {"response": 1},
    "diverse": {"heterogeneity": 0.10},
    "switch": {"heterogeneity": 0.10, "switch_cost": 100},
    "partial_one": {"providers": 1, "partial": True},
    "partial_three": {"partial": True},
}
PAIRS = [
    ("three", "v4"),
    ("one", "v4"),
    ("three", "one"),
    ("independent", "one"),
    ("three", "independent"),
    ("strong", "three"),
    ("diverse", "three"),
    ("switch", "diverse"),
    ("partial_one", "one"),
    ("partial_three", "three"),
    ("partial_three", "partial_one"),
]


def save(name, rows):
    OUT.mkdir(exist_ok=True)
    with (OUT / name).open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def metrics(r):
    rows = r["rows"]
    ai = [x["ai"] for x in rows]
    contracts = [j for x in rows for j in x["order_book"] if j["machine"]]

    def total(k):
        return sum(a[k] for a in ai)

    def avg(k):
        return fmean(x[k] for x in rows)

    def pct(x, y):
        return 100 * x / y if y else None

    def defined(values):
        values = [x for x in values if x is not None]
        return fmean(values) if values else None

    def lost(a):
        pooled = floor(
            sum(p["opening"]["compute"] * p["algorithm"] for p in a["providers"]) + 1e-9
        )
        return min(a["grid"], pooled) - a["capacity"]

    return {
        "price": total("revenue") / (100 * total("used")) if total("used") else None,
        "price_cv_pct": defined(
            100 * a.get("price_cv", 0)
            for a in ai
            if a["capacity"] and a.get("price_cv", 0) is not None
        ),
        "hhi": defined(a.get("hhi", 1) for a in ai if a["used"]),
        "margin_pct": pct(total("profit"), total("revenue")),
        "load_pct": pct(total("used"), total("capacity")),
        "capacity": total("capacity") / len(ai),
        "used": total("used") / len(ai),
        "idle": (total("capacity") - total("used")) / len(ai),
        "rounding_loss": fmean(lost(a) if "providers" in a else 0 for a in ai),
        "energy": total("energy_used") / len(ai),
        "investment": total("investment") / 100,
        "machines": avg("machines"),
        "split_pct": pct(
            sum(sum(x > 0 for x in j.get("mix", ())) > 1 for j in contracts),
            len(contracts),
        ),
        "switching": sum(j.get("switching", 0) for j in contracts) / 100,
        "sales": fmean(x["groups"]["firms"]["sales"] / 100 for x in rows),
        "fulfillment_pct": pct(
            sum(x["groups"]["firms"]["sales"] for x in rows),
            sum(j["cap"] for x in rows for j in x["order_book"]),
        ),
        "net_per_person": r["output"] / 2200,
        "consumption": avg("consumption") / 2200,
        "jobs": avg("employment"),
        "failed": avg("failed"),
        "zero": sum(x["employment"] == 0 for x in rows),
        "debt": r["debt"] / 100,
        "utility": r["utility"],
        "bottom": r["bottom"],
    }


def simulate(case, arm, law):
    w = case["worlds"][0]
    if arm == "v4":
        run, check = old.replay, old_audit.audit
    else:
        w = configure(w, **ARMS[arm])
        run, check = engine.replay, audit
    pair = []
    for path in case["paths"]:
        r = run(w, path, law)
        require(
            r["status"] == "FEASIBLE" and len(r["rows"]) == len(path), arm, r["status"]
        )
        check(w, r)
        pair.append(r)
    require(pair[0]["rows"][:5] == pair[1]["rows"][:5], arm, "common history")
    return pair


def compare(data, regime, arm, base):
    for key in data[regime, arm, SEEDS[0], 0]:
        diff = []
        for seed in SEEDS:
            # Both futures belong to one independent seed.
            changes = []
            for side in range(2):
                a, b = [data[regime, name, seed, side] for name in (arm, base)]
                if key in ("utility", "bottom"):
                    changes.append(BASELINE.cev(a[key] - b[key]))
                else:
                    changes.append(a[key] - b[key])
            diff.append(fmean(changes))
        mean = fmean(diff)
        half = 2.040 * stdev(diff) / sqrt(len(diff))
        yield {
            "regime": regime,
            "arm": arm,
            "base": base,
            "metric": key + ("_cev_pct" if key in ("utility", "bottom") else ""),
            "n": len(diff),
            "mean": mean,
            "lo": mean - half,
            "hi": mean + half,
            "positive": sum(x > 0 for x in diff),
            "negative": sum(x < 0 for x in diff),
        }


def main():
    data, paths, summary, comparisons, providers = {}, [], [], [], []
    for regime, spec in REGIMES.items():
        arms = (
            list(ARMS)
            if regime in ("near", "frontier")
            else ("v4", "one", "independent", "three", "strong")
        )
        for seed in SEEDS:
            case = scenarios.generate("technology", seed, pooled=0, ai_pooled=0, **spec)
            for arm in arms:
                pair = simulate(case, arm, policy())
                for side, r in enumerate(pair):
                    trace = {"regime": regime, "arm": arm, "seed": seed, "side": side}
                    record = data[regime, arm, seed, side] = metrics(r)
                    if arm == "one":
                        require(
                            record == data[regime, "v4", seed, side],
                            regime,
                            seed,
                            "v4 bridge",
                        )
                    paths.append(trace | record)
                    if seed == SEEDS[0] and side == 1 and arm != "v4":
                        for row in r["rows"]:
                            for a in row["ai"]["providers"]:
                                providers.append(
                                    trace
                                    | dict(
                                        q=row["q"],
                                        **{
                                            k: a[k]
                                            for k in (
                                                "id",
                                                "fee",
                                                "reference",
                                                "operating",
                                                "capacity",
                                                "used",
                                                "requested",
                                                "forecast",
                                                "revenue",
                                                "profit",
                                                "margin",
                                                "load",
                                                "investment",
                                                "energy_used",
                                            )
                                        },
                                    )
                                )
        for arm in arms:
            panel = [v for (g, k, _, _), v in data.items() if g == regime and k == arm]
            summary.append(
                dict(
                    regime=regime,
                    arm=arm,
                    n=len(SEEDS),
                    **{k: round(fmean(x[k] for x in panel), 7) for k in panel[0]},
                )
            )
        for arm, base in PAIRS:
            if arm in arms:
                comparisons.extend(compare(data, regime, arm, base))
        print(regime, len(paths), "audited paths so far", flush=True)
    save("paths.csv", paths)
    save("summary.csv", summary)
    save("contrasts.csv", comparisons)
    save("provider_example.csv", providers)


if __name__ == "__main__":
    main()
