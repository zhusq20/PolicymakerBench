"""Run the other two providers with the same forecast cap as the Haiku supplement."""
import os,sys,fcntl
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
E=Path(__file__).resolve().parent
sys.path.insert(0,str(E.parent))
from budget import extend as supplement
from collect import verify,now,write,v
from evaluate import sha,load
MODELS=['gpt','gemini']

def plan():
    p=verify()
    return dict(models=MODELS,max_forecast=16384,max_choice=4096,first=p['first'],
        second=[j for j in p['second'] if j[-1] in ('S','F')],
        source={s:sha(s) for s in ['design.json','prepared.json','budget/design.json','budget/extend.py',
            'expanded/PROTOCOL_zh.md','expanded/extend_all.py','evaluate.py','collect.py']})

def lock():
    assert not any((E/x).exists() for x in ['private','design.json'])
    p=plan()
    write(E/'design.json',dict(at=now(),**p))
    (E/'freeze.sha256').write_text(sha(E/'design.json')+'  design.json\n')
    print(load(E/'design.json')['at'])

def run(replay):
    p=load(E/'design.json')
    assert sha(E/'design.json')==(E/'freeze.sha256').read_text().split()[0]
    assert {k:x for k,x in p.items() if k!='at'}==plan()
    v.PRIVATE=E/'private'
    v.PRIVATE.mkdir(exist_ok=True)
    mats={k:supplement.material(c) for k,c in load('design.json')['cases'].items()}
    v.SYSTEM=supplement.SYSTEM
    original=v.payload
    def payload(config,messages,identity):
        b=original(config,messages,identity)
        if config['provider']=='codex':b['max_output_tokens']=config['max_tokens']
        else:b['generationConfig']['maxOutputTokens']=config['max_tokens']
        return b
    v.payload=payload
    def worker(m):
        def phase(first):
            jobs=p['first' if first else 'second']
            cap=p['max_forecast' if first else 'max_choice']
            v.SETTINGS[m]=dict(v.SETTINGS[m],max_tokens=cap)
            def one(j):
                k,g,a=j
                t=None if first else fc[k]
                if not first and t is None:
                    return dict(model=m,case=k,goal=g,arm=a,action='T00_open',bad=True,skipped=True)
                raw=v.answer(m,j,1,supplement.render(mats[k],g,a,t),replay)
                if first:
                    try:return supplement.parse(raw,mats[k][1])
                    except (ValueError,TypeError,OverflowError):return None
                try:act,bad=v.policy_name(supplement.asdict(supplement.protocol.parse_policy(raw)[0])),False
                except (ValueError,TypeError,OverflowError):act,bad='T00_open',True
                return dict(model=m,case=k,goal=g,arm=a,action=act,bad=bad)
            with ThreadPoolExecutor(v.LIMIT[m]) as pool:
                rows=[]
                for i,r in enumerate(pool.map(one,jobs),1):
                    rows.append(r)
                    if i%8==0:print(now(),m,first,i,flush=True)
            data={j[0]:r for j,r in zip(jobs,rows)} if first else rows
            out=E/m/('forecasts.json' if first else 'choices.json')
            stamp=E/m/('predicted.json' if first else 'completed.json')
            if not stamp.exists():
                assert not replay
                write(out,data)
                write(stamp,dict(at=now(),digest=sha(out)))
            assert data==load(out) and load(stamp)['digest']==sha(out)
            return data
        fc=phase(True)
        phase(False)
    with (v.PRIVATE/'lock').open('a') as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with ThreadPoolExecutor(2) as pool:list(pool.map(worker,MODELS))
if __name__=='__main__':
    os.umask(0o077)
    dict(freeze=lock,collect=lambda:run(False),replay=lambda:run(True))[sys.argv[1]]()
