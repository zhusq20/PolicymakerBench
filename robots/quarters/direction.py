"""Post-score objective check using frozen candidate paths only."""

import sys
from pathlib import Path
import numpy as np
import pandas as pd

from model import DATA, RULES, load, write
from score import evaluate, outcomes, stats, choose, paired


def balanced(g):
    rates = []
    for name in ("down", "joint_up"):
        yes = g.obs.eq(name)
        identified = g.decision.eq(name)
        assert yes.any() and (~yes).any()
        rates.extend([identified[yes].mean(), (~identified[~yes]).mean()])
    return np.mean(rates)


def run(folder):
    x = pd.read_csv(DATA / "all_forecasts.csv")
    p = evaluate(
        x.merge(
            outcomes(load()),
            on=["firm", "origin", "h", "target"],
            validate="many_to_one",
        )
    )
    dev = p[p.phase.eq("dev")]
    grid = choose(dev)
    primary = grid.rule.iat[0]
    grid["balanced"] = grid.rule.map(
        lambda k: balanced(dev[dev.model == k + "_orders"])
    )
    grid = grid.sort_values(
        ["balanced", "error_pct", "rule"], ascending=[False, True, True]
    )
    alt = grid.rule.iat[0]
    write(grid, folder / "direction_selection.csv")
    zero = next(k for k, v in RULES.items() if v == (*RULES[primary][:-1], 0))
    test = p[p.phase == "test"]
    mapping = {
        "selected": alt + "_orders",
        "without_orders": alt + "_no_orders",
        "prior": "rule_00_orders",
        "direct": "direct_orders",
        "direct_no_orders": "direct_no_orders",
        "main": primary + "_orders",
        "zero_band": zero + "_orders",
        "seasonal": "seasonal",
    }
    tab = pd.concat(
        [test[test.model.eq(m)].assign(model=name) for name, m in mapping.items()]
    )
    write(tab[tab.model.eq("selected")], folder / "direction_forecasts.csv")
    write(paired(tab), folder / "direction_intervals.csv")
    rows = []
    for (h, model), g in tab.groupby(["h", "model"]):
        for firm, a in [("both", g), *g.groupby("firm")]:
            big = a[100 * (a.actual - a.initial).abs() >= a.initial]
            rows.append(
                dict(
                    firm=firm,
                    h=h,
                    model=model,
                    balanced=balanced(a),
                    **stats(a),
                    large=len(big),
                    large_correct=stats(big)["direction"],
                )
            )
    final = pd.DataFrame(rows)
    write(final, folder / "direction_summary.csv")
    stress = test[
        (test.firm == "Wartsila")
        & (test.origin == "2022Q1")
        & test.model.isin([alt + x for x in ["_orders", "_extra1", "_extra3"]])
    ].copy()
    stress["extra_capacity_pct"] = stress.model.str[-1].replace({"s": "0"}).astype(int)
    write(stress, folder / "direction_vaasa.csv")
    print(alt, zero)
    print(
        final[final.firm == "both"]
        .drop(
            columns=[
                "firm",
                "net_down",
                "sales_log_error",
                "alerts",
                "joint_up",
                "large",
                "n",
            ]
        )
        .round(3)
        .to_string(index=False)
    )


if __name__ == "__main__":
    run(Path(sys.argv[1]))
