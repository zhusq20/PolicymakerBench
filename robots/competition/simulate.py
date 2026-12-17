"""Historical forecasts conditional on purchase. Never load evaluation labels in model fitting."""

import argparse
import os
import subprocess
from pathlib import Path
import tempfile

import numpy as np
import pandas as pd
import panel
import market
import replay
from replay import CLASSES


def baselines(hist, test):
    b = hist[hist["first"]].copy().reset_index(drop=True)
    common = pd.concat([b[test.columns], test], ignore_index=True).assign(
        measure="srobot"
    )
    y = replay.classify(b.end_n / b.base_n, b.q_ratio, 0)
    z = replay.design(common, len(b), True)
    return {
        "history": np.tile(np.bincount(y, minlength=3) / len(y), (len(test), 1)),
        "lp_only": replay.direct(z[["relative"]], y),
        "direct": replay.direct(z, y),
    }, replay.scenarios(common, b, True)


def record(meta, method, probs, ratios=()):
    assert np.isfinite(probs).all() and np.allclose(probs.sum(1), 1)
    report = meta.copy()
    report["model"] = method
    report[CLASSES] = probs
    for name, values in zip(["jobs", "output", "productivity"], ratios):
        report["median_" + name] = np.median(values, axis=1)
    return report


def generate(p, frames, selected, work):
    results = []
    tasks = []
    audits = []
    books = []
    effects = []
    with (work / "inputs").open("wb") as writer:
        for name in selected:
            years, h = panel.COHORTS[name]
            for t in years:
                x = frames[t]
                test = panel.cohort(x, name)
                mask = x.case.isin(test.case).to_numpy()
                assert test.case.to_list() == x.loc[mask, "case"].to_list()
                # Earlier windows can only use endpoints strictly before the event.
                hist = market.training(frames, p[p.year < t], t, h, test.case)
                ref, old = baselines(hist, test)
                fit = market.fit(hist, x)
                draws, balance, central = market.simulate(x, fit, mask)
                books.append(
                    (name, h, central.assign(target=mask, nonimport=x.nonimport))
                )
                draws["original"] = old
                audits.append(balance.assign(sample=name, t=t))
                m = fit.matched
                effect = dict(
                    sample=name,
                    t=t,
                    latest=int(hist.end.max()),
                    eligible=len(test),
                    controls=fit.controls,
                    imports=int(hist["first"].sum()),
                    matched=len(m),
                    mean_distance=m.distance.mean(),
                    mean_peers=m.neighbors.mean(),
                    mean_q_effect=fit.average[0],
                    mean_a_effect=fit.average[1],
                )
                for k in ["momentum", "hiring"]:
                    diff = m[k] - m["peer_" + k]
                    effect[k + "_n"] = diff.notna().sum()
                    effect[k + "_gap"] = diff.mean()
                effects.append(effect)
                meta = test[["case", "t", "industry", "base_n"]].assign(sample=name)
                for method, probs in ref.items():
                    results.append(record(meta, method, probs))
                for method, (q, a) in draws.items():
                    replay.write_draws(writer, q, a)
                    tasks.append(
                        (meta, method, q.shape, test.base_n.to_numpy()[:, None])
                    )
    subprocess.run(
        [
            os.environ.get("JULIA", "julia"),
            "--startup-file=no",
            "-t1",
            str(panel.HERE.parent / "firms.jl"),
            str(work / "inputs"),
            str(work / "outputs"),
        ],
        check=True,
    )
    with (work / "outputs").open("rb") as binary:
        for meta, method, shape, n0 in tasks:
            workers, q = (
                np.fromfile(binary, dtype=np.float64, count=np.prod(shape)).reshape(
                    shape
                )
                for _ in range(2)
            )
            assert (workers >= 1).all() and (q > 0).all()
            n = workers / n0
            lab = replay.classify(n, q, 0)
            probs = np.stack([(lab == j).mean(axis=1) for j in range(3)], axis=1)
            results.append(record(meta, method, probs, (n, q, q / n)))
        assert binary.read(1) == b""
    forecasts = pd.concat(results, ignore_index=True).sort_values(
        ["sample", "t", "case", "model"]
    )
    return {
        "predictions": forecasts,
        "industries": pd.concat(audits),
        "matching": pd.DataFrame(effects),
    }, books


def write(outputs, folder):
    folder.mkdir(exist_ok=True, parents=True)
    for name, df in outputs.items():
        df.to_csv(folder / (name + ".csv"), index=False, float_format="%.10g")


def run(p, frames, selected, folder):
    with tempfile.TemporaryDirectory() as scratch:
        forecasts, books = generate(p, frames, selected, Path(scratch))
    write(forecasts, folder)
    observations = pd.concat([panel.labels(p, frames, name) for name in selected])
    from validation import compare

    sectors, firms = compare(p, books)
    write(
        {"observed": observations, "sector_check": sectors, "breakdown": firms}, folder
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("raw", type=Path)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--development", action="store_true")
    args = parser.parse_args()
    p = panel.load_panel(args.raw)
    frames = {t: panel.snapshot(p, t) for t in range(2001, 2011)}
    run(
        p,
        frames,
        ["first"] if args.development else list(panel.COHORTS),
        args.directory,
    )
