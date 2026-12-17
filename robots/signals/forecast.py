"""Rolling updates to the second experiment, conditional on the import event."""

import argparse
import os
from pathlib import Path
import subprocess
import tempfile

import numpy as np
import pandas as pd

from features import HERE, COLS, GROUPS, frame, load, panel
import market
import replay
from simulate import record, write

SAMPLES = dict(panel.COHORTS, early=([2004], 2))


def updates(hist, x, fit):
    ctrl = hist.loc[hist.nonimport, COLS]
    assert len(ctrl) == len(fit.errors)
    # Missing entries carry zero information in the standardized design.
    med = ctrl.median()
    sd = ctrl.std().clip(lower=0.01)

    def design(f):
        return ((f[COLS] - med) / sd).clip(-3, 3).fillna(0)

    u, v = design(ctrl), design(x)
    variants = {
        "all": COLS,
        **{
            "without_" + k: [j for j in COLS if j not in group]
            for k, group in GROUPS.items()
        },
        "without_end": [j for j in COLS if j != "end_gap"],
        "end_only": ["end_gap"],
    }
    results = {"market": np.zeros_like(fit.firm)}
    audit = []
    for name, cols in variants.items():
        a = u[cols].to_numpy()
        beta = np.linalg.solve(
            a.T @ a + 0.15 * len(a) * np.eye(len(cols)), a.T @ fit.errors
        )
        results[name] = (v[cols].to_numpy() @ beta).clip(-0.25, 0.25)
        if name == "all":
            audit = pd.DataFrame(
                dict(
                    signal=cols,
                    train_n=ctrl.count(),
                    center=med,
                    scale=sd,
                    output=beta[:, 0],
                    productivity=beta[:, 1],
                    jobs=beta[:, 0] - beta[:, 1],
                )
            ).reset_index(drop=True)
    return results, audit


def scenarios(x, fit, mask, corrections):
    """Replay common paired shocks once. Normalize separately for each proposed allocation."""
    n = market.DRAW_COUNT
    ix = np.flatnonzero(mask)
    industry = x.industry.to_numpy()
    base = x.q.to_numpy()
    scale = np.bincount(industry, weights=base * np.exp(fit.growth[:, 0]))
    mass = scale[industry]
    active = x.imported.to_numpy()[:, None] * fit.adjustment
    score = base * np.exp(fit.firm[:, 0])
    adjust = np.exp(active[:, 0])
    prod = fit.growth[ix, 1] + fit.firm[ix, 1] + active[ix, 1]
    shocks = market.balanced_shocks(fit.errors, n)
    rng = np.random.default_rng(20261217 + int(x.t.iloc[0]))
    ranks = rng.permuted(
        np.broadcast_to(np.arange(n, dtype=np.int16), (len(x), n)), axis=1
    ).T.copy()
    shape = (len(ix), n)
    out = {k: (np.empty(shape), np.empty(shape)) for k in [*corrections, "independent"]}
    ratios = {k: np.exp(v[:, 0]) for k, v in corrections.items()}
    denominator = x.base_n.to_numpy()[ix]
    err = 0.0
    used = np.unique(industry)
    for j in range(n):
        shock = shocks[ranks[j]]
        raw = score * np.exp(shock[:, 0])
        prod_j = prod + shock[ix, 1]
        for k, (q, a) in out.items():
            if k == "independent":
                q[:, j] = (
                    market.allocate(raw, mass, industry)[ix] * adjust[ix] / base[ix]
                )
                a[:, j] = np.exp(prod_j) / denominator
                continue
            allocation = market.allocate(raw * adjust * ratios[k], mass, industry)
            gap = np.bincount(industry, weights=allocation)[used] / scale[used] - 1
            err = max(err, np.max(np.abs(gap)))
            q[:, j] = allocation[ix] / base[ix]
            a[:, j] = np.exp(prod_j + corrections[k][ix, 1]) / denominator
    assert err < 1e-10
    return out, err


