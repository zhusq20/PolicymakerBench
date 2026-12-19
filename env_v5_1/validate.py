"""Recompute v4's near-term holdout moments with fixed baseline paid hours."""

from statistics import fmean

from env_v3.law import policy
from env_v4 import audit as old_audit
from env_v4 import engine as old
from env_v4 import scenarios
from env_v4.calibration import HOLDOUT
from env_v4.experiment import market_per_hour
from env_v5 import audit as v5_audit
from env_v5 import engine as v5

from . import engine
from .audit import audit, require
from .experiment import CORE, save
from .scenarios import NEAR, configure

PLANS = CORE | {"follow": {"pricing": "follow"}}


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

    for arm in PLANS:

        def run(side, frozen=False, arm=arm):
            w = configure(base, **PLANS[arm]) if arm != "v4" else base
            if frozen:
                w = dict(w, chip_growth=0, software_growth=0)
            simulate, check = (
                (old.replay, old_audit.audit) if arm == "v4" else (engine.replay, audit)
            )
            if arm == "v5":
                simulate, check = v5.replay, v5_audit.audit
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
                "fixed_q40_capacity": fixed[-1]["ai"]["capacity"],
                "q40_capacity": rows[-1]["ai"]["capacity"],
                "fixed_q40_used": fixed[-1]["ai"]["used"],
                "q40_used": rows[-1]["ai"]["used"],
                "fixed_late_stop": int(
                    all(not x["ai"]["investment"] for x in fixed[-9:-1])
                ),
                "late_stop": int(all(not x["ai"]["investment"] for x in rows[-9:-1])),
            }


def main():
    data = [r for s in HOLDOUT for r in validate(s)]
    save("validation.csv", data)
    groups = []
    for arm in PLANS:
        for side in (0, 1):
            panel = [r for r in data if (r["arm"], r["side"]) == (arm, side)]
            groups.append(
                dict(
                    arm=arm,
                    side=side,
                    n=len(panel),
                    **{
                        k: fmean(r[k] for r in panel)
                        for k in panel[0]
                        if k not in ("arm", "side", "seed")
                    },
                )
            )
    save("validation_summary.csv", groups)
    print(groups)


if __name__ == "__main__":
    main()
