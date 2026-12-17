"""Score only after forecasts have been written; use matched comparisons."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import rankdata

from replay import KEY, CLASSES, RUNS, load, classify


def evaluate(data, folder):
    cases, obs = load(data)
    predictions = pd.read_csv(folder / "predictions.csv", dtype={"case": str})
    assert not predictions.duplicated(["case", "run", "model"]).any()
    df = predictions.merge(cases, on=KEY, validate="many_to_one").merge(
        obs, on=KEY, validate="many_to_one"
    )
    df["jobs"] = df.end_n / df.base_n
    df["output"] = np.where(df.run == "national", df.national_ratio, df.q_ratio)
    df["productivity"] = df.output / df.jobs
    margin = df.run.map({s: v[2] for s, v in RUNS.items()})
    df["actual"] = classify(df.jobs, df.output, margin)
    df["predicted"] = df[CLASSES].to_numpy().argmax(axis=1)
    df["correct"] = (df.predicted == df.actual).astype(int)
    for j, k in enumerate(CLASSES):
        df["obs_" + k] = (df.actual == j).astype(int)
        df["loss_" + k] = (df["obs_" + k] - df[k]) ** 2
    df["loss_total"] = df[["loss_" + k for k in CLASSES]].sum(axis=1)
    return df


def auc(g, k):
    # A positive and a negative must be from the same event cohort.
    concordant = pairs = 0
    for _, f in g.groupby("t"):
        y = f["obs_" + k].to_numpy()
        m = y.sum()
        concordant += np.dot(rankdata(f[k]), y) - m * (m + 1) / 2
        pairs += m * (len(y) - m)
    return concordant / pairs if pairs else np.nan


def scores(df):
    results = []
    for (run, model), f in df.groupby(["run", "model"]):
        for year, g in [("all", f), *f.groupby("t")]:
            row = dict(
                run=run,
                model=model,
                year=year,
                n=len(g),
                accuracy=g.correct.mean(),
                brier3=g.loss_total.mean(),
            )
            for k in CLASSES:
                row["actual_" + k] = g["obs_" + k].mean()
                row["pred_" + k] = g[k].mean()
                row["brier_" + k] = g["loss_" + k].mean()
                row["auc_" + k] = auc(g, k)
            for k in ["jobs", "output", "productivity"]:
                row["growth_" + k] = g[k].median() - 1
                if model in ("sim", "no_dose"):
                    row["fitted_" + k] = g["median_" + k].median() - 1
                    row["mae_log_" + k] = np.abs(np.log(g[k] / g["median_" + k])).mean()
            results.append(row)
    return pd.DataFrame(results)


def intervals(df):
    """Hold fitted models and cohort sizes fixed. Resample the same firms across models."""
    rng = np.random.default_rng(1217)
    rows = []
    for run, d in df.groupby("run"):
        sim = d[d.model == "sim"].sort_values(["t", "case"])
        groups = [np.flatnonzero(sim.t.values == t) for t in sim.t.unique()]
        ids = np.hstack([rng.choice(g, (4000, len(g))) for g in groups])
        for other in ["history", "no_dose", "direct", "lp_only"]:
            ref = d[d.model == other].sort_values(["t", "case"])
            assert np.array_equal(ref.case, sim.case) and np.array_equal(ref.t, sim.t)
            for k in ["correct", "loss_total", "loss_cut", "loss_expand"]:
                delta = sim[k].values - ref[k].values
                low, high = np.quantile(delta[ids].mean(axis=1), [0.025, 0.975])
                rows.append(
                    dict(
                        run=run,
                        ref=other,
                        metric=k,
                        n=len(sim),
                        diff=delta.mean(),
                        low=low,
                        high=high,
                    )
                )
    return pd.DataFrame(rows)


def top_bottom(df):
    out = []
    for (run, model), d in df[df.model != "history"].groupby(["run", "model"]):
        for k in ["cut", "expand"]:
            sets = {"low": [], "high": []}
            for _, g in d.groupby("t"):
                a = g.sort_values([k, "case"])
                n = len(a) // 4
                sets["low"].append(a.iloc[:n])
                sets["high"].append(a.iloc[-n:])
            for name, items in sets.items():
                g = pd.concat(items)
                out.append(
                    dict(
                        run=run,
                        model=model,
                        event=k,
                        quartile=name,
                        n=len(g),
                        mean_prediction=g[k].mean(),
                        observed_count=g["obs_" + k].sum(),
                        frequency=g["obs_" + k].mean(),
                    )
                )
    return pd.DataFrame(out)


def main(data, folder):
    df = evaluate(data, folder)
    # Subsets are re-scored without re-fitting.
    main = df[df.run == "main"].copy()
    parts = [df]
    for name, sel in [
        ("two_prior", main.output_trend.notna() & main.jobs_trend.notna()),
        ("no_2010", main.end != 2010),
        ("clean_prior", main.prior_clean == 1),
    ]:
        parts.append(main[sel].assign(run=name))
    df = pd.concat(parts, ignore_index=True)

    def save(a, name):
        a.to_csv(folder / (name + ".csv"), index=False, float_format="%.8f")

    summary = scores(df)
    save(summary, "scores")
    save(intervals(df), "paired")
    save(top_bottom(df), "rank")
    s = main[main.model == "sim"].copy()
    s["prediction"] = np.array(CLASSES)[s.predicted]
    s["observed"] = np.array(CLASSES)[s.actual]
    s["more_output_fewer_people"] = (s.jobs < 1) & (s.output > 1)
    save(
        s[
            [
                "case",
                "t",
                "industry",
                "base_n",
                "end_n",
                "output",
                "median_jobs",
                "median_output",
                *CLASSES,
                "prediction",
                "observed",
                "more_output_fewer_people",
            ]
        ],
        "firms",
    )
    print(
        summary.loc[
            summary.year.eq("all"),
            [
                "run",
                "model",
                "n",
                "accuracy",
                "brier3",
                "brier_cut",
                "brier_expand",
                "auc_cut",
                "auc_expand",
            ],
        ]
        .round(4)
        .to_string(index=False)
    )
    print(pd.crosstab(s.observed, s.prediction, margins=True))
    print(pd.crosstab(s.jobs < 1, s.output > 1))
    print("growing output but shrinking workforces:", s.more_output_fewer_people.sum())


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("data", type=Path)
    ap.add_argument("output", type=Path)
    args = ap.parse_args()
    main(args.data, args.output)
