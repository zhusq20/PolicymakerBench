"""Four isolated calls per selected decision. Never send a forecast to a decision."""
import sys,os,json,fcntl,threading
from concurrent.futures import ThreadPoolExecutor,as_completed
from dataclasses import asdict
from paths import v,verify,protocol,POLICIES,now
from scoring import D,MODELS,ARMS,save,load,sha
SYS='Analyze the supplied simulated economy. Return only the requested JSON. Do not provide private deliberation.'
ORIGINAL=v.SYSTEM
LOCAL=threading.local()
def orientation(x,arm):
    return x['choice_flip'] if arm=='choose' else x['flip']^(arm=='reverse')
def prompt(c,x,packet,arm):
    original=v.text_for(c,x['goal'],'dynamic',packet,{})
    if arm=='repeat':return original
    # Only public inputs and dates plus the two anonymized policy schedules.
    text='The technology path'+original.split('The technology path',1)[1]
    text=text.split('Return exactly one JSON')[0]+'- `ai_income_tax`:'+text.split('- `ai_income_tax`:',1)[1]
    text=text.split('If your response is malformed')[0]+'## Reading observations'+text.split('## Reading observations',1)[1]
    text=text.split('Options. The last two columns')[0]
    prefix=('The term lasts 60 periods. You have no tools or simulator. The past is fixed and identical under both schedules. '
            'From the current period until period 60, each schedule is binding exactly as listed. Nothing after period 60 counts. '
            'The lower-income half is reselected each period by disposable income.\n')
    if arm=='choose':
        task=v.PHRASES[c['word']][x['goal']]+' Choose one schedule. Return only {"choice":"A"} or {"choice":"B"}.'
    else:
        task=('Forecast which schedule produces the higher 60-period average of mean consumption per household for each group. '
              'Report both groups independently. No recommendation. For each group use A or B, or T only for an exact tie. '
              'Return only a JSON object with keys "all" for all households and "lower" for the lower-income half, each with a single letter value.')
    choices=[x['original'],x['other']]
    if orientation(x,arm):choices.reverse()
    lines=['Binding schedules. Each row specifies periods, ai_income_tax, investment_limit_to_output.']
    for label,key in zip('AB',choices):
        lines.append('Schedule '+label)
        for j,name in enumerate(x['plans'][key],x['round']-1):
            pol=POLICIES[name]
            lines.append(f'{j*10+1}-{j*10+10} | {pol.ai_income_tax} | {json.dumps(pol.investment_limit_to_output)}')
    return prefix+task+'\n\n'+text+'\n'.join(lines)+'\n'+task

def parse(raw,x,arm):
    if arm=='repeat':return v.policy_name(asdict(protocol.parse_policy(raw)[0]))
    s=raw.strip()
    if s.startswith('```') and s.endswith('```') and s.splitlines()[0] in ('```','```json'):
        s='\n'.join(s.splitlines()[1:-1])
    def unique(pairs):
        if len(dict(pairs))!=len(pairs):raise ValueError
        return dict(pairs)
    r=json.loads(s,object_pairs_hook=unique)
    choice=arm=='choose'
    if type(r)!=dict or set(r)!=({'choice'} if choice else {'all','lower'}):raise ValueError
    def decode(label):
        if label=='T' and not choice:return 'tie'
        if label not in ('A','B'):raise ValueError
        return 'original' if (label=='B')==orientation(x,arm) else 'other'
    return decode(r['choice']) if choice else {k:decode(v0) for k,v0 in r.items()}

def run(replay=False):
    p=verify()
    prep=load('prepared.json')
    assert p['at']<prep['started']<prep['at']
    for key,n in [('digest','states'),('design','design'),('packets','packets'),('jobs','jobs')]:
        assert prep[key]==sha(n+'.json')
    states={x['id']:x for x in load('states.json') if x['probe']}
    jobs=load('jobs.json')
    packets=load('packets.json')
    assert set(packets)==set(states)
    v.PRIVATE=D/'private'/'calls'
    v.PRIVATE.mkdir(exist_ok=True)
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
            try:result=parse(raw,x,a)
            except (ValueError,TypeError,OverflowError):result=None
            return key,a,result
        with ThreadPoolExecutor(v.LIMIT[m]) as pool:
            fs=[pool.submit(one,j) for j in jobs[m]]
            for i,f in enumerate(as_completed(fs),1):
                f.result()
                if i%48==0:print(now(),m,i,'/',len(fs),flush=True)
            return [f.result() for f in fs]
    with (v.PRIVATE/'lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if not (D/'started.json').exists():
            assert not replay
            save('started.json',dict(at=now(),prepared=sha('prepared.json')))
        assert prep['at']<load('started.json')['at'] and load('started.json')['prepared']==sha('prepared.json')
        results={k:{} for k in states}
        with ThreadPoolExecutor(3) as pool:
            for rows in pool.map(worker,MODELS):
                for k,a,r in rows:results[k][a]=r
        assert all(set(row)==set(ARMS) for row in results.values())
        verify()
        if not replay and not (D/'completed.json').exists():
            save('answers.json',results)
            save('completed.json',dict(at=now(),digest=sha('answers.json'),started=sha('started.json')))
        assert results==load('answers.json') and sha('answers.json')==load('completed.json')['digest']
        print('verified',len(results)*4)
if __name__=='__main__':
    os.umask(0o077)
    dict(collect=run,replay=lambda:run(True))[sys.argv[1]]()
