"""Independently reconstruct valuations, then build the offline policy comparison."""
import csv
import gzip
import json
import math
from collections import defaultdict
from itertools import combinations
from statistics import fmean

from env_v2.score import ranks
from .audit import require
from .experiment import digest, encode, write_csv
from .scenarios import generate
from .values import OUT, LAWS, PROFILES, REGIMES, SEEDS, fingerprint

NAMES = {
    "current":"现行税制", "fund":"公共基金", "adaptive":"技术加速后入股",
    "tax":"提高股息税", "tax_fund":"股息税＋基金", "c3_auto":"原综合政策",
    "cash":"工资和股息税返还", "floor":"无薪补助 450", "safety":"无薪补助 700",
    "jobs":"保岗与协同补贴", "short":"低周薪补贴", "levy":"无人服务税＋股息税",
}


def metrics(rows, ids):
    # Sufficient statistics averaged over residents and discounted quarters.
    terms = defaultdict(float)
    denominator = sum(.99**t for t in range(len(rows))) * len(ids)
    for t,row in enumerate(rows):
        weight = .99**t / denominator
        for i in ids:
            raw, exit_value, hours, seeking, switched = row["people"][i]
            require(not seeking or hours == 0, "searching during paid work")
            x = (raw + exit_value)/1300000
            l = 1-hours/40
            terms["c"] += weight*math.log(x)
            terms["ordinary"] += weight*math.log(raw/1300000)
            terms["sqrt"] += weight*math.sqrt(x)
            terms["inverse"] += weight/x
            terms["free"] += weight*l
            terms["concave"] += weight*math.sqrt(l)
            terms["search"] += weight*seeking
            terms["fade"] += weight*seeking*max(0,min(1,(1.8-row["eta"])/.8))
            terms["switch"] += weight*switched
    return dict(terms)


def welfare(m, p, flow=False, autonomous=1):
    # autonomous is the share of unsuccessful applicants' time valued as leisure.
    if p.sigma == 1:
        c, moment = m["ordinary" if flow else "c"], 1
    elif p.sigma == .5:
        c, moment = 2*(m["sqrt"]-1), m["sqrt"]
    elif p.sigma == 2:
        c, moment = 1-m["inverse"], m["inverse"]
    else:
        raise ValueError(p)
    free = m["free" if p.leisure_power==1 else "concave"] - (1-autonomous)*m["search"]
    u = math.log(1000)+c+p.alpha*free-p.penalty*m["fade" if p.fade_at else "search"]-p.kappa*m["switch"]
    return u,moment


def read():
    require(fingerprint(OUT) == json.loads((OUT/"manifest.json").read_text()), "valuation manifest")
    with (OUT/"scores.csv").open() as stream:
        scores = {(r["regime"],int(r["seed"]),r["policy"],r["future"],r["profile"]): r
                  for r in csv.DictReader(stream)}
    pairs = defaultdict(list)
    low = {}
    for seed in SEEDS:
        w = generate("technology",seed)["worlds"][0]
        low[seed] = list(range(12,20)) + [min(range(12),key=w["old"].__getitem__)]
    with gzip.open(OUT/"allocations.jsonl.gz") as stream:
        for line in stream:
            row = json.loads(line)
            seed = row["seed"]
            key = row["regime"],seed,row["policy"]
            valid = row["status"]=="FEASIBLE"
            group = [metrics(row["rows"],ids) for ids in (range(22),low[seed])] if valid else None
            pairs[key].append(group)
            trace = digest(line.strip())
            for name,p in PROFILES.items():
                r = scores.pop((*key,row["future"],name))
                require(r["trace"]==trace and r["status"]==row["status"],"allocation")
                if valid:
                    for m,k,j in zip(group,("utility","bottom"),("moment","bottom_moment")):
                        u,moment = welfare(m,p,name=="flow_only")
                        require(abs(u-float(r[k]))<1e-10 and abs(moment-float(r[j]))<1e-10, k,key,name)
    require(not scores, "unmatched scores")
    result = []
    for regime in REGIMES:
        for seed in SEEDS:
            data = {}
            for law in LAWS:
                pair = pairs[regime,seed,law]
                require(len(pair)==2,"pair")
                if all(pair):
                    data[law] = [{k:(a[k]+b[k])/2 for k in a} for a,b in zip(*pair)]
            result.append(dict(seed=seed, regime=regime, data=data))
    return result


def autonomy_table(cases):
    for scope in ("all",*REGIMES):
        tasks = [c["data"] for c in cases if scope in ("all",c["regime"])]
        for fraction in (0,.25,.5,.75,1):
            p = PROFILES["time"]
            scores = [{k:welfare(v[0],p,autonomous=fraction)[0] for k,v in x.items()} for x in tasks]
            positions = [ranks({k:s.get(k) for k in LAWS}) for s in scores]
            means = {k:fmean(x[k] for x in positions) for k in LAWS}
            order = ranks({k:-v for k,v in means.items()})
            for k in LAWS:
                effects = [s[k]-s["current"] for s in scores if k in s]
                yield dict(scope=scope, autonomous=fraction, policy=k, place=order[k],
                           mean_rank=means[k], n=len(effects),total=len(tasks),
                           cev=100*math.expm1(fmean(effects)) if effects else None)



def head_to_head():
    with (OUT/"tasks.csv").open() as stream:
        tasks = {(x["regime"],int(x["seed"]),x["profile"],x["policy"]):
                 float(x["utility"]) if int(x["feasible"]) else None
                 for x in csv.DictReader(stream)}
    for scope in ("all",*REGIMES):
        cases = [(r,s) for r in REGIMES if scope in ("all",r) for s in SEEDS]
        for profile in PROFILES:
            for a,b in combinations(LAWS,2):
                diffs = []
                for reg,seed in cases:
                    x,y = [tasks[reg,seed,profile,k] for k in (a,b)]
                    if x is not None and y is not None:
                        diffs.append(x-y)
                yield dict(scope=scope,profile=profile,a=a,b=b,total=len(cases),n=len(diffs),
                           wins=sum(d>0 for d in diffs),losses=sum(d<0 for d in diffs),
                           ties=sum(d==0 for d in diffs))


if __name__ == "__main__":
    cases = read()
    pairs = list(head_to_head())
    write_csv(OUT.parent/"pairwise.csv",pairs,list(pairs[0]))
    rows = list(autonomy_table(cases))
    write_csv(OUT.parent/"autonomy.csv",rows,list(rows[0]))
    template = (OUT.parent/"protocol/explorer.html").read_text()
    payload = dict(names=NAMES,cases=cases)
    (OUT.parent/"policy.html").write_text(template.replace("/*PAYLOAD*/",encode(payload).decode()))
    print("All allocations and scores verified", len(cases), "paired tasks")
