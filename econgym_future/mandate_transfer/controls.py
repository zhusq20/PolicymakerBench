"""Post-design diagnostics. Fit on 701-705 only. No model calls or model answers."""
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from statistics import mean
from collections import defaultdict
import csv, json
from study import (HERE, PREV, FIXED, CASES, GOALS, OLD, SEEDS, POLICIES, read, write, protocol)

SCENARIOS = sorted({c['scenario'] for c in CASES.values()})
DEV = [c for c in OLD['cases'] if c['scenario'] in SCENARIOS]
SCHEDULES = [(p,)*6 for p in POLICIES] + [(p,)*t + (q,)*(6-t)
             for t,p,q in product(range(1,6),POLICIES,POLICIES) if p!=q]
assert len(set(SCHEDULES)) == len(SCHEDULES) == 156
COSTS = (2,3,4,5)

def lookup():
    data = defaultdict(list)
    with (PREV/'outcomes.csv').open() as f:
        for r in csv.DictReader(f):
            if r['scenario'] in SCENARIOS and r['controller'] in POLICIES and r['horizon']=='60':
                assert 701<=int(r['seed'])<=705 and float(r['final_equipment_cost'])==2
                for g,k in [('all','consumption_gain_percent'),('lower','bottom_gain_percent')]:
                    data[r['scenario'],g,r['controller']].append(float(r[k]))
    assert len(data)==48 and all(len(l)==5 for l in data.values())
    return {s:{g:max(POLICIES,key=lambda p:mean(data[s,g,p])) for g in GOALS} for s in SCENARIOS}

def simulate(case, schedules, cost):
    seed = case['seed']
    people = protocol.population(seed)
    future = protocol.TaskFuture(**dict(case['future'],final_equipment_cost=cost))
    ref = protocol.TaskEconomy(seed, protocol.TaskFuture('ref',0.,8.,future.ownership), people=people)
    row = ref.step(protocol.TaskPolicy())
    fields = dict(all='consumption_per_household',lower='bottom_half_mean_consumption')
    out = []
    for actions in schedules:
        env = protocol.TaskEconomy(seed,future,people=people)
        for action in actions:
            for _ in range(10): env.step(POLICIES[action])
        out.append({g:100*(mean(r[k] for r in env.history)/row[k]-1) for g,k in fields.items()})
    return out

def dev_scores(c):
    return simulate(c,SCHEDULES,2)

def transfer(args):
    c, chosen, rule = args
    schedules = [chosen[c['scenario']][g] for g in GOALS]
    outcomes = simulate(c,schedules,2)
    checks = []
    for cost in COSTS:
        vals = dict(zip(POLICIES,simulate(c,SCHEDULES[:6],cost)))
        if cost == 2:
            for p in vals:
                assert all(abs(vals[p][g]-read(FIXED)[c['id']][p][g])<1e-8 for g in GOALS)
        for g in GOALS:
            best = max(v[g] for v in vals.values())
            optimal = [p for p,v in vals.items() if abs(v[g]-best)<1e-8]
            action = rule[c['scenario']][g]
            checks.append(dict(case=c['id'],cost=cost,goal=g,old_rule=action,best=' '.join(optimal),
                               correct=int(action in optimal),loss_pp=best-vals[action][g],
                               **{p:v[g] for p,v in vals.items()}))
    return c['id'],dict(zip(GOALS,outcomes)),checks

def main():
    rule = lookup()
    write(HERE/'lookup.json',rule)
    with ProcessPoolExecutor(4) as pool:
        by_case = dict(zip([c['id'] for c in DEV],pool.map(dev_scores,DEV)))
        chosen = {}
        for s in SCENARIOS:
            chosen[s] = {}
            group = [by_case[c['id']] for c in DEV if c['scenario']==s]
            assert len(group)==5
            for g in GOALS:
                avg = [mean(scores[i][g] for scores in group) for i in range(len(SCHEDULES))]
                assert SCHEDULES[max(range(6),key=avg.__getitem__)][0]==rule[s][g]
                chosen[s][g] = SCHEDULES[max(range(len(avg)),key=avg.__getitem__)]
        write(HERE/'schedule_rule.json',chosen)
        out = list(pool.map(transfer,[(c,chosen,rule) for c in CASES.values()]))
    write(HERE/'schedule_test.json',{key:result for key,result,_ in out})
    rows = [row for _,_,cases in out for row in cases]
    with (HERE/'cost_transfer.csv').open('w',newline='') as f:
        w = csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    for cost in COSTS:
        vals = [r for r in rows if r['cost']==cost]
        print(cost,sum(r['correct'] for r in vals),len(vals),mean(r['loss_pp'] for r in vals))
    print(chosen)

if __name__=='__main__': main()
