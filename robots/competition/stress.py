"""Post-score diagnostics. Reuse unchanged one-year forecasts on earlier vintages."""

import argparse
from pathlib import Path
import tempfile

import pandas as pd

import panel
import simulate


def consistency(p):
    base = p[(p.n > 0) & (p.q > 0)].copy()
    base["sell"] = base.salesoutput / base.q
    stats = []
    for t in range(2006, 2011):
        before = base[base.year == t - 1].set_index("case")
        after = base[base.year == t].set_index("case")
        ix = before.index.intersection(after.index)
        x = before.loc[ix]
        y = after.loc[ix]
        diff = (y.startyear - x.startyear).dropna()
        stats.append(
            dict(
                year=t,
                n=len(ix),
                start_valid=len(diff),
                equal=(diff == 0).sum(),
                plus_four=(diff == 4).sum(),
                n_rho=x.n.corr(y.n, method="spearman"),
                output_rho=x.q.corr(y.q, method="spearman"),
                lower_decile_jobs=(y.n / x.n).quantile(0.1),
                median_jobs=(y.n / x.n).median(),
                upper_decile_jobs=(y.n / x.n).quantile(0.9),
                pre_sales=x.sell.median(),
                post_sales=y.sell.median(),
            )
        )
    return pd.DataFrame(stats)


def run(p, folder):
    frames = {t: panel.snapshot(p, t) for t in range(2001, 2010)}
    # Only rerun the short horizon on earlier first importers. Their identity
    # overlaps primary firms, so these scores must remain separate.
    old = panel.COHORTS["short"]
    try:
        panel.COHORTS["short"] = (range(2006, 2010), 1)
        with tempfile.TemporaryDirectory() as work:
            outputs, _ = simulate.generate(p, frames, ["short"], Path(work))
        obs = panel.labels(p, frames, "short")
    finally:
        panel.COHORTS["short"] = old
    simulate.write(
        {
            "annual_predictions": outputs["predictions"].assign(sample="annual"),
            "annual_observed": obs.assign(sample="annual"),
            "continuity": consistency(p),
        },
        folder,
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("raw", type=Path)
    ap.add_argument("directory", type=Path)
    args = ap.parse_args()
    run(panel.load_panel(args.raw), args.directory)
