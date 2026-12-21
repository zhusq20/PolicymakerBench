"""Cross-checks added after the protocol was frozen. No inference calls."""
from collections import Counter, defaultdict
from itertools import product
from statistics import mean
import csv, json, sys, math
from evaluate import D, sha, load, GOALS, ARMS

from functools import lru_cache
from concurrent.futures import ThreadPoolExecutor
load=lru_cache(maxsize=None)(load)

def cache_journals(roots):
    paths=[p for root in roots for p in root.glob('*/*.json') if p.name.endswith(('.request.json','.answer.json'))]
    with ThreadPoolExecutor(10) as pool:
        for _ in pool.map(load,paths):pass

def journal(p,w,fc,answers):
    ids,receipts=set(),set()
    usage=defaultdict(Counter)
    finish=Counter()
    errors=[]
    for m,k in product(p['models'],p['cases']):
        tables={}
        for goal,a in [('both','predict')]+list(product(GOALS,ARMS)):
            if a in ('S','F') and fc[m][k] is None:
                assert answers[m,k,goal,a]['skipped']
                continue
            base=D/'private'/m/f'{k}_{goal}_{a}_1'
            q,y=[load(base.with_suffix('.'+t+'.json')) for t in ['request','answer']]
            start,end=('predict_start','predicted') if a=='predict' else ('choice_start','completed')
            assert load(start+'.json')['at']<=q['at']<=y['at']<=load(end+'.json')['at']
            assert q['identity'] not in ids and q['identity']==q['request']['identity']
            ids.add(q['identity'])
            b=q['request']['body']
            assert not b['tools'] and q['request']['config']==p['models'][m]
            msg=b.get('messages',b.get('input',b.get('contents')))[0]
            text=msg.get('parts',msg.get('content'))[0]['text']
            assert k not in text and text.count('Market(A):')==1
            assert ('sole mandate' in text)==(a!='predict')
            if a=='predict':assert 'Do not select a policy.' in text
            if y['ok']:
                assert y['served']==p['models'][m]['model'] and y['response_id'] and y['response_id'] not in receipts
                receipts.add(y['response_id'])
                usage[m].update(y['tokens'])
                finish[y['finish']]+=1
            else:errors.append([m,k,goal,a,y['status']])
            tables[goal,a]=text.splitlines()[:-6]
            vals=fc[m][k] if a in ('S','F') else w[k]['target']['values'] if a=='O' else None
            for idx,line in enumerate(text.splitlines()[-6:]):
                label,tax,cap,x1,x2=line.split(' | ')
                name=f'T{int(float(tax)*100):02d}_'+('open' if cap=='null' else 'limit10')
                assert label=='ABCDEF'[idx]
                assert [x1,x2]==([f'{vals[name][g]:.6f}' for g in GOALS] if vals else ['-','-'])
        if fc[m][k]:
            for g in GOALS:
                assert tables[g,'S']==tables[g,'B'] and tables[g,'F']==tables[g,'O']
    assert len(ids)==len(receipts)+len(errors)==96+sum(not r.get('skipped') for r in answers.values())
    assert len(list((D/'private').glob('*/*.request.json')))==len(ids)
    return dict(sessions=len(ids),responses=len(receipts),usage=usage,finish=finish,errors=errors,
        transport_logs=len(list((D/'private').glob('*/*.error*.json'))))

