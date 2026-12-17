"""Fixed-roster sector demand, firm shares and matched changes in output per worker."""

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.spatial.distance import cdist
from sklearn.ensemble import HistGradientBoostingRegressor

from panel import observed

FEATURES = [
    "log_n",
    "rel_productivity",
    "log_age",
    "capital",
    "margin",
    "inventory",
    "finished",
    "sales_gap",
    "export",
    "debt",
    "momentum",
    "hiring",
    "investment",
]
MATCH = [
    "log_n",
    "rel_productivity",
    "log_age",
    "capital",
    "margin",
    "export",
    "inventory",
    "hiring",
    "momentum",
]
DRAW_COUNT = 768


@dataclass
class Estimates:
    growth: np.ndarray
    firm: np.ndarray
    adjustment: np.ndarray
    average: np.ndarray
    errors: np.ndarray
    matched: pd.DataFrame
    controls: int


def training(frames, past, t, h, excluded):
    """The latest possible label is in t-1. Never look at t operations."""
    assert past.year.max() < t
    completed = []
    for vintage, x in frames.items():
        end = vintage + h - 1
        if end >= t or x.empty:
            continue
        a = observed(x, past, h)
        later = past.loc[(past.year == end) & past.srobot.gt(0), "case"]
        use_control = a.nonimport & ~a.case.isin(later)
        completed.append(a[(a["first"] | use_control) & ~a.case.isin(excluded)])
    data = pd.concat(completed, ignore_index=True)
    assert data.end.max() < t and set(data.case).isdisjoint(excluded)
    return data


def pairs(ctrl, buyers):
    """Up to ten closest non-importing firms within the same industry and window."""
    scale = ctrl[MATCH].std().clip(lower=0.01)
    center = ctrl[MATCH].median()

    def coords(d):
        return ((d[MATCH] - center) / scale).clip(-3, 3).fillna(0).to_numpy()

    groups = ctrl.groupby(["t", "industry"]).indices
    comparison = []
    for key, d in buyers.groupby(["t", "industry"]):
        if key not in groups:
            continue
        peers = ctrl.iloc[groups[key]]
        n = min(10, len(peers))
        distance = cdist(coords(d), coords(peers), "sqeuclidean")
        idx = np.argsort(distance, axis=1, kind="stable")[:, :n]
        z = d.copy()
        z["distance"] = np.sqrt(np.take_along_axis(distance, idx, 1).mean(1))
        z["neighbors"] = n
        for k in ("gq", "ga", "momentum", "hiring"):
            a = peers[k].to_numpy()[idx]
            count = np.isfinite(a).sum(1)
            z["peer_" + k] = np.where(
                count > 0, np.nansum(a, axis=1) / np.maximum(count, 1), np.nan
            )
        comparison.append(z)
    return pd.concat(comparison, ignore_index=True)


def doses(df):
    return np.column_stack(
        [np.log1p(100 * df.units / df.base_n), np.log1p(df.value / df.base_n)]
    )


def matched_effect(matches, x):
    # Regularized differences relative to historical peers, not causal effects.
    y = (
        matches[["gq", "ga"]].to_numpy() - matches[["peer_gq", "peer_ga"]].to_numpy()
    ).clip(-1, 1)
    d = doses(matches)
    z = (d - d.mean(0)) / np.maximum(d.std(0), 0.1)
    coef = np.linalg.solve(z.T @ z + len(d) * np.eye(2), z.T @ (y - y.mean(0)))
    znew = ((doses(x) - d.mean(0)) / np.maximum(d.std(0), 0.1)).clip(-2.5, 2.5)
    mu = y.mean(0)
    return (mu + znew @ coef).clip(-0.5, 0.5), mu


def sector_estimates(ctrl, x):
    # Estimate growth among continuing firms, keeping the sector and event vintage fixed.
    d = ctrl.assign(q1_c=ctrl.q * np.exp(ctrl.gq))
    by = d.groupby(["t", "industry"], as_index=False).agg(
        vol=("q", "sum"),
        next_vol=("q1_c", "sum"),
        a=("ga", "median"),
        n=("case", "size"),
    )
    by["q"] = np.log(by.next_vol / by.vol)
    global_by_year = d.groupby("t").agg(
        vol=("q", "sum"), next_vol=("q1_c", "sum"), a=("ga", "median")
    )
    center = np.array(
        [
            np.log(global_by_year.next_vol / global_by_year.vol).mean(),
            global_by_year.a.mean(),
        ]
    )
    # Pool small groups towards the across-industry estimate and weight vintages equally.
    by[["q", "a"]] = (
        center
        + (by[["q", "a"]].to_numpy() - center)
        * (by.n / (by.n + 200)).to_numpy()[:, None]
    )
    means = by.groupby("industry")[["q", "a"]].mean()
    return means.reindex(x.industry).fillna(dict(zip(["q", "a"], center))).to_numpy()


