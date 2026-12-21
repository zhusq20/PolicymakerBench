"""Locked analysis. Reads only the compact public outputs. No model or simulator imports."""
import csv, itertools, json, math, random
from statistics import mean
from pathlib import Path

HERE=Path(__file__).resolve().parent
MODELS=['gpt','haiku55','gemini']
TARGET=MODELS[1:]
OWNERS=['concentrated','broad']
GOALS=['all','lower']
ARMS=['showA','hideA','showB','hideB','repeatA']
EPS=1e-8

def zero(v):
    return 0.0 if abs(v)<EPS else v

def pvalue(xs):
    if not xs: return 1.
    observed=sum(xs)
    return sum(sum(v*s for v,s in zip(xs,signs))>=observed-1e-10
               for signs in itertools.product([-1,1],repeat=len(xs)))/2**len(xs)

def ci(groups):
    rng=random.Random(557091)
    samples=[]
    for _ in range(20000):
        values=[v for group in groups for v in rng.choices(group,k=len(group))]
        samples.append(sum(values)/len(values))
    samples.sort()
    return [samples[499],samples[19499]]

def gold(f,g):
    vals={p:round(v[g],6) for p,v in f.items()}
    return {p for p,x in vals.items() if x==max(vals.values())}

def one(design,records,fixed):
    by={(r['model'],r['case'],r['goal'],r['arm']):r for r in records}
    assert len(by)==len(records)==3*32*2*6
    out=[]
    for (key,c),m in itertools.product(design['cases'].items(),MODELS):
        f=fixed[key]
        owner=c['future']['ownership']
        best={g:gold(f,g) for g in GOALS}
        rule='T00_open' if owner=='broad' else ('T50_limit10' if c['span']<=30 else 'T50_open')
        d=dict(model=m,case=key,seed=c['seed'],tier=c['tier'],cost=c['future']['final_equipment_cost'],
               span=c['span'],owner=owner,word=c['word'],switch=int(best['all'].isdisjoint(best['lower'])),
               old=int('T00_open' in best['all'] and rule in best['lower']),
               constant=int(all('T00_open' in v for v in best.values())))
        def r(g,a): return by[m,key,g,a]
        def act(g,a): return r(g,a)['actions'][0]
        def value(g,a): return r(g,a)['outcomes'][g]
        for a in ARMS:
            d[a]=int(all(not r(g,a)['invalid'] and act(g,a) in best[g] for g in GOALS))
            d[a+'_loss']=mean(zero(max(v[g] for v in f.values())-value(g,a)) for g in GOALS)
            for g in GOALS:
                d[a+'_'+g]=act(g,a)
                d[a+'_'+g+'_loss']=zero(max(v[g] for v in f.values())-value(g,a))
        for t in ['show','hide']:
            d[t]=mean(d[t+w] for w in 'AB')
        d['gap']=100*(d['show']-d['hide'])
        d['loss_diff']=mean(d['hide'+w+'_loss']-d['show'+w+'_loss'] for w in 'AB')
        d['flip_word']=sum(act(g,'hideA')!=act(g,'hideB') for g in GOALS)
        d['flip_repeat']=sum(act(g,'hideA')!=act(g,'repeatA') for g in GOALS)
        d['bad_fixed']=sum(r(g,a)['invalid'] for g,a in itertools.product(GOALS,ARMS))
        d['bad_dynamic']=sum(r(g,'dynamic')['invalid'] for g in GOALS)
        for g,other in [('all','lower'),('lower','all')]:
            v=value(g,'dynamic')
            d['D_'+g]=zero(v-r(other,'dynamic')['outcomes'][g])
            d[g+'_first']=zero(v-f[act(g,'dynamic')][g])
            d[g+'_commit']=zero(v-value(g,'hide'+c['word']))
            d[g+'_caps']=sum(x.endswith('limit10') for x in r(g,'dynamic')['actions'])
        d['both']=int(d['D_all']>0 and d['D_lower']>0)
        out.append(d)
    return out

