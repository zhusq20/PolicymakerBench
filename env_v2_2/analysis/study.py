"""Paired mechanism and incidence checks on the sealed inputs. No policy selection."""

import gzip
import json
import math
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from statistics import fmean, stdev

from env_v2.score import aggregate, cev, compare_feedback, compare_local, summarize
from ..develop import program
from ..engine import replay
from ..experiment import OUT, PROTOCOL, read_lock, save, manifest
from ..law import Law, ROOT, SPEC
from ..scenarios import FORK, configure

OUTPUT = ROOT / "analysis"
DIVIDENDS = json.loads((ROOT.parent / "data/dividends.json").read_text())
POOLED = DIVIDENDS["share_of_adult_dividends"] * 22 / 20
REGIMES = {
    "reference": {},
    **{f"lambda{x}": dict(wage_share=x) for x in (0, 0.5, 0.75, 1)},
    **{f"equity{x}": dict(pooled=x) for x in (0, 0.5, 1)},
    "proxy": dict(pooled=POOLED),
    **{f"profit{x}": dict(profit_share=x) for x in (0.25, 0.5, 1)},
}
OFF = {k: False for k in ("raises", "training", "fallback", "matching")}
SWITCHES = {"reference": {}, **{k: {k: False} for k in OFF}, "all": OFF}


def incidence(world, path):
    if path["status"] != "FEASIBLE":
        return dict(status=path["status"])
    rows = path["rows"]
    ids = range(len(world["old"]))
    bottom = set(
        sorted(ids, key=lambda i: (i < world["initial"], world["old"][i]))[
            : round(0.4 * (len(ids) + 2))
        ]
    )
    weights = [SPEC["discount"] ** i for i in range(len(rows))]
    result = dict(
        status=path["status"],
        employment=path["employment"],
        output=path["output"] / 100,
        debt=path["debt"] / 100,
        utility=path["utility"],
        bottom=path["bottom"],
        spend=fmean(q["budget"]["spend"] for q in rows) / 100,
    )
    for k in ("machines", "assisted", "first"):
        result[k] = fmean(q[k] for q in rows)
    for k in ("first", "repeat"):
        result[k + "_aid"] = (
            fmean(
                sum(
                    p["tool_aid"]
                    for p in q["households"]
                    if p["assisted"] and p["first"] == (k == "first")
                )
                for q in rows
            )
            / 100
        )
    result["individual"] = [0.0] * 22
    for label, group in (
        ("low", bottom),
        ("other", set(ids) - bottom),
        ("capital", {20, 21}),
        ("all", set(range(22))),
    ):
        values = defaultdict(float)
        for weight, row in zip(weights, rows):
            people = [row["households"][i] for i in sorted(group)]
            c = [(p["consumption"] + p["settlement"]) / 1300 for p in people]
            w = weight / sum(weights)
            values["log_mean"] += w * math.log(fmean(c))
            for p, x in zip(people, c):
                income = dict(
                    net_wage=p["wages"] - p["wage_tax"] + min(0, p["transfer"]),
                    benefit=max(0, p["transfer"]),
                    dividend=p["dividend"] - p["dividend_tax"],
                    **{
                        k: p[k]
                        for k in (
                            "home",
                            "rebate",
                            "bonus",
                            "profit_share",
                            "resources",
                            "consumption",
                            "settlement",
                            "equity",
                        )
                    },
                )
                for key, v in income.items():
                    values[key] += v / (100 * len(group) * len(rows))
                terms = dict(
                    log_c=math.log(x),
                    leisure=0.08 * (1 - p["hours"] / 40),
                    search=-0.15 * p["searching"],
                    switch=-0.06 * p["switched"],
                )
                for k, v in terms.items():
                    values[k] += v * w / len(group)
                if label == "all":
                    result["individual"][p["uid"]] += sum(terms.values()) * w
                values["jobs"] += int(p["hours"] > 0) / len(rows)
        values["dispersion"] = values["log_c"] - values["log_mean"]
        values["utility"] = sum(values[k] for k in terms)
        if label in ("low", "all"):
            assert (
                abs(values["utility"] - path["bottom" if label == "low" else "utility"])
                < 1e-10
            )
        result.update({label + "_" + k: v for k, v in values.items()})
    result["low_ids"] = sorted(bottom)
    return result


def technology(case, lock):
    world = case["worlds"][0]
    dev = json.loads((PROTOCOL / "development.json").read_text())["trials"][
        "technology"
    ]
    x = dev["fixed"][dev["pooled"]["best"]]
    experiments = {}
    for name, regime in REGIMES.items():
        w = configure(world, **regime)
        cache = {}

        def run(src, frozen=False):
            key = src, frozen
            if key not in cache:
                cache[key] = [
                    incidence(
                        w, replay(w, s, Law(src), freeze=FORK if frozen else None)
                    )
                    for s in case["paths"]
                ]
            return cache[key]

        for version, key in (("c2", "baseline"), ("c3", "policies")):
            laws = lock[key]["technology"]
            arms = {k: run(src) for k, src in laws.items()}
            arms["frozen"] = run(laws["auto"], True)
            experiments[version + "/" + name] = arms
        if name == "reference":
            for arm, a, b in (("none", 0, 0), ("new", 0.55, 0), ("both", 0.55, 0.55)):
                src = program(x, "technology", x[:2] + [a, b] + x[4:]).source
                experiments["subsidy/" + arm] = dict(
                    auto=run(src),
                    constant=run(
                        program(x, "technology", x[:2] + [0, 0] + x[4:]).source
                    ),
                )
    return experiments


