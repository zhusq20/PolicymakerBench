"""Replay only sealed laws on acceptance cases. Use development cases for ablations."""

import csv
import gzip
import json
import math
from collections import defaultdict
from itertools import product
from statistics import fmean

from env_v2.score import cev
from env_v2_1.engine import replay
from env_v2_1.experiment import OUT, manifest, read_lock
from env_v2_1.law import SPEC, Law, employer, policy
from env_v2_1.scenarios import FORK, generate

WEIGHTS = [SPEC["discount"] ** t for t in range(SPEC["quarters"])]
WEIGHTS = [x / sum(WEIGHTS) for x in WEIGHTS]


def average(rows):
    return {k: fmean(r[k] for r in rows) for k in rows[0]}


def flows(p):
    # All technology policies have equal taxes. Negative personal payments
    # are wage surcharges. The remainder of tax comes from dividends.
    basic = round(SPEC["base_tax"] * p["wages"])
    return dict(
        net_pay=p["wages"] - basic + min(0, p["transfer"]),
        benefit=max(0, p["transfer"]),
        home=p["home"],
        net_dividend=p["dividend"] - p["tax"] + basic,
        rebate=p["rebate"],
    )


def resident(p):
    money = flows(p)
    assert sum(money.values()) == p["income"] + p["rebate"]
    c = p["consumption"]
    final = c + p["settlement"]
    utility = dict(
        log_c=math.log(final / (100 * SPEC["weeks"])),
        leisure=SPEC["leisure"] * (1 - p["hours"] / 40),
        search=-SPEC["unemployment"] * p["searching"],
        switch=-SPEC["switch"] * p["switched"],
    )
    return dict(**money, c=c, final=final, **utility, u=sum(utility.values()))


def detail(world, a, b):
    bottom = sorted(range(20), key=lambda i: (i < world["initial"], world["old"][i]))[:9]
    groups = dict(
        all=range(22), bottom=bottom, others=sorted(set(range(20)) - set(bottom)), owners=[20, 21]
    )
    periods = {"full": range(20), "before": range(6), "after": range(6, 20)}
    result = {}
    for period, times in periods.items():
        econ = defaultdict(float)
        for t in times:
            for sign, row in [(1, a[t]), (-1, b[t])]:
                for key in (
                    "employment",
                    "machines",
                    "assisted",
                    "net_output",
                    "rentals",
                    "imports",
                    "output",
                    "depreciation",
                    "consumption",
                ):
                    econ[key] += (
                        sign
                        * row[key]
                        / len(times)
                        / (1 if key in ("employment", "machines", "assisted") else 100)
                    )
                for key in ("profit", "payout", "retained", "subsidy", "levy", "wages", "sales"):
                    econ[key] += sign * row["groups"]["firms"][key] / len(times) / 100
                for key in ("revenue", "spend", "rebate", "interest"):
                    econ[key] += sign * row["budget"][key] / len(times) / 100
        result[period] = dict(economy=econ)
        for group, ids in groups.items():
            g = defaultdict(float)
            for i in ids:
                u = 0
                for t in times:
                    x, y = a[t]["residents"][i], b[t]["residents"][i]
                    r, s = resident(x), resident(y)
                    state = str(int(x["hours"] > 0)) + str(int(y["hours"] > 0))
                    g[state] += 1
                    u += WEIGHTS[t] * (r["u"] - s["u"])
                    g["u_" + state] += WEIGHTS[t] * (r["u"] - s["u"]) / len(ids)
                    for key in r:
                        delta = r[key] - s[key]
                        if key in ("log_c", "leisure", "search", "switch", "u"):
                            g[key] += WEIGHTS[t] * delta / len(ids)
                        else:
                            g[key] += delta / (100 * len(times) * len(ids))
                    g["log_c_excl_settlement"] += WEIGHTS[t] * math.log(r["c"] / s["c"]) / len(ids)
                g["losers"] += int(u < 0)
            for key in ("00", "01", "10", "11"):
                g.setdefault(key, 0)
                g.setdefault("u_" + key, 0)
            # Exact split into the log of the group mean and a dispersion term.
            for t in times:

                def total(rows):
                    return sum(
                        p["consumption"] + p["settlement"]
                        for p in (rows[t]["residents"][i] for i in ids)
                    )

                g["log_mean"] += WEIGHTS[t] * math.log(total(a) / total(b))
            g["dispersion"] = g["log_c"] - g["log_mean"]
            g["jobs"] = (g["10"] - g["01"]) / len(times)
            result[period][group] = g
    for name, field in [("all", "utility"), ("bottom", "bottom")]:
        target = sum(w * (x[field] - y[field]) for w, x, y in zip(WEIGHTS, a, b, strict=True))
        assert abs(target - result["full"][name]["u"]) < 1e-12
    return result


