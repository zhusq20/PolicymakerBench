"""Standard-library scoring. This file never contacts a model."""
import csv, hashlib, json, random, sys
from itertools import product
from pathlib import Path
from statistics import mean

D = Path(__file__).resolve().parent
sys.path.insert(0, str(D.parent / 'mandate_information'))
from analysis import best, interval, test, GOALS

ARMS = ['B','S','F','O']
def load(name):
    return json.loads((D/name).read_text())

def sha(name):
    return hashlib.sha256((D/name).read_bytes()).hexdigest()

def out(name, rows):
    with (D/name).open('w') as h:
        w = csv.DictWriter(h,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

def winners(f,g,tol):
    top = max(v[g] for v in f.values())
    return {a for a,x in f.items() if top-x[g] <= tol+1e-10}

def classify(gold,pred,action,bad):
    if bad: return 'invalid'
    if not pred: return 'missing'
    if action in gold: return 'correct' if action in pred else 'rescued'
    if pred & gold:
        return 'choice_only' if pred <= gold else 'ambiguous'
    return 'forecast_only' if action in pred else 'both'

def score(t,f,g,a,bad,tol=None):
    gold = best(t,g) if tol is None else winners(t,g,tol)
    pred = winners(f,g,tol or 0) if f else set()
    top = max(v[g] for v in t.values())
    losses = [top-t[x][g] for x in sorted(pred)]
    gap = max(v[g] for v in f.values())-f[a][g] if f else None
    return dict(best='/'.join(sorted(gold)),predicted='/'.join(sorted(pred)),
                hit=not bad and a in gold,agree=not bad and a in pred,
                loss=top-t[a][g],gap=gap,kind=classify(gold,pred,a,bad),
                mae=mean(abs(f[x][g]-t[x][g]) for x in t) if f else None,
                tie=len(pred)>1,intersection=bool(pred & gold),
                mechanical=mean(losses) if losses else None,
                optimistic=min(losses,default=None),pessimistic=max(losses,default=None))

def share(rs,field='kind',loss='loss'):
    d = sum(r[loss] for r in rs)
    return sum(r[loss] for r in rs if r[field]=='forecast_only')/d if d else 0

def ratio_ci(n,d):
    rng = random.Random(914521)
    def sample():
        idx = rng.choices(range(8),k=8)+rng.choices(range(8,16),k=8)
        den = sum(d[i] for i in idx)
        return sum(n[i] for i in idx)/den if den else 0
    values = sorted(sample() for _ in range(20000))
    return [values[499],values[19499]]

def summary(rs):
    def avg(k):
        x = [r[k] for r in rs if r[k] is not None]
        return mean(x) if x else None
    def pairs(s):
        return len(s)//2-len({(r['model'],r['case']) for r in s if not r['hit']})
    sw = [r for r in rs if r['switch']]
    result = dict(n=len(rs),invalid=sum(r['bad'] for r in rs),correct=sum(r['hit'] for r in rs),
        agree=sum(r['agree'] for r in rs),near=sum(not r['bad'] and r['loss']<=.1000000001 for r in rs),
        agree_near=sum(not r['bad'] and r['gap'] is not None and r['gap']<=.1000000001 for r in rs),
        ties=sum(r['tie'] for r in rs),overlap=sum(r['intersection'] for r in rs),
        share=share(rs),near_share=share(rs,'near_kind'),donor_share=share(rs,'donor_kind','donor_loss'),
        **{k:avg(k) for k in ['mae','mechanical','optimistic','pessimistic','loss','gap']})
    if len({r['goal'] for r in rs})==2:
        result.update(joint=pairs(rs),switch_n=len(sw)//2,switch_joint=pairs(sw))
    for c in ['forecast_only','choice_only','both','ambiguous','correct','rescued','invalid','missing']:
        sub = [r for r in rs if r['kind']==c]
        result[c]=len(sub)
        result[c+'_loss_sum']=sum(r['loss'] for r in sub)
    return result

def evaluate():
    p = load('design.json')
    assert sha('design.json')==(D/'freeze.sha256').read_text().split()[0]
    for name,h in p['source'].items(): assert sha(name)==h, name
    for file,stamp in [('worlds','prepared'),('forecasts','predicted'),('choices','completed')]:
        assert sha(file+'.json')==load(stamp+'.json')['digest']
    w,fc,choices = map(load,['worlds.json','forecasts.json','choices.json'])
    models = list(p['models'])
    assert set(fc)==set(models) and all(set(x)==set(p['cases']) for x in fc.values())
    rows = []
    for x in choices:
        m,k,g,a = (x[y] for y in ['model','case','goal','action'])
        t,f = w[k]['target']['values'],fc[m][k]
        donor = w[k]['mean']
        args = f,g,a,x['bad']
        d = score(donor,*args)
        rows.append(dict(**x,block=p['cases'][k]['block'],switch=best(t,'all').isdisjoint(best(t,'lower')),
                         **score(t,*args),near_kind=score(t,*args,.1)['kind'],donor_kind=d['kind'],donor_loss=d['loss']))
    ix = {(r['model'],r['case'],r['goal'],r['arm']):r for r in rows}
    assert len(ix)==len(rows)==768 and set(ix)==set(product(models,p['cases'],GOALS,ARMS))
    for r in rows:
        b = ix[r['model'],r['case'],r['goal'],'B']
        r['changed_from_B']=r['action']!=b['action']
    out('items.csv',rows)
    stats,by_goal,blocks = {},[],[]
    for m in models+['pool']:
        stats[m]={}
        for a in ARMS:
            rs = [r for r in rows if r['arm']==a and m in ('pool',r['model'])]
            stats[m][a]=dict(summary(rs),changed=sum(r['changed_from_B'] for r in rs))
            for g in GOALS:
                by_goal.append(dict(model=m,arm=a,goal=g,**summary([r for r in rs if r['goal']==g])))
            for i in range(16):
                s = [r for r in rs if r['block']==i]
                blocks.append(dict(model=m,arm=a,block=i,loss=mean(r['loss'] for r in s),
                    forecast_loss=mean(r['loss'] if r['kind']=='forecast_only' else 0 for r in s),
                    agree=mean(r['agree'] for r in s)))
    out('by_goal.csv',by_goal)
    out('blocks.csv',blocks)
    def values(a,key='loss'):
        return [x[key] for x in blocks if x['arm']==a and x['model']=='pool']
    def diff(a,b,key='loss'):
        return [x-y for x,y in zip(values(a,key),values(b,key))]
    s,f,o = [stats['pool'][a] for a in 'SFO']
    quality = all(x for group in fc.values() for x in group.values()) and all(
        x['invalid']<=.01*x['n'] for x in stats['pool'].values())
    ci = ratio_ci(values('S','forecast_loss'),values('S'))
    delta = diff('F','O')
    pv = test(delta)
    def h1(x):
        return x['loss']>1 and x['share']>=.75 and x['agree']>=.9*x['n']
    def h2(x):
        return x['F']['loss']-x['O']['loss']>1 and x['O']['loss']<=.25*x['F']['loss']
    first = [m for m in models if h1(stats[m]['S'])]
    second = [m for m in models if h2(stats[m])]
    passed1 = quality and h1(s) and ci[0]>.50 and len(first)>=2 and s['mechanical']>1
    passed2 = quality and min(f['agree'],o['correct'])>=.95*f['n'] and o['loss']<=1 and o['joint']>=.90*96 and h2(stats['pool']) and pv<=.025 and len(second)>=2
    report = dict(quality=quality,H1=passed1,H2=passed2,strong=passed1 and passed2,
        H1_models=first,H2_models=second,share_ci=ci,loss_ci={a:interval(values(a)) for a in ARMS},
        F_minus_O=mean(delta),FO_ci=interval(delta),p=pv,
        S_minus_B_agreement_ci=interval(diff('S','B','agree')),B_minus_S_loss_ci=interval(diff('B','S')),stats=stats)
    (D/'verdict.json').write_text(json.dumps(report,indent=2)+'\n')
    print({k:v for k,v in report.items() if k!='stats'})

if __name__=='__main__': evaluate()
