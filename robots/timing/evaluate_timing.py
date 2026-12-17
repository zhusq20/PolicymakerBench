"""Compare forecasts and audit year-by-year changes after locking predictions."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from timing import HERE, write
from evaluate import KEY, get
from assess import metrics, decisions, risk_audit
from replay import CLASSES
from uncertainty import bootstrap


def read(folder, k):
    return pd.read_csv(folder / (k + ".csv"), dtype={"case": str})


def key(d):
    return d.assign(sample=d.window + "_" + d.group, t=d.event)


def changes(timeline):
    x = timeline.dropna(subset=["n06"]).copy()
    for name, a, b in [
        ("import_year", "base_n", "n06"),
        ("next_year", "n06", "end_n"),
        ("net", "base_n", "end_n"),
    ]:
        x[name] = np.select([x[a] > x[b], x[a] < x[b]], ["down", "up"], default="flat")
    x["turn"] = ((x.import_year == "down") & (x.next_year == "up")) | (
        (x.import_year == "up") & (x.next_year == "down")
    )
    x["growing_cut"] = x.q_ratio.gt(1 + 1e-12) & x.net.eq("down")
    stats = (
        x.groupby(["group", "import_year", "next_year"])
        .agg(
            n=("case", "size"),
            net_down=("net", lambda a: a.eq("down").sum()),
            growing_cut=("growing_cut", "sum"),
        )
        .reset_index()
    )
    rows = []
    for name, g in [("both", x), *x.groupby("group")]:
        for label, z in [("all", g), ("growing_cut", g[g.growing_cut])]:
            down = z.import_year.eq("down")
            up = z.import_year.eq("up")
            next_down = z.next_year.eq("down")
            rows.append(
                dict(
                    group=name,
                    subset=label,
                    n=len(z),
                    reversals=z.turn.sum(),
                    down_first=down.sum(),
                    up_first=up.sum(),
                    flat_first=(~down & ~up).sum(),
                    down_second=next_down.sum(),
                    down_both=(down & next_down).sum(),
                    down_then_up=(down & z.next_year.eq("up")).sum(),
                    up_then_down=(up & next_down).sum(),
                    flat_then_down=((~down & ~up) & next_down).sum(),
                    net_down=z.net.eq("down").sum(),
                    down_first_only=(down & ~next_down).sum(),
                )
            )
    return x, stats, pd.DataFrame(rows)


def same_firms(p, o):
    # Apply both forecast sets to precisely the same year-end outcomes.
    subset = p[p.window.eq("two_year") & p.model.eq("market")]
    old = read(HERE.parent / "competition/results", "predictions")
    old = old[old.t.eq(2006) & old.model.eq("market")]
    match = subset.merge(
        old[["case", "sample"] + CLASSES],
        left_on=["case", "group"],
        right_on=["case", "sample"],
        suffixes=["", "_old"],
        validate="one_to_one",
    )
    both = match[subset.columns].copy()
    old = both.assign(model="annual")
    for k in CLASSES:
        old[k] = match[k + "_old"]
    for k in ("median_jobs", "median_output", "median_productivity"):
        old[k] = np.nan
    obs = o[o.window.eq("two_year") & o.case.isin(match.case)]
    return get(key(pd.concat([both, old])), key(obs)[KEY + ["end_n", "q_ratio"]])


def firms(d):
    keep = [
        "case",
        "window",
        "group",
        "industry",
        "event",
        "base",
        "end",
        "base_n",
        "end_n",
        "q_ratio",
        "actual",
    ]
    g = d[d.model == "market"].copy()
    g["actual"] = np.array(CLASSES)[g.actual]
    g["decision"] = np.array(CLASSES)[g.predicted]
    f = g[
        keep
        + ["decision"]
        + CLASSES
        + ["median_jobs", "median_output", "median_productivity"]
    ]
    for m in ["no_purchase", "direct", "history"]:
        z = d[d.model == m]
        f = f.merge(
            z[["case", "window"] + CLASSES].rename(
                columns={k: m + "_" + k for k in CLASSES}
            ),
            on=["case", "window"],
            validate="one_to_one",
        )
    return f


def score(folder):
    p = read(folder, "predictions")
    o = read(folder, "observed")
    d = get(key(p), key(o)[KEY + ["end_n", "q_ratio"]])
    scores = metrics(d)
    compare = same_firms(p, o)
    same = metrics(compare)
    path, counts, totals = changes(read(folder, "timeline"))
    out = score_table(scores)
    coverage = (
        p[p.model.eq("market")]
        .groupby(["window", "group"])
        .size()
        .rename("eligible")
        .to_frame()
    )
    coverage["scored"] = o.groupby(["window", "group"]).size()
    write(
        dict(
            scores=out,
            changes=bootstrap(d, scores),
            confusion=decisions(d),
            risk=risk_audit(d),
            firms=firms(d),
            paths=path,
            transitions=counts,
            turns=totals,
            coverage=coverage.reset_index(),
            prior_comparison=score_table(same),
            prior_intervals=bootstrap(compare, same),
        ),
        folder,
    )
    print(
        out[out.method.isin(["market", "direct", "history", "no_purchase"])][
            ["sample", "method", "n", "correct", "brier", "auc_cut", "auc_expand"]
        ]
        .round(4)
        .to_string(index=False)
    )


def score_table(s):
    return s[s.year.eq("all")].drop(columns="year")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    score(parser.parse_args().folder)
