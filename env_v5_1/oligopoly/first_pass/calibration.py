"""Choose technology inputs on pilot moments only, then evaluate withheld seeds."""
from pathlib import Path
from statistics import fmean, stdev
from itertools import product
import csv
import json
from env_v3.law import policy
from env_v4.experiment import market_per_hour
from env_v4.scenarios import generate
from .market import MAIN, require

HERE = Path(__file__).parent
OUT = HERE / "results"
PILOT = range(6510100,6510108)
HOLDOUT = range(6510200,6510232)
GRID = tuple(product((36,42,48,54,60), ((.05,0.),(.05,.01),(.10,.01),(.15,.01),(.20,.025))))


def save(name,rows):
    OUT.mkdir(exist_ok=True)
    with (OUT/name).open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=rows[0],lineterminator='\n')
        w.writeheader()
        w.writerows(rows)


def moments(seed,settings):
    case = generate("technology",seed,horizon=40,pooled=0,ai_pooled=0,**settings)
    w,path=case["worlds"][0],case["paths"][1]
    def run(world):
        r=MAIN.replay(world,path,policy(),detail=True)
        require(r["status"]=="FEASIBLE",seed,r["status"])
        return r["rows"]
    rows=run(w)
    fixed=run(dict(w,chip_growth=0.,software_growth=0.))
    require(rows[:5]==fixed[:5],seed,"common prefix")
    basket=[i for i in range(rows[0]["orders"]) if i!=path[0]["closure"]]
    def growth(x):
        start,end=market_per_hour(x[:4]),market_per_hour(x[-4:])
        require(start and end and min(start,end)>0,seed,"undefined productivity")
        return 100*((end/start)**(1/9)-1)
    return dict(seed=seed, automated=100*fmean(r["firms"][i]["machine"]
                for r in rows[16:20] for i in basket),
                growth_pp=growth(rows)-growth(fixed),
                jobs=fmean(r["employment"] for r in rows[:20]),
                exits=sum(a["exit"] for r in rows for a in r["ai"]["providers"]))


def summary(rows,settings):
    d=dict(**settings,n=len(rows))
    for k in ("automated","growth_pp","jobs","exits"):
        xs=[r[k] for r in rows]
        d[k]=fmean(xs)
        d[k+"_se"]=stdev(xs)/len(xs)**.5
    d["loss"]=((d["automated"]-27)/3)**2+((d["growth_pp"]-.85)/.45)**2
    return d


def main():
    grid=[]
    for init,(chip,soft) in GRID:
        settings=dict(initial_weeks=init,chip_growth=chip,software_growth=soft)
        grid.append(summary([moments(s,settings) for s in PILOT],settings))
    save("pilot.csv",grid)
    best=min(grid,key=lambda d:d["loss"])
    selected={k:best[k] for k in settings}
    print("pilot",best,flush=True)
    dest=OUT/"near.json"
    value=json.dumps(selected,sort_keys=True)+"\n"
    if dest.exists():
        require(dest.read_text()==value,"changed selection")
    else:
        dest.write_text(value)
    panel=[moments(s,selected) for s in HOLDOUT]
    save("holdout.csv",panel)
    check=summary(panel,selected)
    save("holdout_summary.csv",[check])
    print("holdout",check)


if __name__=="__main__":
    main()
