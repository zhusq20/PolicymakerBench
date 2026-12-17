"""Exploratory reweighting of unchanged headcounts after the primary backtest."""

import argparse
from pathlib import Path
import tempfile

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression

import timing
from evaluate_timing import key, read, score_table
from evaluate import KEY, get
from replay import CLASSES
from assess import metrics
from uncertainty import bootstrap
from simulate import write


def rates(hist, target):
    y = hist.base_n.eq(hist.end_n)
    cols = [
        "log_n",
        "rel_productivity",
        "log_age",
        "capital",
        "margin",
        "inventory",
        "export",
        "hiring",
    ]
    a = hist[cols]

    def design(g):
        z = ((g[cols] - a.median()) / a.std().clip(lower=0.01)).clip(-3, 3).fillna(0)
        z["importer"] = g.imported.astype(float)
        return z

    model = LogisticRegression(C=0.05, max_iter=500, tol=1e-9)
    model.fit(design(hist), y)
    return y[hist["first"]].mean(), model.predict_proba(design(target))[:, 1]


def extract(p, work, raw, evaluation):
    tables = []
    with (work / "outputs").open("rb") as reader:
        for target, meta, h in evaluation:
            w = meta.window.iloc[0]
            _, cases, _, hist = timing.setup(p, w)
            assert cases.case.tolist() == meta.case.tolist()
            rate, by_firm = rates(hist, target)
            # The frozen simulation writes four pairs of matrices per window.
            for m in ("market", "no_purchase", "mean_purchase", "independent"):
                shape = (len(meta), timing.market.DRAW_COUNT)
                jobs, q = (
                    np.fromfile(reader, dtype=np.float64, count=np.prod(shape)).reshape(
                        shape
                    )
                    for _ in range(2)
                )
                start = meta.base_n.to_numpy()[:, None]
                ref = (
                    raw[(raw.window == w) & (raw.model == m)]
                    .set_index("case")
                    .loc[meta.case]
                )
                np.testing.assert_allclose((jobs < start).mean(axis=1), ref.cut)
                np.testing.assert_allclose(
                    ((jobs > start) & (q > 1 + 1e-12)).mean(axis=1), ref.expand
                )
                if m == "market":
                    tables.append(
                        meta[["case", "window"]].assign(
                            simulated=(jobs == start).mean(axis=1),
                            common=rate,
                            conditional=by_firm,
                        )
                    )
        assert reader.read(1) == b""
    return pd.concat(tables, ignore_index=True)


def primary(raw, folder):
    p = timing.closing(timing.panel.load_panel(raw))
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        forecasts, evaluation = timing.simulate(p, work)
        forecasts["unchanged"] = extract(p, work, forecasts["predictions"], evaluation)
        write(forecasts, folder)
    write(timing.outcomes(p, evaluation), folder)


def adjust(p, original, estimated):
    """Replace mass at unchanged employment, retaining relative odds in moving paths."""
    z = p.copy()
    assert original.lt(1).all() and (original <= z.other + 1e-9).all()
    z[CLASSES] = z[CLASSES].mul((1 - estimated) / (1 - original), axis=0)
    z["other"] = 1 - z.cut - z.expand
    z[["median_jobs", "median_output", "median_productivity"]] = np.nan
    return z


def score(folder):
    p = read(folder, "predictions")
    o = read(folder, "observed")
    u = read(folder, "unchanged")
    base = p[p.model.eq("market")].reset_index(drop=True)
    a = base[["case", "window"]].merge(u, on=["case", "window"], validate="one_to_one")
    rows = [base]
    for m in ["common", "conditional"]:
        rows.append(adjust(base, a.simulated, a[m]).assign(model=m))
    preds = pd.concat(rows, ignore_index=True)
    d = get(key(preds), key(o)[KEY + ["end_n", "q_ratio"]])
    counts = o.merge(u, on=["case", "window"], validate="one_to_one")
    counts["same"] = counts.base_n.eq(counts.end_n)
    counts = (
        counts.groupby(["window", "group"])
        .agg(
            n=("case", "size"),
            identical=("same", "sum"),
            observed=("same", "mean"),
            market=("simulated", "mean"),
            common=("common", "mean"),
            conditional=("conditional", "mean"),
        )
        .reset_index()
    )
    s = metrics(d)
    write(
        dict(
            hold_predictions=preds,
            hold_scores=score_table(s),
            hold_intervals=bootstrap(d, s),
            hold_rates=counts,
        ),
        folder,
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--raw", type=Path)
    args = ap.parse_args()
    if args.raw:
        primary(args.raw, args.folder)
    score(args.folder)
