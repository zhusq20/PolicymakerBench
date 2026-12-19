"""Score only sealed law objects. Never call a model or optimize a policy here."""

import json
import math
import sys
import tempfile
from random import Random
from statistics import fmean
from pathlib import Path
from env_v2.score import board, compare_feedback, aggregate, cev, summarize
from env_v2_2.engine import paired, replay
from env_v2_2.experiment import compressed, export_csv, read_lock, encode, digest, save
from env_v2_2.law import Law, InvalidLaw
from env_v2_2.analysis.study import incidence
from .trial import HERE, MODELS, DRAW, read, sha, records, answers, notes, verify

OUT = HERE / "results"
FUTURES = {"both": (0, 1), "slow": (0,), "fast": (1,)}
JOINT = ("output", "employment", "bottom", "utility")


def details(w, r):
    rows = r["rows"]
    d = incidence(w, r)
    d.update(
        quarters=len(rows),
        stop=r.get("q"),
        reason=r.get("reason"),
        no_credit=r.get("no_credit_status"),
    )
    if not rows:
        return d
    d["peak_debt"] = max(q["budget"]["debt"] for q in rows) / 100
    if r["status"] != "FEASIBLE":
        return d
    if len(rows) != 20:
        raise ArithmeticError("quarters")
    for row in rows:
        for p in row["households"]:
            expected = (
                sum(
                    p[k]
                    for k in [
                        "wages",
                        "home",
                        "dividend",
                        "transfer",
                        "rebate",
                        "paid_claim",
                    ]
                )
                - p["dividend_tax"]
                - p["wage_tax"]
                - p["claim"]
            )
            if (
                p["resources"] != expected
                or p["opening"] + expected != p["savings"] + p["consumption"]
            ):
                raise ArithmeticError("household")
    d.update(
        changed=sum(bool(q["changes"]) for q in rows),
        hours=fmean(sum(p["hours"] for p in q["households"]) for q in rows),
        training=fmean(len(q["courses"]) for q in rows),
        levies=fmean(q["groups"]["firms"]["levy"] for q in rows) / 100,
        subsidy=fmean(q["groups"]["firms"]["subsidy"] for q in rows) / 100,
        revenue=fmean(q["budget"]["revenue"] for q in rows) / 100,
        # Exclude household production for the additional market-sector ratio.
        market=d["output"] - 22 * d["all_home"],
    )
    for k in (
        "failed",
        "inactive",
        "part_time",
        "fallback",
        "tech_output",
        "rentals",
        "tuition_grants",
        "imports",
    ):
        d[k] = fmean(q[k] for q in rows) / (
            100 if k in ("tech_output", "rentals", "tuition_grants", "imports") else 1
        )
    for k in ("low", "capital", "other", "all"):
        if not math.isclose(
            d[k + "_resources"],
            sum(
                d[k + "_" + v]
                for v in ("net_wage", "dividend", "benefit", "rebate", "home")
            ),
            abs_tol=1e-7,
        ):
            raise ArithmeticError("components")
    return d


def run(cases, laws, out):
    policies = read_lock()["policies"]
    controls = policies["controls"] | policies["technology"]
    result = {}
    with (out / "ledger.jsonl.gz").open("xb") as raw, compressed(raw) as stream:
        for b, case in cases.items():
            w = case["worlds"][0]
            pairs = result[b] = {}

            def simulate(m, src, primary=False, **kw):
                paths = pairs[m] = []
                for j, shocks in enumerate(case["paths"]):
                    uid = f"{b}/{m}/{j}"
                    try:
                        law = Law(src)
                    except InvalidLaw as exc:
                        r = dict(status="INVALID", reason=str(exc), rows=[])
                    else:
                        r = (paired if primary else replay)(
                            w, shocks, law, path=uid, **kw
                        )
                    rec = encode(dict(id=uid, **r)).encode()
                    if primary:
                        stream.write(rec + b"\n")
                    paths.append(dict(**details(w, r), trace=digest(rec)))
                aggregate(paths)

            for name, src in controls.items():
                simulate(name, src, True)
            simulate("current.off", controls["current"], technology=False)
            for m in MODELS:
                src = laws[b, m]
                simulate(m, src, True)
                simulate(m + ".off", src, technology=False)
                simulate(m + ".frozen", src, freeze=5)
                for k, v in json.loads(controls["current"]).items():
                    ablated = encode(json.loads(src) | {k: v})
                    simulate(m + "." + k, ablated)
    return result


