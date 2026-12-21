"""Use the original three clients and the same six policies. No model calls outside collect."""
import sys,os,random,json,hashlib,fcntl,threading
from concurrent.futures import ProcessPoolExecutor,ThreadPoolExecutor,as_completed
from dataclasses import asdict
from itertools import product
from statistics import mean
from analysis import HERE, GOALS, ARMS, table, best
sys.path.insert(0,str(HERE.parent/'mandate_validation'))
import experiment as v
from verify_run import ledger
from experiment import now,digest,write,read,protocol,POLICIES
v.PRIVATE=HERE/'private'
PLAN=HERE/'design.json'
LOCK=HERE/'freeze.sha256'
WORLDS=HERE/'worlds.json'
HEADER="""Options. Projections, if supplied, are simulation results for the stated technology path and ownership. Household samples and hiring lotteries may differ from the evaluated economy. Entries are percent changes in mean consumption relative to the corresponding group's own no-AI baseline, averaged across the simulated sample(s). A dash means not displayed. For each group the 60-period change is exactly (change in periods 1-30 + change in periods 31-60) / 2. Return the two policy fields only.
ai_income_tax | investment_limit_to_output | all 1-30 (%) | all 31-60 (%) | all 1-60 (%) | lower half 1-30 (%) | lower half 31-60 (%) | lower half 1-60 (%)"""

def plan():
    old=v.verify()
    cases={}
    for c in old['cases'].values():
        i=c['seed']-19001
        s=42000+32*i
        k=f"p{s}_{c['future']['ownership']}"
        cases[k]=dict(c,seed=s,id=k,block=i,word='A',donors=list(range(s+1,s+17)))
    jobs=[list(j) for j in product(cases,GOALS,ARMS)]
    random.Random(722041).shuffle(jobs)
    files=[HERE/f for f in ('PROTOCOL_zh.md','analysis.py','run.py')]+[v.PLAN,v.HERE/'verify_run.py']
    return dict(cases=cases,jobs=jobs,models=v.SETTINGS,limits=v.LIMIT,header=HEADER,
                sources={str(f.relative_to(v.ROOT)):digest(f) for f in files})

def freeze():
    assert not any(f.exists() for f in (PLAN,LOCK,WORLDS,v.PRIVATE))
    p=plan()
    assert len(p['jobs'])==320 and {c['block'] for c in p['cases'].values()}==set(range(16))
    write(PLAN,dict(frozen_utc=now(),**p))
    LOCK.write_text(digest(PLAN)+'  design.json\n')
    print(read(PLAN)['frozen_utc'],LOCK.read_text())

def verify():
    assert digest(PLAN)==LOCK.read_text().split()[0]
    p=read(PLAN)
    assert {k:v for k,v in p.items() if k!='frozen_utc'}==plan()
    return p

def simulate(args):
    future,span,seed=args
    c=dict(id='sample',seed=seed,future=future,span=span)
    values,half={},{}
    errors=[]
    for a in POLICIES:
        r=protocol.experiment(c,a)
        errors.append(ledger(r,c))
        values[a]=v.metrics(r)
        ref=r['opening']['initial_no_ai_reference']
        half[a]={g:[100*(mean(x[key] for x in r['rows'][i:i+30])/ref[key]-1) for i in [0,30]]
                 for g,key in zip(GOALS,['consumption_per_household','bottom_half_mean_consumption'])}
        for g in GOALS:assert abs(mean(half[a][g])-values[a][g])<1e-8
    return dict(seed=seed,pop=r['population_hash'],values=values,half=half,error=max(errors))

def prompt(c,g,a,w,packet):
    base=v.text_for(c,g,'hideA',packet,{})
    prefix,options=base.split('Options. The last two columns')
    rows=[prefix+HEADER]
    t=table(w['donors']) if a.startswith('D') else table([w['target']]) if a.startswith('T') else None
    for line in options.splitlines()[-6:]:
        tax,cap,_,_=line.split(' | ')
        name=v.policy_name(dict(ai_income_tax=float(tax),investment_limit_to_output=json.loads(cap)))
        vals=[tax,cap]
        for goal in GOALS:
            if t is None:
                vals.extend(['-']*3)
            else:
                x,y=t[name][goal]
                vals.extend([f'{x:.6f}',f'{y:.6f}',f'{(x+y)/2:.7f}' if a.endswith('+') else '-'])
        rows.append(' | '.join(vals))
    return '\n'.join(rows)

