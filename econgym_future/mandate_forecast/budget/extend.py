"""Separate Haiku forecast-budget study. Never overwrite original responses."""
import sys, os, fcntl, json
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
B=Path(__file__).resolve().parent
sys.path.insert(0,str(B.parent))
from collect import v, verify, material, render, parse, protocol, now, write, SYSTEM
from evaluate import sha, load, D
M='haiku55'
def design():
    p=verify()
    return dict(model=M,max_forecast=16384,max_choice=4096,first=p['first'],
        second=[j for j in p['second'] if j[-1] in ('S','F')],
        source={s:sha(s) for s in ['design.json','prepared.json','budget/PROTOCOL_zh.md','budget/extend.py','evaluate.py','collect.py']})

def lock():
    assert not (B/'design.json').exists() and not (B/'private').exists()
    plan=design()
    write(B/'design.json',dict(at=now(),**plan))
    (B/'freeze.sha256').write_text(sha(B/'design.json')+'  design.json\n')
    print(load(B/'design.json')['at'])

def run(replay):
    p=load(B/'design.json')
    assert sha(B/'design.json')==(B/'freeze.sha256').read_text().split()[0]
    assert {k:x for k,x in p.items() if k!='at'}==design()
    mats={k:material(c) for k,c in load('design.json')['cases'].items()}
    v.PRIVATE=B/'private'
    v.PRIVATE.mkdir(exist_ok=True)
    v.SYSTEM=SYSTEM
    original=v.payload
    def payload(config,messages,identity):
        return dict(original(config,messages,identity),max_tokens=config['max_tokens'])
    v.payload=payload
    def phase(which):
        first=which=='first'
        cap=p['max_forecast' if first else 'max_choice']
        v.SETTINGS[M]=dict(v.SETTINGS[M],max_tokens=cap)
        def one(j):
            k,g,a=j
            t=None if first else fc[k]
            if not first and t is None:
                return dict(model=M,case=k,goal=g,arm=a,action='T00_open',bad=True,skipped=True)
            raw=v.answer(M,j,1,render(mats[k],g,a,t),replay)
            if first:
                try:return parse(raw,mats[k][1])
                except (ValueError,TypeError,OverflowError):return None
            try:act,bad=v.policy_name(asdict(protocol.parse_policy(raw)[0])),False
            except (ValueError,TypeError,OverflowError):act,bad='T00_open',True
            return dict(model=M,case=k,goal=g,arm=a,action=act,bad=bad)
        with ThreadPoolExecutor(6) as pool:
            rows=[]
            for i,r in enumerate(pool.map(one,p[which]),1):
                rows.append(r)
                if i%8==0:print(now(),which,i,flush=True)
        data={j[0]:r for j,r in zip(p[which],rows)} if first else rows
        out=B/('forecasts.json' if first else 'choices.json')
        stamp=B/('predicted.json' if first else 'completed.json')
        if not stamp.exists():
            assert not replay
            write(out,data)
            write(stamp,dict(at=now(),digest=sha(out)))
        assert data==load(out) and load(stamp)['digest']==sha(out)
        return data
    with (v.PRIVATE/'lock').open('a') as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        fc=phase('first')
        phase('second')
    ids=set()
    for j in p['first']+p['second']:
        if j[2]!='predict' and not fc[j[0]]:continue
        base=v.path(M,j,1)
        q,y=[load(base.with_suffix('.'+t+'.json')) for t in ['request','answer']]
        mid=load(B/'predicted.json')['at']
        start,end=(p['at'],mid) if j[2]=='predict' else (mid,load(B/'completed.json')['at'])
        assert start<q['at']<=y['at']<=end
        assert q['request']['body']['max_tokens']==(16384 if j[2]=='predict' else 4096)
        assert q['identity'] not in ids
        ids.add(q['identity'])
    print('verified',len(ids))
if __name__=='__main__':
    os.umask(0o077)
    dict(freeze=lock,collect=lambda:run(False),replay=lambda:run(True))[sys.argv[1]]()
