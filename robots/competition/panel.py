"""Manufacturing snapshots, with operating inputs and future observations kept apart."""

import hashlib
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import prepare as old  # noqa: E402

EXTRA = {
    "固定资产合计": "fixed",
    "其中产成品": "finished",
    "存货": "inventory",
    "营业利润": "profit",
    "lev": "leverage",
}
FIELDS = [c for c in old.COLUMNS if c not in ("srobot8", "robot1")] + list(EXTRA)
KEY = ["case", "t"]
COHORTS = {
    "first": (range(2006, 2010), 2),
    "repeat": (range(2006, 2010), 2),
    "short": ([2010], 1),
}


def load_panel(file):
    old.source(file)
    data = pd.read_stata(file, columns=FIELDS, convert_categoricals=False)
    return normalize(data)


def normalize(data):
    panel = data.loc[data.year <= 2010, FIELDS].rename(columns=EXTRA).copy()
    assert not panel.duplicated(["firmid", "year"]).any()
    assert panel.srobot.gt(0).equals(panel.srobotvalue.gt(0))
    keys = panel.firmid.unique()
    codes = {
        i: hashlib.sha256(("robot01/" + i).encode()).hexdigest()[:12] for i in keys
    }
    assert len(set(codes.values())) == len(codes)
    panel["case"] = panel.pop("firmid").map(codes)
    panel["n"] = panel.labor1.where(panel.year.ne(2003), panel.labor2)
    panel["q"] = panel.output
    return panel.sort_values(["year", "case"]).reset_index(drop=True)


def positive(rows):
    return rows.n.gt(0) & rows.q.gt(0) & rows.industry_2.isin(old.MFG)


def relative(values, industry):
    return values - values.groupby(industry).transform("median")


def changes(k, year, end):
    lookup = {s: old.inflation(s, year, end) for s in old.MFG}
    return k.map(lookup)


def snapshot(panel, t):
    """Only data through t-1 and the event flag, units, value and eligibility at t."""
    year = t - 1
    pre = panel.loc[panel.year <= year]
    b = pre.loc[pre.year.eq(year) & positive(pre)].set_index("case")
    event = (
        panel.loc[panel.year.eq(t), ["case", "srobot", "srobotvalue", "industry_2"]]
        .set_index("case")
        .reindex(b.index)
    )
    prior = pre.loc[pre.srobot.gt(0)].groupby("case").year
    first = prior.min().reindex(b.index)
    latest = prior.max().reindex(b.index)
    industry = b.industry_2.astype(int)
    z = pd.DataFrame(index=b.index)
    z["t"] = t
    z["industry"] = industry
    z["q"] = b.q
    z["base_n"] = b.n
    z["age"] = (year - b.startyear).where((year - b.startyear).between(0, 149))
    z["rel_productivity"] = relative(np.log(b.q / b.n), industry)
    z["export_share"] = b.exportdelivery / b.q
    z["sold_share"] = b.salesoutput / b.q
    z["prior"] = first.notna()
    z["units"] = event.srobot.fillna(0)
    z["value"] = event.srobotvalue.fillna(0)
    z["imported"] = z.units.gt(0) & event.industry_2.isin(old.MFG)
    z["first"] = z.imported & ~z.prior
    z["repeat"] = z.imported & first.lt(2006) & latest.lt(2006)
    z["nonimport"] = ~z.prior & z.units.eq(0)
    z["log_n"] = np.log(b.n)
    z["capital"] = relative(np.log(b.fixed.where(b.fixed > 0) / b.n), industry)
    z["margin"] = (b.profit / b.q).clip(-0.2, 0.3)
    z["inventory"] = (b.inventory / b.q).clip(0, 1.5)
    z["finished"] = (b.finished / b.q).clip(0, 0.6)
    z["debt"] = b.leverage.clip(0, 1.5)
    z["sales_gap"] = (z.sold_share - 1).clip(-0.3, 0.3)
    z["export"] = z.export_share.clip(0, 1)
    z["log_age"] = np.log1p(z.age)
    for lag in (1, 2):
        if year - lag < 2000:
            continue
        past = pre.loc[pre.year.eq(year - lag)].set_index("case").reindex(z.index)
        inflation = changes(industry, year - lag, year)
        growth = (
            np.log(b.q / past.q.where((past.q > 0) & (past.n > 0)) / inflation) / lag
        )
        hiring = np.log(b.n / past.n.where(past.n > 0)) / lag
        invest = (
            np.log(b.fixed.where(b.fixed > 0) / past.fixed.where(past.fixed > 0)) / lag
        )
        if lag == 1:
            z["output_trend"] = growth
            z["jobs_trend"] = hiring
        for name, x in [
            ("momentum", growth),
            ("hiring", hiring),
            ("investment", invest),
        ]:
            if name not in z:
                z[name] = x
            else:
                z[name] = z[name].fillna(x)
    for name in ("momentum", "hiring", "investment", "output_trend", "jobs_trend"):
        if name not in z:
            z[name] = np.nan
    return z.reset_index()


def observed(x, panel, horizon):
    """Labels only, from the exact endpoint and a base-industry price index."""
    t = x.t.unique().item()
    end = t - 1 + horizon
    obs = panel.loc[
        panel.year.eq(end) & (panel.n > 0) & (panel.q > 0), ["case", "n", "q"]
    ].rename(columns={"n": "end_n", "q": "q1"})
    f = x.merge(obs, on="case", validate="one_to_one")
    f["end"] = end
    f["q_ratio"] = f.pop("q1") / f.q / changes(f.industry, t - 1, end)
    f["gq"] = np.log(f.q_ratio)
    f["ga"] = f.gq - np.log(f.end_n / f.base_n)
    return f


def cohort(x, name):
    return x.loc[x["first" if name == "short" else name]].reset_index(drop=True)


def labels(panel, snapshots, name):
    years, h = COHORTS[name]
    items = []
    for t in years:
        sel = cohort(snapshots[t], name)
        g = observed(sel, panel, h)
        items.append(g[["case", "t", "base_n", "end_n", "q_ratio"]].assign(sample=name))
    return pd.concat(items, ignore_index=True)
