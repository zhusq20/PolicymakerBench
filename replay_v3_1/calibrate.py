"""Supplementary, independent tests for local specialization and feedback."""
from copy import deepcopy
from itertools import product
from statistics import fmean

from env_v3.design import CURRENT, RULES
from env_v3.law import policy
from env_v3_1.scenarios import generate
from env_v3_1.score import feedback, local_pair
from .common import simulate, require, save, dump
from .challenge import governance

DEV = range(3173000,3173004)
TEST = range(3174000,3174016)
LEVELS = {"slots": (10,23), "scale": (650,1650)}


def cases(axis, seed):
    base = generate("technology",seed,pooled=0,ai_pooled=0,energy_weeks=130)
    left, right = deepcopy(base), deepcopy(base)
    for c,v in zip((left,right),LEVELS[axis],strict=True):
        c["worlds"][0][axis]=v
    for path,v in zip(base["paths"],LEVELS[axis],strict=True):
        for event in path[5:]:
            event["eta"]=1.38/1.05
            field="orders" if axis=="slots" else "wage"
            event[field] *= v/base["worlds"][0][axis]
    return left,right,base


def bank(axis):
    high = "order_index>1" if axis=="slots" else "wage>1350"
    fixed, adaptive = [], []
    for aid, tax, fund in product((0,100,200,300,400,500), (10,35), (0,1)):
        base = f"{aid}*lost if pay==0 else -.{tax}*pay"
        extra = f"{min(650,aid+250)}*lost if pay==0 else -.35*pay"
        for dest, clause in ((fixed,base),(adaptive,f"({extra}) if {high} else ({base})")):
            dest.append(policy(".5*(1-staff)",".06*hire*pay+.8*course",clause,".35*div",str(fund)).source)
    return fixed, adaptive


def develop(axis):
    fixed, auto = bank(axis)
    low,high,dynamic = zip(*(cases(axis,s) for s in DEV), strict=True)
    def matrix(worlds, laws):
        return [[simulate(c, law)[0] for c in worlds] for law in laws]
    a,b,c,d = (matrix(low,fixed),matrix(high,fixed),matrix(dynamic,fixed),matrix(dynamic,auto))
    safe = [i for i in range(len(fixed)) if all(a[i]+b[i])]
    require(safe, "no shared feasible candidate")
    def best(data,index):
        def metric(i):
            good = [x["utility"] for x in data[i] if x]
            return (len(good), fmean(good) if good else -1e9)
        return max(index,key=metric)
    return dict(safe=safe, left=fixed[best(a,safe)], right=fixed[best(b,safe)],
                common=fixed[best([x+y for x,y in zip(a,b)],safe)],
                static=fixed[best(c,range(len(fixed)))], auto=auto[best(d,range(len(auto)))])


def build(dest):
    fitted = {axis:develop(axis) for axis in LEVELS}
    dump(dest/"calibration_rules.json",fitted)
    rows = []
    for axis,cfg in fitted.items():
        for seed in TEST:
            a,b,c = cases(axis,seed)
            def pair(src):
                return (simulate(a,src)[0],simulate(b,src)[0])
            aa,ba = pair(cfg["left"])
            ab,bb = pair(cfg["right"])
            refs = dict(current=pair(CURRENT.source), c3=pair(RULES["c3_auto"].source),
                        common=pair(cfg["common"]))
            local = local_pair((aa,ab),(ba,bb),refs,"legacy")
            auto = simulate(c,cfg["auto"])[0]
            frozen = simulate(c,cfg["auto"],freeze=5)[0]
            fixed = simulate(c,cfg["static"])[0]
            dyn = feedback(auto,frozen,fixed,"legacy")
            sequential = governance(c,cfg["auto"])
            rows.append(dict(axis=axis,seed=seed,**{"local_"+k:v for k,v in local.items()},
                             **dyn,**sequential))
    save(dest/"calibration.csv",rows)
