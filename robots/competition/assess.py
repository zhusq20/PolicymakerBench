"""Report paired changes on identical scored firms."""

from pathlib import Path
import argparse
import pandas as pd
import numpy as np
from uncertainty import bootstrap

from simulate import write
from replay import classify, CLASSES
from score import auc

KEY = ["sample", "case", "t", "base_n"]


def get(folder, prefix=""):
    p = pd.read_csv(folder / (prefix + "predictions.csv"), dtype={"case": str})
    o = pd.read_csv(folder / (prefix + "observed.csv"), dtype={"case": str})
    assert not p.duplicated(["sample", "case", "model"]).any()
    assert not o.duplicated(["case"]).any()
    assert (p[CLASSES].min().min() >= 0) and np.allclose(p[CLASSES].sum(1), 1)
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


def metrics(d):
    out = []
    for (sample, method), f in d.groupby(["sample", "model"]):
        for year, g in [("all", f), *f.groupby("t")]:
            row = dict(
                sample=sample,
                method=method,
                year=year,
                n=len(g),
                correct=g.correct.sum(),
                accuracy=g.correct.mean(),
                brier=g.loss_total.mean(),
            )
            for k in ("cut", "expand"):
                row["auc_" + k] = auc(g, k)
                row["brier_" + k] = g["loss_" + k].mean()
                row["pred_" + k] = g[k].mean()
                row["actual_" + k] = g["obs_" + k].mean()
            if g.median_jobs.notna().all():
                for k in ("output", "productivity", "jobs"):
                    row["mae_" + k] = g["mae_" + k].mean()
                    row["rho_" + k] = g["median_" + k].corr(g[k], method="spearman")
                    row["median_" + k] = g["median_" + k].median() - 1
                    row["obs_" + k] = g[k].median() - 1
            out.append(row)
    return pd.DataFrame(out)


def firm_table(data):
    columns = ["industry", "end_n", "q_ratio", "actual"]
    index = KEY + columns
    data = data.copy()
    for key in ("predicted", "actual"):
        data[key] = np.array(CLASSES)[data[key]]
    result = data[index].drop_duplicates()
    for method in ["market", "original", "independent"]:
        keep = (
            ["predicted"]
            + CLASSES
            + ["median_jobs", "median_output", "median_productivity"]
        )
        d = data[data.model == method][index + keep]
        result = result.merge(
            d.rename(columns={k: method + "_" + k for k in keep}),
            on=index,
            validate="one_to_one",
        )
    return result.sort_values(["sample", "t", "case"])


def decisions(data):
    out = []
    for (sample, method), d in data.groupby(["sample", "model"]):
        for subset, sel in [("all", d), ("output_up", d[d.output > 1 + 1e-12])]:
            for i, k in enumerate(CLASSES):
                f = sel[sel.actual.eq(i)]
                row = dict(
                    sample=sample, method=method, subset=subset, actual=k, n=len(f)
                )
                for j, label in enumerate(CLASSES):
                    row["called_" + label] = int(f.predicted.eq(j).sum())
                out.append(row)
    return pd.DataFrame(out)


def shares(folder):
    sectors = pd.read_csv(folder / "sector_check.csv")
    firms = pd.read_csv(folder / "breakdown.csv", dtype={"case": str})
    out = []
    for sample, g in sectors.groupby("sample"):
        d = firms[firms["sample"] == sample]
        y = d.actual_sector * d.actual_relative
        row = dict(
            sample=sample,
            groups=len(g),
            targets=len(d),
            nonimport_windows=g.peers.sum(),
            both_up=((g.actual_peer > 1) & (g.actual_target > 1)).sum(),
            buyers_up_peers_down=((g.actual_peer < 1) & (g.actual_target > 1)).sum(),
            gain_correct=(
                (g.assigned_share > g.q_share) == (g.actual_share > g.q_share)
            ).sum(),
            actual_gain=(g.actual_share > g.q_share).sum(),
            forecast_gain=(g.assigned_share > g.q_share).sum(),
            abs_unchanged_share=(g.q_share - g.actual_share).abs().mean(),
            zero_growth_error=np.log(g.actual_growth).abs().mean(),
        )
        for m in ("neutral", "assigned"):
            row["abs_" + m + "_share"] = (g[m + "_share"] - g.actual_share).abs().mean()
            for k in ("target", "peer", "growth"):
                row["mae_" + m + "_" + k] = (
                    np.log(g[m + "_" + k] / g["actual_" + k]).abs().mean()
                )
        for name, p in [
            ("sector", d.assigned_sector),
            ("full", d.assigned_sector * d.assigned_relative),
            ("neutral", d.neutral_sector * d.neutral_relative),
            ("observed_sector", d.actual_sector * d.assigned_relative),
            ("observed_share", d.assigned_sector * d.actual_relative),
        ]:
            row["mae_" + name] = np.log(p / y).abs().mean()
            row["rho_" + name] = p.corr(y, method="spearman")
        row["rho_share"] = d.assigned_relative.corr(
            d.actual_relative, method="spearman"
        )
        row["rho_sector_actual"] = g.assigned_growth.corr(
            g.actual_growth, method="spearman"
        )
        out.append(row)
    return pd.DataFrame(out)


def risk_audit(data):
    """A fixed inspection budget and a retrospective output-growth subgroup."""
    rows = []
    for (sample, method), d in data.groupby(["sample", "model"]):
        # Break tied probabilities by pre-existing pseudonym. Rank cutoff is
        # defined on the followed sample, so this is a ranking diagnostic.
        groups = [
            g.sort_values(["cut", "case"], ascending=[False, True]).head(
                (len(g) + 3) // 4
            )
            for _, g in d.groupby("t")
        ]
        flagged = pd.concat(groups)
        up = d[(d.output > 1 + 1e-12) & (d.obs_other == 0)]
        rows.append(
            dict(
                sample=sample,
                method=method,
                n=len(d),
                cut=d.obs_cut.sum(),
                flagged=len(flagged),
                found=flagged.obs_cut.sum(),
                precision=flagged.obs_cut.mean(),
                growing_n=len(up),
                growing_cut=up.obs_cut.sum(),
                auc_growing=auc(up, "cut"),
            )
        )
    return pd.DataFrame(rows)


def stress_tests(data, annual):
    no2010 = data[data.t.lt(2009)].copy()
    no2010["sample"] = no2010["sample"] + "_through_2009"
    return metrics(pd.concat([no2010, annual], ignore_index=True))


def main(folder):
    f = get(folder)
    s = metrics(f)
    tests = bootstrap(f, s)
    out = {
        "scores": s,
        "changes": tests,
        "firms": firm_table(f),
        "confusion": decisions(f),
        "order_checks": shares(folder),
        "risk": risk_audit(f),
        "stress": stress_tests(f, get(folder, "annual_")),
    }
    write(out, folder)
    print(
        s[
            s.year.eq("all")
            & s.method.isin(["market", "original", "independent", "history", "lp_only"])
        ][
            [
                "sample",
                "method",
                "n",
                "correct",
                "accuracy",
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
    ap = argparse.ArgumentParser()
    ap.add_argument("directory", type=Path)
    main(ap.parse_args().directory)
