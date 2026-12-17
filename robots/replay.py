"""Rolling conditional forecasts. Future observations enter only the scoring script."""

import argparse
import os
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression

ROOT = Path(__file__).resolve().parent
KEY = ["case", "measure", "spec", "t", "base", "end"]
CLASSES = ["cut", "expand", "other"]
# Only the primary event (prior, srobot, 0 threshold) is the headline result.
RUNS = {
    "main": ("prior", "srobot", 0.0),
    "five_pct": ("prior", "srobot", 0.05),
    "mean_only": ("prior", "srobot", 0.0),
    "after": ("after", "srobot", 0.0),
    "long": ("long", "srobot", 0.0),
    "alt_import": ("prior", "srobot8", 0.0),
    "national": ("prior", "srobot", 0.0),
}


def classify(n_ratio, q_ratio, margin):
    # Job declines (any output), joint expansion, all other cases.
    return np.where(
        n_ratio < 1 - margin,
        0,
        np.where((n_ratio > 1 + margin) & (q_ratio > 1 + margin + 1e-12), 1, 2),
    )


def load(data):
    cases = pd.read_csv(data / "cases.csv", dtype={"case": str})
    obs = pd.read_csv(data / "observations.csv", dtype={"case": str})
    assert not cases.duplicated(["measure", "spec", "case"]).any()
    assert not obs.duplicated(KEY).any()
    return cases, obs


def design(x, ntrain, detail):
    s = x.base_n
    f = pd.DataFrame(
        {
            "size": np.log(s),
            "age": np.log1p(x.age),
            "relative": x.rel_productivity.clip(-2, 2),
            "exports": x.export_share.clip(0, 1),
            "sales": x.sold_share.clip(0.5, 1.5),
            "q_trend": x.output_trend.clip(-0.8, 0.8),
            "n_trend": x.jobs_trend.clip(-0.8, 0.8),
        }
    )
    if detail:
        f["dose"] = np.log1p(100 * x.units / s)
        if x.measure.iloc[0] == "srobot":
            f["spending"] = np.log1p(x.value / s)
    # No future firms contribute to imputation, feature scaling or categorical levels.
    pre = f.iloc[:ntrain]
    z = ((f - pre.mean()) / pre.std(ddof=0).clip(lower=1e-6)).fillna(0).clip(-3, 3)
    groups = pd.get_dummies(x.industry, dtype=float).reindex(
        columns=sorted(x.industry.iloc[:ntrain].unique())
    )
    return pd.concat([z, groups], axis=1)


def equation(x, y):
    """Ridge on bounded historical log growth. One residual per early firm."""
    n = len(y)
    y = np.clip(y, -np.log(4), np.log(4))
    X = x.to_numpy(float)
    X = X - X[:n].mean(axis=0)
    beta = np.linalg.solve(
        X[:n].T @ X[:n] + 0.20 * n * np.eye(X.shape[1]), X[:n].T @ (y - y.mean())
    )
    mu = y.mean() + X @ beta
    return mu[n:, None] + (y - mu[:n])[None, :]


def scenarios(x, hist, detail):
    """Use previous output as a scale; normalize each firm's base-year output to 1."""
    z = design(x, len(hist), detail)
    q = np.log(hist.q_ratio.to_numpy())
    a = q - np.log(hist.end_n.to_numpy() / hist.base_n.to_numpy())
    demand = equation(z.drop(columns="relative"), q)
    efficiency = equation(z.drop(columns=["sales", "q_trend"]), a)
    # Keep paired disturbances for the same historical firm.
    return np.exp(demand), np.exp(efficiency) / x.base_n.to_numpy()[len(hist) :, None]


def direct(z, y):
    model = LogisticRegression(C=1 / (0.10 * len(y)), max_iter=1000, tol=1e-10)
    model.fit(z.iloc[: len(y)].to_numpy(), y)
    pred = np.zeros((len(z) - len(y), 3))
    pred[:, model.classes_] = model.predict_proba(z.iloc[len(y) :].to_numpy())
    return pred


