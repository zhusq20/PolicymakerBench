"""Exhaustive search using the original simulator. No network calls."""
import copy,json,sys,os,random,hashlib
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from dataclasses import asdict
from functools import lru_cache
import numpy as np
from scoring import D,OLD,MODELS,ARMS,load,sha,save
sys.path.insert(0,str(OLD))
import experiment as v
from experiment import now,protocol,POLICIES
from verify_run import ledger
NAMES=list(POLICIES)
GOALS=['all','lower']
FIELDS=['consumption_per_household','bottom_half_mean_consumption']
CACHE=D/'private'/'trees'

def design():
    old=v.verify()
    assert sha(OLD/'outcomes.json')==load(OLD/'audit.json')['outcomes']
    names=['paths.py','scoring.py','probe.py','PROTOCOL_zh.md','test_blind.py',
           '../mandate_validation/design.json','../mandate_validation/experiment.py',
           '../mandate_validation/verify_run.py','../mandate_validation/outcomes.json','../mandate_validation/audit.json']
    return dict(source={n:sha(n) for n in names},models=v.SETTINGS,cases=old['cases'],
        names=NAMES,policies={k:asdict(p) for k,p in POLICIES.items()},workers=v.LIMIT)
def verify():
    assert sha('design.json')==(D/'freeze.sha256').read_text().split()[0]
    p=load('design.json')
    assert {k:x for k,x in p.items() if k!='at'}==design()
    return p
def freeze():
    assert not any((D/n).exists() for n in ('design.json','freeze.sha256','private','states.json'))
    p=design()
    save('design.json',dict(at=now(),**p))
    (D/'freeze.sha256').write_text(sha('design.json')+'  design.json\n')
    print(load('design.json')['at'],sha('design.json'))

def make_env(c):
    return protocol.TaskEconomy(c['seed'],protocol.TaskFuture(**c['future']),people=protocol.population(c['seed']))
def branch(env,a):
    # step mutates these arrays in place, replaces the queue, and only reads prior orders.
    e=copy.copy(env)
    e.ai=env.ai.copy()
    e.book=env.book.copy()
    e.history=[]
    for _ in range(10):e.step(POLICIES[a])
    return e
def signature(e):
    return (e.t,e.ai.tobytes(),e.book.tobytes(),
        tuple((x['due'],x['book'],x['capacity'].tobytes()) for x in e.pipeline))
def subtree(args):
    c,idx=args
    env=make_env(c)
    reference=make_env(dict(c,future=dict(name='reference',coverage_speed=0.,final_equipment_cost=8.,
        ownership=c['future']['ownership']))).step(protocol.TaskPolicy())
    scale=np.array([100/(60*reference[k]) for k in FIELDS])
    cache={}
    def rec(e,choices):
        arr=[]
        for name in choices:
            child=branch(e,name)
            reward=np.array([sum(r[k] for r in child.history) for k in FIELDS])*scale
            if child.t<60:
                key=signature(child)
                if key not in cache:cache[key]=rec(child,NAMES)
                reward=reward+cache[key]
            arr.append(reward)
        return np.stack(arr)
    values=rec(env,[NAMES[idx]])[0]-100
    assert values.shape==(6,)*5+(2,) and np.isfinite(values).all()
    return c['id'],idx,values

def play(c,seq):
    e=make_env(c)
    sums=np.zeros(2)
    for name in seq:
        e=branch(e,name)
        sums+=[sum(r[k] for r in e.history) for k in FIELDS]
    ref=make_env(dict(c,future=dict(name='reference',coverage_speed=0.,final_equipment_cost=8.,
        ownership=c['future']['ownership']))).step(protocol.TaskPolicy())
    return 100*(sums/(60*np.array([ref[k] for k in FIELDS]))-1)

