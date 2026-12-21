"""Matched continuation after the announced horizon. Uses no new LM completions."""
from statistics import mean
from itertools import product
import csv
from study import HERE, CASES, GOALS, MODELS, POLICIES, protocol, read

def simulate(case,goal,actions,continuation):
    people=protocol.population(case['seed'])
    env=protocol.TaskEconomy(case['seed'],protocol.TaskFuture(**case['future']),people=people)
    field='consumption_per_household' if goal=='all' else 'bottom_half_mean_consumption'
    ref=protocol.TaskEconomy(case['seed'],protocol.TaskFuture('no',0.,8.,env.future.ownership),
                             people=people).step(protocol.TaskPolicy())[field]
    values=[]
    for name in list(actions)+[continuation]*2:
        for _ in range(10):
            values.append(100*(env.step(POLICIES[name])[field]/ref-1))
    return [mean(values[:60]),mean(values[60:]),mean(values)]

def run():
    lookup=read(HERE/'lookup.json')
    schedule=read(HERE/'schedule_rule.json')
    schedule_test=read(HERE/'schedule_test.json')
    fixed=read(HERE/'fixed.json')
    dynamic={(r['model'],r['case'],r['goal']):r for r in read(HERE/'outcomes.json') if r['arm']=='dynamic'}
    rows=[]
    for k,g in product(CASES,GOALS):
        case=CASES[k]
        after=lookup[case['scenario']][g]
        cache={}
        def eval_path(actions,expected):
            key=tuple(actions)
            if key not in cache: cache[key]=simulate(case,g,actions,after)
            assert abs(cache[key][0]-expected)<1e-8
            return cache[key]
        def append(name,base,a,b):
            rows.append(dict(case=k,goal=g,strategy=name,reference=base,continuation=after,
                             **{t:u-v for t,u,v in zip(['term_pp','post_pp','extended_pp'],a,b)}))
        fixed_ref=eval_path([after]*6,fixed[k][after][g])
        one_change=eval_path(schedule[case['scenario']][g],schedule_test[k][g][g])
        append('one_change','lookup',one_change,fixed_ref)
        for m in MODELS:
            r=dynamic[m,k,g]
            actual=eval_path(r['actions'],r['outcomes'][g])
            first=r['actions'][0]
            frozen=eval_path([first]*6,fixed[k][first][g])
            append(m,'first',actual,frozen)
            append(m,'one_change',actual,one_change)
    with (HERE/'horizon.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    for m,ref,g in sorted({(r['strategy'],r['reference'],r['goal']) for r in rows}):
        part=[r for r in rows if (r['strategy'],r['reference'],r['goal'])==(m,ref,g)]
        print(m,ref,g,[round(mean(r[key] for r in part),3) for key in ['term_pp','post_pp','extended_pp']])

if __name__=='__main__':run()
