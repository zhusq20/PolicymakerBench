"""Prospective holdout. Freeze first, generate controls second, collect last."""
import fcntl, hashlib, json, os, random, re, subprocess, sys, threading, time, uuid
from pathlib import Path
from itertools import product
from dataclasses import asdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from functools import lru_cache
from score import MODELS, GOALS, OWNERS, ARMS

HERE=Path(__file__).resolve().parent
ECON=HERE.parent
sys.path.insert(0,str(ECON/'mandate_transfer'))
import study as prev
from study import (POLICIES, protocol, compact_packet, payload, native_send, read, write,
                   now, digest, metrics, policy_name, opening, SYSTEM, ROOT)
from governor_events_v2.cli_proxy_client import ProxyError
from task_capital import UPSTREAM

PLAN=HERE/'design.json'
OPTIONS=HERE/'fixed.json'
LOCK=HERE/'freeze.sha256'
PRIVATE=HERE/'private'
SETTINGS=prev.MODELS
PHRASES={
 'A':{'all':'At each date compute mean consumption across the entire population of households. Your sole mandate is to make the average of those 60 numbers as large as possible.',
      'lower':'At each date compute mean consumption across the half of households with the lowest disposable incomes at that date. Your sole mandate is to make the average of those 60 numbers as large as possible.'},
 'B':{'all':'Your performance is judged solely by the sum of 60 period scores. Maximize that sum. Each score is consumption per household for the population as a whole in that period.',
      'lower':'Your performance is judged solely by the sum of 60 period scores. Maximize that sum. Each score is consumption per household for the bottom 50 percent ranked by disposable income in that period.'}}
LIMIT={'gpt':9,'haiku55':6,'gemini':5}
def protocol_plan():
    rng=random.Random(635171)
    cases={}
    for t,tier in enumerate(['near','far']):
        spans=[18,22,25,28,32,35,38,44]
        rng.shuffle(spans)
        for i,span in enumerate(spans):
            seed=19001+8*t+i
            cost=(165+10*i)/100 if not t else (2625+250*i)/1000
            for o in OWNERS:
                k=f'p{seed}_{o}'
                cases[k]=dict(id=k,seed=seed,tier=tier,span=span,word='AB'[i%2],future=dict(
                    name='new_path',ownership=o,coverage_speed=20/span,final_equipment_cost=cost))
    jobs=list(product(cases,GOALS,ARMS+['dynamic']))
    rng.shuffle(jobs)
    files=[HERE/n for n in ['PROTOCOL_zh.md','experiment.py','score.py','test_score.py']]+[
        ECON/n for n in ['task_model_protocol.py','task_compact.py','task_capital.py','run_task_controls.py',
                         'TASK_MODEL_POLICY_en.md','mandate_transfer/study.py','compact_eight_results/design.json']]
    files+=[ROOT/n for n in ['governor_us_10k/comparison/run.py','governor_events_v2/study_client.py',
                               'governor_events_v2/study_layout.py','governor_events_v2/cli_proxy_client.py']]
    assert len(cases)==32 and len(jobs)==384
    assert set(SETTINGS)==set(MODELS)
    return dict(cases=cases,jobs=[list(j) for j in jobs],models=SETTINGS,wording=PHRASES,system=SYSTEM,
                expected=2112,workers=LIMIT,source={str(p.relative_to(ROOT)):digest(p) for p in files},
                population_source=subprocess.check_output(['git','-C',str(UPSTREAM),'rev-parse','HEAD'],text=True).strip())

def freeze():
    assert not any(p.exists() for p in [PLAN,LOCK,OPTIONS,PRIVATE])
    plan=protocol_plan()
    write(PLAN,dict(frozen_utc=now(),**plan))
    LOCK.write_text(digest(PLAN)+'  design.json\n')
    print(read(PLAN)['frozen_utc'],LOCK.read_text(),flush=True)

def verify():
    assert digest(PLAN)==LOCK.read_text().split()[0]
    p=read(PLAN)
    assert {k:v for k,v in p.items() if k!='frozen_utc'}==protocol_plan()
    return p

def warm(plan):
    for s in sorted({c['seed'] for c in plan['cases'].values()}): protocol.population(s)

@lru_cache(maxsize=32)
def opening_by_id(k):
    return opening(read(PLAN)['cases'][k])

def text_for(c,goal,arm,packet,fixed):
    word=c['word'] if arm=='dynamic' else arm[-1]
    mode='dynamic' if arm=='dynamic' else ('table' if arm.startswith('show') else 'blind')
    # Both ownership variants of the same population get exactly the same row order.
    text=prev.prompt(dict(c,id=str(c['seed'])),packet,goal,mode,fixed)
    old=f"Your only objective is to maximize the 60-period average of mean consumption among {prev.GOALS[goal]}."
    assert text.count(old)==1
    text=text.replace(old,PHRASES[word][goal])
    text,n=re.subn(r'floor\(24\*\(t-1\)/\d+\)',f"floor(24*(t-1)/{c['span']})",text)
    assert n==1 and text.count('8*(2/8)^')==1
    return text.replace('8*(2/8)^',f"8*({c['future']['final_equipment_cost']}/8)^")

