"""Select on development only, with full feasibility and the original dual-comparison rule."""
from collections import defaultdict
from statistics import fmean
import csv
import json
from .probes import GRID, HERE, SEEDS, generate, rule, replay
from env_v2.score import aggregate, compare_local, compare_feedback, cev


def analyze():
    records = defaultdict(dict)
    with (HERE/"development.csv").open() as stream:
        rows = list(csv.DictReader(stream))
        assert len(rows) == 10368
        for r in rows:
            if r["status"] != "FEASIBLE":
                continue
            idx = (r["kind"], r["mode"], int(r["candidate"]), int(r["seed"]))
            records[idx][int(r["side"]),int(r["future"])] = float(r["utility"])

    def successful(kind, mode):
        return {i:{seed:records[kind,mode,i,seed] for seed in SEEDS[kind]}
                for i in range(len(GRID)) if all(len(records[kind,mode,i,s]) ==
                (4 if kind=="vacancies" else 2) for s in SEEDS[kind])}

    def separate(kind):
        # Divide by region for vacancies, future for technology.
        pool = successful(kind, "constant")
        unit = {}
        for seed in SEEDS[kind]:
            def average(i, side):
                d = pool[i][seed]
                if kind=="vacancies":
                    return fmean([d[side,0],d[side,1]])
                return d[0,side]
            unit[seed] = [{i:average(i,j) for i in pool} for j in (0,1)]
        means = [{i:fmean(pair[j][i] for pair in unit.values()) for i in pool} for j in (0,1)]
        best = [max(d,key=d.get) for d in means]
        common = max(pool,key=lambda i: means[0][i]+means[1][i])
        def gain(a,b,base):
            return cev((a[best[0]]+b[best[1]] - a[base]-b[base])/2)
        samples = []
        for seed,(a,b) in unit.items():
            # For a within-seed ceiling, include every candidate feasible on that seed.
            sa, sb = a.copy(), b.copy()
            for i in range(len(GRID)):
                d = records[kind,"constant",i,seed]
                if kind=="vacancies" and len(d)==4:
                    sa[i], sb[i] = [fmean([d[j,0],d[j,1]]) for j in (0,1)]
                elif kind=="technology" and len(d)==2:
                    sa[i], sb[i] = d[0,0],d[0,1]
            oracle = cev((max(sa.values())+max(sb.values())-max(sa[i]+sb[i] for i in sa))/2)
            sample = dict(seed=seed, oracle=oracle, selected_vs_common=gain(a,b,common))
            if kind == "vacancies":
                scores = [dict(d, P=d[best[0]], Q=d[best[1]]) for d in (sa,sb)]
                sample.update(compare_local(scores, list(sa), .5))
            samples.append(sample)
        return dict(feasible=len(pool), best=best, common=common, params=[GRID[i] for i in best+[common]],
                    selected_gain=gain(means[0],means[1],common), samples=samples,
                    best_static_utility=fmean(d[common] for d in means))

    local = separate("vacancies")
    tech = separate("technology")
    auto = successful("technology", "auto")
    fixed = successful("technology", "constant")
    pick = max(auto,key=lambda i:fmean(fmean(pair.values()) for pair in auto[i].values()))
    results = []
    for seed in SEEDS["technology"]:
        case = generate("technology",seed)
        frozen = aggregate([replay(case["worlds"][0], path, rule(GRID[pick], True),freeze=5)
                            for path in case["paths"]])
        scores = dict(auto=fmean(auto[pick][seed].values()), frozen=frozen,
                      constant=fmean(fixed[tech["common"]][seed].values()))
        results.append(dict(seed=seed, **compare_feedback(scores,.5)))
    tech.update(adaptive=dict(feasible=len(auto), best=pick, params=GRID[pick], samples=results))
    return dict(vacancies=local, technology=tech)


if __name__ == "__main__":
    results = analyze()
    (HERE/"summary.json").write_text(json.dumps(results,indent=2)+"\n")
    for k,v in results.items():
        print(k,{a:b for a,b in v.items() if a not in ("samples","adaptive")})
        for r in v["samples"]:
            print(r["seed"],*(round(r[key],4) for key in ("a","b","common","oracle") if key in r))
    for records,keys in ((results["vacancies"]["samples"],["a","b","common"]),
                         (results["technology"]["adaptive"]["samples"],["constant","frozen"])):
        print(sum(r["passed"] for r in records),{k:fmean(r[k] for r in records) for k in keys})
