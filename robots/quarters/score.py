"""Compare the fixed rules and the rule chosen solely by development-period loss."""

from pathlib import Path
import argparse
import numpy as np
import pandas as pd
from model import RULES, load, write, DATA

KEY = ["firm", "origin", "h"]


def label(n, n0, s, s0):
    return np.select(
        [n < n0, (n > n0) & (s > s0 + 1e-8)], ["down", "joint_up"], default="other"
    )


def evaluate(x):
    z = x.copy()
    z["obs"] = label(z.actual, z.initial, z.sales, z.sales_base)
    z["decision"] = label(z.staff, z.initial, z.production, z.sales_base)
    z["error_pct"] = 100 * (z.staff - z.actual).abs() / z.initial
    z["sales_log_error"] = np.log(z.production / z.sales).abs()
    z["flag"] = z.decision.eq("down")
    z["fell"] = z.obs.eq("down")
    return z


def outcomes(frames):
    rows = []
    for f in frames:
        for h in (1, 2):
            for t in range(len(f) - h):
                a = f.iloc[t]
                b = f.iloc[t + h]
                rows.append(
                    dict(
                        firm=a.firm,
                        origin=a.quarter,
                        target=b.quarter,
                        h=h,
                        actual=int(b.staff),
                        sales=b.sales,
                        at_release=b.published.date(),
                        near_break=bool(f.iloc[t : t + h + 1].break_flag.any()),
                    )
                )
    return pd.DataFrame(rows)


def choose(dev):
    assert dev.phase.eq("dev").all() and (dev.target <= "2017Q4").all()
    rows = []
    for name, (up, down, rate, speed, band) in RULES.items():
        d = dev[dev.model == name + "_orders"]
        assert len(d) == 96
        rows.append(
            dict(
                rule=name,
                up=up,
                down=down,
                exit_rate=rate,
                speed=speed,
                band=band,
                n=len(d),
                error_pct=d.error_pct.mean(),
            )
        )
    return pd.DataFrame(rows).sort_values(["error_pct", "rule"])


def stats(f):
    a = f.fell
    b = f.flag
    row = dict(
        n=len(f),
        mae_pct=f.error_pct.mean(),
        sales_log_error=f.sales_log_error.mean(),
        correct=(f.obs == f.decision).sum(),
        net_down=a.sum(),
        alerts=b.sum(),
        detected=(a & b).sum(),
        missed=(a & ~b).sum(),
        false_alarm=(~a & b).sum(),
        joint_up=(f.obs == "joint_up").sum(),
        found_joint=((f.decision == "joint_up") & (f.obs == "joint_up")).sum(),
        direction=(np.sign(f.actual - f.initial) == np.sign(f.staff - f.initial)).sum(),
    )
    return row


def summaries(test):
    rows = []
    for scope, d in [("all", test), ("away_from_break", test[~test.near_break])]:
        for (h, m), g in d.groupby(["h", "model"]):
            for firm, b in [("both", g), *g.groupby("firm")]:
                rows.append(dict(scope=scope, firm=firm, h=h, model=m, **stats(b)))
    return pd.DataFrame(rows)


def paired(test):
    rng = np.random.default_rng(20261217)
    rows = []
    for h, g in test.groupby("h"):
        a = g.pivot(index=["target", "firm"], columns="model", values="error_pct")
        assert not a.isna().any().any()
        years = a.index.get_level_values("target").str[:4]
        samples = np.unique(years)
        weights = rng.multinomial(
            len(samples), np.ones(len(samples)) / len(samples), size=4000
        )
        n = a.groupby(years).size().to_numpy()
        for m in a.columns.drop("selected"):
            change = a.selected - a[m]
            delta = weights @ change.groupby(years).sum().to_numpy() / (weights @ n)
            lo, hi = np.quantile(delta, [0.025, 0.975])
            rows.append(
                dict(
                    h=h, reference=m, delta=change.mean(), low=lo, high=hi, years=len(n)
                )
            )
    return pd.DataFrame(rows)


