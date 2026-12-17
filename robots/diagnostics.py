"""Secondary checks after the main forecast. Keep original predictions fixed."""

from pathlib import Path
import argparse
import numpy as np
import pandas as pd

from score import evaluate, auc


def auc_intervals(d):
    """Paired resampling by firm inside each year. Give each within-year pair weight one."""
    rows = []
    rng = np.random.default_rng(20261217)
    models = ["sim", "no_dose", "direct", "lp_only"]
    for k in ("cut", "expand"):
        concordance = {m: np.zeros(4000) for m in models}
        denom = np.zeros(4000)
        for _, g in d.groupby("t"):
            labels = g.drop_duplicates("case").set_index("case")["obs_" + k]
            prob = g.pivot(index="case", columns="model", values=k).reindex(
                labels.index
            )
            w = rng.multinomial(
                len(labels), np.full(len(labels), 1 / len(labels)), size=4000
            ).astype(float)
            pos, neg = w[:, labels.values == 1], w[:, labels.values == 0]
            denom += pos.sum(1) * neg.sum(1)
            for m in models:
                delta = (
                    prob.loc[labels == 1, m].values[:, None]
                    - prob.loc[labels == 0, m].values[None, :]
                )
                wins = (delta > 0) + 0.5 * (delta == 0)
                concordance[m] += np.sum((pos @ wins) * neg, axis=1)
        estimate = {m: auc(d[d.model == m], k) for m in models}
        for m in models:
            q = concordance[m] / denom
            diff = (concordance["sim"] - concordance[m]) / denom
            rows.append(
                dict(
                    event=k,
                    model=m,
                    auc=estimate[m],
                    low=np.quantile(q, 0.025),
                    high=np.quantile(q, 0.975),
                    sim_minus_model=estimate["sim"] - estimate[m],
                    diff_low=np.quantile(diff, 0.025),
                    diff_high=np.quantile(diff, 0.975),
                )
            )
    return pd.DataFrame(rows)


def calibration(sim):
    rows = []
    # floor(n/4) at both ends, two middle groups absorb the remainder.
    for k in ("cut", "expand"):
        groups = []
        for _, d in sim.groupby("t"):
            n = len(d)
            ordered = d.sort_values([k, "case"])
            bins = np.split(np.arange(n), [n // 4, n // 2, n - n // 4])
            groups.append(
                ordered.assign(group=np.repeat(np.arange(1, 5), [len(x) for x in bins]))
            )
        for b, g in pd.concat(groups).groupby("group"):
            z = 1.95996398454
            n = len(g)
            p = g["obs_" + k].mean()
            center = (p + z * z / (2 * n)) / (1 + z * z / n)
            gap = z * np.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / (1 + z * z / n)
            rows.append(
                dict(
                    event=k,
                    group=b,
                    n=n,
                    predicted=g[k].mean(),
                    count=g["obs_" + k].sum(),
                    observed=p,
                    low=center - gap,
                    high=center + gap,
                )
            )
    return pd.DataFrame(rows)


def main(folder, results):
    d = evaluate(folder, results)
    d = d[d.run == "main"]
    sim = d[d.model == "sim"]
    for name, df in [("auc", auc_intervals(d)), ("calibration", calibration(sim))]:
        df.to_csv(results / (name + ".csv"), index=False, float_format="%.8f")
    # How well do we rank each of the two quantities that determine planned employment?
    checks = []
    for year, group in [("all", sim), *sim.groupby("t")]:
        for k in ("output", "productivity", "jobs"):
            pred, obs = group["median_" + k], group[k]
            checks.append(
                dict(
                    year=year,
                    quantity=k,
                    n=len(obs),
                    median_actual=obs.median() - 1,
                    median_predicted=pred.median() - 1,
                    spearman=pred.corr(obs, method="spearman"),
                    mean_absolute_log_error=np.abs(np.log(pred / obs)).mean(),
                )
            )
    pd.DataFrame(checks).to_csv(
        results / "components.csv", index=False, float_format="%.8f"
    )
    # Realized combinations, without recoding net reductions as employer-initiated separations.
    counts = sim.assign(
        labor=np.sign(sim.end_n - sim.base_n).astype(int),
        production=np.sign(sim.output - 1).astype(int),
        decision=sim.predicted.map({0: "cut", 1: "expand", 2: "other"}),
    )
    counts.groupby(["t", "production", "labor", "decision"]).size().rename(
        "firms"
    ).to_csv(results / "joint.csv")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("data", type=Path)
    ap.add_argument("output", type=Path)
    args = ap.parse_args()
    main(args.data, args.output)
