"""Matched tests of forecast calibration, headcount paths and realized output."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from paths import HERE, KEY, write, panel, replay
from evaluate import get
from assess import metrics
from uncertainty import bootstrap

LABELS = replay.CLASSES
CATEGORIES = ["down", "same", "up"]
PAIRS = [a + "_" + b for a in CATEGORIES for b in CATEGORIES]


def read(folder, name):
    return pd.read_csv(folder / (name + ".csv"), dtype={"case": str})


def annual(df):
    a = df[df.t.le(2008) & df["sample"].isin(["first", "repeat"])]
    return a.rename(columns={"sample": "group", "t": "event"}).assign(window="annual")


def observed(folder, raw):
    end = read(HERE.parent / "timing/results", "observed")
    link = read(HERE.parent / "timing/results", "timeline").rename(
        columns={"n06": "interim"}
    )
    end = end.merge(link[KEY + ["interim"]], on=KEY, how="left", validate="one_to_one")
    avg = annual(read(HERE.parent / "competition/results", "observed"))
    panel_data = panel.load_panel(raw)
    m = panel_data[["case", "year", "labor1"]].rename(
        columns={"year": "event", "labor1": "interim"}
    )
    avg = avg.merge(m, on=["case", "event"], validate="one_to_one", how="left")
    avg["interim"] = avg.interim.where(avg.interim > 0)
    fields = KEY + ["base_n", "end_n", "q_ratio", "interim"]
    write(
        {"observed": pd.concat([end[fields], avg[fields]], ignore_index=True)}, folder
    )


def references(p):
    time = HERE.parent / "timing/results"
    early = read(time, "predictions")
    avg = annual(read(HERE.parent / "competition/results", "predictions"))
    keep = KEY + ["base_n", "model"] + LABELS
    archive = pd.concat([early[keep], avg[keep]])
    prior = archive[archive.model.eq("market")]
    f = p[p.model.eq("instant")].merge(
        prior, on=KEY + ["base_n"], validate="one_to_one", suffixes=["", "_old"]
    )
    assert len(f) == len(prior) == p.model.eq("instant").sum()
    for k in LABELS:
        np.testing.assert_allclose(f[k], f[k + "_old"], rtol=0, atol=1e-9)
    refs = archive[archive.model.isin(["history", "direct", "lp_only"])].copy()
    # The previous reweighting experiment exists only for the closing sample.
    hold = read(time, "hold_predictions")
    return refs, hold[hold.model.eq("conditional")][keep]


def prepare(p, o):
    x = p.assign(sample=p.window + "_" + p.group, t=p.event)
    y = o.assign(sample=o.window + "_" + o.group, t=o.event)
    d = get(x, y[["case", "sample", "t", "base_n", "end_n", "q_ratio", "interim"]])
    d["actual_same"] = d.base_n.eq(d.end_n)
    d["growing_cut"] = d.output.gt(1 + 1e-12) & d.obs_cut.eq(1)
    d["flag"] = d.predicted.eq(0)
    return d


def overall(d):
    out = []
    for (window, model), g in d.groupby(["window", "model"]):
        cuts = g.obs_cut.eq(1)
        r = dict(
            window=window,
            model=model,
            n=len(g),
            correct=g.correct.sum(),
            accuracy=g.correct.mean(),
            brier=g.loss_total.mean(),
            pred_cut=g.cut.mean(),
            actual_cut=cuts.mean(),
            actual_expand=g.obs_expand.mean(),
            pred_expand=g.expand.mean(),
            found=(cuts & g.flag).sum(),
            false_alarm=(~cuts & g.flag).sum(),
            missed=(cuts & ~g.flag).sum(),
            actual_same=g.actual_same.mean(),
            growing_cut=g.growing_cut.sum(),
            found_growing_cut=(g.growing_cut & g.flag).sum(),
        )
        for k in [
            "same",
            "mae_output",
            "mae_jobs",
            "release_risk",
            "hours",
            "unfilled",
            "not_replaced",
        ]:
            r[k] = g[k].mean()
        out.append(r)
    return pd.DataFrame(out)


def mistakes(d):
    """Count predicted labels conditional on observed class, including zero cells."""
    x = d.assign(
        outcome=np.array(LABELS)[d.actual],
        forecast=np.array(LABELS)[d.predicted],
    )
    return (
        x.groupby(["window", "model", "outcome", "forecast"])
        .size()
        .unstack(fill_value=0)[LABELS]
        .add_prefix("predicted_")
        .reset_index()
    )


def growing(d):
    """Post-score diagnostic. Only compare realized growers that changed headcount."""
    x = d[
        (d.growing_cut | d.obs_expand.eq(1))
        & d.model.isin(["dynamic", "instant", "history", "direct", "lp_only"])
    ].copy()
    assert x.output.gt(1 + 1e-12).all() and x.base_n.ne(x.end_n).all()
    x["sample"] = x.window
    # Resample the same firms within each import year. Report only cut risk ranking.
    x = x.sort_values(["window", "model", "t", "case"])
    results = metrics(x)
    diffs = paired(x)
    diffs = diffs[diffs.metric.eq("auc_cut")].rename(columns={"reference": "method"})
    level = results.loc[
        results.year.eq("all"), ["sample", "method", "n", "auc_cut"]
    ].copy()
    return level.merge(
        diffs.drop(columns="metric"),
        on=["sample", "method"],
        how="left",
        validate="one_to_one",
    ).rename(
        columns={"sample": "window", "method": "model", "delta": "dynamic_minus_model"}
    )


def trajectories(d):
    z = d[d.interim.gt(0) & d.turn.notna()].copy()
    a = np.sign(z.interim - z.base_n).to_numpy().astype(int)
    b = np.sign(z.end_n - z.interim).to_numpy().astype(int)
    ix = (a + 1) * 3 + (b + 1)
    e = z[PAIRS].to_numpy()
    np.testing.assert_allclose(e.sum(1), 1)
    z["reversed"] = a * b < 0
    z["turn_error"] = (z.turn - z.reversed.astype(float)) ** 2
    z["actual_down_twice"] = (a < 0) & (b < 0)
    z["path_loss"] = ((e - np.eye(9)[ix]) ** 2).sum(1)
    z["path_correct"] = ix == e.argmax(1)
    return (
        z.groupby(["window", "model"])
        .agg(
            n=("case", "size"),
            observed_turn=("reversed", "mean"),
            predicted_turn=("turn", "mean"),
            turn_error=("turn_error", "mean"),
            actual_down_twice=("actual_down_twice", "mean"),
            down_twice=("both_down", "mean"),
            path_correct=("path_correct", "sum"),
            path_loss=("path_loss", "mean"),
        )
        .reset_index()
    )


def paired(d):
    f = d.copy()
    f["model"] = f.model.replace({"dynamic": "market"})
    return bootstrap(f, metrics(f))


def score(folder):
    p = read(folder, "predictions")
    o = read(folder, "observed")
    ref, hold = references(p)
    allrows = pd.concat([p, ref], ignore_index=True)
    # Use the same set of reference models on every observation in each bootstrap.
    main = prepare(allrows, o)
    hc = pd.concat(
        [p[p.model.eq("dynamic") & p.window.ne("annual")], hold], ignore_index=True
    )
    check = prepare(hc, o[o.window.ne("annual")])
    table = pd.concat([main, check[check.model.eq("conditional")]], ignore_index=True)
    base = table[table.model.eq("dynamic")].copy()
    base["actual"] = np.array(LABELS)[base.actual]
    base["decision"] = np.array(LABELS)[base.predicted]
    detail = base[
        KEY
        + [
            "base",
            "end",
            "industry",
            "base_n",
            "interim",
            "end_n",
            "q_ratio",
            "actual",
            "decision",
        ]
        + LABELS
        + ["median_jobs", "median_output", "same", "turn", "release_risk", "unfilled"]
    ].copy()
    for m in ("instant", "direct", "history"):
        f = table[table.model.eq(m)].copy()
        f[m + "_decision"] = np.array(LABELS)[f.predicted]
        detail = detail.merge(
            f[KEY + [m + "_decision", "cut"]].rename(columns={"cut": m + "_cut"}),
            on=KEY,
            validate="one_to_one",
        )
    contrasts = pd.concat([paired(main), paired(check)])
    totals = overall(table)
    write(
        dict(
            summary=totals,
            confusion=mistakes(table),
            growing=growing(table),
            scores=metrics(table),
            intervals=contrasts,
            paths=trajectories(main),
            firms=detail,
        ),
        folder,
    )
    print(
        totals[
            totals.model.isin(
                ["dynamic", "instant", "history", "direct", "conditional"]
            )
        ][
            [
                "window",
                "model",
                "n",
                "correct",
                "brier",
                "found",
                "missed",
                "false_alarm",
                "same",
                "actual_same",
                "mae_output",
            ]
        ]
        .round(4)
        .to_string(index=False)
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--raw", type=Path)
    args = ap.parse_args()
    if args.raw:
        observed(args.folder, args.raw)
    score(args.folder)