def fit(history, x):
    data = history.copy()
    data[["gq", "ga"]] = data[["gq", "ga"]].clip(-np.log(4), np.log(4))
    ctrl = data[data.nonimport].copy()
    buyers = data[data["first"]].copy()
    matched = pairs(ctrl, buyers)
    adjustment, average = matched_effect(matched, x)
    firm = []
    residual = []
    for name in ["gq", "ga"]:
        target = ctrl[name] - ctrl.groupby(["t", "industry"])[name].transform("median")
        reg = HistGradientBoostingRegressor(
            max_iter=60,
            max_leaf_nodes=9,
            min_samples_leaf=100,
            learning_rate=0.07,
            l2_regularization=10,
            early_stopping=False,
            random_state=17,
        )
        reg.fit(ctrl[FEATURES], target)
        firm.append(reg.predict(x[FEATURES]))
        residual.append(target.to_numpy() - reg.predict(ctrl[FEATURES]))
    errors = np.column_stack(residual)
    errors -= np.median(errors, axis=0)
    return Estimates(
        sector_estimates(ctrl, x),
        np.column_stack(firm),
        adjustment,
        average,
        errors,
        matched,
        len(ctrl),
    )


def allocate(weights, mass, industry):
    """Assign an industry total based on nonnegative, unnormalized firm shares."""
    denom = np.bincount(industry, weights=weights)
    return weights * (mass / denom[industry])


def balanced_shocks(errors, draws):
    """Stratify on the employment residual, then on output, keeping observed pairs."""
    assert draws % 32 == 0
    n = draws // 32
    bands = np.array_split(np.argsort(errors[:, 0] - errors[:, 1], kind="stable"), 32)
    chosen = []
    for b in bands:
        by_q = b[np.argsort(errors[b, 0], kind="stable")]
        chosen.append(by_q[((np.arange(n) + 0.5) * len(b) / n).astype(int)])
    return errors[np.concatenate(chosen)]


def simulate(x, fit, targets, draws=DRAW_COUNT):
    """Paired paths across variants. Each firm sees each joint shock once."""
    industry = x.industry.to_numpy()
    base = x.q.to_numpy()
    active = x.imported.to_numpy()
    index = np.flatnonzero(targets)
    scale = np.bincount(industry, weights=base * np.exp(fit.growth[:, 0]))
    mass = scale[industry]
    total_ix = np.unique(industry)
    effects = active[:, None] * fit.adjustment
    shape = (len(index), draws)
    methods = ["market", "no_purchase", "mean_purchase", "fixed_share", "independent"]
    outputs = {k: (np.empty(shape), np.empty(shape)) for k in methods}
    # In the central projection all gains and losses refer to the same continuing firm roster.
    score = base * np.exp(fit.firm[:, 0])
    neutral = allocate(score, mass, industry)
    assigned = allocate(score * np.exp(effects[:, 0]), mass, industry)
    shift = assigned - neutral
    audit = pd.DataFrame(
        dict(
            industry=total_ix,
            base_output=np.bincount(industry, weights=base)[total_ix],
            projected_output=scale[total_ix],
            importer_gain=np.bincount(industry, weights=shift * active)[total_ix],
            peer_gain=np.bincount(industry, weights=shift * ~active)[total_ix],
            importers=np.bincount(industry, weights=active)[total_ix].astype(int),
            firms=np.bincount(industry)[total_ix],
        )
    )
    rng = np.random.default_rng(20261217 + int(x.t.iloc[0]))
    max_gap = 0.0
    ratio = np.exp(effects[:, 0])
    avg = np.exp(active * fit.average[0])
    shocks = balanced_shocks(fit.errors, draws)
    # Random bijection per firm. No special treatment for scored vs. unscored firms.
    ranks = rng.permuted(
        np.broadcast_to(np.arange(draws, dtype=np.int16), (len(x), draws)), axis=1
    ).T.copy()
    n = x.base_n.to_numpy()[index]
    origin = base[index]
    # Unconstrained demand uses identical no-import plans, then keeps the gains
    # at buyers without deducting them from other companies in the sector.
    for j in range(draws):
        error = shocks[ranks[j]]
        rscore = score * np.exp(error[:, 0])
        prod = fit.growth[index, 1] + fit.firm[index, 1] + error[index, 1]
        neutral_q = allocate(rscore, mass, industry)
        for method, pred, adj in [
            ("market", allocate(rscore * ratio, mass, industry), effects[index, 1]),
            ("no_purchase", neutral_q, 0.0),
            ("mean_purchase", allocate(rscore * avg, mass, industry), fit.average[1]),
            ("fixed_share", base * np.exp(fit.growth[:, 0]), effects[index, 1]),
            ("independent", neutral_q * ratio, effects[index, 1]),
        ]:
            if method != "independent":
                gap = (
                    np.bincount(industry, weights=pred)[total_ix] / scale[total_ix] - 1
                )
                max_gap = max(max_gap, np.max(np.abs(gap)))
            out, alpha = outputs[method]
            out[:, j] = pred[index] / origin
            alpha[:, j] = np.exp(prod + adj) / n
    assert max_gap < 1e-10
    audit["max_relative_gap"] = max_gap
    central = x[["case", "t", "industry", "q", "imported"]].assign(
        neutral=neutral,
        assigned=assigned,
        gq=fit.growth[:, 0],
        ga=fit.growth[:, 1],
        dq=effects[:, 0],
        da=effects[:, 1],
    )
    return outputs, audit, central