def alerts(frames):
    rows = []
    for g in frames:
        for t in range(4, len(g) - 1):
            a, b = g.iloc[t], g.iloc[t + 1]
            rows.append(
                dict(
                    firm=a.firm,
                    origin=a.quarter,
                    date=a.published.date(),
                    target=b.quarter,
                    intake_yoy=a.intake_yoy,
                    backlog_yoy=a.backlog_yoy,
                    flag=a.intake_yoy < 0 and a.backlog_yoy < 0,
                    initial=int(a.staff),
                    actual=int(b.staff),
                    fell=b.staff < a.staff,
                    near_break=a.break_flag or b.break_flag,
                )
            )
    x = pd.DataFrame(rows)
    out = []
    for phase, g in [("full", x), ("test", x[x.target >= "2018Q2"])]:
        for firm, b in [("both", g), *g.groupby("firm")]:
            out.append(
                dict(
                    phase=phase,
                    firm=firm,
                    n=len(b),
                    alerts=b.flag.sum(),
                    hit=(b.flag & b.fell).sum(),
                    miss=(~b.flag & b.fell).sum(),
                    false_alarm=(b.flag & ~b.fell).sum(),
                    fell_if_alert=b.loc[b.flag, "fell"].mean(),
                    fell_otherwise=b.loc[~b.flag, "fell"].mean(),
                )
            )
    return x, pd.DataFrame(out)


def gross(frames):
    f = pd.read_csv(DATA / "annual.csv")
    a = next(x for x in frames if x.firm.iat[0] == "Wartsila")
    z = a[a.period.dt.quarter.eq(4)].set_index(
        a[a.period.dt.quarter.eq(4)].period.dt.year
    )
    f["open"] = f.year.map(z.staff.shift(1))
    f["close"] = f.year.map(z.staff)
    f["unexplained"] = f.close - f.open - f.hires + f.resigned
    # Annual departures / beginning headcount, converted to a monthly flow per fixed post.
    dev = f.year.le(2018)
    rate = f.loc[dev, "resigned"].sum() / f.loc[dev, "open"].sum() / 12
    for k, v in [("prior", 0.01), ("calibrated", rate)]:
        f[k + "_rate"] = v
        f[k + "_resignations"] = np.floor(f.open * 12 * v + 1e-8).astype(int)
        f[k + "_error"] = (f[k + "_resignations"] - f.resigned).abs()
    return f


def run(folder, source):
    frames = load()
    panel = pd.concat(frames)
    write(
        panel[
            [
                "id",
                "firm",
                "quarter",
                "published",
                "intake",
                "backlog",
                "sales",
                "staff",
                "intake_yoy",
                "backlog_yoy",
                "sales_yoy",
                "staff_yoy",
                "break_flag",
            ]
        ],
        folder / "panel.csv",
    )
    p = pd.read_csv(source)
    d = p.merge(outcomes(frames), on=KEY + ["target"], validate="many_to_one")
    assert len(d) == len(p) and not p.duplicated(KEY + ["model"]).any()
    assert (pd.to_datetime(d.date) < pd.to_datetime(d.at_release)).all()
    grid = choose(evaluate(d[d.phase == "dev"]))
    best = grid.rule.iloc[0]
    write(grid, folder / "selection.csv")
    test = evaluate(d[d.phase == "test"])
    assert test.date.min() >= str(d.loc[d.phase == "dev", "at_release"].max())

    def sample(mapping):
        return pd.concat(
            [test[test.model.eq(m)].assign(model=name) for name, m in mapping.items()]
        )

    regular = sample(
        {
            "flat": "flat",
            "seasonal": "seasonal",
            "prior": "rule_00_orders",
            "direct": "direct_orders",
            "direct_no_orders": "direct_no_orders",
            "selected": best + "_orders",
            "without_orders": best + "_no_orders",
        }
    )
    assert len(regular) == 7 * 2 * 2 * 34
    write(
        regular.sort_values(["firm", "target", "h", "model"]), folder / "forecasts.csv"
    )
    sums = summaries(regular)
    write(sums, folder / "summary.csv")
    write(paired(regular), folder / "intervals.csv")
    stress = sample(
        {"0": best + "_orders", "1": best + "_extra1", "3": best + "_extra3"}
    )
    stress = stress[(stress.firm == "Wartsila") & (stress.origin == "2022Q1")].rename(
        columns={"model": "extra_capacity_pct"}
    )
    assert len(stress) == 6
    write(stress, folder / "vaasa.csv")
    signal, tab = alerts(frames)
    write(signal, folder / "warnings.csv")
    write(tab, folder / "warning_counts.csv")
    write(gross(frames), folder / "flows.csv")
    print(grid.head(2).to_string(index=False))
    print(
        sums[(sums.firm == "both") & (sums.scope == "all")]
        .round(3)
        .to_string(index=False)
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("source", type=Path)
    opt = ap.parse_args()
    run(opt.folder, opt.source)