def combine(pair, ii):
    paths = [pair[i] for i in ii]
    if not all(p["status"] == "FEASIBLE" for p in paths):
        return
    x = {
        k: fmean(p[k] for p in paths)
        for k, v in paths[0].items()
        if isinstance(v, (float, int))
    }
    x["individual"] = [
        fmean(col) for col in zip(*(p["individual"] for p in paths), strict=True)
    ]
    x["low_ids"] = paths[0]["low_ids"]
    x["per_hour"] = x["market"] / (13 * x["hours"]) if x["hours"] else None
    return x


def diff(a, b):
    if a is None or b is None:
        return {}
    delta = {
        k: v - b[k]
        for k, v in a.items()
        if type(v) in (int, float) and b[k] is not None
    }
    losses = [x < y for x, y in zip(a["individual"], b["individual"], strict=True)]
    delta.update(
        joint=int(all(delta[k] > 0 for k in JOINT)),
        harmed=sum(losses),
        low_harmed=sum(losses[i] for i in a["low_ids"]),
    )
    return delta


def bootstrap(rows):
    rng = Random(22817)
    split = [
        [v for b, v in rows.items() if DRAW[b][0] == kind]
        for kind in ("technology", "ordinary")
    ]
    if not rows:
        return None
    sims = sorted(
        cev(fmean(y for group in split for y in rng.choices(group, k=len(group))))
        for _ in range(5000)
    )
    return [sims[124], sims[4874]]


