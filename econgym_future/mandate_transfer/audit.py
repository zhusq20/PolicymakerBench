"""Recreate all requests offline. Check the provider receipts and replay every policy path."""
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from continuation import install, shift
from itertools import product
from threading import Lock
usage_lock = Lock()
import hashlib, json, math
from study import (CASES, MODELS, GOALS, ARMS, SEEDS, HERE, PRIVATE, POLICIES, SYSTEM, FIXED,
                   protocol, verify, execute, digest, read, write, metrics, prompt, opening, now)


def check_ledger(result, case):
    rows = result['rows']
    assert len(rows)==60
    maxerr = 0.
    for i,row in enumerate(rows):
        def eq(x,y):
            nonlocal maxerr
            err = abs(x-y)/max(1.,abs(x),abs(y))
            assert math.isfinite(err) and err < 1e-8
            maxerr = max(maxerr,err)
        assert row['period']==i+1 and row['policy']==result['decisions'][i//10]['active_policy']
        eq(row['coverage'], min(24,math.floor(24*i*case['future']['coverage_speed']/20))/24)
        eq(row['equipment_cost'], 8*(2/8)**min(1,i/20))
        eq(row['output'], row['wage_income']+row['ai_rent']+row['ordinary_rent'])
        eq(row['output'], row['investment']+row['population']*row['consumption_per_household'])
        eq(row['ai_income_tax'],row['policy']['ai_income_tax']*max(row['ai_rent']-row['ai_depreciation'],0))
        eq(row['dividend']+row['ai_income_tax']+row['investment'],row['ai_rent']+row['ordinary_rent'])
        eq(row['commissioned_book'],rows[i-2]['investment'] if i>=2 else 0.)
        eq(row['ai_book']+row['pending_book'],row['investment']-row['ai_depreciation']+
           (rows[i-1]['ai_book']+rows[i-1]['pending_book'] if i else 0.))
    return maxerr


def run():
    plan = verify()
    fixed = read(FIXED)
    install()
    failures, errors = [], []
    original = protocol.experiment
    cases_seen = {}
    populations = defaultdict(set)
    ledger = []
    def checked(case,*args,**kwargs):
        r = original(case,*args,**kwargs)
        ledger.append(check_ledger(r,case))
        assert cases_seen.setdefault(case['id'],r['opening'])==r['opening']
        populations[case['seed']].add(r['population_hash'])
        return r
    protocol.experiment = checked
    traces, hashes = [], {}
    ids, sessions = set(), set()
    finishes = Counter()
    usage = {m:Counter() for m in MODELS}
    for key,case in CASES.items():
        for p in POLICIES:
            r=checked(case,p)
            assert fixed[key][p]==metrics(r)
        for goal in GOALS:
            a,b,c = [prompt(case, opening(case), goal, arm, fixed[key]) for arm in ARMS[:3]]
            assert b==c and a!=b
            assert b.splitlines()[:-6]==a.splitlines()[:-6]
            for x,y in zip(a.splitlines()[-6:],b.splitlines()[-6:]):
                assert x.split(' | ')[:2]==y.split(' | ')[:2] and y.endswith(' | - | -')
        for arm in ARMS:
            full,low = [prompt(case,opening(case),g,arm,fixed[key]) for g in GOALS]
            assert full.replace('among all households.', 'among the lower-income half of households.')==low
    def replay_main(job):
        m,key,g,arm=job
        result=execute(m,(key,g,arm),fixed,True)
        folder=PRIVATE/m/key/g/arm
        for step in range(1,len(result['actions'])+1):
            base=folder/str(step)
            req=read(base/'request.json')
            assert req['session'] not in sessions
            sessions.add(req['session'])
            hashes[str((base/'request.json').relative_to(PRIVATE))]=digest(base/'request.json')
            if (base/'error0.json').exists():
                errors.extend(read(p) for p in base.glob('error*.json'))
            if not (base/'answer.json').exists():
                failures.append(dict(model=m,case=key,goal=g,arm=arm,step=step,**read(base/'error0.json')))
                assert result['invalid']>0
                continue
            ans=read(base/'answer.json')
            assert req['body']['tools']==[] and ans['served']==MODELS[m]['model']
            assert ans['response_id'] and ans['response_id'] not in ids
            ids.add(ans['response_id'])
            finishes[ans['finish']]+=1
            with usage_lock:
                usage[m].update(ans['tokens'])
                usage[m].update(calls=1)
            for file in (base/'answer.json',):
                hashes[str(file.relative_to(PRIVATE))]=digest(file)
        return dict(model=m,case=key,goal=g,arm=arm,**result)
    with ThreadPoolExecutor(10) as pool:
        traces=list(pool.map(replay_main,product(MODELS,CASES,GOALS,ARMS)))
    assert len(sessions)==len(ids)+len(failures)==plan['expected_calls']
    assert len(ledger)==288 and len(traces)==576
    assert sum(v['calls'] for v in usage.values())==len(ids)
    assert set(populations)==set(SEEDS) and all(len(s)==1 for s in populations.values())
    assert len(set.union(*populations.values()))==6
    assert all((e['rate_limit'] and e['status']==429) or e in [{k:f[k] for k in e} for f in failures] for e in errors)
    assert len(errors)==len(failures)+sum(e['rate_limit'] for e in errors)
    write(PRIVATE/'ids.json',dict(ids=sorted(ids),sessions=sorted(sessions)))
    write(PRIVATE/'journal_hashes.json', hashes)
    write(HERE/'outcomes.json',traces)
    write(HERE/'audit.json',dict(status='passed',at=now(), unique_sessions=len(sessions), unique_responses=len(ids),
        invalid_by_model={m:sum(t['invalid'] for t in traces if t['model']==m) for m in MODELS},
        failed_calls=failures,rate_limit_rejections=sum(e["rate_limit"] for e in errors), finishes=dict(finishes), tokens=usage, fixed_replays=144,dynamic_replays=144,
        audited_periods=len(ledger)*60, max_relative_error=max(ledger), distinct_populations=len(populations),
        matched_prompts=True, payloads_recreated=True, tools=False, outcomes_sha256=digest(HERE/'outcomes.json'),
        design_sha256=digest(HERE/'design.json'),journal_sha256=digest(PRIVATE/'journal_hashes.json')))
    print(read(HERE/'audit.json'))

def shifted():
    install()
    plan=shift.plan()
    assert plan==read(shift.DESIGN)['plan']
    texts=shift.make_prompts()
    rows, failures, errors = [], [], []
    sessions, ids = set(), set()
    usage={m:Counter() for m in MODELS}
    def replay_shift(item):
        m,job=item
        k,g,cost,arm=job
        row=shift.one(m,job,texts,True)
        path=shift.LOG/m/k/g/str(cost)/arm
        sessions.add(read(path/'request.json')['session'])
        if (path/'error0.json').exists(): errors.extend(read(p) for p in path.glob('error*.json'))
        if not (path/'answer.json').exists():
            assert row['invalid']
            failures.append(dict(model=m,case=k,goal=g,cost=cost,arm=arm,**read(path/'error0.json')))
            return row
        ans=read(path/'answer.json')
        assert ans['response_id']
        ids.add(ans['response_id'])
        with usage_lock:
            usage[m].update(ans['tokens'])
            usage[m].update(calls=1)
        return row
    with ThreadPoolExecutor(10) as pool:
        rows=list(pool.map(replay_shift,product(MODELS,plan['jobs'])))
    assert len(sessions)==len(ids)+len(failures)==plan['calls']
    assert len(errors)==len(failures)+sum(e['rate_limit'] for e in errors)
    assert sum(v['calls'] for v in usage.values())==len(ids)
    write(PRIVATE/'ids_shift.json',dict(ids=sorted(ids),sessions=sorted(sessions)))
    write(HERE/'shift_outcomes.json',rows)
    write(HERE/'shift_audit.json',dict(status='passed',at=now(),unique_sessions=len(sessions),unique_responses=len(ids),
          tokens=usage,failed_calls=failures,rate_limit_rejections=sum(e['rate_limit'] for e in errors),
          invalid=sum(r['invalid'] for r in rows),outcomes_sha256=digest(HERE/'shift_outcomes.json'),payloads_recreated=True))
    print(read(HERE/'shift_audit.json'))

if __name__=='__main__':
    import sys
    if 'shift' in sys.argv: shifted()
    else: run()
    if (PRIVATE/'ids.json').exists() and (PRIVATE/'ids_shift.json').exists():
        for field in ['ids','sessions']:
            assert not set(read(PRIVATE/'ids.json')[field]).intersection(read(PRIVATE/'ids_shift.json')[field])
        print('Disjoint sessions and response IDs across experiments.')
