"""Selected, exploratory cost changes. Reuses the exact one-shot input layout and journal."""
import csv, json, random, os, sys, fcntl
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from itertools import product
from study import (CASES, GOALS, HERE, PRIVATE, MODELS, read, write, digest, now, verify,
                   prompt, opening, request, policy_name, protocol, FIXED, POLICIES)

COSTS = (3,4)
DESIGN = HERE/'shift_design.json'
LOG = PRIVATE/'shift'

def data():
    options = {}
    with (HERE/'cost_transfer.csv').open() as f:
        for row in csv.DictReader(f):
            key = (row['case'],int(row['cost']))
            for p in POLICIES:
                options.setdefault(key,{}).setdefault(p,{})[row['goal']] = float(row[p])
    return options

def plan():
    verify()
    jobs = list(product(CASES,GOALS,COSTS,['table','blind']))
    random.Random(37011).shuffle(jobs)
    files = ['shift.py','SHIFT_zh.md','design.json','controls.py','cost_transfer.csv']
    return dict(hashes={name:digest(HERE/name) for name in files}, jobs=[list(j) for j in jobs],
                calls=len(jobs)*len(MODELS), models=MODELS)

def make_prompts():
    base = read(FIXED)
    options = data()
    texts = {}
    for k,case in CASES.items():
        packet=opening(case)
        for goal,arm in product(GOALS,['table','blind']):
            original=prompt(case,packet,goal,arm,base[k])
            for cost in COSTS:
                text=prompt(case,packet,goal,arm,options[k,cost])
                assert text.count('8*(2/8)^')==1
                assert text.splitlines()[:-6]==original.splitlines()[:-6]
                if arm=='blind': assert text==original
                texts[k,goal,cost,arm]=text.replace('8*(2/8)^',f'8*({cost}/8)^')
    return texts

def one(m, job, texts, replay):
    k,g,cost,arm=job
    path=LOG/m/k/g/str(cost)/arm
    raw=request(m,path,texts[tuple(job)],replay)
    try:
        action = policy_name(asdict(protocol.parse_policy(raw)[0]))
        invalid=0
    except (ValueError,TypeError,OverflowError):
        invalid,action=1,'T00_open'
    return dict(case=k,model=m,goal=g,cost=cost,arm=arm,action=action,invalid=invalid)

def main(mode):
    os.umask(0o077)
    texts=make_prompts()
    if mode=='prepare':
        assert not DESIGN.exists() and not LOG.exists()
        write(DESIGN,dict(created=now(),plan=plan()))
        print('Prepared',len(texts), 'per model')
        return
    frozen=read(DESIGN)['plan']
    assert frozen==plan()
    if mode=='collect':
        LOG.mkdir(parents=True, exist_ok=True)
        with (LOG/'lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            def worker(m):
                with ThreadPoolExecutor(3) as pool:
                    for i,_ in enumerate(pool.map(lambda j:one(m,j,texts,False),frozen['jobs']),1):
                        if i%32==0: print(now(),m,i,flush=True)
            with ThreadPoolExecutor(3) as pool: list(pool.map(worker,MODELS))
        return
    assert mode=='audit'
    seen, sessions, rows, errors = set(),set(),[],[]
    tokens={m:0 for m in MODELS}
    for m,j in product(MODELS,frozen['jobs']):
        k,g,cost,arm=j
        rows.append(one(m,j,texts,True))
        path=LOG/m/k/g/str(cost)/arm
        ans=read(path/'answer.json')
        tokens[m]+=ans['tokens']['total']
        seen.add(ans['response_id'])
        sessions.add(read(path/'request.json')['session'])
        errors.extend(read(p) for p in path.glob('error*.json'))
    assert len(seen)==len(sessions)==len(rows)==frozen['calls'] and all(e['rate_limit'] for e in errors)
    write(HERE/'shift_outcomes.json',rows)
    write(HERE/'shift_audit.json',dict(checked=now(),calls=len(rows),rejected=len(errors),unique_responses=len(seen),
          unique_sessions=len(sessions),tokens=tokens,invalid=sum(r['invalid'] for r in rows),
          results_sha256=digest(HERE/'shift_outcomes.json'),payloads_recreated=True))
    print(read(HERE/'shift_audit.json'))

if __name__=='__main__': main(sys.argv[1])
