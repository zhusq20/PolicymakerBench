"""Import-conditional and post-import forecasts using year-end employment throughout."""

import argparse
from pathlib import Path
import sys
import tempfile

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "signals"))
from features import panel  # noqa: E402
from forecast import project  # noqa: E402
import market  # noqa: E402
import replay  # noqa: E402
from simulate import baselines, record, write  # noqa: E402

# First observation (December), horizon, timing of purchase relative to base.
WINDOWS = {"two_year": (2005, 2, 1), "one_year": (2006, 1, 1), "follow": (2006, 1, 0)}


def closing(p):
    return p[p.year <= 2007].assign(n=lambda a: a.labor2)


def snapshot(p, base, offset):
    if offset == 1:
        return panel.snapshot(p[p.year <= base + 1], base + 1)
    # No use of next year's existence, purchase or industry after the event.
    past = p[p.year <= base]
    x = panel.snapshot(past, base + 1).set_index("case")
    a = past[past.year == base].set_index("case").reindex(x.index)
    x["prior"] = x.index.isin(past[(past.year < base) & past.srobot.gt(0)].case)
    x["units"] = a.srobot.fillna(0)
    x["value"] = a.srobotvalue.fillna(0)
    x["imported"] = x.units.gt(0)
    x["first"] = x.imported & ~x.prior
    x["repeat"] = x.imported & x.prior
    x["nonimport"] = ~x.imported & ~x.prior
    return x.reset_index()


def setup(p, window):
    base, h, offset = WINDOWS[window]
    p = p[p.year <= base + offset]
    x = snapshot(p, base, offset)
    old = snapshot(p, base - h, offset)
    test = x["first"] | x["repeat"]
    if window == "follow":
        # Restrict to the original 2006 event roster, using its pre-event information only.
        initial = snapshot(p, 2005, 1)
        test &= x.case.isin(initial.loc[initial["first"] | initial["repeat"], "case"])
    target = x[test].copy().reset_index(drop=True)
    hist = market.training(
        {base - h + 1: old}, p[p.year <= base], base + 1, h, target.case
    )
    assert hist.end.eq(base).all() and hist.t.eq(base - h + 1).all()
    return x, target, test.to_numpy(), hist


def simulate(p, work):
    stats = []
    forecasts = []
    tasks = []
    evaluation = []
    with (work / "inputs").open("wb") as writer:
        for window, (base, h, offset) in WINDOWS.items():
            x, target, mask, hist = setup(p, window)
            fit = market.fit(hist, x)
            draws, balance, _ = market.simulate(x, fit, mask)
            simple, _ = baselines(hist, target)
            meta = target[["case", "industry", "base_n"]].copy()
            meta["window"] = window
            meta["group"] = target["first"].map({True: "first", False: "repeat"})
            meta["base"] = base
            meta["event"] = base + offset
            meta["end"] = base + h
            evaluation.append((target, meta, h))
            stats.append(
                dict(
                    window=window,
                    train_start=base - h,
                    train_end=hist.end.max(),
                    known_import_through=base + offset,
                    controls=fit.controls,
                    first_imports=hist["first"].sum(),
                    matches=len(fit.matched),
                    eligible=len(target),
                    gap=balance.max_relative_gap.max(),
                )
            )
            for method, prob in simple.items():
                forecasts.append(record(meta, method, prob))
            for method in ["market", "no_purchase", "mean_purchase", "independent"]:
                q, a = draws[method]
                replay.write_draws(writer, q, a)
                tasks.append((meta, method, q.shape))
    forecasts.extend(project(work, tasks))
    out = pd.concat(forecasts).sort_values(["window", "group", "case", "model"])
    return {"predictions": out, "training": pd.DataFrame(stats)}, evaluation


def outcomes(p, evaluation):
    rows = []
    for target, meta, h in evaluation:
        observed = panel.observed(target, p, h)
        scores = meta.merge(
            observed[["case", "end_n", "q_ratio"]], on="case", validate="one_to_one"
        )
        rows.append(scores)
    o = pd.concat(rows)
    # Missing intermediate observations never screen firms out of the primary score.
    link = p[(p.year == 2006) & (p.n > 0)][["case", "n", "q"]].rename(
        columns={"n": "n06", "q": "q06"}
    )
    d = o[o.window.eq("two_year")].merge(
        link, on="case", how="left", validate="one_to_one"
    )
    q0 = evaluation[0][0].set_index("case").q
    d["first_output_ratio"] = (
        d.pop("q06") / d.case.map(q0) / panel.changes(d.industry, 2005, 2006)
    )
    d["second_output_ratio"] = d.q_ratio / d.first_output_ratio.where(
        d.first_output_ratio > 0
    )
    return {"observed": o, "timeline": d}


def run(raw, folder):
    p = closing(panel.load_panel(raw))
    with tempfile.TemporaryDirectory() as tmp:
        forecasts, evaluation = simulate(p, Path(tmp))
    write(forecasts, folder)
    write(outcomes(p, evaluation), folder)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("raw", type=Path)
    ap.add_argument("folder", type=Path)
    a = ap.parse_args()
    run(a.raw, a.folder)