def project(work, tasks):
    subprocess.run(
        [
            os.environ.get("JULIA", "julia"),
            "--startup-file=no",
            "-t1",
            str(HERE.parent / "firms.jl"),
            str(work / "inputs"),
            str(work / "outputs"),
        ],
        check=True,
    )
    rows = []
    with (work / "outputs").open("rb") as reader:
        for meta, method, shape in tasks:
            workers, q = (
                np.fromfile(reader, dtype=np.float64, count=np.prod(shape)).reshape(
                    shape
                )
                for _ in range(2)
            )
            assert (workers >= 1).all() and (q > 0).all()
            jobs = workers / meta.base_n.to_numpy()[:, None]
            y = replay.classify(jobs, q, 0)
            probs = np.stack([(y == j).mean(1) for j in range(3)], axis=1)
            rows.append(record(meta, method, probs, (jobs, q, q / jobs)))
        assert reader.read(1) == b""
    return rows


def predict(p, frames, work):
    inputs = []
    tasks = []
    checks = []
    coeff = []
    forecasts = []
    with (work / "inputs").open("wb") as writer:
        for name, (years, h) in SAMPLES.items():
            for t in years:
                x = frames[t]
                mask = x["first" if name in ("early", "short") else name].to_numpy()
                test = x[mask].reset_index(drop=True)
                hist = market.training(frames, p[p.year < t], t, h, test.case)
                fit = market.fit(hist, x)
                update, weights = updates(hist, x, fit)
                draws, gap = scenarios(x, fit, mask, update)
                checks.append(
                    dict(
                        sample=name,
                        t=t,
                        eligible=len(test),
                        last=int(hist.end.max()),
                        controls=fit.controls,
                        trade_year=t - 2,
                        gap=gap,
                    )
                )
                coeff.append(weights.assign(sample=name, t=t))
                meta = test[["case", "t", "base_n", "industry"]].assign(sample=name)
                inputs.append(
                    test[
                        [
                            "case",
                            "t",
                            "industry",
                            "region",
                            "export_weight",
                            "foreign_growth",
                        ]
                        + COLS
                    ].assign(sample=name)
                )
                buyers = hist[hist["first"]]
                actual = replay.classify(
                    buyers.end_n / buyers.base_n, buyers.q_ratio, 0
                )
                forecasts.append(
                    record(
                        meta,
                        "history",
                        np.tile(
                            np.bincount(actual, minlength=3) / len(actual),
                            (len(test), 1),
                        ),
                    )
                )
                for method, (q, a) in draws.items():
                    replay.write_draws(writer, q, a)
                    tasks.append((meta, method, q.shape))
    forecasts.extend(project(work, tasks))
    return dict(
        predictions=pd.concat(forecasts).sort_values(["sample", "t", "case", "model"]),
        inputs=pd.concat(inputs),
        coefficients=pd.concat(coeff),
        training=pd.DataFrame(checks),
    )


def outcomes(p, frames):
    standard = pd.concat([panel.labels(p, frames, name) for name in panel.COHORTS])
    x = panel.cohort(frames[2004], "first")
    cols = ["case", "t", "base_n", "end_n", "q_ratio"]
    end = p[p.year == 2005].copy()
    mean = panel.observed(x, end, 2)[cols].assign(sample="early")
    balance = panel.observed(x, end.assign(n=end.labor2), 2)[cols].assign(
        sample="early"
    )
    return dict(observed=pd.concat([standard, balance]), early_mean=mean)


def main(raw, folder):
    p = load(raw)
    trade = pd.read_csv(HERE / "data/trade.csv")
    frames = {t: frame(p, t, trade) for t in range(2001, 2011)}
    with tempfile.TemporaryDirectory() as tmp:
        write(predict(p, frames, Path(tmp)), folder)
    write(outcomes(p, frames), folder)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("raw", type=Path)
    ap.add_argument("folder", type=Path)
    args = ap.parse_args()
    main(args.raw, args.folder)
