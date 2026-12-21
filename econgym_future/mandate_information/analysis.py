"""Offline scoring from public compact files only."""
from pathlib import Path
from statistics import mean
from itertools import product
import csv,json,random,math

HERE=Path(__file__).resolve().parent
ARMS=['N','D','D+','T','T+']
GOALS=['all','lower']
EPS=1e-6

def load(name):
    return json.loads((HERE/name).read_text())

def table(worlds):
    return {a:{g:[round(mean(w['half'][a][g][i] for w in worlds),6) for i in (0,1)]
               for g in GOALS} for a in sorted(worlds[0]['half'])}

def best(f,g):
    top=max(x[g] for x in f.values())
    return {a for a,x in f.items() if top-x[g]<=EPS}

def mechanical(t,g):
    return max(sorted(t),key=lambda a:round(sum(t[a][g])*1e6))

def interval(xs):
    assert len(xs)==16
    rng=random.Random(914521)
    s=sorted(sum(rng.choices(xs[:8],k=8)+rng.choices(xs[8:],k=8))/16 for _ in range(20000))
    return [s[499],s[19499]]

def test(xs):
    return sum(sum(x*s for x,s in zip(xs,signs))>=sum(xs)-1e-10
               for signs in product((-1,1),repeat=len(xs)))/2**len(xs)

def csvout(name,rows):
    with (HERE/name).open('w') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

def analyze():
    cases=load('design.json')['cases']
    data=load('worlds.json')
    results=load('decisions.json')
    models=list(load('design.json')['models'])
    key=lambda r:(r['case'],r['model'],r['arm'],r['goal'])
    ans={key(r):r for r in results}
    assert len(ans)==len(results)==960 and set(ans)==set(product(cases,models,ARMS,GOALS))
    rows=[]
    forecasts=[]
    for k,c in cases.items():
        w=data[k]
        f=w['target']['values']
        t=table(w['donors'])
        gold={g:best(f,g) for g in GOALS}
        switch=gold['all'].isdisjoint(gold['lower'])
        for g in GOALS:
            other=GOALS[1-GOALS.index(g)]
            rule=mechanical(t,g)
            scores=[d['values'] for d in w['donors']]
            evpi=mean(max(z[g] for z in s.values()) for s in scores)-max(mean(s[a][g] for s in scores) for a in f)
            info=dict(case=k,block=c['block'],owner=c['future']['ownership'],goal=g,switch=switch,
                      best='/'.join(sorted(gold[g])))
            for m,arm in [('rule','D+')]+list(product(models,ARMS)):
                r=ans[k,m,arm,g] if m!='rule' else dict(action=rule,invalid=False)
                a=r['action']
                loss=max(z[g] for z in f.values())-f[a][g]
                assert math.isfinite(loss)
                row=dict(**info,model=m,arm=arm,action=a,invalid=r['invalid'],loss=loss,
                         hit=int(not r['invalid'] and a in gold[g]),near=int(not r['invalid'] and loss<=.1),
                         other_only=int(not r['invalid'] and a not in gold[g] and a in gold[other]))
                rows.append(row)
                if m=='rule':
                    forecasts.append(dict(**row,evpi=evpi,donors_agree=sum(rule in best(s,g) for s in scores)))
    csvout('forecast.csv',forecasts)
    csvout('items.csv',rows)
    def summary(rs):
        pairs={}
        for r in rs:
            pairs.setdefault((r['case'],r['model']),[]).append(r)
        assert all(len(p)==2 for p in pairs.values())
        def count(metric,s=False):
            return sum(all(r[metric] for r in p) for p in pairs.values() if not s or p[0]['switch'])
        n=len(pairs)
        ns=sum(p[0]['switch'] for p in pairs.values())
        return dict(n=n,correct=count('hit'),rate=count('hit')/n,near=count('near'),switch_n=ns,
                    switch_correct=count('hit',True),switch_rate=count('hit',True)/ns if ns else None,
                    loss=mean(r['loss'] for r in rs),invalid=sum(r['invalid'] for r in rs),
                    other_only=sum(r['other_only'] for r in rs if r['switch']),
                    **{g+'_loss':mean(r['loss'] for r in rs if r['goal']==g) for g in GOALS})
    def group(m,a,b=None):
        return summary([r for r in rows if (r['model']==m or m=='pool' and r['model'] in models)
                        and r['arm']==a and (b is None or r['block']==b)])
    stats={m:{a:group(m,a) for a in ARMS} for m in models+['pool']}
    stats['rule']={'D+':group('rule','D+')}
    blocks=[dict(block=b,model=m,arm=a,**group(m,a,b)) for b in range(16) for m in stats for a in stats[m]]
    csvout('blocks.csv',blocks)
    def array(a,metric='loss',m='pool'):
        return [r[metric] for r in blocks if r['arm']==a and r['model']==m]
    def contrast(a,b,metric='loss'):
        x=[u-v for u,v in zip(array(a,metric),array(b,metric))]
        return dict(mean=mean(x),ci=interval(x),p=test(x))
    rule_ci=interval(array('D+','loss','rule'))
    rule=stats['rule']['D+']['loss']
    base=stats['pool']['N']['loss']
    rescue=contrast('N','D+')
    extra=contrast('D+','T+')
    calc=contrast('T+','T','rate')
    def enough(r):
        return bool(r['loss']<=1 and r['rate']>=.9 and (r['switch_rate'] or 0)>=.9)
    verdict={}
    for m in models+['pool']:
        n,d,t,u=[stats[m][a] for a in ['N','D+','T','T+']]
        verdict[m]=dict(help=n['loss']>0 and d['loss']<=.25*n['loss'] and d['rate']-n['rate']>=.15,
                        T=enough(t),Tplus=enough(u))
    valid=sum(r['invalid'] for r in results)<=.01*960 and all(s['invalid']<=.03*192 for s in stats['pool'].values())
    report=dict(quality=valid,stats=stats,by_model=verdict,rule_ci=rule_ci,
                evpi={g:mean(r['evpi'] for r in forecasts if r['goal']==g) for g in GOALS},
                loss_N_minus_Dplus=rescue,loss_Dplus_minus_Tplus=extra,rate_Tplus_minus_T=calc,
                rate_Dplus_minus_N=contrast('D+','N','rate'),rate_Dplus_minus_D=contrast('D+','D','rate'),
                H1=valid and base>0 and rule<=.1*base and rule<=1 and rule_ci[1]<=1,
                H2=valid and verdict['pool']['help'] and sum(verdict[m]['help'] for m in models)>=2 and rescue['p']<=.025,
                close=valid and extra['ci'][1]<1,
                averaging=valid and verdict['pool']['Tplus'] and not verdict['pool']['T'] and calc['mean']>=.1 and calc['p']<=.025)
    (HERE/'verdict.json').write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')
    return report

if __name__=='__main__':
    print({k:v for k,v in analyze().items() if k!='stats'})
