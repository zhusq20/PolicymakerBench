"""Offline verification only. Compare stored requests to reconstructed messages, replay outcomes, check ledgers."""
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from statistics import mean
import hashlib, json, math, sys
from experiment import (HERE, PLAN, OPTIONS, PRIVATE, MODELS, SETTINGS, GOALS, PHRASES, ARMS, protocol,
                        inputs, now, read, write, digest, POLICIES, execute, metrics, path, text_for, opening_by_id)

def ledger(r,c):
    assert len(r['rows'])==60 and len(r['decisions'])==6
    errors=[]
    def check(x,y):
        err=abs(x-y)/max(1,abs(x),abs(y))
        assert math.isfinite(err) and err<1e-8
        errors.append(err)
    for i,row in enumerate(r['rows']):
        assert row['period']==i+1 and row['policy']==r['decisions'][i//10]['active_policy']
        check(row['coverage'],min(24,(24*i)//c['span'])/24)
        check(row['equipment_cost'],8*(c['future']['final_equipment_cost']/8)**min(1,i/20))
        check(row['output'],row['population']*row['consumption_per_household']+row['investment'])
        check(row['output'],row['ai_rent']+row['ordinary_rent']+row['wage_income'])
        check(row['ai_income_tax'],row['policy']['ai_income_tax']*max(0,row['ai_rent']-row['ai_depreciation']))
        check(row['ai_rent']+row['ordinary_rent'],row['investment']+row['dividend']+row['ai_income_tax'])
        check(row['commissioned_book'],r['rows'][i-2]['investment'] if i>=2 else 0)
        check(row['ai_book']+row['pending_book'],row['investment']-row['ai_depreciation']+
              (r['rows'][i-1]['ai_book']+r['rows'][i-1]['pending_book'] if i else 0))
    ref=r['opening']['initial_no_ai_reference']
    for g,key in [('all','consumption_per_household'),('lower','bottom_half_mean_consumption')]:
        check(metrics(r)[g],100*(mean(v[key] for v in r['rows'])/ref[key]-1))
    return max(errors)

def verify_controls(plan,fixed):
    pops=defaultdict(set)
    errors=[]
    for k,c in plan['cases'].items():
        for p in POLICIES:
            r=protocol.experiment(c,p)
            pops[c['seed']].add(r['population_hash'])
            assert fixed[k][p]==metrics(r)
            errors.append(ledger(r,c))
        for arm in ARMS+['dynamic']:
            w=c['word'] if arm=='dynamic' else arm[-1]
            a,b=[text_for(c,g,arm,opening_by_id(k),fixed[k]) for g in GOALS]
            assert a.replace(PHRASES[w]['all'],PHRASES[w]['lower'])==b
            for string in [a,b]:
                assert k not in string and 'coverage_speed' not in string
                assert f"floor(24*(t-1)/{c['span']})" in string
                assert f"8*({c['future']['final_equipment_cost']}/8)^" in string
                for line in string.splitlines()[-6:]:
                    tax,cap,v1,v2=line.split(' | ')
                    p=next(n for n,a0 in POLICIES.items() if a0.ai_income_tax==float(tax)
                           and a0.investment_limit_to_output==json.loads(cap))
                    assert [v1,v2]==([f'{fixed[k][p][g]:.6f}' for g in GOALS] if arm.startswith('show') else ['-','-'])
    assert len(pops)==16 and len(set.union(*pops.values()))==16 and all(len(x)==1 for x in pops.values())
    # Check population disjointness by actual arrays as well as seed.
    for s in [401,402,403,404,501,701,702,703,704,705,861,862,863,864,865,866]:
        x=protocol.population(s)
        h=hashlib.sha256(b''.join(x[k].tobytes() for k in ['age','ability','wealth','eligible'])).hexdigest()
        assert h not in set.union(*pops.values())
    return errors,pops

def run(only_controls=False):
    plan,fixed=inputs()
    prep=read(HERE/'prepared.json')
    start=read(HERE/'started.json')
    assert plan['frozen_utc']<prep['started']<prep['completed']<start['at']
    assert start['design']==digest(PLAN) and start['fixed']==digest(OPTIONS)
    checks,pops=verify_controls(plan,fixed)
    print('Reproduced controls',len(checks),max(checks),flush=True)
    if only_controls:return
    end=read(HERE/'completed.json')
    original=protocol.experiment
    def checked(c,*args,**kwargs):
        r=original(c,*args,**kwargs)
        assert r['population_hash'] in pops[c['seed']]
        checks.append(ledger(r,c))
        return r
    protocol.experiment=checked
    def one(item):
        m,job=item
        r=execute(m,job,plan,fixed,replay=True)
        receipts=[]
        bad=0
        for step in range(1,len(r['actions'])+1):
            f=path(m,job,step)
            q=f.with_suffix('.request.json')
            a=f.with_suffix('.answer.json')
            request=read(q)
            answer=read(a)
            assert start['at']<=request['at']<=answer['at']<=end['at']
            assert request['request']['config']==SETTINGS[m] and request['request']['body']['tools']==[]
            assert request['request']['identity']==request['identity']
            errs=[]
            for j in range(3):
                file=f.with_suffix(f'.error{j}.json')
                if not file.exists():break
                errs.append(read(file))
            if answer['ok']:
                assert answer['served']==SETTINGS[m]['model'] and answer['response_id']
                try: protocol.parse_policy(answer['output'])
                except (ValueError,TypeError,OverflowError): bad+=1
            else:
                assert errs and errs[-1]['status']==answer['status']
                bad+=1
            assert all(e['limited'] and e['status']==429 for e in (errs if answer['ok'] else errs[:-1]))
            receipts.append((m,f.name,request['identity'],answer,errs,digest(q),digest(a)))
        assert bad==r['invalid']
        return r,receipts
    with ThreadPoolExecutor(10) as pool:
        results=list(pool.map(one,product(MODELS,plan['jobs'])))
    ids=set()
    sessions=set()
    usage={m:Counter() for m in MODELS}
    finishes=Counter()
    failures=[]
    journal={}
    retries=0
    for r,receipts in results:
        for m,name,uid,a,errs,qh,ah in receipts:
            assert uid not in sessions
            sessions.add(uid)
            retries+=len(errs)-int(not a['ok'])
            journal[m+'/'+name]=[qh,ah]
            if a['ok']:
                assert a['response_id'] not in ids
                ids.add(a['response_id'])
                finishes[a['finish']]+=1
                usage[m].update(a['tokens'])
                usage[m]['responses']+=1
            else:failures.append(dict(model=m,job=name,status=a['status']))
    assert len(journal)==len(sessions)==len(ids)+len(failures)==2112
    assert len(checks)==384 and len(results)==1152
    assert sum(len(list((PRIVATE/m).glob('*.request.json'))) for m in MODELS)==2112
    assert sum(len(list((PRIVATE/m).glob('*.answer.json'))) for m in MODELS)==2112
    write(PRIVATE/'journal_sha256.json',journal)
    write(HERE/'outcomes.json',[r for r,_ in results])
    write(HERE/'audit.json',dict(at=now(),status='passed',matched_technology=True,exact_replays=True,
        design=digest(PLAN),fixed=digest(OPTIONS),outcomes=digest(HERE/'outcomes.json'),journal=digest(PRIVATE/'journal_sha256.json'),
        sessions=len(sessions),responses=len(ids),failures=failures,rate_limit_retries=retries,usage=usage,
        finish_reasons=finishes,populations=len(pops),fixed_replays=192,dynamic_replays=192,periods=len(checks)*60,
        max_relative_error=max(checks),invalid=[dict(model=r['model'],case=r['case'],goal=r['goal'],arm=r['arm'],count=r['invalid'])
                                               for r,_ in results if r['invalid']]))
    print(read(HERE/'audit.json'))

if __name__=='__main__': run('--controls' in sys.argv)
