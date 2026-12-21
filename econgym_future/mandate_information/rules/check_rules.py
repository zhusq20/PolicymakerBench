"""Offline checks and descriptive table. Does not contact any model."""
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean
from itertools import product
import json,csv,sys
from evaluate import verify,read,sha,D,load

def audit(journal=False):
    verify()
    design=read('design.json')
    plan=load('design.json')
    values=load('worlds.json')
    results=read('decisions.json')
    verdict=read('verdict.json')
    validation=read('validate.json')
    start=read('started.json')
    end=read('completed.json')
    assert design['at']<validation['started']<validation['completed']<start['at']<end['at']
    assert validation['max_error']<=1e-6 and validation['n']==192
    assert sha(D/'validate.json')==start['validation'] and sha(D/'decisions.json')==end['digest']
    models=list(plan['models'])
    records={(x['model'],x['case'],x['goal'],x['arm']):x for x in results}
    assert len(records)==len(results)==384 and set(records)=={(m,*j) for m,j in product(models,design['jobs'])}
    pairs=[]
    for k,c in plan['cases'].items():
        f=values[k]['target']['values']
        for m,a in product(models,['N','R']):
            r=dict(case=k,path=c['block'],model=m,arm=a)
            good=[]
            for g in ['all','lower']:
                x=records[m,k,g,a]
                top=max(v[g] for v in f.values())
                good.append({p for p,v in f.items() if abs(top-v[g])<=1e-6})
                r[g+'_action']=x['action']
                r[g+'_invalid']=x['invalid']
                r[g+'_loss']=top-f[x['action']][g]
                r[g+'_correct']=not x['invalid'] and x['action'] in good[-1]
            r['joint']=r['all_correct'] and r['lower_correct']
            r['must_change']=good[0].isdisjoint(good[1])
            pairs.append(r)
    with (D/'pairs.csv').open('w') as f:
        out=csv.DictWriter(f,fieldnames=list(pairs[0]))
        out.writeheader()
        out.writerows(pairs)
    for m,a in product(models+['pool'],['N','R']):
        rows=[x for x in pairs if (x['model']==m or m=='pool') and x['arm']==a]
        s=verdict['stats'][m][a]
        for g in ['all','lower']:
            assert abs(mean(x[g+'_loss'] for x in rows)-s[g]['loss'])<1e-10
            assert sum(x[g+'_correct'] for x in rows)==s[g]['correct']
        assert sum(x['joint'] for x in rows)==s['joint']
        assert sum(x['joint'] and x['must_change'] for x in rows)==s['switch']
    differences=[sum(x['all_loss']*(1 if x['arm']=='N' else -1) for x in pairs if x['path']==i)/6 for i in range(16)]
    assert abs(mean(differences)-verdict['improvement'])<1e-10
    sums=[0.]
    for x in differences:sums+=[v+x for v in sums]
    assert sum(x<=5e-11 for x in sums)/len(sums)==verdict['p']
    if journal:
        def user_text(request):
            body=request['request']['body']
            message=body.get('messages',body.get('input',body.get('contents')))[0]
            return message.get('parts',message.get('content'))[0]['text']
        appendix=(D/'algorithm.txt').read_text().strip()
        marker='\nCURRENT_STATE_AND_HISTORY_SUMMARY\n'
        sessions=set()
        ids=set()
        usage=defaultdict(Counter)
        finishes=Counter()
        errors=[]
        for m,k,g,a in records:
            f=D/'private'/m/f'{k}_{g}_{a}_1'
            q=read(f.with_suffix('.request.json'))
            y=read(f.with_suffix('.answer.json'))
            assert start['at']<=q['at']<=y['at']<=end['at']
            assert q['identity']==q['request']['identity'] and not q['request']['body']['tools']
            original=user_text(read(D.parent/'private'/m/f'{k}_{g}_N_1.request.json'))
            expected=original if a=='N' else original.replace(marker,'\n'+appendix+'\n'+marker)
            assert original.count(marker)==1 and user_text(q)==expected
            sessions.add(q['identity'])
            if y['ok']:
                assert y['served']==plan['models'][m]['model'] and y['response_id']
                ids.add(y['response_id'])
                usage[m].update(y['tokens'])
                finishes[y['finish']]+=1
            else:
                assert records[m,k,g,a]['invalid']
                errors.append([m,k,g,a,y['status']])
        assert len(sessions)==len(ids)+len(errors)==384
        details=dict(matched_prompts=len(sessions),sessions=len(sessions),responses=len(ids),usage=usage,finish=finishes,errors=errors,
                     invalid=[x for x in results if x['invalid']],source={n:sha(D/n) for n in
                         ['design.json','validate.json','decisions.json','verdict.json','pairs.csv']})
        (D/'audit.json').write_text(json.dumps(details,indent=2)+'\n')
        print(details)
    print('PASS')

if __name__=='__main__':audit('--journal' in sys.argv)
