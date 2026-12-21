"""Check exhaustive values with direct, uncached rollouts of selected schedules."""
import hashlib,random,sys
from concurrent.futures import ProcessPoolExecutor
from scoring import D,OLD,load,sha,save
from paths import np,protocol,v,verify,index,NAMES,GOALS,CACHE
from verify_run import ledger

def check_case(arg):
    k,c,rows,orig,checksum=arg
    t=np.load(CACHE/(k+'.npy'))
    assert hashlib.sha256(t.tobytes()).hexdigest()==checksum
    assert t.shape==(6,)*6+(2,)
    err=0
    seqs={tuple([a]*6) for a in NAMES}
    rng=random.Random(k)
    for _ in range(8):seqs.add(tuple(rng.choices(NAMES,k=6)))
    for x in rows:
        g=GOALS.index(x['goal'])
        seq=orig[x['model'],k,x['goal']]
        j=x['round']-1
        prefix=tuple(seq[:j])
        block=t[index(prefix)][...,g].reshape(6,-1)
        assert x['original']==seq[j]
        assert abs(x['loss']-(np.max(block)-np.max(block[NAMES.index(seq[j])])))<1e-8
        for a in NAMES:
            plan=prefix+tuple(x['plans'][a])
            assert len(plan)==6 and plan[j]==a
            assert abs(x['values'][a]-max(block[NAMES.index(a)]))<1e-8
            assert abs(t[index(plan)][g]-x['values'][a])<1e-8
            if x['probe'] and a in (x['original'],x['other']):seqs.add(plan)
        if x['probe']:
            seqs.add(tuple(seq))
            seqs.add(prefix+(x['other'],)+tuple(seq[j+1:]))
    import json
    from dataclasses import asdict
    for seq in sorted(seqs):
        def action(msg):
            return json.dumps(asdict(protocol.POLICIES[seq[len(msg)//2-1]]))
        run=protocol.experiment(c,'direct',action)
        assert not run['invalid_decisions']
        gains=v.metrics(run)
        err=max(err,ledger(run,c),max(abs(t[index(seq)][i]-gains[g]) for i,g in enumerate(GOALS)))
    assert err<1e-7
    return len(seqs),float(err)

if __name__=='__main__':
    p=verify()
    v.warm(p)
    pre=load('prepared.json')
    assert pre['digest']==sha('states.json') and pre['design']==sha('design.json')
    states=load('states.json')
    orig={(x['model'],x['case'],x['goal']):x['actions'] for x in load(OLD/'outcomes.json') if x['arm']=='dynamic'}
    args=[(k,c,[x for x in states if x['case']==k],orig,pre['tensors'][k]) for k,c in p['cases'].items()]
    with ProcessPoolExecutor(12) as pool:results=list(pool.map(check_case,args))
    result=dict(schedules=sum(n for n,x in results),max_error=max(x for n,x in results),checked_nodes=len(states),checked_plans=6*len(states))
    save('direct_check.json',result)
    print(result)
