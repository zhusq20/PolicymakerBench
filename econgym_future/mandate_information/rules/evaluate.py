import json,sys,random,os,fcntl,hashlib
from pathlib import Path
from statistics import mean
from itertools import product
from concurrent.futures import ThreadPoolExecutor
from aggregate import gain
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent))
from analysis import best,interval,test,load,GOALS
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(name,x):(D/name).write_text(json.dumps(x,indent=2)+'\n')
def read(name):return json.loads((D/name).read_text())
def design():
    jobs=[list(j) for j in product(load('design.json')['cases'],GOALS,['N','R'])]
    random.Random(225173).shuffle(jobs)
    return dict(jobs=jobs,source={n:sha(D/n) for n in ['PROTOCOL_zh.md','algorithm.txt','aggregate.py',
        'evaluate.py','../design.json','../worlds.json','../analysis.py','../run.py','../verdict.json']})
def lock():
    assert not (D/'design.json').exists() and not (D/'private').exists()
    from run import now,verify
    verify()
    save('design.json',dict(at=now(),**design()))
    (D/'freeze.sha256').write_text(sha(D/'design.json')+'  design.json\n')
    print(read('design.json')['at'],sha(D/'design.json'))
def verify():
    assert sha(D/'design.json')==(D/'freeze.sha256').read_text().split()[0]
    assert design()=={k:v for k,v in read('design.json').items() if k!='at'}
def validate():
    from run import now,verify as original
    verify()
    plan=original()
    start=now()
    worlds=load('worlds.json')
    errors=[]
    cache={}
    for k,c in plan['cases'].items():
        f=worlds[k]['target']['values']
        calc={}
        for a in f:
            key=(c['span'],c['future']['final_equipment_cost'],int(a[1:3])/100,a.endswith('limit10'))
            if key not in cache:cache[key]=gain(*key)
            calc[a]=dict(all=cache[key])
            errors.append(abs(cache[key]-f[a]['all']))
        assert best(calc,'all')==best(f,'all')
    assert len(errors)==192 and max(errors)<=1e-6
    report=dict(started=start,completed=now(),n=len(errors),unique=len(cache),max_error=max(errors))
    if (D/'validate.json').exists():assert read('validate.json')['max_error']==max(errors)
    else:save('validate.json',report)
    print(report)
def collect(replay=False):
    from run import v,now,prompt,asdict,protocol,verify as original
    verify()
    p=original()
    v.PRIVATE=D/'private'
    v.PRIVATE.mkdir(exist_ok=True)
    jobs=read('design.json')['jobs']
    appendix=(D/'algorithm.txt').read_text().strip()
    packets={k:v.opening(c) for k,c in p['cases'].items()}
    with (v.PRIVATE/'lock').open('a') as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        assert read('design.json')['at']<read('validate.json')['started'] and read('validate.json')['max_error']<=1e-6
        if not (D/'started.json').exists():
            assert not replay
            save('started.json',dict(at=now(),validation=sha(D/'validate.json')))
        assert read('started.json')['at']>read('validate.json')['completed'] and read('started.json')['validation']==sha(D/'validate.json')
        def worker(m):
            def one(job):
                k,g,a=job
                text=prompt(p['cases'][k],g,'N',{},packets[k])
                mark='\nCURRENT_STATE_AND_HISTORY_SUMMARY\n'
                assert text.count(mark)==1
                if a=='R':text=text.replace(mark,'\n'+appendix+'\n'+mark)
                raw=v.answer(m,job,1,text,replay)
                try:act,bad=v.policy_name(asdict(protocol.parse_policy(raw)[0])),False
                except (ValueError,TypeError,OverflowError):act,bad='T00_open',True
                return dict(model=m,case=k,goal=g,arm=a,action=act,invalid=bad)
            with ThreadPoolExecutor(v.LIMIT[m]) as pool:
                results=[]
                for i,x in enumerate(pool.map(one,jobs),1):
                    results.append(x)
                    if i%32==0:print(now(),m,i,flush=True)
                return results
        with ThreadPoolExecutor(3) as pool:rows=sum(pool.map(worker,v.MODELS),[])
        if not replay and not (D/'completed.json').exists():
            save('decisions.json',rows)
            save('completed.json',dict(at=now(),digest=sha(D/'decisions.json')))
        assert read('decisions.json')==rows and read('completed.json')['digest']==sha(D/'decisions.json')
        ids=set()
        responses=set()
        for m,j in product(v.MODELS,jobs):
            base=v.path(m,j,1)
            req,ans=[v.read(base.with_suffix('.'+s+'.json')) for s in ['request','answer']]
            assert read('started.json')['at']<=req['at']<=ans['at']<=read('completed.json')['at']
            ids.add(req['identity'])
            if ans['ok']:
                assert ans['response_id'] and ans['response_id'] not in responses
                responses.add(ans['response_id'])
        assert len(ids)==len(rows)==384
        print('verified',len(ids),len(responses))
def analyze():
    verify()
    assert sha(D/'decisions.json')==read('completed.json')['digest']
    rows=read('decisions.json')
    plan=load('design.json')
    worlds=load('worlds.json')
    models=list(plan['models'])
    assert len(rows)==384 and {(x['model'],x['case'],x['goal'],x['arm']) for x in rows}==set(product(models,plan['cases'],GOALS,['N','R']))
    for r in rows:
        f=worlds[r['case']]['target']['values']
        g=r['goal']
        r.update(loss=max(v[g] for v in f.values())-f[r['action']][g],switch=best(f,'all').isdisjoint(best(f,'lower')),
                 hit=not r['invalid'] and r['action'] in best(f,g),block=plan['cases'][r['case']]['block'])
    def summary(m,a):
        rs=[x for x in rows if x['arm']==a and (m=='pool' or m==x['model'])]
        out=dict(invalid=sum(x['invalid'] for x in rs))
        for g in GOALS:
            s=[x for x in rs if x['goal']==g]
            out[g]=dict(loss=mean(x['loss'] for x in s),correct=sum(x['hit'] for x in s))
        for key,subset in [('joint',rs),('switch',[x for x in rs if x['switch']])]:
            out[key]=len(subset)//2-len({(x['case'],x['model']) for x in subset if not x['hit']})
        return out
    stats={m:{a:summary(m,a) for a in ['N','R']} for m in models+['pool']}
    def blocks(a):
        return [mean(x['loss'] for x in rows if x['arm']==a and x['goal']=='all' and x['block']==i) for i in range(16)]
    n,r=blocks('N'),blocks('R')
    delta=[a-b for a,b in zip(n,r)]
    quality=sum(x['invalid'] for x in rows)<=.01*384 and all(z['invalid']<=.03*192 for z in stats['pool'].values())
    ci=interval(r)
    pv=test(delta)
    report=dict(stats=stats,quality=quality,R_ci=ci,improvement=mean(delta),ci=interval(delta),p=pv,
                resolved=quality and mean(n)>1 and mean(r)<=min(1,.25*mean(n)) and pv<=.05,
                residual=quality and ci[0]>1)
    save('verdict.json',report)
    print(report)
if __name__=='__main__':
    os.umask(0o077)
    dict(freeze=lock,validate=validate,collect=collect,replay=lambda:collect(True),score=analyze)[sys.argv[1]]()
