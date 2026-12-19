"""Compare welfare criteria on the same laws and allocations. Never optimize on scores."""
import argparse
import gzip
import json
import tempfile
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from pathlib import Path
from statistics import fmean

from env_v2.score import ranks
from .audit import audit, require
from .design import CURRENT, RULES, SEEDS
from .engine import replay
from .experiment import FUTURES, digest, encode, manifest, write_csv
from .law import ROOT, policy
from .scenarios import generate
from .welfare import BASELINE, Preferences, weighted

OUT = ROOT / "values"
PROFILES = {
    "legacy": BASELINE,
    "fade": Preferences(fade_at=1.8),
    "no_search": Preferences(penalty=0),
    "time": Preferences(penalty=0, alpha=.24),
    "concave_time": Preferences(penalty=0, alpha=.24, leisure_power=.5),
    "crra_half": Preferences(sigma=.5),
    "crra_two": Preferences(sigma=2),
    "time_equal": Preferences(sigma=2, penalty=0, alpha=.24),
    "consumption": Preferences(alpha=0, penalty=0, kappa=0),
    "flow_only": BASELINE,
}
LAWS = {
    "current": CURRENT,
    **RULES,
    "cash": policy(person="-.25*pay", owner=".35*div"),
    "floor": policy(person="450*lost if pay==0 else -.25*pay", owner=".35*div"),
    "safety": policy(person="700*lost if pay==0 else -.35*pay", owner=".35*div"),
    "jobs": policy(".5*(1-staff)", ".15*pay+.8*invoice+.8*course", "-.25*pay", ".35*div"),
    "short": policy(person="(200 if pay<=.48*C else -.35*pay) if pay>0 else 250*lost",
                    owner=".35*div"),
    "levy": policy(".5*(1-staff)", owner=".35*div"),
}
REGIMES = {"concentrated": 0, "shared": 1}


def simulate(seed):
    values, ledger = [], []
    for regime, share in REGIMES.items():
        case = generate("technology", seed, pooled=share, ai_pooled=share)
        world = case["worlds"][0]
        for name, law in LAWS.items():
            for future, shocks in zip(FUTURES, case["paths"], strict=True):
                r = replay(world, shocks, law)
                audit(world, r)
                key = dict(seed=seed, regime=regime, policy=name, future=future,
                           status=r["status"])
                # Keep only what is needed for arbitrary evaluations of this allocation.
                rows = [dict(eta=x["ai"]["eta"], people=[
                    [p[k] for k in ("consumption","settlement","hours","searching","switched")]
                    for p in x["households"]]) for x in r["rows"]]
                record = encode(dict(**key, rows=rows))
                ledger.append(record+b"\n")
                key["trace"] = digest(record)
                if r["status"] == "FEASIBLE":
                    key.update(jobs=r["employment"], output=r["output"]/100,
                               hours=fmean(p[2] for x in rows for p in x["people"][:20]),
                               failed=fmean(x["failed"] for x in r["rows"]),
                               inactive=fmean(x["inactive"] for x in r["rows"]),
                               consumption=fmean(p[0]/1300 for x in rows for p in x["people"]))
                for title, pref in PROFILES.items():
                    score = pref.evaluate(world, r, liquidation=title!="flow_only")
                    if score and title == "legacy":
                        require(all(score[k] == r[k] for k in score), "baseline score")
                    values.append(dict(**key, profile=title, **(score or {})))
    return values, gzip.compress(b"".join(ledger), compresslevel=4, mtime=0)


def tables(data):
    idx = {(x["regime"],x["seed"],x["policy"],x["future"],x["profile"]):
           x if x["status"]=="FEASIBLE" else None for x in data}
    tasks, summary, switches = [], [], []
    for scope in ("all", *REGIMES):
        cases = [(regime,s) for regime in REGIMES if scope in ("all",regime) for s in SEEDS]
        reference = {}
        for title, pref in PROFILES.items():
            scores, places = {}, {}
            for reg,s in cases:
                vals = {name: weighted([idx[reg,s,name,f,title] for f in FUTURES],[.5,.5])
                        for name in LAWS}
                pos = ranks({name: x and x["utility"] for name,x in vals.items()})
                scores[reg,s], places[reg,s] = vals,pos
                if scope == "all":
                    for name in LAWS:
                        tasks.append(dict(regime=reg, seed=s, profile=title, policy=name,
                                          rank=pos[name], feasible=int(vals[name] is not None),
                                          **(vals[name] or {})))
            if title == "legacy":
                reference = places
            def top(p):
                return {k for k in p if p[k] == 1}
            flipped = [t for t in cases if top(places[t]) != top(reference[t])]
            avg = {name:fmean(p[name] for p in places.values()) for name in LAWS}
            order = ranks({k:-v for k,v in avg.items()})
            switches.append(dict(scope=scope, profile=title, total=len(cases), changed=len(flipped),
                                 winner="|".join(k for k in LAWS if order[k]==1)))
            for name in sorted(LAWS,key=avg.get):
                common = [(x[name],x["current"]) for x in scores.values()
                          if x[name] and x["current"]]
                result = dict(scope=scope, profile=title, policy=name, place=order[name],
                              mean_rank=avg[name], total=len(cases), valid=sum(x[name] is not None for x in scores.values()),
                              first=sum(p[name]==1 for p in places.values()), paired=len(common))
                for k,m in (("utility","moment"),("bottom","bottom_moment")):
                    result[k+"_cev"] = (pref.cev(fmean(a[k]-b[k] for a,b in common),
                                                fmean(b[m] for a,b in common)) if common else None)
                summary.append(result)
    return tasks,summary,switches


def fingerprint(dest):
    result = manifest(dest)
    result["code"]["env_v3/values.py"] = digest(Path(__file__).read_bytes())
    return result


def build(dest, jobs):
    dest.mkdir(exist_ok=True)
    config = dict(regimes=REGIMES, seeds=list(SEEDS), rules={k:v.source for k,v in LAWS.items()},
                  preferences={k:dict(**asdict(p),liquidation=k!="flow_only") for k,p in PROFILES.items()})
    (dest/"design.json").write_text(json.dumps(config,indent=2,sort_keys=True)+"\n")
    data = []
    with ProcessPoolExecutor(max_workers=jobs) as pool, (dest/"allocations.jsonl.gz").open("wb") as stream:
        for records, ledger in pool.map(simulate, SEEDS):
            data.extend(records)
            stream.write(ledger)
    tasks,summary,switches = tables(data)
    for name, rows in (("scores",data), ("tasks",tasks), ("summary",summary), ("switches",switches)):
        write_csv(dest/(name+".csv"), rows, list(dict.fromkeys(k for x in rows for k in x)))
    lock = fingerprint(dest)
    (dest/"manifest.json").write_text(json.dumps(lock,indent=2,sort_keys=True)+"\n")
    print(len(data)//len(PROFILES), "paths,", len(data), "evaluations,", len(tasks), "two-future scores")
    return lock


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action",choices=("build","verify"))
    parser.add_argument("--jobs",type=int,default=4)
    args = parser.parse_args()
    if args.action == "build":
        build(OUT,args.jobs)
    else:
        lock = json.loads((OUT/"manifest.json").read_text())
        require(lock == fingerprint(OUT), "source or output mismatch")
        with tempfile.TemporaryDirectory() as tmp:
            require(lock == build(Path(tmp),args.jobs), "replay mismatch")
        print("verified")
