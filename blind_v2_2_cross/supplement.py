"""Exploratory diagnostics from existing traces only. No changes to submitted laws."""

import gzip
import json
from statistics import fmean
from itertools import combinations
from env_v2.score import cev
from env_v2_2.experiment import export_csv
from .score import table, manifest
from .registry import MODELS, DRAW, HERE, OUT, read, require


def main():
    require(manifest(OUT) == read(OUT / "manifest.json"), "result drift")
    e = HERE / "evidence"
    idx = {
        (x["b"], x["name"], x["j"]): x
        for x in map(json.loads, gzip.open(OUT / "paths.jsonl.gz", "rt"))
    }
    fail = []
    for b in DRAW:
        for m in MODELS:
            if not any(idx[b, m, j]["status"] == "DEBT_LIMIT" for j in (0, 1)):
                continue
            r = dict(case=b, name=m)
            for k in ("submitted", "purchase", "employer", "person", "owner", "off"):
                role = m if k == "submitted" else m + "." + k
                for j in (0, 1):
                    path = idx[b, role, j]
                    r[k + ("_slow" if not j else "_fast")] = (
                        path["stop"]
                        if path["status"] == "DEBT_LIMIT"
                        else path["status"]
                    )
            fail.append(r)
    export_csv(e / "stops.csv", fail)
    differences = {
        (r["case"], r["name"]): r
        for r in table("contrasts")
        if r["ref"] == "current" and r["future"] == "both" and r["ok"] == "1"
    }
    sets = [
        *combinations(MODELS, 2),
        tuple(MODELS)[:3],
        tuple(MODELS)[:4],
        tuple(MODELS),
    ]
    out = []
    for subset in sets:
        cases = [b for b in DRAW if all((b, m) in differences for m in subset)]
        for m in subset:
            r = dict(
                subset="/".join(subset), name=m, n=len(cases), cases=" ".join(cases)
            )
            if cases:
                r.update(
                    {
                        k: fmean(float(differences[b, m][k]) for b in cases)
                        for k in (
                            "utility",
                            "bottom",
                            "output",
                            "employment",
                            "per_hour",
                            "low_resources",
                            "capital_resources",
                            "hours",
                            "low_harmed",
                        )
                    }
                )
                r.update(cev=cev(r["utility"]), low_cev=cev(r["bottom"]))
            out.append(r)
    export_csv(e / "common.csv", out)
    # Only one first quarter per economy since the two futures share initial shocks.
    first = {}
    for line in gzip.open(OUT / "ledger.jsonl.gz", "rt"):
        record = json.loads(line)
        b, m, j = record["id"].split("/")
        if j != "0" or not record["rows"]:
            continue
        q = record["rows"][0]
        h = q["households"]
        budget = q["budget"]
        first[b, m] = dict(
            case=b,
            name=m,
            employment=q["employment"],
            machines=q["machines"],
            assisted=q["assisted"],
            failed=q["failed"],
            hours=sum(p["hours"] for p in h),
            net_output=q["net_output"] / 100,
            revenue=budget["revenue"] / 100,
            spend=budget["spend"] / 100,
            service=budget["service"] / 100,
            debt=(budget["debt"] + budget["due"]) / 100,
            rebate=budget["rebate"] / 100,
            dividend_tax=sum(p["dividend_tax"] for p in h) / 100,
            net_person=sum(p["transfer"] for p in h) / 100,
            employer=q["groups"]["firms"]["subsidy"] / 100,
            pay=sum(p["wages"] for p in h) / 100,
            bonus=sum(p["bonus"] for p in h) / 100,
        )
    cohort = [b for b in DRAW if (b, "Gemma") in first]
    rows = [
        first[b, m] for b in cohort for m in ("current", *MODELS) if (b, m) in first
    ]
    export_csv(e / "initial.csv", rows)


if __name__ == "__main__":
    main()
