"""Check near-term calibration and longer-run stability on the v4 holdout."""

import csv
from math import isclose

from env_v3.law import policy
from env_v4 import audit, engine, scenarios
from env_v4.calibration import HOLDOUT
from env_v4.experiment import market_per_hour
from env_v5_1.audit import require
from env_v5_1.scenarios import NEAR

from .experiment import ARMS, OUT, means, save, stability
from .model import replay


def growth(rows):
    return 100 * (
        (market_per_hour(rows[-4:]) / market_per_hour(rows[:4])) ** (1 / 9) - 1
    )


def holdout(seed):
    case = scenarios.generate(
        "technology", seed, horizon=40, pooled=0, ai_pooled=0, **NEAR
    )
    w = case["worlds"][0]
    ref = engine.replay(w, case["paths"][0], policy(), technology=False)
    audit.audit(w, ref)
    hours = {p["job"]: p["hours"] for p in ref["rows"][0]["households"] if p["hours"]}

    def run(world, side, d):
        r = replay(world, case["paths"][side], policy(), d)
        require(r["status"] == "FEASIBLE" and len(r["rows"]) == 40, seed, side, d)
        return r["rows"]

    for d in ARMS:
        fixed = run(dict(w, chip_growth=0, software_growth=0), 0, d)
        for side in (0, 1):
            rows = run(w, side, d)
            require(rows[:5] == fixed[:5], seed, side, d, "prefix")
            full = sum(
                hours.get(j["firm"], 0)
                for x in rows[16:20]
                for j in x["order_book"]
                if j["machine"]
            )
            yield dict(
                unit=1 / d,
                seed=seed,
                side=side,
                paid_hour_pct=25 * full / sum(hours.values()),
                increment_pp=growth(rows) - growth(fixed),
                q40_capacity=rows[-1]["ai"]["capacity"],
                q40_used=rows[-1]["ai"]["used"],
                late_stop=int(all(not x["ai"]["investment"] for x in rows[-9:-1])),
                **stability(rows[5:-1]),
            )


def main():
    with (OUT.parent.parent / "results/validation.csv").open() as f:
        archive = {
            (int(x["seed"]), int(x["side"])): x
            for x in csv.DictReader(f)
            if x["arm"] == "both"
        }
    panel = [r for seed in HOLDOUT for r in holdout(seed)]
    for r in panel:
        if r["unit"] == 1:
            old = archive[r["seed"], r["side"]]
            for k in (
                "paid_hour_pct",
                "increment_pp",
                "q40_capacity",
                "q40_used",
                "late_stop",
            ):
                require(
                    isclose(float(old[k]), r[k], abs_tol=1e-9), k, r["seed"], r["side"]
                )
    save("holdout.csv", panel)
    save("holdout_summary.csv", list(means(panel, ("unit", "side"))))


if __name__ == "__main__":
    main()
