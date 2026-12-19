"""Paired provider experiments, investment accounting and conditional constraints."""

import csv
from math import floor, sqrt
from pathlib import Path
from statistics import fmean, stdev

from env_v3.law import policy
from env_v3_1.score import BASELINE
from env_v4 import audit as v4_audit
from env_v4 import engine as v4
from env_v4 import scenarios
from env_v5 import audit as v5_audit
from env_v5 import engine as v5
from env_v5.experiment import REGIMES, SEEDS, metrics

from . import engine
from .audit import audit, require
from .scenarios import configure

OUT = Path(__file__).with_name("results")
CORE = {
    "v4": {},
    "v5": {},
    "price": {"planning": "spot"},
    "plan": {"pricing": "v5"},
    "both": {},
}
EXTRA = {
    "follow": {"pricing": "follow"},
    "no_follow": {"pricing": "v5", "planning": "spot", "response": 0},
    "smooth": {"planning": "smooth"},
    "tail": {"planning": "tail"},
    "memory1": {"memory": 1},
    "memory8": {"memory": 8},
    "slow_price": {"response": 0.25},
    "fast_price": {"response": 0.75},
}
FRESH = range(5920100, 5920132)


def save(name, rows):
    OUT.mkdir(exist_ok=True)
    with (OUT / name).open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def accounts(row):
    ai = row["ai"]
    return ai.get("providers", [ai])


def diagnose(w, r):
    rows = r["rows"]
    ai = [x["ai"] for x in rows]
    # Only nonterminal quarters have a decision. Count disjoint categories
    # in order: no forecast gap, return/grid screens, room, financing, funded.
    counts = {k: 0 for k in ("no_volume", "hurdle", "room", "cash", "funded")}
    idle_rise = idle = stuck = zero = loss = overlap = 0
    negative = [0] * len(accounts(rows[0]))
    longest = 0
    for j, row in enumerate(rows[:-1]):
        group = accounts(row)
        flexible = sum(floor(a["available"] * w["finance"]) for a in group)
        overlap += min(flexible, sum(a["need"] for a in group)) - sum(
            a["internal"] for a in group
        )
        stuck += int(
            any(a["gap"] for a in group)
            and any(floor(a["available"] * w["finance"]) > a["internal"] for a in group)
        )
        for i, a in enumerate(group):
            if a["capacity"] and a["used"] < a["capacity"]:
                idle += 1
                idle_rise += int(accounts(rows[j + 1])[i]["fee"] > a["fee"])
            zero += a["used"] == 0
            loss += a["profit"] < 0
            negative[i] = negative[i] + 1 if a["profit"] < 0 else 0
            longest = max(longest, negative[i])
            raw = a.get("forecast", min(a["grid"], a["requested"]))
            demand = round(fmean(a["signals"])) if "signals" in a else raw
            supply = (
                a["surviving"] + sum(x for _, _, x in a["opening"]["projects"])
            ) * a["algorithm"]
            if not a["need"] and demand <= supply:
                key = "no_volume"
            elif not a["need"] and (
                not a["profitable"] or a.get("target", demand) <= supply
            ):
                key = "hurdle"
            elif not a["need"]:
                key = "room"
            elif a["gap"]:
                key = "cash"
            else:
                key = "funded"
            counts[key] += 1
    n = sum(counts.values())

    def dollars(k):
        return sum(a[k] for a in ai) / 100

    return {
        **metrics(r),
        "longest_loss": longest,
        "revenue": dollars("revenue"),
        "cost": dollars("cost"),
        "payout": dollars("payout"),
        "depreciation": dollars("depreciation"),
        "profit": dollars("profit"),
        "cash_end": ai[-1]["closing"]["cash"] / 100,
        "stock_end": ai[-1]["closing"]["stock"] / 100,
        "new_build": dollars("investment") - dollars("quick"),
        "subscription": dollars("subscription"),
        "q20_capacity": ai[-1]["capacity"],
        "loss_pct": 100 * loss / n,
        "zero_sales_pct": 100 * zero / n,
        "idle_rise": idle_rise,
        "idle_obs": idle,
        "mismatch_q": stuck,
        "pool_bound_per_q": overlap / (100 * (len(rows) - 1)),
        **{k + "_pct": 100 * v / n for k, v in counts.items()},
    }


def decompose(a, b):
    # Exact midpoint decomposition of P*Q with path-level transaction prices.
    qty_a, qty_b = a["used"] * 20, b["used"] * 20
    price = (a["price"] - b["price"]) * (qty_a + qty_b) / 2
    qty = (qty_a - qty_b) * (a["price"] + b["price"]) / 2
    parts = {
        "price": price,
        "volume": qty,
        "opex": b["cost"] - a["cost"],
        "dividends": b["payout"] - a["payout"],
        "cash": b["cash_end"] - a["cash_end"],
        "public": a["subscription"] - b["subscription"],
    }
    diff = a["investment"] - b["investment"]
    dep = a["depreciation"] - b["depreciation"]
    stock = a["stock_end"] - b["stock_end"]
    require(
        abs(diff - sum(parts.values())) < 1e-6 and abs(diff - dep - stock) < 1e-6,
        "cash and stock bridge",
    )
    return dict(parts, investment=diff, depreciation=dep, stock=stock)


