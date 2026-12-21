"""Offline, loss-weighted classification fixed before counterfactual replay."""
import json,random,hashlib,csv
from pathlib import Path
from collections import Counter
from statistics import mean
D=Path(__file__).resolve().parent
OLD=D.parent/'mandate_validation'
MODELS=['gpt','haiku55','gemini']
ARMS=['repeat','forward','reverse','choose']
TYPES=['forecast','decision','recovered','contradiction','unstable_choice','unstable_forecast',
       'invalid_new','invalid_original','unprobed','small']
def load(name):return json.loads((D/name).read_text())
def sha(name):return hashlib.sha256((D/name).read_bytes()).hexdigest()
def save(name,x):
    path=D/name
    tmp=path.with_suffix(path.suffix+'.tmp')
    tmp.write_text(json.dumps(x,indent=2,ensure_ascii=False)+'\n')
    tmp.replace(path)
def csvout(name,rows):
    with (D/name).open('w') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
def eligible(x):return x['valid'] and x['loss']>.1 and x['probe']
def classify(x,repeat=True,both=True):
    if not x['valid']:return 'invalid_original'
    if x['loss']<=.1:return 'small'
    if not x['probe']:return 'unprobed'
    if any(x[a] is None for a in ARMS if (repeat or a!='repeat') and (both or a!='reverse')):return 'invalid_new'
    if repeat and x['repeat']!=x['original']:return 'unstable_choice'
    if x['forward']=='tie' or (both and x['reverse']!=x['forward']):return 'unstable_forecast'
    return {('original','original'):'forecast',('other','original'):'decision',
            ('other','other'):'recovered',('original','other'):'contradiction'}[x['forward'],x['choose']]
def ratios(rows):
    total=sum(x['loss'] for x in rows)
    return {k:sum(x['loss'] for x in rows if x['kind']==k)/total if total else 0 for k in TYPES}
def summarize(rows):
    rs=[x for x in rows if eligible(x)]
    probed=[x for x in rows if x['probe']]
    total=sum(x['loss'] for x in rows)
    stable=[x for x in rs if x['forward'] in ('other','original') and x['forward']==x['reverse']]
    def count(group):return {k:sum(x['kind']==k for x in group) for k in TYPES}
    def choice(group):
        ss=[x for x in stable if x['forward']==group and x['choose']]
        return dict(n=len(ss),wrong=sum(x['choose']=='original' for x in ss))
    return dict(n=len(rows),loss_sum=total,probed=len(probed),eligible=len(rs),
        eligible_loss=sum(x['loss'] for x in rs),coverage=sum(x['loss'] for x in rs)/total if total else 0,
        valid={a:sum(x[a]!=None for x in probed) for a in ARMS},
        repeat_same=sum(x['original']==x['repeat'] for x in rs),stable=len(stable),stable_right=choice('other'),
        stable_wrong=choice('original'),counts=count(rows),shares=ratios(rows))
def intervals(rows):
    blocks=[]
    for i in range(16):
        c=Counter()
        for x in rows:
            if x['block']==i:c[x['kind']]+=x['loss']
        blocks.append([sum(c.values())]+[c[k] for k in TYPES])
    rng=random.Random(516021)
    samples={k:[] for k in TYPES}
    for _ in range(20000):
        picked=rng.choices(blocks[:8],k=8)+rng.choices(blocks[8:],k=8)
        d,*vals=map(sum,zip(*picked))
        for k,n in zip(TYPES,vals):samples[k].append(n/d if d else 0)
    for v in samples.values():v.sort()
    return {k:[v[499],v[19499]] for k,v in samples.items()}
def main():
    assert sha('design.json')==(D/'freeze.sha256').read_text().split()[0]
    for name,h in load('design.json')['source'].items():assert sha(name)==h,name
    assert load('prepared.json')['digest']==sha('states.json')
    assert load('completed.json')['digest']==sha('answers.json')
    data=load('states.json')
    answers=load('answers.json')
    assert set(answers)=={x['id'] for x in data if x['probe']}
    rows=[]
    for x in data:
        a=answers.get(x['id'],{})
        r={k:v for k,v in x.items() if k not in ('values','plans')}
        for arm in ARMS:
            v=a.get(arm)
            r[arm]=v[x['goal']] if arm in ('forward','reverse') and v else v
        r['kind']=classify(r)
        rows.append(r)
    assert len(rows)==len({x['id'] for x in rows})==1152
    csvout('items.csv',rows)
    groups={'pool':rows,'early':[x for x in rows if x['round']<6],
        'robust_early':[x for x in rows if x['round']<6 and x['robust']],
        'last':[x for x in rows if x['round']==6]}
    for key in ['model','goal','owner','round']:
        for val in sorted(set(x[key] for x in rows)):
            groups[str(val)]=[x for x in rows if x[key]==val]
    stats={k:summarize(rs) for k,rs in groups.items()}
    ci=intervals(rows)
    s=stats['pool']
    quality=s['coverage']>=.8 and min(s['valid'].values())>=.95*s['probed'] and s['eligible']>0 and s['stable']>=.70*s['eligible']
    dominant={k:quality and s['shares'][k]>=.5 and ci[k][0]>1/3 and
        sum(stats[m]['shares'][k]>=.4 for m in MODELS)>=2 for k in TYPES[:3]}
    loose={key:ratios([dict(x,kind=classify(x,*args)) for x in rows]) for key,args in
        [('no_repeat',(False,True)),('one_probe',(True,False)),('neither',(False,False))]}
    save('verdict.json',dict(quality=quality,dominant=dominant,ci=ci,stats=stats,loose=loose))
    print(quality,dominant,s,ci)
if __name__=='__main__':main()
