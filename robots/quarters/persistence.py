"""Re-anchor headcount from each published report and retain previous simulated pressure."""

import sys
import os
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
from model import HERE, DATA, load, forecast, write, RULES
from score import stats, evaluate


def simulate(dest):
    cached = pd.read_csv(DATA / "all_forecasts.csv")
    base = cached[
        (cached.model == "direct_orders") & (cached.h == 1) & (cached.phase == "test")
    ].sort_values(["firm", "target"])
    rule = pd.read_csv(dest / "direction_selection.csv").rule.iat[0]
    source = {f.firm.iloc[0]: f for f in load()}
    with tempfile.TemporaryDirectory() as tmp:
        req, ans = Path(tmp) / "input", Path(tmp) / "output"
        with req.open("w") as stream:
            print(*RULES[rule], sep=",", file=stream)
            for row in base.itertuples():
                f = source[row.firm]
                demand, capacity = forecast(f[f.quarter <= row.origin], 1, True)
                print(
                    row.firm,
                    row.target,
                    row.initial,
                    row.staff,
                    demand,
                    capacity,
                    sep=",",
                    file=stream,
                )
        subprocess.run(
            [
                os.getenv("JULIA", "julia"),
                "--startup-file=no",
                "-t1",
                str(HERE / "carry.jl"),
                str(req),
                str(ans),
            ],
            check=True,
        )
        write(pd.read_csv(ans), dest / "carry_paths.csv")


def score(dest):
    predicted = pd.read_csv(dest / "direction_forecasts.csv")
    p = predicted[predicted.h == 1]
    c = pd.read_csv(dest / "carry_paths.csv")
    key = ["firm", "target"]
    values = ["staff", "quits", "hires", "releases", "production"]
    both = c[c["mode"] == "reset"].merge(p, on=key, validate="one_to_one")
    assert len(both) == 68
    for k in values:
        np.testing.assert_allclose(both[k + "_x"], both[k + "_y"], rtol=1e-9)
    g = evaluate(
        c.merge(
            p[key + ["origin", "date", "initial", "actual", "sales_base", "sales"]],
            on=key,
            validate="many_to_one",
        )
    )
    rows = []
    for m, d in g.groupby("mode"):
        for firm, z in [("both", d), *d.groupby("firm")]:
            rows.append(
                dict(mode=m, firm=firm, triggered=(z.releases > 0).sum(), **stats(z))
            )
    write(g, dest / "carry_forecasts.csv")
    write(pd.DataFrame(rows), dest / "carry_summary.csv")


if __name__ == "__main__":
    path = Path(sys.argv[1])
    if len(sys.argv) > 2 and sys.argv[2] == "model":
        simulate(path)
    score(path)
