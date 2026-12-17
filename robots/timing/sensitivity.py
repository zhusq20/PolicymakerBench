"""Post hoc checks on small headcount moves and aggregated scores."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
from evaluate_timing import read, write


def robustness(d):
    rows = []
    for group, g in [("both", d), *d.groupby("group")]:
        for gap in [0, 0.05, 0.10]:

            def direction(n, b):
                change = (n - b) / b
                return np.select([change > gap, change < -gap], [1, -1], default=0)

            a = direction(g.n06, g.base_n)
            b = direction(g.end_n, g.n06)
            net = direction(g.end_n, g.base_n)
            both = (a < 0) & (b < 0)
            up = g.q_ratio.gt(1 + 1e-12) & (net < 0)
            rows.append(
                dict(
                    group=group,
                    threshold=gap,
                    n=len(g),
                    reversed=(a * b < 0).sum(),
                    down_then_up=((a < 0) & (b > 0)).sum(),
                    up_then_down=((a > 0) & (b < 0)).sum(),
                    down_both=both.sum(),
                    growing_cut=up.sum(),
                    growing_down_both=(up & both).sum(),
                )
            )
    return pd.DataFrame(rows)


def pooled(folder):
    frames = []
    for name in ("scores", "hold_scores", "prior_comparison"):
        d = read(folder, name)
        if name != "scores":
            d = d[d.method.ne("market")]
        d["window"] = d["sample"].str.rsplit("_", n=1).str[0]
        frames.append(d)
    both = pd.concat(frames)
    out = []
    for (w, m), f in both.groupby(["window", "method"]):
        assert len(f) == 2
        r = dict(window=w, method=m, n=f.n.sum(), correct=f.correct.sum())
        for col in (
            "accuracy",
            "brier",
            "pred_cut",
            "actual_cut",
            "pred_expand",
            "actual_expand",
        ):
            r[col] = np.average(f[col], weights=f.n)
        out.append(r)
    return pd.DataFrame(out)


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    write(
        dict(sensitivity=robustness(read(folder, "paths")), pooled=pooled(folder)),
        folder,
    )
