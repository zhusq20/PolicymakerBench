"""Forecast as of each individual quarterly disclosure, using only its prefix."""

import itertools
import os
from pathlib import Path
import subprocess
import tempfile

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
PRIOR = (2, 3, 0.01, 1 / 3, 0.03)
GRID = list(
    itertools.product([(2, 3), (0, 0)], [0.01, 0.005], [1 / 3, 1.0], [0.03, 0.0])
)
RULES = {
    f"rule_{i:02}": (*wait, rate, speed, band)
    for i, (wait, rate, speed, band) in enumerate(GRID)
}
assert RULES["rule_00"] == PRIOR
CHANGES = {
    "Ponsse": ["2009Q4", "2022Q1", "2022Q2", "2023Q3"],
    "Wartsila": ["2015Q2", "2018Q2", "2022Q2", "2024Q3", "2025Q3", "2026Q2"],
}


def load():
    df = pd.read_csv(DATA / "reported.csv", parse_dates=["published"])
    sources = pd.read_csv(DATA / "sources.csv", parse_dates=["published"])
    assert sources.url.is_unique and sources.id.is_unique
    assert (
        len(df.merge(sources, on=["id", "published"], validate="one_to_one"))
        == len(df)
        == len(sources)
    )
    df["period"] = pd.PeriodIndex(df.quarter, freq="Q")
    assert (df.published.dt.to_period("Q") == df.period + 1).all()
    assert df.basis.eq(np.where(df.firm.eq("Ponsse"), "ytd", "quarter")).all()
    frames = []
    for firm, x in df.groupby("firm"):
        x = x.sort_values("period").reset_index(drop=True)
        assert list(x.period) == list(pd.period_range("2006Q1", "2026Q3", freq="Q"))
        assert x.published.is_monotonic_increasing
        for k in ["sales", "intake"]:
            z = x[k + "_meur"]
            x[k] = z.where(
                x.basis.eq("quarter") | x.period.dt.quarter.eq(1), z.diff()
            ).round(2)
        x["backlog"] = x.backlog_meur
        x["staff"] = x.staff_end
        x["break_flag"] = x.quarter.isin(CHANGES[firm])
        assert (x[["intake", "sales", "backlog", "staff"]] > 0).all().all()
        for k in ["intake", "sales", "backlog", "staff"]:
            x[k + "_yoy"] = x[k] / x[k].shift(4) - 1
        frames.append(x)
    return frames


def signals(x, orders):
    """One row per origin. Centering and scaling happen inside each historical fit."""
    cols = [np.eye(4)[x.period.dt.quarter - 1]]
    for k in ["staff", "sales"] + (["backlog", "intake"] if orders else []):
        z = np.log(x[k])
        cols.append(z.diff(4).to_numpy())
        if k != "intake":
            cols.append(z.diff().to_numpy())
    if orders:
        cols.append(
            np.log(x.intake.rolling(2).sum() / x.sales.rolling(2).sum()).to_numpy()
        )
    return np.column_stack(cols)


def forecast(x, h, orders):
    # Only the prefix through the origin is passed. No centered rolling windows.
    a = signals(x, orders)[4:]
    y = np.log(np.column_stack([x.sales, x.sales / x.staff]))[4:]
    train = a[:-h]
    change = y[h:] - y[:-h]
    assert len(train) == len(change) >= 12
    mu = train.mean(axis=0)
    scale = train.std(axis=0)
    scale[scale < 1e-10] = 1
    z = (train - mu) / scale
    coef = np.linalg.solve(
        z.T @ z + 8 * np.eye(z.shape[1]), z.T @ (change - change.mean(axis=0))
    )
    pred = change.mean(axis=0) + (a[-1] - mu) / scale @ coef
    return np.exp(y[-1] + pred)


def targets(x, h):
    n = x.staff.iloc[-1]
    # Last h-quarter changes ending in the same quarter of the year.
    ix = x.period.dt.quarter == (x.period.iloc[-1] + h).quarter
    seasonal = x[["staff", "sales"]].pct_change(h)[ix].median()
    simple = {
        "flat": (n, x.sales.iloc[-1]),
        "seasonal": (
            round(n * (1 + seasonal.staff)),
            x.sales.iloc[-1] * (1 + seasonal.sales),
        ),
    }
    paths = {}
    for orders in [True, False]:
        name = "orders" if orders else "no_orders"
        path = [forecast(x, k, orders) for k in range(1, h + 1)]
        q, a = path[-1]
        simple["direct_" + name] = (max(1, round(q / a)), q)
        paths[name] = path
    return simple, paths


def generate(frames):
    simple_rows, metadata, queue = [], [], []

    def send(base, name, rule, path):
        j = len(queue)
        metadata.append(dict(**base, model=name, run=j))
        queue.append([j, base["initial"], len(path), *rule, *np.ravel(path)])

    for x in frames:
        for h in (1, 2):
            for t in range(len(x) - h):
                end = x.period.iat[t] + h
                if end.year < 2012 or str(end) == "2018Q1":
                    continue
                phase = "dev" if end.year < 2018 else "test"
                # The first test release of one firm may precede the other's final dev release.
                cutoff = (
                    max(f.published[f.quarter.eq("2017Q4")].item() for f in frames)
                    if phase == "test"
                    else x.published.iat[t]
                )
                issued = max(cutoff, x.published.iat[t])
                assert issued.to_period("Q") == x.period.iat[t] + 1
                base = dict(
                    firm=x.firm.iat[t],
                    origin=x.quarter.iat[t],
                    date=issued.date(),
                    target=str(end),
                    h=h,
                    phase=phase,
                    initial=int(x.staff.iat[t]),
                    sales_base=x.sales.iat[t],
                )
                simple, paths = targets(x.iloc[: t + 1], h)
                for model, (n, s) in simple.items():
                    simple_rows.append(dict(**base, model=model, staff=n, production=s))
                for tag, scenario in paths.items():
                    for code, rule in RULES.items():
                        send(base, code + "_" + tag, rule, scenario)
                if x.firm.iat[t] == "Wartsila" and x.quarter.iat[t] == "2022Q1":
                    for shock in (1, 3):
                        for code, rule in RULES.items():
                            path = [
                                (q, a * (1 + shock / 100)) for q, a in paths["orders"]
                            ]
                            send(base, code + f"_extra{shock}", rule, path)
    with tempfile.TemporaryDirectory() as tmp:
        src, output = Path(tmp) / "input", Path(tmp) / "output"
        src.write_text("".join(",".join(map(str, row)) + "\n" for row in queue))
        subprocess.run(
            [
                os.getenv("JULIA", "julia"),
                "--startup-file=no",
                "-t1",
                str(HERE / "simulate.jl"),
                str(src),
                str(output),
            ],
            check=True,
        )
        r = pd.read_csv(output)
        assert list(r.run) == list(range(len(queue)))
        dynamic = (
            pd.DataFrame(metadata)
            .merge(r, on="run", validate="one_to_one")
            .drop(columns="run")
        )
    return pd.concat([pd.DataFrame(simple_rows), dynamic], ignore_index=True)


def write(df, path):
    df.to_csv(path, index=False, float_format="%.12g", lineterminator="\n")


if __name__ == "__main__":
    import sys

    dest = Path(sys.argv[1])
    dest.mkdir(exist_ok=True, parents=True)
    write(generate(load()), dest / "all_forecasts.csv")