def simulate(case, arm, options, law):
    w = case["worlds"][0]
    if arm == "v4":
        run, check = v4.replay, v4_audit.audit
    else:
        w = configure(w, **options)
        run, check = (
            (v5.replay, v5_audit.audit) if arm == "v5" else (engine.replay, audit)
        )
    pair = []
    for path in case["paths"]:
        r = run(w, path, law)
        check(w, r)
        require(r["status"] == "FEASIBLE" and len(r["rows"]) == 20, arm, r["status"])
        pair.append(r)
    require(pair[0]["rows"][:5] == pair[1]["rows"][:5], arm, "common history")
    return w, pair


def contrasts(data, seeds, group, arm, base):
    for k in data[arm, seeds[0], 0]:
        delta = []
        for seed in seeds:
            diffs = [
                data[arm, seed, side][k] - data[base, seed, side][k] for side in (0, 1)
            ]
            delta.append(
                fmean(BASELINE.cev(d) for d in diffs)
                if k in ("utility", "bottom")
                else fmean(diffs)
            )
        mean = fmean(delta)
        half = 2.040 * stdev(delta) / sqrt(len(delta))
        yield {
            "group": group,
            "arm": arm,
            "base": base,
            "metric": k + ("_cev_pct" if k in ("utility", "bottom") else ""),
            "n": len(delta),
            "mean": mean,
            "lo": mean - half,
            "hi": mean + half,
            "positive": sum(x > 0 for x in delta),
            "negative": sum(x < 0 for x in delta),
        }


def average(panel):
    return {k: round(fmean(x[k] for x in panel), 8) for k in panel[0]}


def example(row, arm):
    for i, a in enumerate(accounts(row)):
        yield {
            "arm": arm,
            "q": row["q"],
            "provider": i,
            "fee": a["fee"] / 100,
            "used": a["used"],
            "capacity": a["capacity"],
            "requested": a["requested"],
            "forecast": a.get("forecast", min(a["requested"], a["grid"])),
            "target": a.get("target"),
            "test": a["profitable"],
            "need": a["need"] / 100,
            "investment": a["investment"] / 100,
            "profit": a["profit"] / 100,
            "depreciation": a["depreciation"] / 100,
            "cash": a["closing"]["cash"] / 100,
            "compute": a["closing"]["compute"],
        }


def main():
    paths, summary, diffs, bridges, examples = [], [], [], [], []
    regimes = REGIMES | {
        "fresh_near": REGIMES["near"],
        "fresh_frontier": REGIMES["frontier"],
        "fund": REGIMES["near"] | {"build": 4, "spare": 0},
    }
    for group, preset in regimes.items():
        seeds = FRESH if group.startswith("fresh") else SEEDS
        arms = CORE | EXTRA if group in ("near", "frontier") else CORE
        law = policy(fund=".5") if group == "fund" else policy()
        data = {}
        for seed in seeds:
            case = scenarios.generate(
                "technology", seed, pooled=0, ai_pooled=0, **preset
            )
            for arm, opts in arms.items():
                w, pair = simulate(case, arm, opts, law)
                for side, r in enumerate(pair):
                    record = data[arm, seed, side] = diagnose(w, r)
                    paths.append(
                        dict(group=group, arm=arm, seed=seed, side=side, **record)
                    )
                    if (
                        group == "near"
                        and seed == seeds[0]
                        and side == 1
                        and arm in CORE
                    ):
                        for row in r["rows"]:
                            examples.extend(example(row, arm))
        for arm in arms:
            panel = [v for (k, _, _), v in data.items() if k == arm]
            summary.append(dict(group=group, arm=arm, n=len(seeds), **average(panel)))
            bases = [] if arm == "v4" else (["v4"] if arm == "v5" else ["v5"])
            if arm == "both":
                bases.extend(("price", "plan", "v4"))
            for base in bases:
                diffs.extend(contrasts(data, seeds, group, arm, base))
                pieces = [
                    decompose(data[arm, s, i], data[base, s, i])
                    for s in seeds
                    for i in (0, 1)
                ]
                bridges.append(dict(group=group, arm=arm, base=base, **average(pieces)))
        print(group, len(paths), "audited paths", flush=True)
    for name, rows in (
        ("summary", summary),
        ("paths", paths),
        ("contrasts", diffs),
        ("bridges", bridges),
        ("example", examples),
    ):
        save(name + ".csv", rows)


if __name__ == "__main__":
    main()
