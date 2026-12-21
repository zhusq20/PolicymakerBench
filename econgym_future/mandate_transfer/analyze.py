"""Offline scoring and paired contrasts. Requires only the standard library and compact outputs."""
from collections import Counter
from itertools import product
from pathlib import Path
from statistics import mean
import csv,hashlib,json

BASE=Path(__file__).resolve().parent
GOALS=['all','lower']
ARMS=['table','blind','repeat']
EPS=1e-8

def read(name):
    return json.loads((BASE/name).read_text())

def save(name,rows):
    with (BASE/name).open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

def zero(x):
    return 0. if abs(x)<EPS else x

def gold(options,g):
    visible={p:round(v[g],6) for p,v in options.items()}
    return {p for p,v in visible.items() if v==max(visible.values())}

def correct(row,options,g):
    return int(not row['invalid'] and row['actions'][0] in gold(options,g))

def swap(all_result,low_result):
    return (zero(all_result['all']-low_result['all']),zero(low_result['lower']-all_result['lower']))

def paired(traces,fixed,lookup,schedule,model,k,case):
    r={(g,a):traces[model,k,g,a] for g,a in product(GOALS,ARMS+['dynamic'])}
    opts=fixed[k]
    optimal={g:gold(opts,g) for g in GOALS}
    switch=not optimal['all'].intersection(optimal['lower'])
    pair=dict(model=model,case=k,seed=case['seed'],scenario=case['scenario'],switch=int(switch))
    for a in ARMS:
        scores=[]
        for g in GOALS:
            x=r[g,a]
            scores.append(correct(x,opts,g))
            pair[f'{a}_{g}']=scores[-1]
            pair[f'{a}_{g}_choice']=x['actions'][0]
            pair[f'{a}_{g}_loss']=zero(max(v[g] for v in opts.values())-x['outcomes'][g])
        pair[a]=int(all(scores))
    pair['changed_repeat']=sum(r[g,'repeat']['actions']!=r[g,'blind']['actions'] for g in GOALS)
    pair['lookup']=int(all(lookup[case['scenario']][g] in optimal[g] for g in GOALS))
    pair['always_open']=int(all('T00_open' in optimal[g] for g in GOALS))
    pair['table_only']=int(pair['table'] and not pair['blind'])
    pair['blind_only']=int(pair['blind'] and not pair['table'])
    pair['repeat_flip']=int(pair['blind']!=pair['repeat'])
    x,y=swap(*(r[g,'dynamic']['outcomes'] for g in GOALS))
    pair.update(swap_all=x,swap_lower=y,both_improve=int(x>0 and y>0))
    pair['invalid_dynamic']=sum(r[g,'dynamic']['invalid'] for g in GOALS)
    for g in GOALS:
        d=r[g,'dynamic']
        actual=d['outcomes'][g]
        pair[g+'_actions']=' '.join(d['actions'])
        pair[g+'_gain']=actual
        pair[g+'_vs_first']=zero(actual-opts[d['actions'][0]][g])
        pair[g+'_vs_blind']=zero(actual-r[g,'blind']['outcomes'][g])
        pair[g+'_vs_best_fixed']=zero(actual-max(v[g] for v in opts.values()))
        pair[g+'_vs_schedule']=zero(actual-schedule[k][g][g])
    return pair

def summary(pairs):
    keys=['table','blind','repeat','table_only','blind_only','changed_repeat','repeat_flip',
          'lookup','always_open','both_improve','invalid_dynamic']
    out={key:sum(p[key] for p in pairs) for key in keys}
    for arm,g in product(ARMS,GOALS):
        out[arm+'_'+g]=sum(p[arm+'_'+g] for p in pairs)
        out[arm+'_'+g+'_loss']=mean(p[arm+'_'+g+'_loss'] for p in pairs)
    for g in GOALS:
        for k in ['swap_'+g,g+'_gain',g+'_vs_first',g+'_vs_blind',g+'_vs_best_fixed',g+'_vs_schedule']:
            v=[p[k] for p in pairs]
            out[k]=mean(v)
            out[k+'_positive']=sum(x>0 for x in v)
            out[k+'_negative']=sum(x<0 for x in v)
    return dict(n=len(pairs),**out)

def validate(name):
    assert hashlib.sha256((BASE/(name+'outcomes.json')).read_bytes()).hexdigest()==read(name+'audit.json')['outcomes_sha256']

