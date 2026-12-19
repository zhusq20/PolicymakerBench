"""Reproducible, paired synthetic experiment. No model calls or policy selection."""
import argparse
import csv
import gzip
import hashlib
import json
import math
import platform
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import fmean, stdev

from env_v2.score import cev
from env_v2_2.analysis.study import incidence
from .audit import audit, require
from .design import SEEDS, ARMS, LONG, BASE, plan, rules
from .engine import replay
from .law import ROOT, SPEC
from .scenarios import generate, configure

OUT = ROOT / "results"
FUTURES = ("slow", "fast")
WELFARE = ("utility", "bottom", "low_flow", "low_no_search", "capital_utility")
FIELDS = ("output", "market", "employment", "failed", "inactive", "ai_fte", "labor_share",
          "ai_fill", "ai_capital", "internal", "subscription", "public_payout", "public_share",
          "last_jobs", "last_ai", "last_stock", "zero_jobs", "low_net_wage", "low_dividend",
          "low_benefit", "low_rebate", "low_home", "low_resources", "low_consumption",
          "low_ai_gross", "low_fund_gross", "low_ai_equity", "low_search", "all_consumption",
          "capital_resources", "payroll", "dividends", "ai_payout", "wage_tax", "dividend_tax",
          "peak_debt", *WELFARE)


def encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def levels(w, r):
    info = incidence(w, r)
    rows = r["rows"]
    last = rows[-1]
    low = info["low_ids"]
    def mean(fn):
        return fmean(fn(x) for x in rows)

    def household(x, k, ids=range(22)):
        return sum(x["households"][i][k] for i in ids)/100

    def ai(k):
        return mean(lambda x: x["ai"][k])/100

    # Welfare sensitivity removing only the terminal liquidation terms.
    terminal = last["households"]
    adjustment = fmean(math.log1p(terminal[i]["settlement"]/terminal[i]["consumption"])
                       for i in low)
    weights = [SPEC["discount"]**j for j in range(len(rows))]
    payroll = mean(lambda x: household(x, "wages"))
    market = info["output"] - info["all_home"]*22
    info.update(
        market=market, employment=r["employment"], payroll=payroll,
        labor_share=payroll/market, dividends=mean(lambda x: household(x, "dividend")),
        wage_tax=mean(lambda x: household(x, "wage_tax")),
        dividend_tax=mean(lambda x: household(x, "dividend_tax")),
        failed=mean(lambda x: x["failed"]), inactive=mean(lambda x: x["inactive"]),
        ai_fte=mean(lambda x: x["ai"]["used"]/13),
        ai_fill=mean(lambda x: min(x["ai"]["eligible_jobs"], x["ai"]["capacity"]//13)
                     / max(1, x["ai"]["active_jobs"])),
        ai_capital=mean(lambda x: x["ai"]["opening"]["stock"])/100,
        internal=ai("internal"), subscription=ai("subscription"),
        public_payout=ai("public_payout"), ai_payout=ai("payout"),
        public_share=last["published"]["public_share"],
        last_jobs=last["employment"], last_ai=last["ai"]["used"]/13,
        last_stock=last["ai"]["opening"]["stock"]/100,
        zero_jobs=sum(x["employment"] == 0 for x in rows),
        low_ai_gross=mean(lambda x: household(x, "ai_private", low)+household(x, "ai_public", low))/9,
        low_fund_gross=mean(lambda x: household(x, "ai_public", low))/9,
        low_ai_equity=household(last, "ai_equity", low)/9,
        low_flow=info["bottom"]-adjustment*weights[-1]/sum(weights),
        low_no_search=info["bottom"]-info["low_search"],
        peak_debt=max(x["budget"]["debt"] for x in rows)/100,
    )
    return {k: info[k] for k in FIELDS}


def simulate(seed):
    summary, records = [], []
    for horizon, names in ((20, ARMS), (40, LONG)):
        case = generate("technology", seed, horizon=horizon)
        for name in names:
            w = configure(case["worlds"][0], **(BASE | ARMS[name]))
            first = None
            for future, shocks in zip(FUTURES, case["paths"], strict=True):
                key = dict(seed=seed, horizon=horizon, arm=name, future=future)
                r = replay(w, shocks, rules(name), path=str(key))
                audit(w, r)
                if first is None:
                    first = encode(r["rows"][:5])
                else:
                    require(first == encode(r["rows"][:5]), "pre-fork", key)
                row = dict(**key, status=r["status"], quarters=len(r["rows"]),
                           trace=digest(encode(r)))
                if r["status"] == "FEASIBLE":
                    require(len(r["rows"]) == horizon, "horizon", key)
                    row.update(levels(w,r))
                summary.append(row)
                # Save full household rows for one example, quarterly aggregates for all.
                if seed != SEEDS.start:
                    for x in r["rows"]:
                        for k in ("households", "events", "changes", "read", "courses",
                                  "mismatch", "unfilled", "filled"):
                            x.pop(k)
                records.append(encode(dict(**key, result=r)) + b"\n")
    return summary, gzip.compress(b"".join(records), compresslevel=4, mtime=0)


def contrasts(rows):
    index = {(x["horizon"], x["arm"], x["future"], x["seed"]): x for x in rows}
    for h, arms in ((20, ARMS), (40, LONG)):
        tests = [(name, "fast", name, "slow") for name in arms]
        pairs = [(name, "private") for name in arms if name != "private"]
        pairs += [("tax_fund", "tax")]
        if h == 20:
            pairs += [("both_shared", "maintain_shared"), ("half_shared", "half_tasks"), ("adaptive", "fund"),
                      ("maintain", "stop"), ("both_shared", "ai_shared")]
        tests += [(a, f, b, f) for a,b in pairs for f in FUTURES]
        for a, fa, b, fb in tests:
            candidates = [(index[h,a,fa,s], index[h,b,fb,s]) for s in SEEDS]
            common = [(x,y) for x,y in candidates if x["status"] == y["status"] == "FEASIBLE"]
            row = dict(horizon=h, a=a, future_a=fa, b=b, future_b=fb,
                       total=len(candidates), n=len(common),
                       low_wins=sum(x["bottom"] > y["bottom"] for x,y in common),
                       up_low_down=sum(x["output"] > y["output"] and x["bottom"] < y["bottom"]
                                       for x,y in common))
            for k in FIELDS:
                d = [x[k]-y[k] for x,y in common]
                row[k] = fmean(d) if d else None
                if k in WELFARE:
                    row[k+"_cev"] = cev(row[k])
                if k in ("bottom", "utility", "output", "employment"):
                    row[k+"_se"] = stdev(d)/math.sqrt(len(d)) if len(d)>1 else None
            yield row


def write_csv(path, rows, columns):
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def manifest(dest):
    dependencies = [ROOT/(k+".py") for k in ("capital", "law", "production", "engine", "scenarios", "welfare", "design", "audit", "experiment")] + [ROOT/"protocol/fields.json"]
    for pkg in ("env_v2", "env_v2_2"):
        dependencies.extend(ROOT.parent/pkg/file for file in
                            ("engine.py", "scenarios.py", "market.py", "law.py", "protocol/fields.json"))
    dependencies.extend(ROOT.parent/file for file in
                        ("env_v2/score.py", "env_v2_2/analysis/study.py",
                         "data/calibration.json","data/dividends.json"))
    return dict(python=platform.python_version(),
                code={str(p.relative_to(ROOT.parent)): digest(p.read_bytes()) for p in dependencies},
                results={p.name: digest(p.read_bytes()) for p in dest.iterdir()
                         if p.name != "manifest.json" and not p.name.startswith(".")})


def build(dest, jobs):
    dest.mkdir(exist_ok=True)
    (dest/"design.json").write_text(json.dumps(plan(), indent=2, sort_keys=True)+"\n")
    rows = []
    with ProcessPoolExecutor(max_workers=jobs) as pool, (dest/"ledger.jsonl.gz").open("wb") as stream:
        for data, ledger in pool.map(simulate, SEEDS):
            rows.extend(data)
            stream.write(ledger)
    write_csv(dest/"paths.csv", rows, ["seed","horizon","arm","future","status","quarters","trace",*FIELDS])
    comparisons = list(contrasts(rows))
    write_csv(dest/"contrasts.csv", comparisons, list(comparisons[0]))
    lock = manifest(dest)
    (dest/"manifest.json").write_text(json.dumps(lock, indent=2, sort_keys=True)+"\n")
    print(len(rows), "paths,", sum(x["status"]=="FEASIBLE" for x in rows),
          "feasible,", sum(x["quarters"] for x in rows), "quarters")
    return lock


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("build","verify","sample"))
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--seed", type=int, default=SEEDS.start)
    parser.add_argument("--arm", choices=ARMS, default="fund")
    parser.add_argument("--future", choices=FUTURES, default="fast")
    parser.add_argument("--horizon", type=int, choices=(20,40), default=20)
    args = parser.parse_args()
    if args.action == "sample":
        case = generate("technology", args.seed, horizon=args.horizon, **(BASE | ARMS[args.arm]))
        w, path = case["worlds"][0], case["paths"][FUTURES.index(args.future)]
        r = replay(w, path, rules(args.arm), detail=True)
        audit(w,r)
        print(json.dumps(dict(world=w, shocks=path, law=rules(args.arm).source, result=r)))
    elif args.action == "build":
        build(OUT, args.jobs)
    else:
        lock = json.loads((OUT/"manifest.json").read_text())
        require(lock == manifest(OUT), "source or report drift")
        with tempfile.TemporaryDirectory() as tmp:
            require(lock == build(Path(tmp), args.jobs), "replay mismatch")
        print("verified")


if __name__ == "__main__":
    main()