def folds(cases, obs, run, t):
    spec, measure, margin = RUNS[run]
    c = cases[(cases.spec == spec) & (cases.measure == measure)].copy()
    if run == "mean_only":
        c = c[(c.base != 2003) & (c.end != 2003)]
    test = c[c.t == t].reset_index(drop=True)
    train = (
        c[c.end < t]
        .merge(obs[obs.end < t], on=KEY, validate="one_to_one")
        .reset_index(drop=True)
    )
    assert train.end.max() < t and not set(train.case) & set(test.case)
    assert not set(["q_ratio", "end_n", "nominal_ratio", "national_ratio"]) & set(test)
    if run == "national":
        train["q_ratio"] = train.national_ratio
    return train, test, margin


def write_draws(handle, q, a):
    assert q.shape == a.shape and np.isfinite(q).all() and np.isfinite(a).all()
    np.array([q.size], dtype=np.int64).tofile(handle)
    for mat in [q, a]:
        np.ascontiguousarray(mat, dtype=np.float64).tofile(handle)


def forecast(cases, obs, work):
    tasks = []
    tables = []

    def record(meta, method, p, ratios=None):
        assert np.isfinite(p).all() and np.allclose(p.sum(axis=1), 1) and p.min() >= 0
        r = meta.copy()
        r["model"] = method
        r[CLASSES] = p
        if ratios is not None:
            for k, values in zip(
                ["jobs", "output", "productivity"], ratios, strict=True
            ):
                r["median_" + k] = np.median(values, axis=1)
        tables.append(r)

    with (work / "inputs").open("wb") as binary:
        for run in RUNS:
            for t in range(2006, 2008 if run == "long" else 2010):
                train, test, m = folds(cases, obs, run, t)
                hist_label = classify(train.end_n / train.base_n, train.q_ratio, m)
                x = pd.concat([train[test.columns], test], ignore_index=True)
                meta = test[KEY].assign(
                    run=run, history=len(train), last_outcome=train.end.max()
                )
                rates = np.bincount(hist_label, minlength=3) / len(train)
                record(meta, "history", np.tile(rates, (len(test), 1)))
                z = design(x, len(train), True)
                record(meta, "direct", direct(z, hist_label))
                # Exploratory comparator selected after inspection of the main scores.
                record(meta, "lp_only", direct(z[["relative"]], hist_label))
                for method in ("sim", "no_dose"):
                    q, a = scenarios(x, train, method == "sim")
                    write_draws(binary, q, a)
                    tasks.append(
                        (meta, method, q.shape, test.base_n.to_numpy()[:, None], m)
                    )
    subprocess.run(
        [
            os.environ.get("JULIA", "julia"),
            "--startup-file=no",
            "-t1",
            str(ROOT / "firms.jl"),
            str(work / "inputs"),
            str(work / "outputs"),
        ],
        check=True,
    )
    with (work / "outputs").open("rb") as binary:
        for meta, method, shape, n0, m in tasks:
            workers, q = (
                np.fromfile(binary, dtype=np.float64, count=np.prod(shape)).reshape(
                    shape
                )
                for _ in range(2)
            )
            assert (workers >= 1).all() and (q > 0).all()
            n = workers / n0
            labels = classify(n, q, m)
            p = np.stack([(labels == i).mean(axis=1) for i in range(3)], axis=1)
            record(meta, method, p, (n, q, q / n))
        assert not binary.read(1)
    return pd.concat(tables, ignore_index=True).sort_values(
        ["run", "t", "case", "model"]
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("data", type=Path)
    ap.add_argument("output", type=Path)
    args = ap.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        predictions = forecast(*load(args.data), Path(tmp))
    args.output.mkdir(parents=True, exist_ok=True)
    predictions.to_csv(
        args.output / "predictions.csv", index=False, float_format="%.10g"
    )
    print(
        f"{len(predictions)} forecasts saved, including firms without observed outcomes"
    )
