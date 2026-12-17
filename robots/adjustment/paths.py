"""Condition on observed imports. No target outcomes needed to generate paths."""

import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "timing"))
import timing  # noqa: E402
from timing import panel, market, replay, write  # noqa: E402

VARIANTS = (
    "instant",
    "dynamic",
    "no_wait",
    "no_flex",
    "refill",
    "no_releases",
    "no_import",
    "delay",
    "cost_only",
    "price_low",
    "price_high",
)
FIELDS = (
    "mid_n",
    "last_n",
    "mid_q",
    "last_q",
    "hires",
    "quits",
    "releases",
    "temp_start",
    "temp_end",
    "not_replaced",
    "hours",
    "unfilled",
    "closing",
)
DRAWS = market.DRAW_COUNT
KEY = ["window", "group", "case", "event"]


def calibration(hist, fit):
    """Approximate the inaction interval from earlier windows, before integer rounding."""
    b = hist[hist["first"]]
    center = np.log(b.end_n / b.base_n).median()
    same = b.end_n.eq(b.base_n).mean()
    fluctuation = fit.errors[:, 0] - fit.errors[:, 1]
    errors = np.abs(np.expm1(center + fluctuation))
    raw = np.quantile(errors, same) if same > 0 else 0.0
    return dict(same=same, center=center, raw_band=raw, band=min(0.15, raw))


def bridge(p, base, excluded):
    """Joint year-one deviations from two-year log interpolation in older firm histories."""
    assert p.year.max() <= base and not p.case.isin(excluded).any()
    # Only use years with observed annual averages throughout each triple.
    d = p[(p.q > 0) & (p.labor1 > 0) & p.industry_2.isin(panel.old.MFG)].copy()
    d = d.sort_values(["case", "year"])
    by = d.groupby("case")
    lag = by[["year", "q", "labor1", "industry_2"]].shift(2)
    mid = by[["q", "labor1"]].shift(1)
    a = d.year.eq(lag.year + 2)
    end = d[a]
    prev = lag[a]
    mid = mid[a]
    # Same base-industry deflator for the two parts.
    first = np.empty(len(end))
    whole = np.empty(len(end))
    for y in prev.year.unique():
        mask = prev.year.eq(y).to_numpy()
        codes = prev.industry_2[mask]
        first[mask] = panel.changes(codes, int(y), int(y) + 1)
        whole[mask] = panel.changes(codes, int(y), int(y) + 2)
    q = np.log(mid.q / prev.q / first) - 0.5 * np.log(end.q / prev.q / whole)
    n = np.log(mid.labor1 / prev.labor1) - 0.5 * np.log(end.labor1 / prev.labor1)
    z = np.column_stack([q, q - n])
    assert len(z) > 0 and np.isfinite(z).all()
    return (z - np.median(z, axis=0)).clip(-np.log(2), np.log(2))


def specs(p):
    close = timing.closing(p)
    for name, (base, h, offset) in timing.WINDOWS.items():
        x, target, mask, hist = timing.setup(close, name)
        group = target["first"].map({True: "first", False: "repeat"})
        yield name, group, base, h, offset, x, target, mask, hist
    frames = {t: panel.snapshot(p, t) for t in range(2001, 2009)}
    for event in range(2006, 2009):
        for g in ["first", "repeat"]:
            x = frames[event]
            mask = x[g].to_numpy()
            target = x[mask].reset_index(drop=True)
            hist = market.training(frames, p[p.year < event], event, 2, target.case)
            yield "annual", g, event - 1, 2, 1, x, target, mask, hist