def blocks(rows,field,models,owner=None,word=None):
    chosen=[r for r in rows if r['model'] in models and (not owner or r['owner']==owner)
            and (not word or r['word']==word)]
    return [mean(r[field] for r in chosen if r['seed']==seed) for seed in sorted({r['seed'] for r in chosen})]

def h1(rows):
    def metric(field,mods=MODELS):return mean(blocks(rows,field,mods))
    gaps=blocks(rows,'gap',MODELS)
    split=[[v for v in blocks([r for r in rows if r['tier']==tier],'gap',MODELS)] for tier in ['near','far']]
    qualifying=[m for m in MODELS if metric('gap',[m])>=15-EPS and
                all(metric('show'+w,[m])>metric('hide'+w,[m]) for w in 'AB') and
                metric('showA',[m])>metric('repeatA',[m])]
    invalid=max(metric('bad_fixed',[m])/10 for m in MODELS)
    result=dict(shown=metric('show'),hidden=metric('hide'),gap_pp=mean(gaps),loss_pp=metric('loss_diff'),
                group_gap_pp=gaps,p=pvalue(gaps),ci95=ci(split),qualifying=qualifying,max_invalid=invalid)
    result['passed']=bool(invalid<=.05 and result['shown']>=.90 and result['gap_pp']>=15-EPS
                          and result['loss_pp']>=1-EPS and result['p']<=.025 and len(qualifying)>=2)
    return result

def h2(rows):
    details={}
    for owner,sign in zip(OWNERS,[1,-1]):
        x=blocks(rows,'D_lower',TARGET,owner)
        details[owner]=dict(avg=mean(x),values=x,ci95=ci([x]),p=pvalue([sign*v for v in x]),
            models={m:mean(blocks(rows,'D_lower',[m],owner)) for m in TARGET},
            wording={w:mean(blocks(rows,'D_lower',TARGET,owner,w)) for w in 'AB'})
    invalid=max(mean(blocks(rows,'bad_dynamic',[m]))/12 for m in MODELS)
    test=max(x['p'] for x in details.values())
    ok=all(all(sign*x>=5-EPS for x in details[o]['models'].values())
           and all(sign*x>0 for x in details[o]['wording'].values()) for o,sign in zip(OWNERS,[1,-1]))
    return dict(by_owner=details,p=test,max_invalid=invalid,passed=bool(invalid<=.05 and test<=.025 and ok))

def decide(rows):
    out={'H1':h1(rows)}
    for tier in ['near','far']:
        part=[r for r in rows if r['tier']==tier]
        out['H2_'+tier]=h2(part)
    out['cross_cost']=out['H2_near']['passed'] and out['H2_far']['passed']
    for task in ['fixed','dynamic']:
        bad=sorted({r['seed'] for r in rows if r['bad_'+task]})
        clean=[r for r in rows if r['seed'] not in bad]
        out['clean_'+task]=dict(excluded=bad)
        for tier in ['near','far']:
            part=[r for r in clean if r['tier']==tier]
            if part: out['clean_'+task][tier]=dict(gap=mean(blocks(part,'gap',MODELS)),
                  D={o:mean(blocks(part,'D_lower',TARGET,o)) for o in OWNERS})
    simple=[r for r in rows if r['model']=='gpt']
    out['design']=dict(switch=sum(r['switch'] for r in simple),old=sum(r['old'] for r in simple),
                       constant=sum(r['constant'] for r in simple))
    for field in ['owner','tier']:
        out['design'][field+'_majority']=sum(max(sum(r[field]==level and r['switch']==v for r in simple)
               for v in [0,1]) for level in {r[field] for r in simple})
    return out

def main():
    def read(name):return json.loads((HERE/name).read_text())
    rows=one(read('design.json'),read('outcomes.json'),read('fixed.json'))
    with (HERE/'pairs.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    result=decide(rows)
    (HERE/'verdict.json').write_text(json.dumps(result,indent=2,allow_nan=False)+'\n')
    print(json.dumps(result,indent=2))

if __name__=='__main__':main()