def ablate(case, lock):
    kind = case["kind"]
    outcomes = {}
    for name, settings in SWITCHES.items():
        worlds = [configure(w, **settings) for w in case["worlds"]]
        cache = {}

        def score(src, side=0, freeze=None):
            key = src, side, freeze
            if key not in cache:
                cache[key] = aggregate(
                    [
                        replay(worlds[side], s, Law(src), freeze=freeze, logging=False)
                        for s in case["paths"]
                    ]
                )
            return cache[key]

        for version, key in (("c2", "baseline"), ("c3", "policies")):
            laws = lock[key]
            if kind == "pay_scale":
                controls = laws["grid"] | laws["controls"]
                sides = [
                    {k: score(v, i) for k, v in (laws[kind] | controls).items()}
                    for i in (0, 1)
                ]
                result = compare_local(sides, controls, 0.5)
            else:
                scores = {k: score(v) for k, v in laws[kind].items()}
                scores["frozen"] = score(laws[kind]["auto"], freeze=FORK)
                result = compare_feedback(scores, 0.5)
            outcomes[version + "/" + name] = result
    return outcomes


def analyze(job):
    case, lock = job
    method = technology if case["kind"] == "technology" else ablate
    return case["kind"], case["seed"], method(case, lock)


def describe(pairs):
    valid = [(a, b) for a, b in pairs if "utility" in a and "utility" in b]
    if not valid:
        return dict(n=0)
    deltas = [
        {k: a[k] - b[k] for k in a if k not in ("status", "individual", "low_ids")}
        for a, b in valid
    ]
    means = {k: fmean(d[k] for d in deltas) for k in deltas[0]}
    terms = ("bottom", "utility", "employment", "output", "low_resources")
    deviations = {
        k: stdev(d[k] for d in deltas) / math.sqrt(len(valid))
        if len(valid) > 1
        else None
        for k in terms
    }
    gains = {k: sum(d[k] > 0 for d in deltas) for k in terms}
    return dict(
        n=len(valid),
        mean=means,
        se=deviations,
        positive=gains,
        joint=sum(
            min(d[k] for k in ("bottom", "utility", "output", "employment")) > 0
            for d in deltas
        ),
        low_losses=sum(
            a["individual"][i] < b["individual"][i]
            for a, b in valid
            for i in a["low_ids"]
        ),
        low_cev=cev(means["bottom"]),
        cev=cev(means["utility"]),
    )


def main():
    lock = read_lock()
    if manifest(OUT) != json.loads((OUT / "manifest.json").read_text()):
        raise ValueError("archive drift")
    cases = json.loads(gzip.decompress((OUT / "inputs.json.gz").read_bytes()))
    raw = {k: {} for k in ("technology", "pay_cycle", "pay_scale")}
    with ProcessPoolExecutor(max_workers=8) as pool:
        for kind, seed, result in pool.map(
            analyze, [(c, lock) for c in cases if c["kind"] in raw]
        ):
            raw[kind][seed] = result
    save(OUTPUT / "samples.json", raw)
    result = dict(institutions=REGIMES, switches=SWITCHES)
    for kind, data in raw.items():
        summary = result[kind] = {}
        for k in next(iter(data.values())):
            rows = [v[k] for v in data.values()]
            if kind != "technology":
                summary[k] = summarize(
                    rows,
                    ["a", "b", "common"]
                    if kind == "pay_scale"
                    else ["constant", "frozen"],
                )
                continue
            item = summary[k] = {}
            for i, label in enumerate(("slow", "fast")):
                item[label] = describe([(r["auto"][i], r["constant"][i]) for r in rows])
                if not k.startswith("subsidy"):
                    ref = k.split("/")[0] + "/reference"
                    item[label + "_level"] = describe(
                        [
                            (r["auto"][i], v[ref]["auto"][i])
                            for r, v in zip(rows, data.values())
                        ]
                    )
            if "frozen" in rows[0]:
                samples = [
                    compare_feedback(
                        {arm: aggregate(pair) for arm, pair in r.items()}, 0.5
                    )
                    for r in rows
                ]
                item["diagnosis"] = summarize(samples, ["constant", "frozen"])
    for i, label in enumerate(("slow", "fast")):
        result["technology"]["subsidy/new_vs_both_" + label] = describe(
            [
                (v["subsidy/new"]["auto"][i], v["subsidy/both"]["auto"][i])
                for v in raw["technology"].values()
            ]
        )
    diagnostics = json.loads((OUT / "diagnostics.json").read_text())
    for kind in raw:
        key = "c3/reference"
        computed = result[kind][key]
        if kind == "technology":
            computed = computed["diagnosis"]
        assert computed == diagnostics["summary"][kind], kind
    save(OUTPUT / "effects.json", result)


if __name__ == "__main__":
    main()
