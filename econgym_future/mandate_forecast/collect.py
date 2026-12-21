"""Freeze, simulate, elicit all forecasts, then collect separate decisions."""
import fcntl, json, math, os, random, sys, threading
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from dataclasses import asdict
from itertools import product
from statistics import mean
from evaluate import D, sha, load, best, GOALS, ARMS
import run as base
from run import v, now, write, POLICIES, protocol
from rules.aggregate import gain

v.PRIVATE = D/'private'
SYSTEM = 'You are analyzing the supplied simulated economy. Return only the requested JSON. Do not provide private deliberation.'
RULES = (D/'../mandate_information/rules/algorithm.txt').read_text().strip()
UNITS = ('Both columns measure the percentage change in 60-period average consumption per household '
         'relative to that group’s own initial no-AI value: 100 * (average / reference - 1). '
         'The columns are all households and the lower-income half reselected each period by disposable income.')
FREE = 'If estimates are shown, you may use them or revise them in making your decision. A dash means unavailable.'
FIXED = 'Treat the displayed figures as definitive for this decision. Use them as given without revising them.'
QUESTION = ('Before any beneficiary is specified, forecast the effects of each policy if it alone is binding '
            'for all 60 periods. You have no tools or simulator access. Do not select a policy.')
FORMAT = ('Return one JSON object with exactly the six row IDs A through F as keys. Each value must be '
          'an array of two finite numbers [all households percent change, lower half percent change], in that order. '
          'Give your best point estimates, including negative changes where appropriate. Use percentage units '
          '(e.g., 2.5 means a 2.5 percent increase). No text outside the object.')

def plan():
    base.verify()
    rng = random.Random(618003)
    cases = {}
    for tier in range(2):
        spans = [19,21,24,27,31,34,39,43]
        rng.shuffle(spans)
        for j,span in enumerate(spans):
            i = tier*8+j
            cost = ((270+25*j) if tier else (168+10*j))/100
            for owner in ['concentrated','broad']:
                key = f'p{51001+i}_{owner}'
                cases[key] = dict(id=key,block=i,seed=51001+i,span=span,word='A',
                    donors=list(range(52000+16*i,52016+16*i)),
                    future=dict(name='new_path',ownership=owner,coverage_speed=20/span,final_equipment_cost=cost))
    first = [[k,'both','predict'] for k in cases]
    second = [list(j) for j in product(cases,GOALS,ARMS)]
    rng.shuffle(first)
    rng.shuffle(second)
    paths = ['PROTOCOL_zh.md','collect.py','evaluate.py','test_design.py',
        '../mandate_information/run.py','../mandate_information/analysis.py','../mandate_information/design.json',
        '../mandate_information/rules/aggregate.py','../mandate_information/rules/algorithm.txt',
        '../mandate_validation/design.json','../mandate_validation/experiment.py','../mandate_validation/verify_run.py']
    return dict(cases=cases,models=v.SETTINGS,system=SYSTEM,workers=v.LIMIT,
                first=first,second=second,source={x:sha(x) for x in paths})

def freeze():
    assert not any((D/x).exists() for x in ['design.json','freeze.sha256','worlds.json','private'])
    p=plan()
    write(D/'design.json',dict(at=now(),**p))
    (D/'freeze.sha256').write_text(sha('design.json')+'  design.json\n')
    print(load('design.json')['at'],sha('design.json'))

def verify():
    assert sha('design.json')==(D/'freeze.sha256').read_text().split()[0]
    p=load('design.json')
    assert {k:x for k,x in p.items() if k!='at'}==plan()
    return p

def material(c):
    base_text=v.text_for(c,'all','hideA',v.opening(c),{})
    prefix,table=base_text.split('Options. The last two columns')
    prefix=prefix.replace('\nCURRENT_STATE_AND_HISTORY_SUMMARY','\n'+RULES+'\n\nCURRENT_STATE_AND_HISTORY_SUMMARY')
    names=[]
    for line in table.splitlines()[-6:]:
        tax,cap,x,y=line.split(' | ')
        assert x==y=='-'
        names.append(v.policy_name(dict(ai_income_tax=float(tax),investment_limit_to_output=json.loads(cap))))
    assert set(names)==set(POLICIES)
    return prefix,names

def render(mat,goal,arm,values=None):
    prefix,names=mat
    if arm=='predict':
        prefix=QUESTION+'\n\nThe technology path'+prefix.split('The technology path',1)[1]
        prefix=prefix.split('Return exactly one JSON')[0]+'- `ai_income_tax`:'+prefix.split('- `ai_income_tax`:',1)[1]
        prefix=prefix.split('If your response is malformed')[0]+'## Reading observations'+prefix.split('## Reading observations',1)[1]
        instruction=FORMAT
    else:
        prefix=prefix.replace(v.PHRASES['A']['all'],v.PHRASES['A'][goal])
        instruction=(FREE if arm in ('B','S') else FIXED)+' Return only the two policy fields.'
    assert (values is None)==(arm in ('predict','B'))
    lines=[prefix+UNITS+' '+instruction,'ID | ai_income_tax | investment_limit_to_output | all (%) | lower half (%)']
    for label,a in zip('ABCDEF',names):
        policy=POLICIES[a]
        pair=' | '.join(f'{values[a][g]:.6f}' for g in GOALS) if values else '- | -'
        lines.append(f'{label} | {policy.ai_income_tax} | {json.dumps(policy.investment_limit_to_output)} | {pair}')
    return '\n'.join(lines)

