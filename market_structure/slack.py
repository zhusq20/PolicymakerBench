"""Diagnose slack capacity with unchanged market engines. Run as market_structure.slack."""

import csv
from itertools import groupby
from math import isclose
from statistics import fmean

from env_v3.law import policy
from env_v4.scenarios import generate
from env_v5 import engine
from env_v5_1.audit import audit, require
from env_v5_1.granularity.model import Suppliers, finalize

from .experiment import ARMS, GROUPS, OUT, REGIMES, means, save

CASES = {
    "v4": {},
    "v4_price_mean": {},
    "solo": {},
    "independent": {},
    "v51": {},
    "no_chip_gain": {"chip_growth": 0},
    "half_initial": {"initial_weeks": 52},
    "no_invest": {"reinvest": False},
}


def replay(name, w, path, law):
    if name != "v4_price_mean":
        return ARMS.get(name, ARMS["v51"]).replay(w, path, law)
    # With one firm, the original v5 quote equals v4. Keep the v5.1 mean plan.
    single, _ = ARMS["solo"].setup(w)
    single["pricing"] = "v5"
    r = engine.replay(single, path, law, provider_model=Suppliers(40, 1))
    audit(single, r, adaptive_single=True, compete=False)
    for row in r["rows"]:
        (p,) = row["ai"]["providers"]
        require(p["fee"] == p["reference"], row["q"], "single legacy price")
    return finalize(r, 40)


def longest(series):
    groups = groupby(series, lambda p: p < 0)
    return max((sum(1 for _ in g) for loss, g in groups if loss), default=0)


def decompose(w, a):
    # All machines are homogeneous. No electrical rationing of installed stock here.
    require(a["potential"] == a["capacity"], "grid binding")
    physical = a["opening"]["compute"] * a["algorithm"]
    unit = w["wear"] * w["unit_cost"] / (a["hardware"] * a["algorithm"])
    sold = unit * a["used"]
    idle = unit * (physical - a["used"])
    vintage = a["depreciation"] / 100 - unit * physical
    contribution = (a["revenue"] - a["cost"]) / 100 - sold
    require(isclose(contribution - idle - vintage, a["profit"] / 100, abs_tol=1e-7),
            "profit decomposition")
    return contribution, idle, vintage


def summarize(w, rows):
    ai = [x["ai"] for x in rows]
    panel = [p for a in ai for p in a["providers"]]
    firms = zip(*(a["providers"] for a in ai), strict=True)
    series = [[p["profit"] for p in firm] for firm in firms]
    components = list(zip(*(decompose(w, a) for a in ai), strict=True))
    fields = ("revenue", "cost", "depreciation", "profit", "investment", "payout")
    amounts = {k: sum(a[k] for a in ai) / 100 for k in fields}
    used = sum(a["used"] for a in ai)
    return dict(
        **amounts,
        sold_surplus=sum(components[0]), idle_dep=sum(components[1]),
        vintage_dep=sum(components[2]), price=amounts["revenue"] / used,
        book_break_even=(amounts["cost"] + amounts["depreciation"]) / used,
        margin_pct=100 * amounts["profit"] / amounts["revenue"],
        load_pct=100 * used / sum(a["capacity"] for a in ai),
        weeks=used / len(ai), end_capacity=ai[-1]["capacity"],
        end_cash=ai[-1]["closing"]["cash"] / 100,
        end_stock=ai[-1]["closing"]["stock"] / 100,
        loss_quarters=sum(a["profit"] < 0 for a in ai),
        industry_streak=longest([a["profit"] for a in ai]),
        firm_streak=fmean(map(longest, series)),
        firm_loss_pct=100 * fmean(p["profit"] < 0 for p in panel),
        negative_cashflow_count=sum(p["revenue"] < p["cost"] for p in panel),
        loss_investment=sum(p["investment"] for p in panel if p["profit"] < 0) / 100,
        sales_pct=100 * sum(x["groups"]["firms"]["sales"] for x in rows)
        / sum(j["cap"] for x in rows for j in x["order_book"]),
    )


