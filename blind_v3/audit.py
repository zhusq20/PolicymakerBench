"""Reconstruct paired welfare and ranks from the sealed resident ledger."""

import csv
import gzip
import json
import math
from collections import defaultdict
from statistics import fmean

from env_v3.audit import require
from env_v3.explore import metrics, welfare
from .trial import MODELS, PROFILES, check, hashof, read
from .evaluate import INDEX, OUT


def table(name):
    with (OUT / (name + ".csv")).open() as f:
        return list(csv.DictReader(f))


def near(a, b):
    require(math.isclose(float(a), float(b), rel_tol=1e-10, abs_tol=1e-10), a, b)


def reread():
    cases = read("inputs.json")
    evidence = {}
    paths = {
        (x["case"], x["ownership"], x["source_task"], x["model"], x["future"]): x
        for x in table("paths")
    }
    with gzip.open(OUT / "ledger.jsonl.gz") as f:
        for raw in f:
            data = json.loads(raw)
            s, o, b, m, h = (
                data[k] for k in ("case", "ownership", "source_task", "model", "future")
            )
            key = (s, o, b, m, h)
            result = data["result"]
            summary = paths.pop(key)
            require(
                summary["trace"] == hashof(result)
                and summary["status"] == result["status"],
                key,
            )
            w = cases[s][o]["worlds"][0]
            if result["status"] != "FEASIBLE":
                evidence[key] = None
                continue
            low = list(range(12, 20)) + [min(range(12), key=w["old"].__getitem__)]
            rows = [
                dict(
                    eta=r["ai"]["eta"],
                    people=[
                        [
                            p[k]
                            for k in (
                                "consumption",
                                "settlement",
                                "hours",
                                "searching",
                                "switched",
                            )
                        ]
                        for p in r["households"]
                    ],
                )
                for r in result["rows"]
            ]
            require(len(rows) == 20 and all(len(r["people"]) == 22 for r in rows), key)
            near(summary["hours"], fmean(i[2] for r in rows for i in r["people"][:20]))
            near(
                summary["jobs"], fmean(sum(p[2] > 0 for p in r["people"]) for r in rows)
            )
            near(
                summary["consumption"],
                fmean(p[0] / 1300 for r in rows for p in r["people"]),
            )
            near(
                summary["subscription"],
                sum(r["budget"]["subscription"] for r in result["rows"]) / 2000,
            )
            evidence[key] = [metrics(rows, group) for group in (range(22), low)]
    require(not paths and len(evidence) == 960, "ledger cardinality")
    return evidence


def scores(paths, s, o, b, m, p):
    both = [paths[s, o, b, m, h] for h in ("slow", "fast")]
    if any(x is None for x in both):
        return None
    return [
        tuple(
            map(
                fmean,
                zip(
                    *(welfare(x[i], PROFILES[p], p == "flow_only") for x in both),
                    strict=True,
                ),
            )
        )
        for i in (0, 1)
    ]


def run():
    check()
    paths = reread()
    tasks = table("tasks")
    groups = defaultdict(list)
    for row in tasks:
        mode, s, o, m, p = (
            row[k] for k in ("mode", "case", "ownership", "model", "profile")
        )
        b = INDEX[
            s,
            "private" if mode == "transplant" else o,
            "legacy" if mode == "revalue" else p,
        ]
        x = scores(paths, s, o, b, m, p)
        ref = scores(paths, s, o, "control", "current", p)
        near(row["valid"], int(x is not None))
        if x:
            for i, (term, moment) in enumerate(
                (("utility", "moment"), ("bottom", "bottom_moment"))
            ):
                u, v = x[i]
                near(row[term], u)
                near(row[moment], v)
                if ref:
                    gap = u - ref[i][0]
                    r = 1 - PROFILES[p].sigma
                    if r == 0 or 1 + r * gap / ref[i][1] > 0:
                        mult = (
                            math.exp(gap)
                            if r == 0
                            else (1 + r * gap / ref[i][1]) ** (1 / r)
                        )
                        near(row[term + "_cev"], 100 * (mult - 1))
        groups[mode, s, o, p].append(row)
    for key, rows in groups.items():
        require({x["model"] for x in rows} == MODELS.keys() and len(rows) == 4, key)
        valid = sorted(
            [float(x["utility"]) for x in rows if x["valid"] == "1"], reverse=True
        )
        for x in rows:
            rank = (
                4
                if x["valid"] == "0"
                else fmean(
                    i for i, u in enumerate(valid, 1) if u == float(x["utility"])
                )
            )
            near(x["rank"], rank)
    for row in table("summary"):
        chosen = [
            x
            for x in tasks
            if x["mode"] == row["mode"]
            and x["model"] == row["model"]
            and row["profile"] in ("all", x["profile"])
            and row["ownership"] in ("all", x["ownership"])
        ]
        near(row["mean_rank"], fmean(float(x["rank"]) for x in chosen))
        near(row["valid"], sum(int(x["valid"]) for x in chosen))
        near(row["first"], sum(float(x["rank"]) == 1 for x in chosen))
        near(row["total"], len(chosen))
    require(len(tasks) == 1152 and len(groups) == 288, "task cardinality")
    print("Reconciled", len(paths), "paths and", len(tasks), "two-path evaluations")


if __name__ == "__main__":
    run()
