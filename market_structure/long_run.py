"""Forty-quarter checks on held-out seeds, with the same fine grid across arms."""

from env_v3.law import policy
from env_v4.calibration import HOLDOUT
from env_v4.scenarios import generate
from env_v5_1.audit import require
from env_v5_1.granularity.experiment import REGIMES, means, quarter

from .experiment import ARMS, PAIRS, contrasts, record, save

GROUPS = {"near": HOLDOUT, "frontier": HOLDOUT}


def main():
    paths = []
    law = policy()
    for group, seeds in GROUPS.items():
        for seed in seeds:
            c = generate(
                "technology", seed, horizon=40, pooled=0, ai_pooled=0, **REGIMES[group]
            )
            for arm, model in ARMS.items():
                if model.ticks != 40:
                    continue
                for side, path in enumerate(c["paths"]):
                    r = model.replay(c["worlds"][0], path, law)
                    require(
                        r["status"] == "FEASIBLE" and len(r["rows"]) == 40,
                        group,
                        seed,
                        arm,
                        side,
                    )
                    if side == 0:
                        prefix = r["rows"][:5]
                    else:
                        require(prefix == r["rows"][:5], arm, seed, "common history")
                    m = record(r, [quarter(x) for x in r["rows"]])
                    m["late_stop"] = int(
                        all(not x["ai"]["investment"] for x in r["rows"][-9:-1])
                    )
                    paths.append(dict(group=group, arm=arm, seed=seed, side=side, **m))
        print(group, len(paths), "long paths verified", flush=True)
    save("long_paths.csv", paths)
    save(
        "long_summary.csv",
        list(
            means(
                [{k: v for k, v in r.items() if k != "side"} for r in paths],
                ("group", "arm"),
            )
        ),
    )
    pairs = {k: v for k, v in PAIRS.items() if all(ARMS[x].ticks == 40 for x in v)}
    save("long_paired.csv", list(contrasts(paths, GROUPS, pairs)))


if __name__ == "__main__":
    main()
