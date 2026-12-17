"""All extra fields refer to periods before the import event."""

import hashlib
from pathlib import Path
import sys

import numpy as np
import pandas as pd

from sources import REGION

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "competition"))
import panel  # noqa: E402

EXTRA = ["本年应付工资总额", "industry_4", "provincecode"]
GROUPS = {
    "operations": [
        "sales_trend",
        "stock_draw",
        "turnover",
        "vs_peak",
        "export_change",
        "peer_growth",
    ],
    "labor": ["end_gap", "pay", "pay_change"],
    "foreign": ["foreign_exposure"],
}
COLS = sum(GROUPS.values(), [])


def load(raw):
    panel.old.source(raw)
    d = pd.read_stata(raw, columns=panel.FIELDS + EXTRA, convert_categoricals=False)
    d = d[d.year <= 2010].copy()
    p = panel.normalize(d)
    d["case"] = d.firmid.map(
        lambda i: hashlib.sha256(("robot01/" + i).encode()).hexdigest()[:12]
    )
    return p.merge(
        d[["case", "year"] + EXTRA], on=["case", "year"], validate="one_to_one"
    )


def prior_features(p, t, trade):
    y = t - 1
    b = p[p.year == y].set_index("case")
    z = pd.DataFrame(index=b.index)
    sec = b.industry_2

    def positive(a):
        return a.where(a > 0)

    def relative(a):
        return panel.relative(a, sec)

    def pay(d):
        return np.log(positive(d.本年应付工资总额) / positive(d.n))

    def ratio(d):
        return np.log(positive(d.q) / positive(d.fixed))

    z["turnover"] = relative(ratio(b))
    z["pay"] = relative(pay(b))
    z["end_gap"] = np.log(positive(b.labor2) / positive(b.labor1))
    z["export_weight"] = (b.exportdelivery / positive(b.q)).clip(0, 1)
    z["foreign_growth"] = sec.map(
        trade[trade.year == t - 2].set_index("industry").growth
    )
    z["foreign_exposure"] = z.foreign_growth * z.export_weight
    z["region"] = b.provincecode.map({i: k for k, v in REGION.items() for i in v})
    values = []
    for lag in (1, 2):
        a = p[p.year == y - lag].set_index("case").reindex(b.index)
        price = (
            panel.changes(sec, y - lag, y)
            if y - lag >= 2000
            else pd.Series(np.nan, index=b.index)
        )
        sales = np.log(positive(b.salesoutput) / positive(a.salesoutput) / price) / lag
        # Estimate narrow peer growth excluding the current enterprise.
        valid = b.industry_4.where(b.industry_4.str.len() == 4)
        wins = sales.clip(-1, 1)
        g = wins.groupby(valid)
        n = g.transform("count") - wins.notna().astype(int)
        peer = ((g.transform("sum") - wins.fillna(0)) / n.where(n >= 10)).where(
            valid.notna()
        )
        values.append(
            dict(
                sales_trend=sales,
                stock_draw=(a.finished / positive(a.q) - b.finished / positive(b.q))
                / lag,
                export_change=(b.exportdelivery / price - a.exportdelivery)
                / positive(a.q)
                / lag,
                pay_change=(pay(b) - pay(a)) / lag,
                peer_growth=peer,
                turn=ratio(a),
            )
        )
    for k in (
        "sales_trend",
        "stock_draw",
        "export_change",
        "pay_change",
        "peer_growth",
    ):
        z[k] = values[0][k].fillna(values[1][k])
    peak = pd.concat([v["turn"] for v in values], axis=1).max(axis=1)
    z["vs_peak"] = (ratio(b) - peak).clip(-2, 2)
    return z.reset_index()


def frame(p, t, trade):
    x = panel.snapshot(p, t)
    if x.empty:
        return x
    add = prior_features(p[p.year < t], t, trade[trade.year <= t - 2])
    return x.merge(add, on="case", validate="one_to_one")


def survey_matches(inputs, folder):
    # Link only after forecasting. This vintage is available in November 2007.
    z = inputs[inputs.t == 2008].copy()
    return z.merge(
        pd.read_csv(folder / "industry.csv"),
        how="left",
        on="industry",
        validate="many_to_one",
    ).merge(
        pd.read_csv(folder / "regions.csv"),
        how="left",
        on="region",
        validate="many_to_one",
    )
