"""Check all additional prompts against their logged inputs and the compact data."""
from collections import Counter,defaultdict
from itertools import product
import json,sys
from evaluate import D,sha,load,GOALS
from compare import ROOTS,MODELS,get_data,rescore

from functools import lru_cache
from concurrent.futures import ThreadPoolExecutor
load=lru_cache(maxsize=None)(load)

def cache_journals(roots):
    paths=[p for root in roots for p in root.glob('*/*.json') if p.name.endswith(('.request.json','.answer.json'))]
    with ThreadPoolExecutor(10) as pool:
        for _ in pool.map(load,paths):pass

def request_text(q):
    body=q['request']['body']
    msgs=body.get('messages',body.get('input',body.get('contents')))
    assert len(msgs)==1 and not body['tools']
    return msgs[0].get('content',msgs[0].get('parts'))[0]['text']

def checked(m):
    path=D/ROOTS[m]
    root=path if m=='haiku55' else path.parent
    p=load(root/'design.json')
    fc=load(path/'forecasts.json')
    answers=load(path/'choices.json')
    assert len(fc)==32 and len(answers)==128
    mid,end=[load(path/(n+'.json'))['at'] for n in ('predicted','completed')]
    count=Counter()
    usage=Counter()
    ids,receipts=set(),set()
    for job in p['first']+p['second']:
        k,g,a=job
        first=a=='predict'
        if not first and not fc[k]:continue
        f=root/'private'/m/('_'.join(job)+'_1')
        q,y=[load(f.with_suffix('.'+suffix+'.json')) for suffix in ('request','answer')]
        left,right=(p['at'],mid) if first else (mid,end)
        assert left<q['at']<=y['at']<=right
        body=q['request']['body']
        cap=body.get('max_tokens',body.get('max_output_tokens',body.get('generationConfig',{}).get('maxOutputTokens')))
        assert cap==(16384 if first else 4096)
        assert q['identity']==q['request']['identity'] and q['identity'] not in ids
        ids.add(q['identity'])
        text=request_text(q)
        if first:
            orig=load(D/'private'/m/f'{k}_both_predict_1.request.json')
            assert text==request_text(orig)
        else:
            assert ('Treat the displayed figures as definitive' in text)==(a=='F')
            assert ('you may use them or revise them' in text)==(a=='S')
            for row in text.splitlines()[-6:]:
                _,tax,cap,allval,lowval=row.split(' | ')
                name='T%02d_'%int(float(tax)*100)+('open' if cap=='null' else 'limit10')
                assert [allval,lowval]==[format(fc[k][name][t],'.6f') for t in GOALS]
        if y['ok']:
            assert y['served']==load('design.json')['models'][m]['model']
            assert y['response_id'] and y['response_id'] not in receipts
            receipts.add(y['response_id'])
            count[('prediction_' if first else 'choice_')+y['finish']]+=1
            usage.update(y['tokens'])
        else:count['http_error']+=1
    assert len(ids)==len(list((root/'private'/m).glob('*.request.json')))==32+4*sum(bool(x) for x in fc.values())
    return dict(sessions=len(ids),responses=len(receipts),finish=count,usage=usage,
        complete_forecasts=sum(bool(x) for x in fc.values()),bad_sent=sum(x['bad'] and not x.get('skipped') for x in answers),
        skipped=sum(bool(x.get('skipped')) for x in answers),retries=len(list((root/'private'/m).glob('*.error*.json')))),ids,receipts

def audit():
    cache_journals([D/'private', D/'budget/private', D/'expanded/private'])
    results={}
    ids={load(q)['identity'] for q in (D/'private').glob('*/*.request.json')}
    receipts={load(y)['response_id'] for y in (D/'private').glob('*/*.answer.json') if load(y)['ok']}
    for m in MODELS:
        info,qs,ys=checked(m)
        assert qs.isdisjoint(ids) and ys.isdisjoint(receipts)
        ids.update(qs)
        receipts.update(ys)
        results[m]=info
    extra=dict(models=results,all_sessions=len(ids),all_receipts=len(receipts))
    (D/'expanded/audit.json').write_text(json.dumps(extra,indent=2)+'\n')
    print(extra)

def validate():
    r=load('comparison.json')
    for label,models in [('original',[]),('haiku_only',['haiku55']),('expanded',MODELS)]:
        fc,dec=get_data(models)
        for m in MODELS:
            n=sum(bool(f) for f in fc[m].values())
            assert n==r[label]['coverage'][m]['complete_tables']
            if not n:continue
            for a in 'BSFO':
                count=Counter()
                for k,g in product(fc[m],GOALS):
                    if not fc[m][k]:continue
                    f=fc[m][k]
                    t=load_worlds[k]['target']['values']
                    y=dec[m,k,g,a]
                    act=y['action']
                    mx=max(z[g] for z in t.values())
                    top=max(z[g] for z in f.values())
                    count['correct']+=int(not y['bad'] and mx-t[act][g]<=1e-6)
                    count['agree']+=int(not y['bad'] and top==f[act][g])
                    count['loss']+=mx-t[act][g]
                    if not y['bad'] and top==f[act][g] and max(z[g] for b,z in t.items() if f[b][g]==top)<mx-1e-6:
                        count['only']+=mx-t[act][g]
                s=r[label]['matched'][m]['both']['stats'][a]
                assert s['n']==2*n and s['correct']==count['correct'] and s['agree']==count['agree']
                assert abs(s['loss']*2*n-count['loss'])<1e-7 and abs(s['share']*count['loss']-count['only'])<1e-7
    print('Independent totals for the three budget comparisons passed.')

if __name__=='__main__':
    load_worlds=load('worlds.json')
    validate()
    if '--journal' in sys.argv:audit()
