"""Post-enumeration expansion, specified before any new model answers."""
import json,os,sys,random,fcntl,threading
from concurrent.futures import ThreadPoolExecutor,as_completed
from scoring import D,OLD,MODELS,ARMS,load,save,sha
from probe import v,prompt,parse,now,verify,ORIGINAL,SYS,LOCAL
F=D/'full'
def packet(x):
    f=OLD/'private'/x['model']/f"{x['case']}_{x['goal']}_dynamic_{x['round']}.request.json"
    b=load(f)['request']['body']
    msg=b.get('messages',b.get('input',b.get('contents')))[0]
    text=msg.get('parts',msg.get('content'))[0]['text']
    return json.loads(text.split('CURRENT_STATE_AND_HISTORY_SUMMARY\n')[1].splitlines()[0])
def freeze():
    assert not (D/'started.json').exists() and not (D/'private/calls').exists() and not (F/'design.json').exists()
    p=verify()
    states=load('states.json')
    js={m:[] for m in MODELS}
    packets={}
    rng=random.Random(716204)
    for x in states:
        if x['probe'] or not x['valid'] or x['loss']<=.1:continue
        x.update(probe=True,flip=rng.choice([True,False]),choice_flip=rng.choice([True,False]))
        packets[x['id']]=packet(x)
        text=prompt(p['cases'][x['case']],x,packets[x['id']],'repeat')
        assert x['case'] not in text and text.count(' | - | -')==6
        js[x['model']].extend([[x['id'],a] for a in ARMS])
    for jobs in js.values():rng.shuffle(jobs)
    assert len(packets)==152
    save('full/packets.json',packets)
    save('full/states.json',states)
    save('full/jobs.json',js)
    paths=['full/PROTOCOL_zh.md','full_sample.py','full/packets.json','full/states.json','full/jobs.json',
           'design.json','cache_fix.json','tree_cache.py','prepared.json','direct_check.json','states.json','scoring.py','probe.py']
    save('full/design.json',dict(at=now(),source={n:sha(n) for n in paths}))
    (F/'freeze.sha256').write_text(sha('full/design.json')+'  design.json\n')
    print(load('full/design.json')['at'],len(packets))
def check():
    assert sha('full/design.json')==(F/'freeze.sha256').read_text().split()[0]
    p=load('full/design.json')
    for n,h in p['source'].items():assert h==sha(n),n
    assert p['at']<load('started.json')['at']
def run(replay=False):
    check()
    p=verify()
    assert sha('answers.json')==load('completed.json')['digest']
    v.PRIVATE=D/'private'/'calls'
    states={x['id']:x for x in load('full/states.json')}
    packets=load('full/packets.json')
    js=load('full/jobs.json')
    payload0=v.payload
    def payload(config,messages,uid):
        messages[0]['content']=LOCAL.system
        return payload0(config,messages,uid)
    v.payload=payload
    def worker(m):
        stop=threading.Event()
        def one(job):
            if stop.is_set():return
            key,a=job
            x=states[key]
            assert x['model']==m
            LOCAL.system=ORIGINAL if a=='repeat' else SYS
            text=prompt(p['cases'][x['case']],x,packets[key],a)
            try:raw=v.answer(m,job,1,text,replay)
            except Exception:
                stop.set()
                print('check',job,flush=True)
                raise
            try:r=parse(raw,x,a)
            except (ValueError,TypeError,OverflowError):r=None
            return key,a,r
        with ThreadPoolExecutor(v.LIMIT[m]) as pool:
            fs=[pool.submit(one,j) for j in js[m]]
            for i,f in enumerate(as_completed(fs),1):
                f.result()
                if i%48==0:print(now(),m,i,'/',len(fs),flush=True)
            return [f.result() for f in fs]
    with (v.PRIVATE/'lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if not (F/'started.json').exists():
            assert not replay
            save('full/started.json',dict(at=now(),previous=sha('completed.json'),design=sha('full/design.json')))
        results=load('answers.json')
        assert set(results).isdisjoint(packets)
        with ThreadPoolExecutor(3) as pool:
            for rows in pool.map(worker,MODELS):
                for key,a,r in rows:results.setdefault(key,{})[a]=r
        assert len(results)==594 and all(set(y)==set(ARMS) for y in results.values())
        if not replay and not (F/'completed.json').exists():
            save('full/answers.json',results)
            save('full/completed.json',dict(at=now(),digest=sha('full/answers.json'),started=sha('full/started.json')))
        assert load('full/answers.json')==results and sha('full/answers.json')==load('full/completed.json')['digest']
        print('verified',len(packets)*4)
def score():
    import scoring
    check()
    assert load('full/completed.json')['digest']==sha('full/answers.json')
    assert load('completed.json')['digest']==sha('answers.json')
    for n,v0 in load('answers.json').items():assert load_full[n]==v0
    def source(n):
        if n=='prepared.json':return dict(digest=sha('full/states.json'))
        return load('full/'+n if n in ('answers.json','completed.json','states.json') else n)
    scoring.load=source
    scoring.sha=lambda n:sha('full/'+n if n in ('states.json','answers.json') else n)
    scoring.save=lambda n,x:save('full/'+n,x)
    out=scoring.csvout
    scoring.csvout=lambda n,x:out('full/'+n,x)
    scoring.main()
if __name__=='__main__':
    os.umask(0o077)
    if sys.argv[1]=='score':load_full=load('full/answers.json')
    dict(freeze=freeze,collect=run,replay=lambda:run(True),score=score)[sys.argv[1]]()
