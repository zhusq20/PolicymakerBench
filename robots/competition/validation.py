"""Audit central (zero residual) allocations ex post. No values flow back into forecasts."""

import pandas as pd

import panel


def compare(p, books):
    sectors, details = [], []
    for name, h, x in books:
        # Fixed membership within each comparison, determined *after* prediction.
        end = x.t.iloc[0] + h - 1
        a = p.loc[(p.year == end) & p.q.gt(0) & p.n.gt(0), ["case", "q"]].rename(
            columns={"q": "end_q"}
        )
        d = x.merge(a, on="case", validate="one_to_one")
        d["actual"] = d.end_q / panel.changes(d.industry, end - h, end)
        for k, g in d.groupby("industry"):
            if not g.target.any() or not g.nonimport.any():
                continue
            target = g[g.target].copy()
            peer = g[g.nonimport]
            s = {
                "sample": name,
                "t": int(g.t.iloc[0]),
                "industry": k,
                "firms": len(g),
                "targets": len(target),
                "peers": len(peer),
            }
            for key in ("q", "neutral", "assigned", "actual"):
                total = g[key].sum()
                s[key + "_share"] = target[key].sum() / total
                if key == "q":
                    continue
                s[key + "_growth"] = total / g.q.sum()
                s[key + "_peer"] = peer[key].sum() / peer.q.sum()
                s[key + "_target"] = target[key].sum() / target.q.sum()
                target[key + "_sector"] = s[key + "_growth"]
                target[key + "_relative"] = target[key] / target.q / s[key + "_growth"]
            sectors.append(s)
            target["sample"] = name
            details.append(
                target[
                    ["sample", "t", "industry", "case", "gq", "ga", "dq", "da"]
                    + [
                        m + "_" + k
                        for m in ("neutral", "assigned", "actual")
                        for k in ("sector", "relative")
                    ]
                ]
            )
    return pd.DataFrame(sectors), pd.concat(details, ignore_index=True)