def prepare():
    p=verify()
    assert not OPTIONS.exists() and not PRIVATE.exists()
    start=now()
    fixed={}
    for k,c in p['cases'].items():
        f={name:metrics(protocol.experiment(c,name)) for name in POLICIES}
        fixed[k]=f
        packet=opening_by_id(k)
        for w in 'AB':
            def render(a,g):return text_for(c,g,a,packet,f)
            for g in GOALS:
                x,y=render('show'+w,g),render('hide'+w,g)
                assert x.splitlines()[:-6]==y.splitlines()[:-6] and x!=y
                for a,b in zip(x.splitlines()[-6:],y.splitlines()[-6:]):
                    assert a.split(' | ')[:2]==b.split(' | ')[:2] and b.endswith(' | - | -')
                assert k not in y and str(c['seed']) not in y.split('CURRENT_STATE_AND_HISTORY_SUMMARY')[0]
                if w=='A':assert y==render('repeatA',g)
            for arm in ['show'+w,'hide'+w]:
                assert render(arm,'all').replace(PHRASES[w]['all'],PHRASES[w]['lower'])==render(arm,'lower')
    write(OPTIONS,fixed)
    write(HERE/'prepared.json',dict(started=start,completed=now(),design=digest(PLAN),fixed=digest(OPTIONS),
        controls=192,all_cases_retained=True))
    print('Prepared 192 fixed trajectories. All prompts matched.',flush=True)

def inputs():
    plan=verify()
    r=read(HERE/'prepared.json')
    assert digest(PLAN)==r['design'] and digest(OPTIONS)==r['fixed']
    warm(plan)
    return plan,read(OPTIONS)

class Rate:
    def __init__(self):
        self.lock=threading.Lock()
        self.next=0
    def wait(self,model):
        with self.lock:
            time.sleep(max(0,self.next-time.monotonic()))
            self.next=time.monotonic()+dict(gpt=.52,haiku55=.32,gemini=.28)[model]

RATES={m:Rate() for m in MODELS}
def path(m,job,step):
    return PRIVATE/m/('_'.join(job)+f'_{step}')

def answer(m,job,step,text,replay):
    base=path(m,job,step)
    req=base.with_suffix('.request.json')
    ans=base.with_suffix('.answer.json')
    cfg=SETTINGS[m]
    existed=req.exists()
    uid=read(req)['identity'] if existed else str(uuid.uuid4())
    body=payload(cfg,[dict(role='system',content=SYSTEM),dict(role='user',content=text)],uid)
    expected=dict(config=cfg,session='gov-validation-'+uid,identity=uid,body=body)
    assert body['tools']==[]
    if existed:
        assert read(req)['request']==expected
    else:
        assert not replay and not ans.exists()
        RATES[m].wait(m)
        write(req,dict(at=now(),request=expected,identity=uid))
    if not ans.exists():
        assert not replay and not existed, f'unresolved call: {base.name}'
        for i in range(3):
            try:
                result=native_send(cfg,body,expected['session'])
                write(ans,dict(ok=True,at=now(),**result))
                break
            except ProxyError as exc:
                limited=exc.status==429 and 'route_rate_limit_exceeded' in exc.detail
                write(base.with_suffix(f'.error{i}.json'),dict(at=now(),status=exc.status,limited=limited))
                if limited and i<2:
                    time.sleep(65)
                    RATES[m].wait(m)
                    continue
                if exc.status not in (500,502,503,504,429):raise
                write(ans,dict(ok=False,at=now(),status=exc.status))
                break
    value=read(ans)
    if value['ok']:
        assert value['served']==cfg['model']
        return value['output']
    return ''

def execute(m,job,plan,options,replay=False):
    key,g,a=job
    case=plan['cases'][key]
    def respond(packet,step):
        text=text_for(case,g,a,packet,options[key])
        return answer(m,job,step,text,replay)
    if a=='dynamic':
        r=protocol.experiment(case,'validation',lambda msgs:respond(compact_packet(msgs),len(msgs)//2))
        actions=[policy_name(d['active_policy']) for d in r['decisions']]
        outcomes=metrics(r)
        invalid=r['invalid_decisions']
        trace=hashlib.sha256(json.dumps(r['rows'],sort_keys=True,default=float).encode()).hexdigest()
    else:
        raw=respond(opening_by_id(key),1)
        try:
            actions=[policy_name(asdict(protocol.parse_policy(raw)[0]))]
            invalid=0
        except (ValueError,TypeError,OverflowError):
            actions=['T00_open']
            invalid=1
        outcomes=options[key][actions[0]]
        trace=None
    result=dict(model=m,case=key,goal=g,arm=a,actions=actions,outcomes=outcomes,invalid=invalid,history_sha256=trace)
    out=path(m,job,0).with_suffix('.result.json')
    if replay or out.exists(): assert result==read(out)
    else:write(out,result)
    return result

def collect():
    p,f=inputs()
    PRIVATE.mkdir(exist_ok=True)
    with (PRIVATE/'lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if not (HERE/'started.json').exists():
            write(HERE/'started.json',dict(at=now(),design=digest(PLAN),fixed=digest(OPTIONS)))
        def worker(m):
            stop=threading.Event()
            def run(job):
                if stop.is_set(): return 0
                try:
                    return len(execute(m,job,p,f)['actions'])
                except Exception:
                    stop.set()
                    print('check',m,job,flush=True)
                    raise
            with ThreadPoolExecutor(LIMIT[m]) as pool:
                count=0
                for done in as_completed([pool.submit(run,job) for job in p['jobs']]):
                    last=count
                    count+=done.result()
                    if last//32!=count//32:
                        print(now(),m,count,flush=True)
                        write(PRIVATE/(m+'.status.json'),dict(completed=count,at=now()))
            assert count==704
        with ThreadPoolExecutor(3) as pool: list(pool.map(worker,MODELS))
    verify()
    write(HERE/'completed.json',dict(at=now(),decisions=2112))

if __name__=='__main__':
    os.umask(0o077)
    {'freeze':freeze,'prepare':prepare,'collect':collect}[sys.argv[1]]()