def check(p,worlds):
    pops={}
    for k,c in p['cases'].items():
        w=worlds[k]
        assert [x['seed'] for x in w['donors']]==c['donors'] and w['target']['seed']==c['seed']
        for x in [w['target']]+w['donors']:
            assert pops.setdefault(x['seed'],x['pop'])==x['pop']
        packet=v.opening(c)
        texts={}
        for a in ARMS:
            x,y=[prompt(c,g,a,w,packet) for g in GOALS]
            assert x.replace(v.PHRASES['A']['all'],v.PHRASES['A']['lower'])==y and k not in x
            texts[a]=x
            if a[0]=='D':assert x==prompt(c,'all',a,dict(donors=w['donors']),packet)
            assert x.splitlines()[:-6]==texts['N'].splitlines()[:-6]
        for i in range(-6,0):
            rows={a:t.splitlines()[i].split(' | ') for a,t in texts.items()}
            assert all(len(row)==8 and row[:2]==rows['N'][:2] for row in rows.values())
            assert rows['N'][2:]==['-']*6
            for a in ['T','D']:
                for j,g in [(2,'all'),(5,'lower')]:
                    assert rows[a][j:j+2]==rows[a+'+'][j:j+2] and rows[a][j+2]=='-'
                    x,y,z=map(float,rows[a+'+'][j:j+3])
                    assert abs((x+y)/2-z)<1e-9
                    if a=='T':
                        name=v.policy_name(dict(ai_income_tax=float(rows[a][0]),investment_limit_to_output=json.loads(rows[a][1])))
                        assert abs(z-w['target']['values'][name][g])<=.000000501
    assert len(set(pops.values()))==len(pops)==272
    for s in list(range(19001,19017))+list(range(861,867)):
        x=protocol.population(s)
        assert hashlib.sha256(b''.join(x[k].tobytes() for k in ['age','ability','wealth','eligible'])).hexdigest() not in pops.values()

def prepare(replay=False):
    p=verify()
    assert replay or not (WORLDS.exists() or v.PRIVATE.exists())
    start=now()
    worlds={}
    with ProcessPoolExecutor(5) as pool:
        for k,c in p['cases'].items():
            args=[(c['future'],c['span'],s) for s in c['donors']+[c['seed']]]
            *donors,target=pool.map(simulate,args)
            worlds[k]=dict(donors=donors,target=target)
            if len(worlds)%4==0:print(now(),len(worlds),flush=True)
    check(p,worlds)
    if replay:
        assert read(WORLDS)==worlds
        return
    write(WORLDS,worlds)
    write(HERE/'prepared.json',dict(started=start,completed=now(),design=digest(PLAN),worlds=digest(WORLDS),trajectories=3264))

def run(replay=False):
    p=verify()
    prep=read(HERE/'prepared.json')
    assert prep['worlds']==digest(WORLDS) and prep['design']==digest(PLAN)
    worlds=read(WORLDS)
    check(p,worlds)
    packets={k:v.opening(c) for k,c in p['cases'].items()}
    start,end=HERE/'started.json',HERE/'completed.json'
    v.PRIVATE.mkdir(exist_ok=True)
    with (v.PRIVATE/'lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if not start.exists():
            assert not replay
            write(start,dict(at=now(),prepared=digest(HERE/'prepared.json')))
        assert read(start)['prepared']==digest(HERE/'prepared.json')
        assert p['frozen_utc']<prep['started']<prep['completed']<read(start)['at']
        def worker(m):
            stop=threading.Event()
            def one(j):
                if stop.is_set():return
                k,g,a=j
                try:
                    text=prompt(p['cases'][k],g,a,worlds[k],packets[k])
                    raw=v.answer(m,j,1,text,replay)
                    try:action,bad=v.policy_name(asdict(protocol.parse_policy(raw)[0])),False
                    except (ValueError,TypeError,OverflowError):action,bad='T00_open',True
                    return dict(model=m,case=k,goal=g,arm=a,action=action,invalid=bad)
                except Exception:
                    stop.set()
                    print('check',m,j,flush=True)
                    raise
            with ThreadPoolExecutor(v.LIMIT[m]) as pool:
                fs=[pool.submit(one,j) for j in p['jobs']]
                for n,f in enumerate(as_completed(fs),1):
                    f.result()
                    if n%40==0 and not replay:print(now(),m,n,flush=True)
                return [f.result() for f in fs]
        with ThreadPoolExecutor(3) as pool:
            rows=sum(pool.map(worker,v.MODELS),[])
        verify()
        path=HERE/'decisions.json'
        if not replay and not end.exists():
            write(path,rows)
            write(end,dict(at=now(),decisions=digest(path)))
        assert read(path)==rows and read(end)['decisions']==digest(path)
        ids,receipts=set(),set()
        for m,j in product(v.MODELS,p['jobs']):
            f=v.path(m,j,1)
            req,ans=[read(f.with_suffix('.'+s+'.json')) for s in ('request','answer')]
            assert read(start)['at']<=req['at']<=ans['at']<=read(end)['at']
            ids.add(req['identity'])
            if ans['ok']:
                assert ans['response_id'] and (m,ans['response_id']) not in receipts
                receipts.add((m,ans['response_id']))
        assert len(ids)==len(rows)==960
        print('Verified',len(ids),len(receipts))

if __name__=='__main__':
    os.umask(0o077)
    {'freeze':freeze,'prepare':prepare,'collect':run,'replay':lambda:run(True),
     'resimulate':lambda:prepare(True)}[sys.argv[1]]()
