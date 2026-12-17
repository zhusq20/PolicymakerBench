"""Post-score check of staff changes that had already begun at baseline."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from features import panel
from score import auc
from simulate import write
from evaluate import get, paired, firm_table


def previous_and_future(p, targets):
    x = targets[targets.t.between(2006, 2008)].copy()
    a = p[["case", "year", "labor2"]].copy()
    pre = a.assign(t=a.year + 1).rename(columns={"labor2": "before"})
    post = a.assign(t=a.year - 1).rename(columns={"labor2": "after"})
    cols = ["case", "t"]
    return (
        x[cols + ["sample"]]
        .merge(pre[cols + ["before"]], on=cols, validate="one_to_one")
        .merge(post[cols + ["after"]], on=cols, how="left", validate="one_to_one")
    )


def changes(data, dates):
    merged = data[data.model == "market"].merge(
        dates, on=["sample", "case", "t"], validate="one_to_one"
    )
    z = merged[merged.before.gt(0)].copy()
    z["cut"] = -np.log(z.before / z.base_n)
    stats = []
    for sample, d in z.groupby("sample"):
        for name, f in [
            ("available", d),
            ("two_closings", d[d.t.eq(2006) & d.after.gt(0)]),
        ]:
            for start, end in [
                ("base_n", "end_n"),
                ("before", "end_n"),
                ("before", "after"),
            ]:
                if end == "after" and name != "two_closings":
                    continue
                a = f.assign(obs_cut=(f[end] < f[start]).astype(int))
                annual = f.end_n < f.base_n
                down = f.before < f.base_n
                stats.append(
                    dict(
                        sample=sample,
                        subset=name,
                        start=start,
                        end=end,
                        n=len(a),
                        cut_n=a.obs_cut.sum(),
                        gap_auc=auc(a, "cut"),
                        gap_negative=down.sum(),
                        cut_given_negative=a[down].obs_cut.mean(),
                        cut_otherwise=a[~down].obs_cut.mean(),
                        annual_cut_no_further_drop=(
                            annual & (f[end] >= f.before)
                        ).sum(),
                        rise_annual_cut=((f.output > 1 + 1e-12) & annual).sum(),
                        rise_cut_no_further_drop=(
                            (f.output > 1 + 1e-12) & annual & (f[end] >= f.before)
                        ).sum(),
                    )
                )
    return pd.DataFrame(stats)


def forward_risk(table, dates):
    """Use unmodified risk rankings. Evaluate the new endpoint only after scoring."""
    z = table.merge(dates, on=["sample", "case", "t"], validate="one_to_one")
    stats = []
    for sample, d in z.groupby("sample"):
        for outcome, group in [
            ("annual", d),
            ("from_closing", d),
            ("closing_to_closing", d[d.t.eq(2006) & d.after.gt(0)]),
        ]:
            start = "base_n" if outcome == "annual" else "before"
            stop = "after" if outcome == "closing_to_closing" else "end_n"
            for label, selected in [
                ("all", group),
                (
                    "up",
                    group[(group.q_ratio > 1 + 1e-12) & group[start].ne(group[stop])],
                ),
                (
                    "up_annual_cut",
                    group[(group.q_ratio > 1 + 1e-12) & group.actual.eq("cut")],
                ),
            ]:
                actual = selected[stop] < selected[start]
                for m in ["v2", "v3", "end_only"]:
                    calls = selected[m + "_predicted"].eq("cut")
                    a = selected.assign(
                        obs_cut=actual.astype(int), cut=selected[m + "_cut"]
                    )
                    stats.append(
                        dict(
                            sample=sample,
                            outcome=outcome,
                            subset=label,
                            model=m,
                            n=len(a),
                            cut_n=actual.sum(),
                            found=(calls & actual).sum(),
                            false_alarm=(calls & ~actual).sum(),
                            missed=(~calls & actual).sum(),
                            auc_cut=auc(a, "cut"),
                        )
                    )
    return pd.DataFrame(stats)


def read(folder, k):
    return pd.read_csv(folder / (k + ".csv"), dtype={"case": str})


def extract(raw, folder):
    p = panel.load_panel(raw)
    dates = previous_and_future(p, read(folder, "inputs"))
    write({"closings": dates}, folder)


def run(folder):
    d = get(read(folder, "predictions"), read(folder, "observed"))
    dates = read(folder, "closings")
    subset = d[
        d.model.isin(["market", "end_only"]) & d["sample"].isin(["first", "repeat"])
    ].copy()
    subset["model"] = subset.model.replace({"end_only": "all"})
    end = paired(subset)
    growth = paired(subset[(subset.output > 1 + 1e-12) & (subset.obs_other == 0)])
    growth = growth[growth.metric.isin(["auc_cut", "accuracy"])]
    deltas = pd.concat([end.assign(subset="full"), growth.assign(subset="output_up")])
    detail = firm_table(d)
    base = d[d.model == "end_only"].copy()
    base["end_only_predicted"] = np.array(["cut", "expand", "other"])[base.predicted]
    base = base.rename(columns={"cut": "end_only_cut", "expand": "end_only_expand"})
    key = ["sample", "case", "t"]
    table = detail.merge(
        base[key + ["end_only_cut", "end_only_expand", "end_only_predicted"]],
        on=key,
        validate="one_to_one",
    )
    table = table.merge(
        dates[key + ["before"]].rename(columns={"before": "prior_year_end"}),
        on=key,
        how="left",
        validate="one_to_one",
    )
    write(
        dict(
            closing_check=changes(d, dates),
            closing_intervals=deltas,
            firms=table,
            forward=forward_risk(table, dates),
        ),
        folder,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--raw", type=Path)
    args = parser.parse_args()
    if args.raw:
        extract(args.raw, args.folder)
    run(args.folder)