def tools_paid(auto, constant, law):
    # At the actual wage, reprice with zero invoice. This retains hiring
    # aid and observes the employer cap. Exclude separate course payments.
    fees = defaultdict(int)
    for a, b in zip(auto[6:], constant[6:], strict=True):
        for p in a["residents"]:
            j = p["job"]
            if j is None or not a["firms"][j]["assisted"]:
                continue
            firm = a["firms"][j]
            wage = round(p["hourly"] * 40, 2) * (p["hours"] / 40)
            other = employer(law, a["read"], wage, int(p["hired"]), SPEC["weeks"])
            amount = firm["subsidy"] - other
            fees["total"] += amount
            if b["firms"][j]["assisted"]:
                fees["also_assisted"] += amount
                if b["residents"][p["uid"]]["job"] == j:
                    fees["also_same_worker"] += amount
    return fees


def acceptance(laws):
    with (OUT / "paths.csv").open() as f:
        archive = {
            (r["mandate"], r["role"], int(r["future"])): r
            for r in csv.DictReader(f)
            if r["mandate"].startswith("technology-")
        }
    comparisons = defaultdict(list)
    fees = defaultdict(int)
    seeds = []
    for case in json.loads(gzip.decompress((OUT / "inputs.json.gz").read_bytes())):
        if case["kind"] != "technology":
            continue
        w = case["worlds"][0]
        runs = {}
        for name in ("auto", "constant", "frozen"):
            law = Law(laws["auto" if name == "frozen" else name])
            for j, shocks in enumerate(case["paths"]):
                score = replay(
                    w, shocks, law, detail=True, freeze=FORK if name == "frozen" else None
                )
                old = archive[f"technology-{case['seed']}", name, j]
                assert score["law"] == old["law"] and score["status"] == old["status"] == "FEASIBLE"
                for k in ("utility", "bottom", "employment", "output", "debt"):
                    assert score[k] == float(old[k])
                runs[name, j] = score["rows"]
        for key, value in tools_paid(
            runs["auto", 1], runs["constant", 1], Law(laws["auto"])
        ).items():
            fees[key] += value
        for label, left, right in [
            ("fast_auto_vs_constant", ("auto", 1), ("constant", 1)),
            ("slow_auto_vs_constant", ("auto", 0), ("constant", 0)),
            ("fast_auto_vs_frozen", ("auto", 1), ("frozen", 1)),
            ("auto_fast_vs_slow", ("auto", 1), ("auto", 0)),
            ("constant_fast_vs_slow", ("constant", 1), ("constant", 0)),
        ]:
            comparison = detail(w, runs[left], runs[right])
            comparisons[label].append(comparison)
            if label == "fast_auto_vs_constant":
                r = comparison["full"]
                seeds.append(
                    dict(
                        seed=case["seed"],
                        pooled=w["pooled"],
                        jobs=r["all"]["jobs"],
                        output=r["economy"]["net_output"],
                        bottom_jobs=r["bottom"]["jobs"],
                        bottom_u=r["bottom"]["u"],
                        u=r["all"]["u"],
                        rebate=r["bottom"]["rebate"],
                    )
                )
    means = {
        k: {p: {g: average([x[p][g] for x in rows]) for g in rows[0][p]} for p in rows[0]}
        for k, rows in comparisons.items()
    }
    return dict(means=means, fast_auto_vs_constant=seeds, tool_aid_cents=fees)


