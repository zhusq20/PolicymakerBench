"""Scores on identical firms with paired comparisons and retrospective diagnostics."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from features import COLS, HERE, survey_matches
from replay import CLASSES, classify
from simulate import write
from score import auc
from assess import metrics, decisions, risk_audit
from uncertainty import bootstrap

KEY = ["sample", "case", "t", "base_n"]


def get(p, o):
    assert not p.duplicated(["sample", "case", "model"]).any()
    assert not o.duplicated(["sample", "case"]).any()
    assert np.allclose(p[CLASSES].sum(axis=1), 1) and (p[CLASSES] >= 0).all().all()
    d = p.merge(o, on=KEY, validate="many_to_one")
    assert len(d) == len(o) * p.model.nunique()
    d["jobs"] = d.end_n / d.base_n
    d["output"] = d.q_ratio
    d["productivity"] = d.output / d.jobs
    d["actual"] = classify(d.jobs, d.output, 0.0)
    d["predicted"] = d[CLASSES].to_numpy().argmax(axis=1)
    d["correct"] = (d.predicted == d.actual).astype(int)
    for j, k in enumerate(CLASSES):
        d["obs_" + k] = (d.actual == j).astype("int32")
        d["loss_" + k] = (d["obs_" + k] - d[k]) ** 2
    d["loss_total"] = d[["loss_" + k for k in CLASSES]].sum(axis=1)
    for k in ["jobs", "output", "productivity"]:
        d["mae_" + k] = np.log(d[k] / d["median_" + k]).abs()
    return d


def paired(d):
    # Use the same bootstrap procedure as round two, with 'all' as reference.
    d = d.copy()
    d["model"] = d.model.replace({"market": "v2", "all": "market"})
    out = bootstrap(d, metrics(d))
    out["reference"] = out.reference.replace({"v2": "market"})
    return out


def survey(inputs, d):
    s = survey_matches(inputs, HERE / "data")
    g = s.merge(
        d[d.model == "market"][
            [
                "sample",
                "t",
                "case",
                "jobs",
                "output",
                "obs_cut",
                "obs_expand",
                "cut",
                "expand",
            ]
        ],
        on=["sample", "t", "case"],
        validate="one_to_one",
    )
    rows = []
    for name, z in [("both", g), *g.groupby("sample")]:
        for col, in_group in [
            ("order_balance", "industry"),
            ("utilization", "industry"),
            ("export_balance", "industry"),
            ("jobs_balance", "region"),
        ]:
            a = z.dropna(subset=[col]).copy()
            if in_group == "industry":
                a[in_group] = a[in_group].replace(15, 14)
            if col == "export_balance":
                a = a[a.export_weight.gt(0)].copy()
            agg = a.groupby(in_group).agg(
                value=(col, "first"),
                jobs=("jobs", "median"),
                output=("output", "median"),
            )
            ref_cut, ref_expand = auc(a, "cut"), auc(a, "expand")
            a["cut"] = -a[col]
            a["expand"] = a[col]
            rows.append(
                dict(
                    sample=name,
                    signal=col,
                    firms=len(a),
                    groups=len(agg),
                    market_cut=ref_cut,
                    market_expand=ref_expand,
                    auc_cut=auc(a, "cut"),
                    auc_expand=auc(a, "expand"),
                    rho_output_groups=agg.value.corr(agg.output, method="spearman")
                    if len(agg) > 2
                    else np.nan,
                    rho_jobs_groups=agg.value.corr(agg.jobs, method="spearman")
                    if len(agg) > 2
                    else np.nan,
                )
            )
    return pd.DataFrame(rows), s


def firm_table(d):
    meta = KEY + ["industry", "end_n", "q_ratio", "actual"]
    out = d[meta].drop_duplicates().copy()
    for m in ("market", "all"):
        fields = (
            ["predicted"]
            + CLASSES
            + ["median_jobs", "median_output", "median_productivity"]
        )
        v = d[d.model == m][KEY + fields].copy()
        v["predicted"] = np.array(CLASSES)[v.predicted]
        key = "v2" if m == "market" else "v3"
        out = out.merge(
            v.rename(columns={k: key + "_" + k for k in fields}),
            on=KEY,
            validate="one_to_one",
        )
    out["actual"] = np.array(CLASSES)[out.actual]
    return out


def extra(d, p, mean, inputs):
    early = d[d["sample"] == "early"]
    other = p[p["sample"] != "early"].case
    before = d[d["sample"].isin(("first", "repeat")) & (d.t < 2009)].copy()
    before["sample"] = before["sample"] + "_before_2010"
    x = get(p[p["sample"] == "early"], mean).assign(sample="early_mean")
    parts = [
        before,
        x,
        early[~early.case.isin(other)].assign(sample="early_unseen_cases"),
    ]
    v = d[d["sample"].isin(["first", "repeat"])].merge(
        inputs[["case", "t", "end_gap", "export_weight", "foreign_growth"]],
        on=["case", "t"],
        validate="many_to_one",
    )
    for name, mask in [
        ("with_end", v.end_gap.notna()),
        ("exporters", v.export_weight.gt(0) & v.foreign_growth.notna()),
    ]:
        parts.append(v[mask].assign(sample=v.loc[mask, "sample"] + "_" + name))
    return pd.concat(parts, ignore_index=True)


def main(folder):
    def read(name):
        return pd.read_csv(folder / (name + ".csv"), dtype={"case": str})

    p, o, inputs = map(read, ["predictions", "observed", "inputs"])
    d = get(p, o)
    q = metrics(d)
    check, matched = survey(inputs, d)
    extra_cases = extra(d, p, read("early_mean"), inputs)
    coverage = (
        inputs.groupby(["sample", "t"])
        .agg(
            n=("case", "size"),
            **{k: (k, "count") for k in COLS},
            exporters=("export_weight", lambda s: s.gt(0).sum()),
        )
        .reset_index()
    )
    up = d[
        (d.output > 1 + 1e-12)
        & (d.obs_other == 0)
        & d["sample"].ne("short")
        & d.model.isin(["all", "market"])
    ]
    change_up = paired(up)
    write(
        dict(
            scores=q,
            changes=paired(d),
            confusion=decisions(d),
            risk=risk_audit(d),
            growth_changes=change_up[change_up.metric.isin(["auc_cut", "accuracy"])],
            firms=firm_table(d),
            coverage=coverage,
            stress=metrics(extra_cases),
            survey=check,
            survey_inputs=matched,
        ),
        folder,
    )
    print(
        q[q.year.eq("all")][
            [
                "sample",
                "method",
                "n",
                "correct",
                "brier",
                "auc_cut",
                "auc_expand",
                "rho_output",
                "rho_jobs",
            ]
        ]
        .round(4)
        .to_string(index=False)
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    main(parser.parse_args().folder)
