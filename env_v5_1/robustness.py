"""Paired checks with nonidentical suppliers, switching costs and divisible output."""

from env_v3.law import policy
from env_v4 import scenarios

from .experiment import REGIMES, SEEDS, average, contrasts, diagnose, save, simulate

VARIANTS = {
    "diverse": {"heterogeneity": 0.1},
    "switch": {"heterogeneity": 0.1, "switch_cost": 100},
    "partial": {"partial": True},
}


def main():
    rows, summary, comparisons = [], [], []
    for regime in ("near", "frontier"):
        for variant, spec in VARIANTS.items():
            data = {}
            group = regime + "_" + variant
            for seed in SEEDS:
                case = scenarios.generate(
                    "technology", seed, pooled=0, ai_pooled=0, **REGIMES[regime]
                )
                for arm in ("v5", "both"):
                    w, pair = simulate(case, arm, spec, policy())
                    for side, r in enumerate(pair):
                        record = data[arm, seed, side] = diagnose(w, r)
                        rows.append(
                            dict(group=group, arm=arm, seed=seed, side=side, **record)
                        )
            for arm in ("v5", "both"):
                summary.append(
                    dict(
                        group=group,
                        arm=arm,
                        n=len(SEEDS),
                        **average([v for (k, _, _), v in data.items() if k == arm]),
                    )
                )
            comparisons.extend(contrasts(data, SEEDS, group, "both", "v5"))
            print(group, len(rows), "audited paths", flush=True)
    save("robustness.csv", rows)
    save("robustness_summary.csv", summary)
    save("robustness_contrasts.csv", comparisons)


if __name__ == "__main__":
    main()