def main():
    validate('')
    plan=read('design.json')
    models,cases=plan['models'],plan['cases']
    fixed,rule,sched=map(read,['fixed.json','lookup.json','schedule_test.json'])
    data=read('outcomes.json')
    traces={(r['model'],r['case'],r['goal'],r['arm']):r for r in data}
    assert len(data)==len(traces)==576
    pairs=[paired(traces,fixed,rule,sched,m,k,cases[k]) for m,k in product(models,cases)]
    save('pairs.csv',pairs)
    groups=[]
    for m in models:
        rows=[p for p in pairs if p['model']==m]
        assert len(rows)==24
        groups.append(dict(model=m,group='overall',**summary(rows)))
        for key in ['switch','seed','scenario']:
            for v in sorted({p[key] for p in rows}):
                groups.append(dict(model=m,group=f'{key}_{v}',**summary([p for p in rows if p[key]==v])))
        clean=[p for p in rows if not p['invalid_dynamic']]
        if len(clean)!=len(rows):
            for label,subset in [('complete',clean),('complete_switch',[p for p in clean if p['switch']])]:
                if subset: groups.append(dict(model=m,group=label,**summary(subset)))
    save('summary.csv',groups)
    for r in groups:
        if r['group'] in ['overall','switch_1','switch_0','complete','complete_switch']:
            print(r['model'],r['group'],*(round(r[k],3) for k in ('n','table','blind','repeat','changed_repeat',
                'both_improve','swap_all','swap_lower','all_vs_first','lower_vs_first','all_vs_schedule','lower_vs_schedule')))
    return pairs

def shift_summary(pairs):
    validate('shift_')
    fixed=read('fixed.json')
    opts={}
    with (BASE/'cost_transfer.csv').open() as f:
        for x in csv.DictReader(f):
            for p in fixed[x['case']]:
                opts.setdefault((x['case'],int(x['cost'])),{}).setdefault(p,{})[x['goal']]=float(x[p])
    data=read('shift_outcomes.json')
    new={(x['model'],x['case'],x['cost'],x['arm'],x['goal']):x for x in data}
    assert len(new)==len(data)==576
    rows=[]
    for pair,cost,arm in product(pairs,[3,4],['table','blind']):
        m,k=pair['model'],pair['case']
        policy=opts[k,cost]
        r=dict(model=m,case=k,cost=cost,arm=arm)
        for g in GOALS:
            x=new[m,k,cost,arm,g]
            previous=pair[f'{arm}_{g}_choice']
            act=x['action']
            r[g+'_correct']=int(not x['invalid'] and act in gold(policy,g))
            r[g+'_invalid']=x['invalid']
            r[g+'_choice']=act
            r[g+'_loss']=zero(max(v[g] for v in policy.values())-policy[act][g])
            r[g+'_must_change']=int(gold(policy,g).isdisjoint(gold(fixed[k],g)))
            r[g+'_unchanged']=int(previous==act)
            r[g+'_both']=pair[f'{arm}_{g}']*r[g+'_correct']
        r['joint']=r['all_correct']*r['lower_correct']
        r['must_switch']=int(gold(policy,'all').isdisjoint(gold(policy,'lower')))
        r['did_switch']=int(r['all_choice']!=r['lower_choice'])
        rows.append(r)
    save('shift_pairs.csv',rows)
    out=[]
    for m,c,a in product(read('design.json')['models'],[3,4],['table','blind']):
        part=[r for r in rows if (r['model'],r['cost'],r['arm'])==(m,c,a)]
        assert len(part)==24
        res=dict(model=m,cost=c,arm=a,n_pairs=len(part),joint=sum(r['joint'] for r in part),
                 did_switch=sum(r['did_switch'] for r in part))
        for g in GOALS:
            res[g+'_correct']=sum(r[g+'_correct'] for r in part)
            res[g+'_loss']=mean(r[g+'_loss'] for r in part)
        for change,label in [(1,'change'),(0,'keep')]:
            items=[(r,g) for r in part for g in GOALS if r[g+'_must_change']==change]
            res[label+'_n']=len(items)
            res[label+'_unchanged']=sum(r[g+'_unchanged'] for r,g in items)
            res[label+'_both']=sum(r[g+'_both'] for r,g in items)
        out.append(res)
        print(*[round(v,3) if type(v)==float else v for v in res.values()])
    save('shift_summary.csv',out)

if __name__=='__main__':
    shift_summary(main())
