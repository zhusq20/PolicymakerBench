"""Independent checks on the locked scorer and released results using the standard library."""
from pathlib import Path
from itertools import product
from statistics import mean
import csv, hashlib, json, math
HERE=Path(__file__).resolve().parent

def read(name):return json.loads((HERE/name).read_text())
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def equal(a,b):assert abs(a-b)<1e-7,(a,b)
def check():
    design=read('design.json')
    audit=read('audit.json')
    assert sha(HERE/'design.json')==(HERE/'freeze.sha256').read_text().split()[0]
    for n in ['design','outcomes','fixed']:
        assert sha(HERE/(n+'.json'))==audit[n]
    for file in ['experiment.py','score.py','test_score.py','PROTOCOL_zh.md']:
        assert sha(HERE/file)==design['source']['econgym_future/mandate_validation/'+file]
    assert design['frozen_utc']<read('prepared.json')['started']<read('prepared.json')['completed']<read('started.json')['at']<read('completed.json')['at']<audit['at']
    records=read('outcomes.json')
    cases=design['cases']
    fixed=read('fixed.json')
    v=read('verdict.json')
    answers={(x['case'],x['model'],x['goal'],x['arm']):x for x in records}
    assert sum(len(x['actions']) for x in records)==2112 and len(answers)==1152
    assert len(set(x['seed'] for x in cases.values()))==16
    both={}
    diffs={}
    for k,m in product(cases,design['models']):
        for arm in ['showA','hideA','showB','hideB','repeatA']:
            flags=[]
            for g in ['all','lower']:
                r=answers[k,m,g,arm]
                assert r['outcomes']==fixed[k][r['actions'][0]]
                value=float(format(r['outcomes'][g],'.6f'))
                optimum=float(format(max(x[g] for x in fixed[k].values()),'.6f'))
                flags.append(r['invalid']==0 and value==optimum)
            both[k,m,arm]=all(flags)
        a=answers[k,m,'all','dynamic']['outcomes']
        b=answers[k,m,'lower','dynamic']['outcomes']
        diffs[k,m]=(a['all']-b['all'],b['lower']-a['lower'])
    with (HERE/'pairs.csv').open() as f: rows=list(csv.DictReader(f))
    assert len(rows)==96
    for row in rows:
        k,m=row['case'],row['model']
        for arm in ['showA','hideA','showB','hideB','repeatA']:
            assert int(row[arm])==both[k,m,arm]
        for i,g in enumerate(['all','lower']):
            equal(float(row['D_'+g]),diffs[k,m][i])
    for arm,name in [('show','shown'),('hide','hidden')]:
        equal(mean(val for (k,m,a),val in both.items() if a.startswith(arm)),v['H1'][name])
    for tier,owner in product(['near','far'],['concentrated','broad']):
        avg=mean(x[1] for (k,m),x in diffs.items() if m!='gpt' and cases[k]['tier']==tier and cases[k]['future']['ownership']==owner)
        equal(avg,v['H2_'+tier]['by_owner'][owner]['avg'])
    # Recompute exact null tail using subset sums of absolute magnitudes.
    for part in [v['H1']]+[v['H2_'+t]['by_owner'][o] for t,o in product(['near','far'],['concentrated','broad'])]:
        xs=part.get('group_gap_pp',part.get('values'))
        if 'values' in part and any(part==v['H2_'+t]['by_owner']['broad'] for t in ['near','far']):
            xs=[-x for x in xs]
        sums=[0.]
        for x in xs:sums=sums+[s+abs(x) for s in sums]
        threshold=sum(abs(x) for x in xs if x<0)
        equal(sum(s<=threshold+5e-11 for s in sums)/len(sums),part['p'])
    print('Checked freeze chronology, data hashes, all paired scores, dynamic contrasts and exact test tails.')

if __name__=='__main__':check()