def development(laws):
    # A 2 x 2 x 2 component check, with the fast branch's hiring credit
    # and benefit held at 15% and 300. No selection or acceptance scoring.
    dev = json.loads((OUT.parent / "protocol/development.json").read_text())
    table = defaultdict(list)
    ownership = defaultdict(list)
    for seed in dev["seeds"]["technology"]:
        case = generate("technology", seed)

        def pair(law, **changes):
            world = dict(case["worlds"][0], **changes)
            scores = [replay(world, shocks, law, logging=False) for shocks in case["paths"]]
            assert all(s["status"] == "FEASIBLE" for s in scores)
            return {
                f"{j}_{k}": s[k]
                for j, s in enumerate(scores)
                for k in ("utility", "bottom", "employment", "output")
            }

        constant = pair(Law(laws["constant"]))
        auto = pair(Law(laws["auto"]))
        for label, x, y in (
            ("original", auto, constant),
            (
                "equal_equity",
                pair(Law(laws["auto"]), pooled=1.0),
                pair(Law(laws["constant"]), pooled=1.0),
            ),
        ):
            ownership[label].append(
                {
                    k: (x[k] - y[k]) / (100 if k.endswith("output") else 1)
                    for k in x
                    if k.startswith("1_")
                }
            )
        for hire, ui, tool in product((0.06, 0.15), (200, 300), (0, 0.55)):
            law = policy(
                "0.5*(1-staff)",
                f"(0.15*hire*pay+{tool}*invoice+0.8*course) if rent<1 else ({hire}*hire*pay+0.8*course)",
                f"(300*lost if pay==0 else -0.25*pay) if rent<1 else ({ui}*lost if pay==0 else -0.25*pay)",
                "0.35*div",
            )
            scores = pair(law)
            if (hire, ui, tool) == (0.15, 300, 0):
                assert scores == constant
            if (hire, ui, tool) == (0.06, 200, 0.55):
                assert scores == auto
            row = {
                k: (v - constant[k]) / (100 if k.endswith("output") else 1)
                for k, v in scores.items()
            }
            row["equal_cev"] = cev((row["0_utility"] + row["1_utility"]) / 2)
            table[f"{hire}/{ui}/{tool}"].append(row)
    return dict(
        terms={k: average(rows) for k, rows in table.items()},
        ownership={k: average(rows) for k, rows in ownership.items()},
    )


def wages():
    bridge = json.loads((OUT / "bridge.json").read_text())
    samples = json.loads((OUT / "diagnostics.json").read_text())["samples"]
    results = {}
    for engine in ("c1", "c2"):
        scale = [v[engine] for k, v in bridge.items() if k.startswith("pay_scale-")]
        cycle = [v[engine] for k, v in bridge.items() if k.startswith("pay_cycle-")]
        results[engine] = dict(
            low_wage_jobs_P_minus_Q=fmean(
                r["paths"]["0/P"][j]["employment"] - r["paths"]["0/Q"][j]["employment"]
                for r in scale
                for j in (0, 1)
            ),
            scale_common_cev=fmean(r["result"]["common"] for r in scale),
            falling_wage_jobs_auto_minus_constant=fmean(
                r["paths"]["0/auto"][0]["employment"] - r["paths"]["0/constant"][0]["employment"]
                for r in cycle
            ),
            cycle_constant_cev=fmean(r["result"]["constant"] for r in cycle),
        )
    # The best of P and Q alone is a weaker control than the official full pool.
    results["new_laws"] = {
        k: sum(r["feasible"] and min(r["a"], r["b"]) > 1.0025 for r in samples[k])
        for k in ("pay_scale", "vacancies", "home_income")
    }
    return results


def main():
    lock = read_lock()
    assert manifest(OUT) == json.loads((OUT / "manifest.json").read_text())
    laws = lock["policies"]["technology"]
    print(
        json.dumps(
            dict(
                acceptance=acceptance(laws), development=development(laws), bridge_and_local=wages()
            ),
            indent=2,
            allow_nan=False,
        )
    )


if __name__ == "__main__":
    main()
