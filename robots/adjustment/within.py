"""Check compatibility of observed and simulated annual averages with December stocks."""

from pathlib import Path
import argparse
import os
import subprocess
import tempfile

import numpy as np
import pandas as pd

from paths import HERE, KEY, DRAWS, market, timing, panel, replay, calibration, write
from check_results import read, LABELS


def shocks(hist, p, base, target):
    first = hist[hist["first"]]
    assert first.end.eq(base).all() and set(first.case).isdisjoint(target.case)
    previous = p[(p.year == base) & (p.labor1 > 0)].set_index("case").labor1
    average = first.case.map(previous)
    d = (1 - first.end_n / average).dropna().clip(-0.25, 0.25)
    assert len(d) > 0
    return d


def generate(p, work):
    c = timing.closing(p)
    items = []
    with (work / "input").open("wb") as writer:
        for name in ("one_year", "follow"):
            base, _, offset = timing.WINDOWS[name]
            x, test, mask, hist = timing.setup(c, name)
            fit = market.fit(hist, x)
            cal = calibration(hist, fit)
            draws, _, _ = market.simulate(x, fit, mask)
            q, a = draws["market"]
            n = np.broadcast_to(test.base_n.to_numpy()[:, None], q.shape)
            d = shocks(hist, p[p.year <= base], base, test)
            tilt = np.random.default_rng(20261217 + offset).choice(
                d.to_numpy(), size=q.shape
            )
            np.array([q.size], dtype=np.int64).tofile(writer)
            np.array([cal["band"]], dtype=np.float64).tofile(writer)
            for value in (n, q, a, tilt):
                np.ascontiguousarray(value, dtype=np.float64).tofile(writer)
            items.append(
                test[["case", "base_n"]].assign(
                    window=name,
                    group=test["first"].map({True: "first", False: "repeat"}),
                    event=base + offset,
                    training_n=len(d),
                    mean_abs_tilt=d.abs().mean(),
                )
            )
    subprocess.run(
        [
            os.environ.get("JULIA", "julia"),
            "--startup-file=no",
            "-t1",
            str(HERE / "halves.jl"),
            str(work / "input"),
            str(work / "output"),
        ],
        check=True,
    )
    tables = []
    with (work / "output").open("rb") as reader:
        for meta in items:
            for profile in ("level", "split"):
                for mode in ("dynamic", "no_releases", "refill"):
                    end, avg, out, cuts = (
                        np.fromfile(
                            reader, dtype=np.float64, count=len(meta) * DRAWS
                        ).reshape(len(meta), DRAWS)
                        for _ in range(4)
                    )
                    base = meta.base_n.to_numpy()[:, None]
                    y = replay.classify(end / base, out, 0)
                    outside = (avg < np.minimum(base, end)) | (
                        avg > np.maximum(base, end)
                    )
                    f = meta.assign(
                        profile=profile,
                        model=mode,
                        median_end=np.median(end, axis=1),
                        median_mean=np.median(avg, axis=1),
                        median_output=np.median(out, axis=1),
                        release_risk=(cuts > 0).mean(1),
                        outside=outside.mean(1),
                    )
                    for j, k in enumerate(LABELS):
                        f[k] = (y == j).mean(1)
                    tables.append(f)
        assert reader.read(1) == b""
    return pd.concat(tables, ignore_index=True)


def run(raw, folder):
    p = panel.load_panel(raw)
    with tempfile.TemporaryDirectory() as work:
        write({"within_predictions": generate(p, Path(work))}, folder)
    cases = read(folder, "observed")
    cases = cases[cases.window.isin(["follow", "one_year"])]
    year = p[p.year == 2007][["case", "labor1"]].rename(
        columns={"labor1": "annual_mean"}
    )
    cases = cases.merge(year, on="case", validate="one_to_one")
    assert cases.annual_mean.gt(0).all()
    lo = np.minimum(cases.base_n, cases.end_n)
    hi = np.maximum(cases.base_n, cases.end_n)
    cases["outside_gap"] = (
        np.maximum(0, np.maximum(lo - cases.annual_mean, cases.annual_mean - hi))
        / cases.base_n
    )
    write({"within_actual": cases}, folder)


def score(folder):
    cases = read(folder, "within_actual")
    f = read(folder, "within_predictions")
    d = f.merge(cases, on=KEY + ["base_n"], validate="many_to_one")
    y = replay.classify(d.end_n / d.base_n, d.q_ratio, 0)
    d["loss"] = ((d[LABELS].to_numpy() - np.eye(3)[y]) ** 2).sum(1)
    d["hit"] = d[LABELS].to_numpy().argmax(1) == y
    d["pred_cut"] = d[LABELS].to_numpy().argmax(1) == 0
    d["false_alarm"] = d.pred_cut & (y != 0)
    d["found"] = d.pred_cut & (y == 0)
    for k, m in [("end", "end_n"), ("mean", "annual_mean"), ("output", "q_ratio")]:
        d["err_" + k] = np.log(d["median_" + k] / d[m]).abs()
    counts = []
    for w, a in [("both", cases), *cases.groupby("window")]:
        counts.append(
            dict(
                window=w,
                n=len(a),
                outside=(a.outside_gap > 0).sum(),
                above=(a.annual_mean > np.maximum(a.end_n, a.base_n)).sum(),
                below=(a.annual_mean < np.minimum(a.end_n, a.base_n)).sum(),
                over_05=(a.outside_gap > 0.05).sum(),
                over_10=(a.outside_gap > 0.1).sum(),
            )
        )
    rows = []
    for (w, profile), g in d.groupby(["window", "profile"]):
        ref = g[g.model.eq("dynamic")].set_index("case")
        for m, b in g.groupby("model"):
            b = b.set_index("case").loc[ref.index]
            diff = (b[LABELS] - ref[LABELS]).abs().max(axis=1)
            rows.append(
                dict(
                    window=w,
                    profile=profile,
                    model=m,
                    n=len(b),
                    correct=b.hit.sum(),
                    brier=b.loss.mean(),
                    mean_error=b.err_mean.mean(),
                    end_error=b.err_end.mean(),
                    output_error=b.err_output.mean(),
                    predicted_outside=b.outside.mean(),
                    release_risk=b.release_risk.mean(),
                    same_predictions=diff.eq(0).sum(),
                    difference=diff.mean(),
                    false_alarm=b.false_alarm.sum(),
                    found=b.found.sum(),
                )
            )
    write(
        dict(within_counts=pd.DataFrame(counts), within_scores=pd.DataFrame(rows)),
        folder,
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--raw", type=Path)
    a = ap.parse_args()
    if a.raw:
        run(a.raw, a.folder)
    score(a.folder)
