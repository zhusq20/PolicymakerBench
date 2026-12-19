"""Shared deterministic I/O and simulation for v3.1."""
import csv
import hashlib
import json
from pathlib import Path
from statistics import fmean

from env_v3_1.engine import submission
from env_v3_1.audit import audit, require
from env_v3_1.score import evaluate, pooled

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def encode(x):
    return json.dumps(x, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def dump(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)+"\n")


def save(path, rows):
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, list(dict.fromkeys(k for x in rows for k in x)))
        writer.writeheader()
        writer.writerows(rows)


def read(path):
    with path.open() as f:
        return list(csv.DictReader(f))


def digest(x):
    return hashlib.sha256(encode(x).encode()).hexdigest()


def simulate(c, source, profile="legacy", *, freeze=None, revise=None):
    world = c["worlds"][0]
    paths = submission(source, world, c["paths"], profile=profile, freeze=freeze, revise=revise)
    for r in paths:
        audit(world, r, profile)
    value = evaluate(world, paths, profile)
    if value:
        require(all(len(r["rows"]) == len(c["paths"][0]) for r in paths), "truncated")
        require(pooled(paths) == value, "online vs ledger")
        require(paths[0]["rows"][:5] == paths[1]["rows"][:5], "early divergence")
    return value, paths


def describe(paths):
    out = dict(slow=paths[0]["status"], fast=paths[1]["status"],
               stop_slow=paths[0].get("q"), stop_fast=paths[1].get("q"))
    if any(x["status"]!="FEASIBLE" for x in paths):
        return out
    rows = [r for x in paths for r in x["rows"]]
    return dict(**out, jobs=fmean(r["employment"] for r in rows),
                hours=fmean(p["hours"] for r in rows for p in r["households"][:20]),
                willing_unmatched=fmean(r["failed"] for r in rows),
                consumption=fmean(r["consumption"]/(22*1300) for r in rows),
                output=fmean(r["net_output"]/100 for r in rows),
                max_debt=max((r["budget"]["debt"]+r["budget"]["due"])/100 for r in rows),
                repriced=sum(any(d is not None and d!=0 for _,_,d in r["changes"]) for r in rows),
                worst_utility=min(r["utility"] for r in paths), slow_u=paths[0]["utility"],
                fast_u=paths[1]["utility"])
