"""Rebuild the report tables offline from raw, pinned-run CSVs using only Python."""

from collections import defaultdict
import csv
import gzip
from math import isclose, sqrt, isfinite
from pathlib import Path
from statistics import mean, stdev, median
import sys


def read(name):
    file = source / (name + ".csv")
    handle = file.open() if file.exists() else gzip.open(str(file) + ".gz", "rt")
    with handle:
        return list(csv.DictReader(handle))


def groups(rows, *keys):
    out = defaultdict(list)
    for row in rows:
        out[tuple(row[k] for k in keys)].append(row)
    return out


def save(name, rows):
    with (dest / (name + ".csv")).open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def val(rows, key):
    result = [float(r[key]) for r in rows]
    assert all(map(isfinite, result)), key
    return result


def rmse(errors):
    return sqrt(mean(d * d for d in errors))


def forecast():
    origins = []
    truth = {}
    controls = read("ar1")
    ar1 = {(r["origin"], r["metric"], r["h"]): float(r["forecast"]) for r in controls}
    assert len(controls) == len(ar1) == 7 * 4 * 4
    for variant in ["release", "elementwise", "main", "large"]:
        rows = read(variant + "_paths")
        records = groups(rows, "origin", "metric", "horizon")
        assert len(records) == 7 * 4 * 4
        for (year, metric, h), group in records.items():
            assert {int(r["seed"]) for r in group} == set(
                range(271829 + 1000 * int(year), 271893 + 1000 * int(year))
            )
            assert len(group) == 64
            a = val(group, "actual")[0]
            assert set(val(group, "actual")) == {a}
            assert truth.setdefault((year, metric, h), a) == a
            predictions = val(group, "forecast")
            origins.append(
                dict(
                    variant=variant,
                    origin=year + "Q4",
                    metric=metric,
                    h=int(h),
                    firms=group[0]["firms"],
                    workers=group[0]["workers"],
                    forecast=mean(predictions),
                    mc_se=stdev(predictions) / 8,
                    actual=a,
                    flat=0.0,
                    ar1=ar1[year, metric, h],
                    drift=val(group, "drift")[0],
                    initial_gap_pp=mean(val(group, "initial_gap_pp")),
                )
            )
    save("by_origin", origins)
    scores = []
    for (variant, metric, h), obs in groups(origins, "variant", "metric", "h").items():
        assert len(obs) == 7
        errors = [r["forecast"] - r["actual"] for r in obs]
        base = val(obs, "actual")
        leave_one_out = [
            rmse(errors[:j] + errors[j + 1 :]) - rmse(base[:j] + base[j + 1 :])
            for j in range(7)
        ]
        scores.append(
            dict(
                variant=variant,
                metric=metric,
                h=h,
                n_origins=len(obs),
                rmse=rmse(errors),
                flat_rmse=rmse(base),
                drift_rmse=rmse([r["drift"] - r["actual"] for r in obs]),
                ar1_rmse=rmse([r["ar1"] - r["actual"] for r in obs]),
                bias=mean(errors),
                mae=mean(map(abs, errors)),
                wins_vs_flat=sum(abs(e) < abs(a) for e, a in zip(errors, base)),
                min_loo_rmse_diff=min(leave_one_out),
                max_loo_rmse_diff=max(leave_one_out),
                median_mc_se=median(val(obs, "mc_se")),
            )
        )
    save("forecast", scores)


def baseline():
    rows = [r for a in ("release", "main", "us") for r in read(a + "_baseline")]
    out = []
    for (v, b, t), obs in groups(rows, "variant", "baseline", "t").items():
        assert len(obs) == 8 and len(set(r["seed"] for r in obs)) == 8
        u = val(obs, "worker_unemp")
        assert max(val(obs, "max_coexistence")) == 0
        out.append(
            dict(
                variant=v,
                baseline=b,
                t=t,
                industries=obs[0]["industries"],
                firms=obs[0]["firms"],
                workers=obs[0]["workers"],
                mean_u_pct=100 * mean(u),
                min_u_pct=100 * min(u),
                max_u_pct=100 * max(u),
                num_zero=sum(x == 0 for x in u),
                mean_k_ratio=mean(val(obs, "capital_ratio")),
                mean_gdp_ratio=mean(val(obs, "gdp_ratio")),
                max_exp_gap=max(val(obs, "expenditure_gap")),
                max_income_gap=max(val(obs, "income_gap")),
                max_bank_gap=max(val(obs, "bank_gap")),
                max_cb_gap=max(val(obs, "cb_gap")),
            )
        )
    assert len(out) == 54
    save("baseline", out)
    return {(r["variant"], r["baseline"], r["seed"], r["t"]): r for r in rows}


def matching(base):
    output = []
    for variant, b in [("main", "IT2010Q1"), ("us", "US2024Q4")]:
        rows = read(variant + "_matching")
        for (p,), obs in groups(rows, "ready").items():
            assert len(obs) == 96 and len(groups(obs, "seed", "t")) == 96
            for r in obs:
                assert int(r["employed"]) + int(r["unemployed"]) == int(r["workers"])
                if p == "1.0" and int(r["t"]) in (1, 4, 8, 12):
                    check = base[variant, b, r["seed"], r["t"]]
                    assert isclose(
                        float(check["gdp_ratio"]), float(r["gdp_ratio"]), rel_tol=1e-10
                    )
                    assert isclose(
                        float(check["worker_unemp"]),
                        int(r["unemployed"]) / int(r["workers"]),
                    )
            output.append(
                dict(
                    variant=variant,
                    baseline=b,
                    ready=p,
                    n=len(obs),
                    quarters_with_both=sum(
                        int(r["unemployed"]) > 0 and int(r["vacancies"]) > 0
                        for r in obs
                    ),
                    avg_unfilled=mean(val(obs, "vacancies")),
                    avg_u_pct=100
                    * mean(val(obs, "unemployed"))
                    / int(obs[0]["workers"]),
                    max_exp_gap=max(val(obs, "expenditure_gap")),
                )
            )
    save("matching", output)


def stage():
    out = []
    for (v, origin, t), obs in groups(
        read("stage"), "variant", "origin", "quarter"
    ).items():
        if int(t) not in (0, 12, 24):
            continue
        assert len(obs) == 16
        out.append(
            dict(
                variant=v,
                origin=origin,
                t=t,
                mean_utilization=mean(val(obs, "utilization")),
                mean_capacity=mean(val(obs, "capacity_index")),
                mean_capital=mean(val(obs, "book_capital")),
                mean_unemployment_pct=mean(val(obs, "unemployment_rate")),
            )
        )
    assert len(out) == 18
    save("us_stage", out)


if __name__ == "__main__":
    root = Path(__file__).resolve().parent
    source = Path(sys.argv[1]) if len(sys.argv) > 1 else root / "raw"
    dest = Path(sys.argv[2]) if len(sys.argv) > 2 else root / "results"
    dest.mkdir(exist_ok=True, parents=True)
    forecast()
    matching(baseline())
    stage()
