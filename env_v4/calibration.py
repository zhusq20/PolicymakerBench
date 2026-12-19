"""Exploratory calibration and untouched simulated seeds. Not a real-world backtest."""

from statistics import fmean, stdev

from .experiment import OUT, run, save

# Grid from the initial exploration (same six pilot seeds). Select on two distinct moments.
RATES = [
    (0.0, 0.0),
    (0.20, 0.0),
    (0.20, 0.025),
    (0.05, 0.01),
    (0.05, 0.0),
    (0.10, 0.01),
]
PILOT = range(4900200, 4900206)
HOLDOUT = range(4900300, 4900332)


def moments(seeds, initial, chip, soft):
    for s in seeds:
        settings = {
            "initial_weeks": initial,
            "chip_growth": chip,
            "software_growth": soft,
        }
        if chip == soft == 0:
            continue
        trial = run(s, "candidate", dict(settings, horizon=40))
        base = run(
            s, "flat", dict(settings, horizon=40, chip_growth=0.0, software_growth=0.0)
        )
        yield {
            "seed": s,
            "initial": initial,
            "chip": chip,
            "soft": soft,
            "eligibility": trial["eligible_pct"],
            "automated": trial["year5_pct"],
            "growth_pp": trial["hourly_growth"] - base["hourly_growth"],
            "jobs": trial["jobs"],
            "fee": trial["fee"],
        }


def summarize(data):
    r = {k: data[0][k] for k in ("initial", "chip", "soft")}
    r["n"] = len(data)
    for k in ("eligibility", "automated", "growth_pp", "jobs", "fee"):
        col = [x[k] for x in data]
        r[k] = fmean(col)
        r[k + "_se"] = stdev(col) / len(col) ** 0.5
    return r


def main():
    OUT.mkdir(exist_ok=True)
    grid = []
    for h, a in RATES[1:]:
        for initial in (39, 52, 65):
            r = summarize(list(moments(PILOT, initial, h, a)))
            # Three percentage points on adoption and .45 pp on growth as loss scales.
            r["loss"] = ((r["automated"] - 27) / 3) ** 2 + (
                (r["growth_pp"] - 0.85) / 0.45
            ) ** 2
            grid.append(r)
    best = min(grid, key=lambda r: r["loss"])
    panel = list(moments(HOLDOUT, best["initial"], best["chip"], best["soft"]))
    save("pilot.csv", grid)
    save("holdout.csv", panel)
    save("holdout_summary.csv", [summarize(panel)])
    print(best)
    print(summarize(panel))


if __name__ == "__main__":
    main()
