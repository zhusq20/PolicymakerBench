"""Recompute v4's near-term holdout moments with fixed baseline paid hours."""

from statistics import fmean

from env_v3.law import policy
from env_v4 import audit as old_audit
from env_v4 import engine as old
from env_v4 import scenarios
from env_v4.calibration import HOLDOUT
from env_v4.experiment import market_per_hour

from . import engine
from .audit import audit, require
from .experiment import ARMS, save
from .scenarios import NEAR, configure


def validate(seed):
    case = scenarios.generate(
        "technology", seed, horizon=40, pooled=0, ai_pooled=0, **NEAR
    )
    base = case["worlds"][0]
    ref = old.replay(base, case["paths"][0], policy(), technology=False)
    old_audit.audit(base, ref)
    weights = {p["job"]: p["hours"] for p in ref["rows"][0]["households"] if p["hours"]}

    def growth(rows):
        return 100 * (
            (market_per_hour(rows[-4:]) / market_per_hour(rows[:4])) ** (1 / 9) - 1
        )

    for arm in ("v4", "one", "three"):

        def run(side, frozen=False, arm=arm):
            w = base if arm == "v4" else configure(base, **ARMS[arm])
            if frozen:
                w = dict(w, chip_growth=0, software_growth=0)
            simulate, check = (
                (old.replay, old_audit.audit) if arm == "v4" else (engine.replay, audit)
            )
            r = simulate(w, case["paths"][side], policy(), detail=True)
            require(r["status"] == "FEASIBLE", arm, seed, r["status"])
            check(w, r)
            return r["rows"]

        fixed = run(0, True)
        for side in (0, 1):
            rows = run(side)
            require(rows[:5] == fixed[:5], arm, seed, "prefix")
            full = partial = 0
            for r in rows[16:20]:
                for i, h in weights.items():
                    f = r["firms"][i]
                    if f["machine"]:
                        setting = base["firms"][i]
                        unit = round(
                            round(base["reference_scale"] * setting["relative"], 2)
                            * setting["productivity"],
                            2,
                        )
                        full += h
                        partial += h * min(1, f["sales"] / (100 * 13 * unit * h / 40))
            yield {
                "arm": arm,
                "seed": seed,
                "side": side,
                "paid_hour_pct": 25 * full / sum(weights.values()),
                "workload_pct": 25 * partial / sum(weights.values()),
                "increment_pp": growth(rows) - growth(fixed),
            }


def main():
    data = [r for s in HOLDOUT for r in validate(s)]
    save("validation.csv", data)
    groups = []
    for arm in ("v4", "one", "three"):
        for side in (0, 1):
            panel = [r for r in data if (r["arm"], r["side"]) == (arm, side)]
            groups.append(
                dict(
                    arm=arm,
                    side=side,
                    n=len(panel),
                    **{
                        k: fmean(r[k] for r in panel)
                        for k in ("paid_hour_pct", "workload_pct", "increment_pp")
                    },
                )
            )
    save("validation_summary.csv", groups)
    print(groups)


if __name__ == "__main__":
    main()
