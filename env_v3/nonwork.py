"""Post-hoc matched transition diagnostic. Do not interpret as chosen retirement."""
import gzip
import json
import math
from statistics import fmean

from .audit import require
from .experiment import write_csv
from .values import OUT, fingerprint, LAWS, REGIMES, SEEDS


def cohort():
    require(fingerprint(OUT)==json.loads((OUT/"manifest.json").read_text()),"values changed")
    allocation = {}
    with gzip.open(OUT/"allocations.jsonl.gz") as stream:
        for r in map(json.loads,stream):
            allocation[r["seed"],r["policy"],r["regime"],r["future"]] = r
    for name in LAWS:
        for seed in SEEDS:
            if any(allocation[seed,name,reg,f]["status"]!="FEASIBLE"
                   for reg in REGIMES for f in ("slow","fast")):
                continue
            for i in range(20):
                pair = {reg:[q["people"][i] for q in allocation[seed,name,reg,"fast"]["rows"]]
                        for reg in REGIMES}
                if not all(all(p[2]==40 for p in path[:5]) and all(p[2]==0 for p in path[-4:])
                           for path in pair.values()):
                    continue
                for reg, path in pair.items():
                    early,late = path[:5],path[-4:]
                    before, after = [fmean(x[0] for x in period) / 1300 for period in (early,late)]
                    def value(x, penalty):
                        return math.log(x[0]/1300)+.08*(1-x[2]/40)-penalty*x[3]-.06*x[4]
                    def improved(penalty):
                        return int(fmean(value(x,penalty) for x in late) >=
                                   fmean(value(x,penalty) for x in early))
                    yield dict(policy=name,seed=seed,uid=i,regime=reg,early=before,late=after,
                               preserved=int(after>=before),late_search=fmean(x[3] for x in late),
                               legacy=improved(.15),no_search=improved(0))


if __name__=="__main__":
    rows = list(cohort())
    write_csv(OUT.parent/"transitions.csv",rows,list(rows[0]))
    for name in LAWS:
        for reg in REGIMES:
            matches = [r for r in rows if r["regime"]==reg and r["policy"]==name]
            if matches:
                print(name,reg,len(matches),*(round(fmean(x[k] for x in matches),2)
                      for k in ("early","late","late_search")),
                      *(sum(x[k] for x in matches) for k in ("preserved","legacy","no_search")))