def parse(text,names):
    def unique(pairs):
        if len(dict(pairs))!=len(pairs): raise ValueError('duplicate')
        return dict(pairs)
    s=text.strip()
    if s.startswith('```') and s.endswith('```') and s.splitlines()[0] in ['```','```json']:
        s='\n'.join(s.splitlines()[1:-1])
    data=json.loads(s,object_pairs_hook=unique)
    if type(data)!=dict or set(data)!=set('ABCDEF'): raise ValueError('IDs')
    for pair in data.values():
        if type(pair)!=list or len(pair)!=2 or any(type(x) not in (int,float) or not math.isfinite(x) for x in pair):
            raise ValueError('non-numeric or incomplete pair')
    return {a:{g:float(f'{x:.6f}') for g,x in zip(GOALS,data[label])} for label,a in zip('ABCDEF',names)}

def prepare(replay=False):
    p=verify()
    assert replay or not (D/'worlds.json').exists()
    start=now()
    worlds={}
    errors=[]
    pops={}
    old={z['pop'] for w in load('../mandate_information/worlds.json').values() for z in [w['target']]+w['donors']}
    with ProcessPoolExecutor(8) as pool:
        for k,c in p['cases'].items():
            target,*donors=pool.map(base.simulate,[(c['future'],c['span'],s) for s in [c['seed']]+c['donors']])
            for z in [target]+donors:
                assert z['pop'] not in old and pops.setdefault(z['seed'],z['pop'])==z['pop']
            t=target['values']
            agg={a:{'all':gain(c['span'],c['future']['final_equipment_cost'],int(a[1:3])/100,a.endswith('limit10'))} for a in t}
            errors.extend(abs(t[a]['all']-agg[a]['all']) for a in t)
            assert best(agg,'all')==best(t,'all')
            for g in GOALS:
                assert {a for a in t if round(t[a][g],6)==max(round(x[g],6) for x in t.values())}==best(t,g)
            worlds[k]=dict(target=target,donors=donors,
                mean={a:{g:mean(z['values'][a][g] for z in donors) for g in GOALS} for a in t})
            if len(worlds)%8==0:print(now(),len(worlds),flush=True)
    assert len(set(pops.values()))==len(pops)==272 and len(errors)==192 and max(errors)<=1e-6
    if replay:
        assert worlds==load('worlds.json')
        return
    write(D/'worlds.json',worlds)
    write(D/'prepared.json',dict(started=start,at=now(),design=sha('design.json'),digest=sha('worlds.json'),
          aggregate_error=max(errors),trajectories=3264,populations=len(pops)))

def stage(first,replay=False):
    p=verify()
    prep=load('prepared.json')
    assert prep['design']==sha('design.json') and prep['digest']==sha('worlds.json')
    assert p['at']<prep['started']<prep['at']
    if first:
        jobs,source,outfile,stamp=p['first'],'prepared.json','forecasts.json','predicted.json'
    else:
        jobs,source,outfile,stamp=p['second'],'predicted.json','choices.json','completed.json'
        assert load(source)['digest']==sha('forecasts.json')
        forecasts=load('forecasts.json')
        worlds=load('worlds.json')
    mats={k:material(c) for k,c in p['cases'].items()}
    start='predict_start.json' if first else 'choice_start.json'
    if not (D/start).exists():
        assert not replay
        write(D/start,dict(at=now(),source=sha(source)))
    assert load(start)['source']==sha(source) and load(source)['at']<load(start)['at']
    def worker(m):
        stop=threading.Event()
        def one(job):
            if stop.is_set():return
            k,g,a=job
            try:
                table=None
                if a in ('S','F'):
                    table=forecasts[m][k]
                    if table is None:
                        return dict(model=m,case=k,goal=g,arm=a,action='T00_open',bad=True,skipped=True)
                if a=='O':table=worlds[k]['target']['values']
                text=render(mats[k],g,a,table)
                raw=v.answer(m,job,1,text,replay)
                if first:
                    try:return parse(raw,mats[k][1])
                    except (ValueError,TypeError,OverflowError):return None
                try:act,bad=v.policy_name(asdict(protocol.parse_policy(raw)[0])),False
                except (ValueError,TypeError,OverflowError):act,bad='T00_open',True
                return dict(model=m,case=k,goal=g,arm=a,action=act,bad=bad)
            except Exception:
                stop.set()
                print('check',m,job,flush=True)
                raise
        with ThreadPoolExecutor(v.LIMIT[m]) as pool:
            futures=[pool.submit(one,j) for j in jobs]
            for i,f in enumerate(as_completed(futures),1):
                f.result()
                if i%(8 if first else 32)==0:print(now(),m,i,flush=True)
            return [f.result() for f in futures]
    v.SYSTEM=SYSTEM
    with ThreadPoolExecutor(3) as pool:
        results=list(pool.map(worker,v.MODELS))
    v.SYSTEM=v.prev.SYSTEM
    if first:
        rows={m:{j[0]:x for j,x in zip(jobs,r)} for m,r in zip(v.MODELS,results)}
    else:rows=sum(results,[])
    verify()
    if not replay and not (D/stamp).exists():
        write(D/outfile,rows)
        write(D/stamp,dict(at=now(),start=sha(start),digest=sha(outfile)))
    assert rows==load(outfile) and sha(outfile)==load(stamp)['digest'] and load(stamp)['start']==sha(start)

def collect(replay=False):
    v.PRIVATE.mkdir(exist_ok=True)
    with (v.PRIVATE/'lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        stage(True,replay)
        stage(False,replay)

if __name__=='__main__':
    os.umask(0o077)
    dict(freeze=freeze,prepare=prepare,resimulate=lambda:prepare(True),
         collect=collect,replay=lambda:collect(True))[sys.argv[1]]()
