"""Continue unstarted jobs after provider failure. Never resubmit a 500 or fabricate a receipt."""
import fcntl, os, sys, uuid
from concurrent.futures import ThreadPoolExecutor
import study
from study import (PRIVATE, MODELS, SYSTEM, read, write, verify, FIXED, payload, execute, now)
import shift

original = study.request

def guarded(m, folder, text, replay=False):
    req, ans, error = (folder/n for n in ['request.json','answer.json','error0.json'])
    if req.exists() and not ans.exists() and error.exists():
        e = read(error)
        assert e['status'] in (500,502,503,504) and e['kind']=='ProxyError'
        old=read(req)
        uid=old['identity']
        assert old==dict(identity=uid,session='mandate-transfer-'+uid,config=MODELS[m],
                         body=payload(MODELS[m],[dict(role='system',content=SYSTEM),
                                                dict(role='user',content=text)],uid))
        # The strict policy parser treats this missing response as invalid.
        # A 500 never creates an answer.json and is absent from the usage total.
        return ''
    return original(m,folder,text,replay)

def install():
    study.request=guarded
    shift.request=guarded

def resume(model,kind):
    os.umask(0o077)
    install()
    plan=verify()
    fixed=read(FIXED)
    for seed in study.SEEDS: study.protocol.population(seed)
    with (PRIVATE/f'continue-{model}-{kind}.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if kind=='main':
            jobs=[j for j in plan['jobs'] if not (PRIVATE/model/j[0]/j[1]/j[2]/'result.json').exists()]
            def work(j): execute(model,j,fixed)
        else:
            assert kind=='shift'
            assert shift.plan()==read(shift.DESIGN)['plan']
            texts=shift.make_prompts()
            jobs=[j for j in shift.plan()['jobs'] if not (shift.LOG/model/j[0]/j[1]/str(j[2])/j[3]/'request.json').exists()]
            def work(j): shift.one(model,j,texts,False)
        print(now(),model,kind,len(jobs),flush=True)
        with ThreadPoolExecutor(3) as pool:
            for i,_ in enumerate(pool.map(work,jobs),1):
                if i%12==0:print(now(),model,i,flush=True)

if __name__=='__main__': resume(*sys.argv[1:])