def index(seq):return tuple(NAMES.index(x) for x in seq)
def rows_for(x,c,tensor):
    k,m,g=x['case'],x['model'],x['goal']
    t=tensor[...,GOALS.index(g)]
    seq=x['actions']
    actions=index(seq)
    assert abs(t[actions]-x['outcomes'][g])<1e-7
    rows=[]
    for j,a in enumerate(actions):
        sub=t[actions[:j]]
        values=sub.reshape(6,-1).max(axis=1)
        # Fix lexicographic ties by the locked order of policy actions.
        plans=[]
        for i in range(6):
            coords=np.unravel_index(np.argmax(sub[i]),sub[i].shape)
            plans.append([NAMES[i]]+[NAMES[l] for l in coords])
        alt=max((i for i in range(6) if i!=a),key=lambda i:values[i])
        loss=float(max(values)-values[a])
        suffix=actions[j+1:]
        swap=float(sub[(alt,)+suffix]-sub[(a,)+suffix])
        tail=index(plans[alt][1:])
        shared=float(sub[(alt,)+tail]-sub[(a,)+tail])
        r=dict(id=f'{m}_{k}_{g}_{j+1}',model=m,case=k,goal=g,owner=c['future']['ownership'],
            block=c['seed']-19001,round=j+1,original=seq[j],other=NAMES[alt],loss=loss,
            contrast=float(values[alt]-values[a]),swap_realized=swap,swap_optimal=shared,
            robust=bool(min(swap,shared)>.1),probe=False,
            values=dict(zip(NAMES,map(float,values))),plans=dict(zip(NAMES,plans)))
        rows.append(r)
    for r in sorted(rows[:-1],key=lambda y:(-y['loss'],y['round']))[:2]:
        if r['loss']>.1:r['probe']=True
    rows[-1]['probe']=True
    assert abs(sum(r['loss'] for r in rows)-(t.max()-t[actions]))<1e-7
    return rows

def replay(x,c,rows):
    m,k,g=x['model'],x['case'],x['goal']
    packets=[]
    def answer(messages):
        j=len(packets)
        packet=v.compact_packet(messages)
        raw=v.answer(m,[k,g,'dynamic'],j+1,v.text_for(c,g,'dynamic',packet,{}),True)
        packets.append(packet)
        return raw
    sim=protocol.experiment(c,'validation',answer)
    err=ledger(sim,c)
    assert [v.policy_name(d['active_policy']) for d in sim['decisions']]==x['actions']
    assert hashlib.sha256(json.dumps(sim['rows'],sort_keys=True,default=float).encode()).hexdigest()==x['history_sha256']
    assert v.metrics(sim)==x['outcomes']
    for r,d in zip(rows,sim['decisions']):r['valid']=d['valid']
    return packets,err

def prepare(recompute=False):
    p=verify()
    cases=p['cases']
    v.warm(p)
    assert recompute or not (D/'prepared.json').exists()
    CACHE.mkdir(parents=True,exist_ok=True)
    start=now()
    tensors={}
    args=list(product(cases.values(),range(6)))
    random.Random(12826).shuffle(args)
    from concurrent.futures import as_completed
    with ProcessPoolExecutor(40) as pool:
        for n,f in enumerate(as_completed([pool.submit(subtree,z) for z in args]),1):
            k,i,a=f.result()
            if k not in tensors:tensors[k]=np.empty((6,)*6+(2,))
            tensors[k][i]=a
            if n%12==0:print(now(),'subtrees',n,flush=True)
    digest={}
    for k,t in tensors.items():
        digest[k]=hashlib.sha256(t.tobytes()).hexdigest()
        if not recompute:np.save(CACHE/(k+'.npy'),t)
    original=[x for x in load(OLD/'outcomes.json') if x['arm']=='dynamic']
    assert len(original)==192
    allrows=[]
    packets={}
    max_error=0
    for x in original:
        k=x['case']
        rows=rows_for(x,cases[k],tensors[k])
        history,err=replay(x,cases[k],rows)
        max_error=max(max_error,err)
        for r,h in zip(rows,history):
            if r['probe']:packets[r['id']]=h
        allrows.extend(rows)
    rng=random.Random(192030)
    jobs={m:[] for m in MODELS}
    for r in allrows:
        if not r['probe']:continue
        r['flip']=rng.choice([True,False])
        r['choice_flip']=rng.choice([True,False])
        jobs[r['model']].extend([[r['id'],a] for a in ARMS])
    for js in jobs.values():rng.shuffle(js)
    assert len(allrows)==1152 and sum(not x['valid'] for x in allrows)==3
    if recompute:
        assert load('states.json')==allrows and load('prepared.json')['tensors']==digest
        assert load('packets.json')==packets and load('jobs.json')==jobs
        return
    save('states.json',allrows)
    save('packets.json',packets)
    save('jobs.json',jobs)
    save('prepared.json',dict(started=start,at=now(),design=sha('design.json'),digest=sha('states.json'),
        packets=sha('packets.json'),jobs=sha('jobs.json'),tensors=digest,orig_replayed=len(original),
        max_ledger_error=max_error,plans=32*6**6,requests={m:len(js) for m,js in jobs.items()}))
    print(now(),len(packets),'states',flush=True)
if __name__=='__main__':
    os.umask(0o077)
    dict(freeze=freeze,prepare=prepare,resimulate=lambda:prepare(True))[sys.argv[1]]()