def pack(writer, p, job):
    name, group, base, h, offset, x, target, mask, hist = job
    assert hist.end.max() <= base and set(hist.case).isdisjoint(target.case)
    fit = market.fit(hist, x)
    cal = calibration(hist, fit)
    draws, _, _ = market.simulate(x, fit, mask)
    final = (*draws["market"], *draws["no_purchase"])
    shape = final[0].shape
    n = np.broadcast_to(target.base_n.to_numpy()[:, None], shape)
    if h == 2:
        d = bridge(p[(p.year <= base) & ~p.case.isin(target.case)], base, target.case)
        rng = np.random.default_rng(30307 + base)
        shocks = d[rng.integers(len(d), size=shape)]
        # Shared historical pair in all interventions, preserving exact final-year anchors.
        mid = tuple(
            np.sqrt(a) * np.exp(shocks[:, :, i % 2]) / (np.sqrt(n) if i % 2 else 1.0)
            for i, a in enumerate(final)
        )
        count = len(d)
    else:
        mid = final
        count = 0
    np.array([n.size, h, int(name != "annual"), offset], dtype=np.int64).tofile(writer)
    np.array([cal["band"]], dtype=np.float64).tofile(writer)
    for a in (n, *mid, *final):
        assert (a > 0).all() and np.isfinite(a).all()
        np.ascontiguousarray(a, dtype=np.float64).tofile(writer)
    meta = target[["case", "base_n", "industry"]].assign(
        window=name, group=group, base=base, event=base + offset, end=base + h
    )
    summary = dict(
        window=name,
        group=group if isinstance(group, str) else "both",
        base=base,
        last=int(hist.end.max()),
        eligible=len(target),
        buyers=int(hist["first"].sum()),
        controls=fit.controls,
        bridge_n=count,
        **cal,
    )
    return meta, summary


def report(meta, mode, r):
    base = meta.base_n.to_numpy()[:, None]
    f = meta.copy()
    f["model"] = mode
    n = r["last_n"]
    q = r["last_q"]
    assert np.array_equal(
        base
        + r["hires"]
        + r["temp_start"]
        - r["quits"]
        - r["releases"]
        - r["temp_end"],
        r["closing"],
    )
    assert np.isfinite(q).all() and (q > 0).all() and (n >= 1).all()
    assert ((r["unfilled"] >= 0) & (r["unfilled"] <= 1)).all()
    outcome = replay.classify(n / base, q, 0)
    for j, label in enumerate(replay.CLASSES):
        f[label] = (outcome == j).mean(1)
    for k, a in [("jobs", n / base), ("output", q), ("productivity", q * base / n)]:
        f["median_" + k] = np.median(a, axis=1)
    f["same"] = (n == base).mean(1)
    f["release_risk"] = (r["releases"] > 0).mean(1)
    for k in FIELDS[4:]:
        f[k] = r[k].mean(1)
    if meta.end.iloc[0] - meta.base.iloc[0] == 2:
        first = np.sign(r["mid_n"] - base)
        second = np.sign(n - r["mid_n"])
        f["turn"] = (first * second == -1).mean(1)
        f["both_down"] = ((first < 0) & (second < 0)).mean(1)
        f["midpoint_jobs"] = np.median(r["mid_n"] / base, axis=1)
        f["midpoint_output"] = np.median(r["mid_q"], axis=1)
        for i, u in enumerate(["down", "same", "up"]):
            for j, v in enumerate(["down", "same", "up"]):
                f[u + "_" + v] = ((first == i - 1) & (second == j - 1)).mean(1)
    return f


def predict(p, work):
    metas = []
    cal = []
    tables = []
    with (work / "inputs").open("wb") as writer:
        for job in specs(p):
            meta, summary = pack(writer, p, job)
            print(
                "Prepared",
                summary["window"],
                summary["base"],
                summary["group"],
                flush=True,
            )
            metas.append(meta)
            cal.append(summary)
    subprocess.run(
        [
            os.environ.get("JULIA", "julia"),
            "--startup-file=no",
            "-t1",
            str(HERE / "drive.jl"),
            str(work / "inputs"),
            str(work / "outputs"),
        ],
        check=True,
    )
    with (work / "outputs").open("rb") as reader:
        for meta in metas:
            for mode in VARIANTS:
                r = {
                    k: np.fromfile(
                        reader, dtype=np.float64, count=len(meta) * DRAWS
                    ).reshape(len(meta), DRAWS)
                    for k in FIELDS
                }
                tables.append(report(meta, mode, r))
        assert reader.read(1) == b""
    return pd.concat(tables, ignore_index=True), pd.DataFrame(cal)


def run(raw, folder):
    p = panel.load_panel(raw)
    with tempfile.TemporaryDirectory() as tmp:
        predictions, params = predict(p, Path(tmp))
    write(dict(predictions=predictions, calibration=params), folder)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("raw", type=Path)
    ap.add_argument("folder", type=Path)
    args = ap.parse_args()
    run(args.raw, args.folder)