def project_values(w, rows, seed, side):
    """Fixed realized quotes, full use, one physical unit. No feedback to decisions."""
    paths = [r["ai"]["providers"] for r in rows]
    survival = 1 - w["wear"]
    discount = 1 + w["hurdle"]
    # The original 20-quarter run allows investment only through quarter 19.
    for t, providers in enumerate(paths[:19]):
        for p in providers:
            if not p["investment"]:
                continue
            require(p["investment"] == p["quick"], "project delay")
            unit = 100 * w["unit_cost"] / p["hardware"]
            value = 0
            for h in range(1, 9):
                b = paths[t + h][p["id"]]
                spread = (b["fee"] - b["operating"]) * b["algorithm"]
                value += spread * survival ** (h - 1) / discount**h / unit
            book = (survival / discount) ** 8
            replacement = book * p["hardware"] / b["hardware"]
            yield dict(
                seed=seed, side=side, quarter=t + 1, firm=p["id"],
                amount=p["investment"] / 100, service_pv=value,
                book_npv=value + book - 1, replacement_npv=value + replacement - 1,
            )


def firm_spells(rows, seed, side):
    for i in range(3):
        firm = [x["ai"]["providers"][i] for x in rows]
        profits = [p["profit"] for p in firm]
        yield dict(
            seed=seed, side=side, firm=i,
            streak20=longest(profits[:20]), streak40=longest(profits),
            profit20=sum(profits[:20]) / 100,
            profit21_40=sum(profits[20:]) / 100,
            profit31_40=sum(profits[30:]) / 100,
            cash20=firm[19]["closing"]["cash"] / 100,
        )


def run(name, case, side, law):
    w = case["worlds"][0] | CASES[name]
    path = case["paths"][side]
    result = replay(name, w, path, law)
    require(
        result["status"] == "FEASIBLE" and len(result["rows"]) == len(path),
        name, side, len(path),
    )
    return w, result["rows"]


def main():
    with (OUT / "paths.csv").open() as f:
        archive = {
            (r["arm"], int(r["seed"]), int(r["side"])): r
            for r in csv.DictReader(f) if r["group"] == "slack"
        }
    law = policy()
    records, spells, projects = [], [], []
    windows = [(1, 5), (6, 10), (11, 15), (16, 20), (21, 40), (31, 40), (40, 40), (1, 40)]
    for seed in GROUPS["slack"]:
        settings = dict(pooled=0, ai_pooled=0, **REGIMES["slack"])
        short = generate("technology", seed, horizon=20, **settings)
        long = generate("technology", seed, horizon=40, **settings)
        for side in (0, 1):
            w, extended = run("v51", long, side, law)
            ids = dict(seed=seed, side=side)
            for start, end in windows:
                m = summarize(w, extended[start - 1:end])
                records.append(dict(arm="v51", **ids, period=f"{start}-{end}", **m))
            projects.extend(project_values(w, extended, seed, side))
            spells.extend(firm_spells(extended, seed, side))

            for name in CASES:
                w, rows = run(name, short, side, law)
                m = summarize(w, rows)
                if name in ARMS:
                    old = archive[name, seed, side]
                    for key in ("price", "profit", "investment", "end_cash", "margin_pct"):
                        require(isclose(m[key], float(old[key]), abs_tol=1e-7),
                                name, seed, side, key)
                if name == "v51":
                    require(
                        all(r["ai"] == x["ai"] for r, x in zip(rows[:19], extended[:19], strict=True)),
                        seed, side, "pre-terminal supplier path",
                    )
                    require(
                        rows[19]["ai"]["profit"] == extended[19]["ai"]["profit"],
                        seed, side, "profit across horizons",
                    )
                records.append(dict(arm=name, **ids, period="1-20", **m))

    save("slack_projects.csv", projects)
    save("slack_spells.csv", spells)
    keys = ("arm", "period", "side")
    combined = [dict(r, side="both") for r in records]
    save("slack_summary.csv", list(means(records + combined, keys)))


if __name__ == "__main__":
    main()
