"""Independent, standard-library checks of raw summaries and scored contrasts."""
import hashlib,json,csv,math,itertools,sys
from collections import defaultdict,Counter
from statistics import mean
from pathlib import Path
from decimal import Decimal
from datetime import datetime, timezone
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def get(file):
    return json.loads((HERE/file).read_text())

def independent():
    p=get('design.json')
    prep=get('prepared.json')
    start=get('started.json')
    end=get('completed.json')
    assert p['frozen_utc']<prep['started']<prep['completed']<start['at']<end['at']
    assert sha(HERE/'design.json')==prep['design']==(HERE/'freeze.sha256').read_text().split()[0]
    assert sha(HERE/'worlds.json')==prep['worlds'] and sha(HERE/'decisions.json')==end['decisions']
    assert sha(HERE/'prepared.json')==start['prepared']
    for manifest in [p['sources'],get('../mandate_validation/design.json')['source']]:
        assert all(sha(ROOT/k)==v for k,v in manifest.items())
    worlds=get('worlds.json')
    report=get('verdict.json')
    scores=report['stats']
    answers=get('decisions.json')
    assert len(answers)==len(set((r['model'],r['case'],r['goal'],r['arm']) for r in answers))==960
    exact={}
    forecast={}
    hashes={}
    error=0
    for k,w in worlds.items():
        for z in [w['target']]+w['donors']:
            assert hashes.setdefault(z['seed'],z['pop'])==z['pop']
            error=max(error,z['error'])
            for a,g in itertools.product(z['values'],['all','lower']):
                assert abs(z['values'][a][g]-sum(z['half'][a][g])/2)<1e-8
        for g in ('all','lower'):
            f={a:q[g] for a,q in w['target']['values'].items()}
            exact[k,g]={a:max(f.values())-x for a,x in f.items()}
            def displayed(sets,a):
                return sum(Decimal(format(mean(z['half'][a][g][j] for z in sets),'.6f')) for j in (0,1))/2
            full={a:displayed([w['target']],a) for a in f}
            assert all(exact[k,g][a]<=1e-6 for a in f if full[a]==max(full.values()))
            d={a:displayed(w['donors'],a) for a in f}
            forecast[k,g]={a for a in f if d[a]==max(d.values())}
    assert len(hashes)==len(set(hashes.values()))==272 and error<1e-8
    with (HERE/'forecast.csv').open() as f: rule=list(csv.DictReader(f))
    assert len(rule)==64
    for r in rule:
        key=(r['case'],r['goal'])
        assert r['action']==min(forecast[key]) and abs(float(r['loss'])-exact[key][r['action']])<1e-10
    metric=defaultdict(list)
    for r in answers:
        k,g,a,m=r['case'],r['goal'],r['arm'],r['model']
        pol=r['action']
        for name in [m,'pool']:
            metric[name,a].append((k,m,g,pol,exact[k,g][pol],r['invalid']))
    details=[]
    for (m,a),records in metric.items():
        def passed(q):return not q[-1] and q[-2]<=1e-6
        winners=lambda k,g:{act for act,x in exact[k,g].items() if x<=1e-6}
        switch=lambda k:winners(k,'all').isdisjoint(winners(k,'lower'))
        pairs=defaultdict(list)
        for q in records:pairs[q[:2]].append(q)
        joint=sum(all(map(passed,v)) for v in pairs.values())
        s=scores[m][a]
        assert s['correct']==joint and s['n']==len(pairs)
        assert s['switch_correct']==sum(switch(k) and all(map(passed,v)) for (k,_),v in pairs.items())
        assert abs(s['loss']-mean(q[-2] for q in records))<1e-10
        for g in ['all','lower']:
            group=[q for q in records if q[2]==g]
            follow=sum(not bad and act in forecast[k,g] for k,_,_,act,_,bad in group) if a.startswith('D') else None
            details.append(dict(model=m,condition=a,goal=g,n=len(group),optimal=sum(map(passed,group)),
                forecast_optimal=follow,mean_loss=mean(q[-2] for q in group),
                wrong_other_winner=sum(not bad and switch(k) and act in winners(k,'lower' if g=='all' else 'all')
                                       for k,_,_,act,_,bad in group),
                invalid=sum(q[-1] for q in group)))
    with (HERE/'by_goal.csv').open('w') as f:
        w=csv.DictWriter(f,fieldnames=details[0].keys())
        w.writeheader()
        w.writerows(sorted(details,key=lambda r:(r['model'],r['condition'],r['goal'])))
    for a,b,key,rate in [('N','D+','loss_N_minus_Dplus',False),('T+','T','rate_Tplus_minus_T',True)]:
        def block(arm,i):
            rs=[q for q in metric['pool',arm] if p['cases'][q[0]]['block']==i]
            assert len(rs)==12
            if rate:return 1-len({q[:2] for q in rs if not passed(q)})/6
            return mean(q[-2] for q in rs)
        diffs=[block(a,i)-block(b,i) for i in range(16)]
        sums=[0.]
        for x in diffs:sums+=[t+x for t in sums]
        assert report[key]['p']==sum(t<=5e-11 for t in sums)/len(sums)
        assert abs(report[key]['mean']-mean(diffs))<1e-10
    return dict(max_relative_error=error,populations=len(hashes),trajectories=len(hashes)*2*6,
                displayed_optima_valid=True,score_checks=True)

def journal(info):
    receipts=set()
    failures=[]
    usage=defaultdict(Counter)
    ledger={}
    for r in get('decisions.json'):
        m=r['model']
        name='_'.join([r['case'],r['goal'],r['arm'],'1'])
        base=HERE/'private'/m/name
        for ext in ['request','answer']:
            f=base.with_suffix('.'+ext+'.json')
            ledger[str(f.relative_to(HERE))]=sha(f)
        q=get(f)
        if q['ok']:
            assert q['served']==get('design.json')['models'][m]['model']
            receipts.add(q['response_id'])
            usage[m].update(q['tokens'])
        else:
            assert r['invalid']
            failures.append(dict(model=m,job=name,status=q['status']))
    assert len(receipts)+len(failures)==960
    counts={key:len(list((HERE/'private').glob('*/*.'+key+'*.json'))) for key in ['request','answer','error']}
    assert counts['request']==counts['answer']==960
    info.update(at=datetime.now(timezone.utc).isoformat(),usage=usage,failures=failures,
        receipts=len(receipts),files=counts,journal=hashlib.sha256(json.dumps(ledger,sort_keys=True).encode()).hexdigest(),
        sha256={f:sha(HERE/f) for f in ['design.json','worlds.json','decisions.json','verdict.json','items.csv','by_goal.csv','forecast.csv','blocks.csv']})
    (HERE/'audit.json').write_text(json.dumps(info,indent=2)+'\n')

if __name__=='__main__':
    checks=independent()
    if '--journal' in sys.argv:journal(checks)
    print('PASS',checks)
