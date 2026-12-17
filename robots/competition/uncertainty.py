"""Firm-paired resampling within event year. Condition on fitted predictions."""

import numpy as np
import pandas as pd


def bootstrap(data, scores, n=4000):
    rng = np.random.default_rng(20261217)
    rows = []
    scores = scores[scores.year.eq("all")].set_index(["sample", "method"])
    for sample, d in data.groupby("sample"):
        methods = sorted(d.model.unique())
        values = {
            m: {k: np.zeros(n) for k in ("brier", "accuracy", "auc_cut", "auc_expand")}
            for m in methods
        }
        denom = {"auc_cut": np.zeros(n), "auc_expand": np.zeros(n)}
        for _, group in d.groupby("t"):
            ordered = {m: x.sort_values("case") for m, x in group.groupby("model")}
            ref = ordered["market"]
            size = len(ref)
            weights = rng.multinomial(size, np.full(size, 1 / size), size=n).astype(
                float
            )
            for m, g in ordered.items():
                assert g.case.tolist() == ref.case.tolist()
                values[m]["brier"] += weights @ g.loss_total.to_numpy()
                values[m]["accuracy"] += weights @ g.correct.to_numpy()
            for k in ("cut", "expand"):
                name = "auc_" + k
                pos = ref["obs_" + k].to_numpy().astype(bool)
                wp, wn = weights[:, pos], weights[:, ~pos]
                denom[name] += wp.sum(1) * wn.sum(1)
                for m, g in ordered.items():
                    pred = g[k].to_numpy()
                    diff = pred[pos, None] - pred[None, ~pos]
                    wins = (diff > 0) + 0.5 * (diff == 0)
                    values[m][name] += ((wp @ wins) * wn).sum(1)
        for m in methods:
            if m == "market":
                continue
            for k in values[m]:
                divisor = denom.get(k, len(d) // len(methods))
                with np.errstate(invalid="ignore", divide="ignore"):
                    delta = (values["market"][k] - values[m][k]) / divisor
                low, high = np.nanquantile(delta, [0.025, 0.975])
                point = scores.loc[(sample, "market"), k] - scores.loc[(sample, m), k]
                rows.append(
                    dict(
                        sample=sample,
                        reference=m,
                        metric=k,
                        delta=point,
                        low=low,
                        high=high,
                        draws=np.isfinite(delta).sum(),
                    )
                )
    return pd.DataFrame(rows)