def check(raw=False):
    p,w,fc,v=map(load,['design.json','worlds.json','forecasts.json','verdict.json'])
    assert p['at']<load('prepared.json')['started']<load('prepared.json')['at']<load('predict_start.json')['at']<load('predicted.json')['at']<load('choice_start.json')['at']<load('completed.json')['at']
    assert sha('design.json')==load('prepared.json')['design']==(D/'freeze.sha256').read_text().split()[0]
    for marker,key,source in [('predict_start','source','prepared'),('choice_start','source','predicted'),
                              ('predicted','start','predict_start'),('completed','start','choice_start'),
                              ('predicted','digest','forecasts'),('completed','digest','choices'),('prepared','digest','worlds')]:
        assert load(marker+'.json')[key]==sha(source+'.json')
    for name,h in p['source'].items():assert sha(name)==h,name
    for name,h in load('../mandate_validation/design.json')['source'].items():assert sha(D.parents[1]/name)==h,name
    models=list(p['models'])
    keys=set(product(models,p['cases'],GOALS,ARMS))
    answers={(r['model'],r['case'],r['goal'],r['arm']):r for r in load('choices.json')}
    assert set(answers)==keys and len(keys)==len(load('choices.json'))==768
    rows=list(csv.DictReader((D/'items.csv').open()))
    assert len(rows)==len(keys)
    pops={}
    ledger=0
    for k,x in w.items():
        c=p['cases'][k]
        sims=[x['target']]+x['donors']
        assert [z['seed'] for z in sims]==[c['seed']]+c['donors']
        for z in sims:
            assert pops.setdefault(z['seed'],z['pop'])==z['pop']
            ledger=max(ledger,z['error'])
        for a,g in product(x['mean'],GOALS):
            assert mean(z['values'][a][g] for z in x['donors'])==x['mean'][a][g]
    assert len(pops)==len(set(pops.values()))==272 and ledger<1e-8
    for r in rows:
        m,k,g,a=key=tuple(r[n] for n in ('model','case','goal','arm'))
        keys.remove(key)
        x=answers[key]
        assert x['action']==r['action']
        t={n:u[g] for n,u in w[k]['target']['values'].items()}
        loss=max(t.values())-t[x['action']]
        assert math.isclose(loss,float(r['loss'])) and (loss<=1e-6 and not x['bad'])==(r['hit']=='True')
        if fc[m][k]:
            f={n:u[g] for n,u in fc[m][k].items()}
            agree=f[x['action']]==max(f.values()) and not x['bad']
            assert agree==(r['agree']=='True')
            optimal={n for n in f if f[n]==max(f.values())}
            only=agree and all(t[n]<max(t.values())-1e-6 for n in optimal)
            assert only==(r['kind']=='forecast_only')
    assert not keys
    for m,a in product(models+['pool'],ARMS):
        rs=[r for r in rows if m in (r['model'],'pool') and r['arm']==a]
        s=v['stats'][m][a]
        assert math.isclose(mean(float(r['loss']) for r in rs),s['loss'])
        assert sum(r['agree']=='True' for r in rs)==s['agree']
        assert sum(r['hit']=='True' for r in rs)==s['correct']
        pairs=Counter((r['model'],r['case']) for r in rs if r['hit']=='True')
        assert sum(n==2 for n in pairs.values())==s['joint']
    diff=[sum(float(r['loss'])*(1 if r['arm']=='F' else -1) for r in rows
              if r['arm'] in ('F','O') and int(r['block'])==i)/12 for i in range(16)]
    sums=[0.]
    for x in diff:sums+=[y+x for y in sums]
    assert sum(y<=5e-11 for y in sums)/len(sums)==v['p']
    if raw:
        cache_journals([D/'private'])
        info=journal(p,w,fc,answers)
        info.update(max_ledger_error=ledger,populations=len(pops),invalid_forecasts=sum(t is None for m in fc.values() for t in m.values()),
            invalid_decisions=sum(r['bad'] for r in answers.values()),hashes={x:sha(x) for x in
            ['design.json','worlds.json','forecasts.json','choices.json','items.csv','blocks.csv','by_goal.csv','verdict.json']})
        (D/'audit.json').write_text(json.dumps(info,indent=2)+'\n')
    if (D/'audit.json').exists():
        for n,h in load('audit.json')['hashes'].items():assert sha(n)==h
    print('Verified timing, hashes, paired populations, all decision rows, joint scores and exact sign test.')
if __name__=='__main__':check('--journal' in sys.argv)