def analyze(paths, laws, codes, out):
    tables = {}
    for kind in ("all", "technology", "ordinary"):
        tasks = {b: p for b, p in paths.items() if kind in ("all", DRAW[b][0])}
        for slow in (0.5, 0.75, 0.25):
            t = tables[f"{kind}_{slow}"] = board(tasks, MODELS, (slow, 1 - slow))
            if slow == 0.5:
                for row in t["shared"]:
                    a, b = row["a"], row["b"]
                    x = {
                        key: s[a] - s[b]
                        for key, task in t["tasks"].items()
                        if (s := task["scores"])[a] is not None and s[b] is not None
                    }
                    row.update(
                        ci=bootstrap(x),
                        wins=sum(v > 0 for v in x.values()),
                        losses=sum(v < 0 for v in x.values()),
                    )
    save(out / "board.json", tables)
    primary = tables["all_0.5"]["tasks"]
    contrasts = []
    data = []
    policies = []
    diagnostic = []
    with (out / "paths.jsonl.gz").open("xb") as raw, compressed(raw) as stream:
        for b, p in paths.items():
            for name, pair in p.items():
                for j, x in enumerate(pair):
                    stream.write(
                        encode(dict(b=b, name=name, j=j, **x)).encode() + b"\n"
                    )
            for f, ii in FUTURES.items():
                val = {m: combine(pair, ii) for m, pair in p.items()}
                for m in [
                    *MODELS,
                    "optimized",
                    "simple",
                    "uniform",
                    "auto",
                    "constant",
                    "current",
                ]:
                    a = val[m]
                    row = dict(
                        case=b,
                        kind=DRAW[b][0],
                        name=m,
                        future=f,
                        feasible=int(a is not None),
                    )
                    if a:
                        row.update(
                            {k: v for k, v in a.items() if not isinstance(v, list)}
                        )
                    data.append(row)
                    refs = {
                        "current": "current",
                        "optimized": "optimized",
                        "auto": "auto",
                    }
                    if m in MODELS:
                        refs.update(
                            {
                                k: m + "." + k
                                for k in (
                                    "purchase",
                                    "person",
                                    "employer",
                                    "owner",
                                    "off",
                                    "frozen",
                                )
                            }
                        )
                    if m == "current":
                        refs["off"] = "current.off"
                    for key, ref in refs.items():
                        d = diff(a, val[ref])
                        contrasts.append(
                            dict(
                                case=b,
                                kind=DRAW[b][0],
                                name=m,
                                future=f,
                                ref=key,
                                ok=int(bool(d)),
                                **d,
                            )
                        )
            for m in MODELS:
                h, note = codes[b, m]
                d = compare_feedback(
                    dict(
                        auto=aggregate(p[m]),
                        constant=aggregate(p["constant"]),
                        frozen=aggregate(p[m + ".frozen"]),
                    ),
                    0.5,
                )
                if DRAW[b][0] == "technology":
                    diagnostic.append(dict(case=b, name=m, **d))
                policies.append(
                    dict(
                        case=b,
                        name=m,
                        code=h,
                        rank=primary[b]["ranks"][m],
                        score=primary[b]["scores"][m],
                        slow=p[m][0]["status"],
                        fast=p[m][1]["status"],
                        stop_slow=p[m][0]["stop"],
                        stop_fast=p[m][1]["stop"],
                        **{
                            k: json.loads(laws[b, m]).get(k, "")
                            for k in ("purchase", "employer", "person", "owner")
                        },
                        note=note,
                    )
                )
    for name, rows in (
        ("policies", policies),
        ("levels", data),
        ("contrasts", contrasts),
        ("feedback", diagnostic),
    ):
        export_csv(out / (name + ".csv"), rows)
    summary = []
    for kind in ("all", "technology", "ordinary"):
        for name, f, ref in sorted(
            set((r["name"], r["future"], r["ref"]) for r in contrasts)
        ):
            rr = [
                r
                for r in contrasts
                if kind in (r["kind"], "all")
                and r["name"] == name
                and r["future"] == f
                and r["ref"] == ref
            ]
            valid = [r for r in rr if r["ok"]]
            z = dict(
                kind=kind, name=name, future=f, ref=ref, n=len(valid), total=len(rr)
            )
            if valid:
                z["n_per_hour"] = sum("per_hour" in r for r in valid)
                for k, v in max(valid, key=len).items():
                    if k == "ok" or not isinstance(v, (int, float)):
                        continue
                    z[k] = fmean(r[k] for r in valid if k in r)
                    if k in JOINT:
                        z[k + "_wins"] = sum(r[k] > 0 for r in valid)
                z.update(
                    cev=cev(z["utility"]),
                    low_cev=cev(z["bottom"]),
                    capital_cev=cev(z["capital_utility"]),
                    count=sum(r["joint"] for r in valid),
                )
            ci = summarize(
                [dict(passed=r.get("joint", 0), feasible=r["ok"]) for r in rr], []
            )["wilson95"]
            summary.append(z | dict(lb=ci[0], ub=ci[1]))
    export_csv(out / "summary.csv", summary)


def main(action):
    verify()
    if read("answers.json") != answers() or read("notes.json") != notes():
        raise ValueError("tampered")
    labels = read("labels.json")
    if set(labels) != set(notes()) or len(labels) != len(DRAW) * len(MODELS):
        raise ValueError("missing annotation")
    laws, codes = {}, {}
    for b, m, h, src, note in records():
        laws[b, m] = src
        codes[b, m] = labels[h[:12]], note

    def manifest(folder):
        return {
            x.name: sha(x)
            for x in [
                *folder.iterdir(),
                HERE / "labels.json",
                HERE / "answers.json",
                HERE / "sample.json",
                Path(__file__),
            ]
            if x.name != "manifest.json"
        }

    with tempfile.TemporaryDirectory() as tmp:
        if action == "build":
            OUT.mkdir()
            folder = OUT
        elif action == "verify":
            if read(OUT / "manifest.json") != manifest(OUT):
                raise ValueError("stored files differ")
            folder = Path(tmp)
        else:
            raise ValueError(action)
        paths = run(read("inputs.json"), laws, folder)
        analyze(paths, laws, codes, folder)
        if action == "build":
            save(OUT / "manifest.json", manifest(OUT))
        elif manifest(folder) != read(OUT / "manifest.json"):
            raise ValueError("replay mismatch")
        print(action, len(paths), sum(len(x) * 2 for x in paths.values()), "paths")


if __name__ == "__main__":
    main(sys.argv[1])
