"""Check panel completeness and archived controls. Export differences in readable units."""

import csv
from math import isclose, isfinite
from statistics import fmean

from env_v4.calibration import HOLDOUT
from env_v5_1.audit import require
from env_v5_1.granularity.experiment import GROUPS

from .experiment import ARCHIVE, ARMS, OUT, PAIRS, save


def read(path):
    with path.open() as f:
        return list(csv.DictReader(f))


def close(x, y, *message):
    require(isclose(float(x), float(y), rel_tol=1e-10, abs_tol=1e-7), x, y, *message)


def verify(prefix, groups, arms):
    rows = read(OUT / (prefix + "paths.csv"))
    data = {(x["group"], x["arm"], int(x["seed"]), int(x["side"])): x for x in rows}
    expected = {
        (g, a, s, b)
        for g, seeds in groups.items()
        for a in arms
        for s in seeds
        for b in (0, 1)
    }
    require(len(data) == len(rows) and set(data) == expected, prefix, "balanced panel")
    for (g, a, s, b), x in data.items():
        require(
            all(isfinite(float(v)) for k, v in x.items() if k not in ("group", "arm")),
            g,
            a,
            s,
            b,
        )
        require(
            0 <= float(x["extra"]) <= float(x["machines"]) / arms[a].ticks + 1e-8,
            g,
            a,
            s,
            b,
            "contract bound",
        )
        close(
            x["consumption"],
            (20 * float(x["workers_consumption"]) + 2 * float(x["owners_consumption"]))
            / 22,
            "households",
        )
        close(
            x["utility"],
            float(x["log_mean_c"])
            - float(x["log_inequality"])
            + float(x["nonconsumption"]),
            "welfare",
        )
    if not prefix:
        for x in read(ARCHIVE.parent.parent / "results/paths.csv"):
            if x["arm"] not in ("v4", "both") or x["group"] not in groups:
                continue
            arm = "v4_week" if x["arm"] == "v4" else "v51_week"
            y = data[x["group"], arm, int(x["seed"]), int(x["side"])]
            for k in (
                "net_per_person",
                "consumption",
                "investment",
                "price",
                "jobs",
                "used",
                "utility",
                "bottom",
                "revenue",
                "cost",
                "payout",
                "depreciation",
            ):
                close(x[k], y[k], arm, k)
    else:
        for x in read(ARCHIVE / "holdout.csv"):
            if float(x["unit"]) == 0.025:
                y = data["near", "v51", int(x["seed"]), int(x["side"])]
                for k in (
                    "late_stop",
                    "d_investment_pct",
                    "sd_output_pct",
                    "sd_price_pct",
                    "d_jobs",
                ):
                    close(x[k], y[k], k)
    summary = {(x["group"], x["arm"]): x for x in read(OUT / (prefix + "summary.csv"))}
    for (g, a), x in summary.items():
        for k, v in x.items():
            if k not in ("group", "arm"):
                close(
                    v,
                    fmean(
                        float(data[g, a, s, b][k]) for s in groups[g] for b in (0, 1)
                    ),
                    g,
                    a,
                    k,
                )
    paired = {
        (x["group"], x["contrast"], x["metric"]): x
        for x in read(OUT / (prefix + "paired.csv"))
    }
    for group in groups:
        for label, (left, right) in PAIRS.items():
            if left not in arms or right not in arms:
                continue
            lhs, rhs = summary[group, left], summary[group, right]
            result = {"group": group, "contrast": label, "lhs": left, "rhs": right}
            for k in (
                "price",
                "price_equal",
                "investment",
                "total_investment",
                "net_per_person",
                "consumption",
                "energy",
            ):
                result[k + "_pct"] = 100 * (float(lhs[k]) / float(rhs[k]) - 1)
            for k in (
                "jobs",
                "zero",
                "margin_pct",
                "sd_output_pct",
                "d_investment_pct",
                "workers_consumption",
                "owners_consumption",
            ):
                result[k + "_delta"] = float(lhs[k]) - float(rhs[k])
                close(
                    result[k + "_delta"],
                    paired[group, label, k]["mean"],
                    group,
                    label,
                    k,
                )
            for k in ("utility", "bottom"):
                row = paired[group, label, k + "_cev_pct"]
                for key in ("mean", "lo", "hi"):
                    result[k + "_cev_pct_" + key] = float(row[key])
            yield result


def main():
    effects = list(verify("", GROUPS, ARMS))
    long = list(
        verify(
            "long_",
            {"near": HOLDOUT, "frontier": HOLDOUT},
            {k: v for k, v in ARMS.items() if v.ticks == 40},
        )
    )
    save("effects.csv", effects)
    save("long_effects.csv", long)
    print(len(effects), "main and", len(long), "long comparisons verified")


if __name__ == "__main__":
    main()
