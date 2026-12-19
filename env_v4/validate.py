"""Post-selection diagnostics. Keep both futures, no further fitting."""

from statistics import fmean

from env_v3.law import policy

from .audit import audit, require
from .calibration import HOLDOUT
from .engine import replay
from .experiment import OUT, market_per_hour, save
from .scenarios import NEAR, generate


def validate(seed):
    cfg = {"pooled": 0, "ai_pooled": 0, "horizon": 40}

    def run(settings, side, technology=True):
        case = generate("technology", seed, **cfg, **settings)
        w = case["worlds"][0]
        shocks = case["paths"][side]
        r = replay(w, shocks, policy(), detail=True, technology=technology)
        audit(w, r)
        require(r["status"] == "FEASIBLE", seed, r["status"])
        return w, r["rows"]

    # Fixed weights are Q1 paid hours without automation, not available jobs.
    w, base = run(NEAR, 0, False)
    weights = {p["job"]: p["hours"] for p in base[0]["households"] if p["hours"]}
    denom = sum(weights.values())
    eligible = sum(
        h for i, h in weights.items() if w["firms"][i]["threshold"] < w["coverage"]
    )
    _, fixed = run(dict(NEAR, chip_growth=0.0, software_growth=0.0), 1)

    def growth(rows):
        return 100 * (
            (market_per_hour(rows[-4:]) / market_per_hour(rows[:4])) ** (1 / 9) - 1
        )

    paths = [run(NEAR, k)[1] for k in (0, 1)]
    require(paths[0][:5] == paths[1][:5] == fixed[:5], seed, "common prefix")
    for name, series in zip(("slow", "fast"), paths, strict=True):

        def displaced(row, partial):
            total = 0
            for i, h in weights.items():
                f = row["firms"][i]
                if not f["machine"]:
                    continue
                # Full displacement of a baseline job is capped at its old workload.
                full = round(
                    round(w["reference_scale"] * w["firms"][i]["relative"], 2)
                    * w["firms"][i]["productivity"],
                    2,
                )
                total += h * (
                    min(1, f["sales"] / (100 * 13 * full * h / 40)) if partial else 1
                )
            return 100 * total / denom

        yield {
            "seed": seed,
            "path": name,
            "baseline_hours": denom,
            "eligible_pct": 100 * eligible / denom,
            "paid_hour_pct": fmean(displaced(x, False) for x in series[16:20]),
            "workload_pct": fmean(displaced(x, True) for x in series[16:20]),
            "increment_pp": growth(series) - growth(fixed),
            "kwh_ratio": sum(x["ai"]["energy_used"] for x in series[16:20])
            / sum(x["ai"]["energy_used"] for x in series[:4]),
            "online": sum(x["ai"]["online"] for x in series),
        }


def main():
    OUT.mkdir(exist_ok=True)
    data = [r for s in HOLDOUT for r in validate(s)]
    summary = []
    for path in ("slow", "fast"):
        subset = [r for r in data if r["path"] == path]
        summary.append(
            dict(
                path=path,
                n=len(subset),
                **{
                    k: fmean(r[k] for r in subset)
                    for k in data[0]
                    if k not in ("path", "seed")
                },
            )
        )
    save("validation.csv", data)
    save("validation_summary.csv", summary)
    print(summary)


if __name__ == "__main__":
    main()
