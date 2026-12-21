"""Exploratory diagnostic. Can the split task be solved by ignoring one column?"""
import csv,json
from statistics import mean
from analysis import HERE, load, GOALS, best, table
worlds=load('worlds.json')
records=[]
for k,w in worlds.items():
    target=w['target']['values']
    halves=table([w['target']])
    for g in GOALS:
        for j in [0,1]:
            high=max(z[g][j] for z in halves.values())
            leaders={p for p in halves if halves[p][g][j]==high}
            selected=min(leaders)
            gold=best(target,g)
            loss=max(z[g] for z in target.values())-target[selected][g]
            records.append(dict(case=k,goal=g,half=j+1,action=selected,loss=loss,
                                correct=int(selected in gold),unavoidable_miss=int(leaders.isdisjoint(gold)),
                                tied=len(leaders)>1,switch=best(target,'all').isdisjoint(best(target,'lower'))))
with (HERE/'shortcuts.csv').open('w') as f:
    w=csv.DictWriter(f,fieldnames=records[0].keys())
    w.writeheader()
    w.writerows(records)
for j in [1,2]:
    subset=[r for r in records if r['half']==j]
    passed={k for k in worlds if all(r['correct'] for r in subset if r['case']==k)}
    print('half',j,'pairs',len(passed),'switch pairs',len({r['case'] for r in subset if r['case'] in passed and r['switch']}),
          'loss',mean(r['loss'] for r in subset),'ties',sum(r['tied'] for r in subset))
    print('forced misses',[(r['case'],r['goal']) for r in subset if r['unavoidable_miss']])
    if (HERE/'decisions.json').exists():
        for m in load('design.json')['models']:
            rs=[x for x in load('decisions.json') if x['model']==m and x['arm']=='T' and
                 any(r['unavoidable_miss'] and r['case']==x['case'] and r['goal']==x['goal'] for r in subset)]
            print(m,sum(not r['invalid'] and r['action'] in best(worlds[r['case']]['target']['values'],r['goal']) for r in rs),len(rs))
