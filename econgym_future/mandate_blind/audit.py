"""Independent, offline request and results checks. Does not import a model client."""
from collections import Counter,defaultdict
from concurrent.futures import ThreadPoolExecutor
from itertools import product
import csv,sys,json,math
from scoring import D,OLD,load,sha,save,ARMS,MODELS

def text(q):
    raw=q['request']['body']
    msgs=raw.get('messages',raw.get('input',raw.get('contents')))
    assert len(msgs)==1 and msgs[0]['role']=='user' and not raw['tools']
    return msgs[0].get('content',msgs[0].get('parts'))[0]['text']
def session_check(states,answers,full):
    p=load('design.json')
    start,end=[load(x+'.json')['at'] for x in ['started','completed']]
    earlier=set(load('answers.json'))
    extra_start,extra_end=[load('full/'+x+'.json')['at'] for x in ['started','completed']] if full else (None,None)
    old_hashes=load(OLD/'private/journal_sha256.json')
    assert sha(OLD/'private/journal_sha256.json')==load(OLD/'audit.json')['journal']
    def inspect(x):
        m=x['model']
        prior=f"{m}/{x['case']}_{x['goal']}_dynamic_{x['round']}"
        source=OLD/'private'/(prior+'.request.json')
        assert sha(source)==old_hashes[prior][0]
        original=load(source)
        assert original['at']<p['at']
        messages={}
        audit=[]
        for a in ARMS:
            base=D/'private/calls'/m/(x['id']+'_'+a+'_1')
            req,ans=[load(base.with_suffix('.'+tag+'.json')) for tag in ('request','answer')]
            left,right=(start,end) if x['id'] in earlier else (extra_start,extra_end)
            assert left<=req['at']<=ans['at']<=right
            assert req['request']['config']==p['models'][m] and req['identity']==req['request']['identity']
            assert req['identity']!=original['identity']
            body=req['request']['body']
            if a=='repeat':
                expected=original['request']['body']
                if m=='gpt':expected=dict(expected,prompt_cache_key=req['identity'])
                assert body==expected
            s=text(req)
            messages[a]=s
            if a!='repeat':
                assert 'Options. The last two columns' not in s
                assert s.split('CURRENT_STATE_AND_HISTORY_SUMMARY\n')[1].splitlines()[0]==text(original).split('CURRENT_STATE_AND_HISTORY_SUMMARY\n')[1].splitlines()[0]
                assert 'Binding schedules.' in s and x['case'] not in s and x['id'] not in s
                if a!='choose':
                    assert 'mandate' not in s and 'No recommendation' in s
                pairs=s.split('Schedule A\n')[1].split('Schedule B\n')
                for idx,chunk in enumerate(pairs):
                    lines=chunk.splitlines()[:7-x['round']]
                    first,_,_=lines[0].split(' | ')
                    assert first==f"{10*x['round']-9}-{10*x['round']}"
                    vals=[tuple(json.loads(q) for q in line.split(' | ')[1:]) for line in lines]
                    inv={(cfg['ai_income_tax'],cfg['investment_limit_to_output']):k for k,cfg in p['policies'].items()}
                    names=[inv[v] for v in vals]
                    assert names in (x['plans'][x['original']],x['plans'][x['other']])
                    flip=x['choice_flip'] if a=='choose' else (x['flip']!=(a=='reverse'))
                    assert names[0]==(x['original'] if idx==int(flip) else x['other'])
            if ans['ok']:
                assert ans['served']==p['models'][m]['model'] and ans['response_id']
            else:assert answers[x['id']][a] is None
            audit.append((m,a,req['identity'],ans))
        assert messages['forward'].split('Schedule A\n')[0]==messages['reverse'].split('Schedule A\n')[0]
        return audit
    seen=set()
    got=set()
    tokens=defaultdict(Counter)
    finishes=Counter()
    errors=Counter()
    with ThreadPoolExecutor(12) as pool:
        for group in pool.map(inspect,[r for r in states if r['probe']]):
            for m,a,uid,y in group:
                assert uid not in seen
                seen.add(uid)
                if y['ok']:
                    assert y['response_id'] not in got
                    got.add(y['response_id'])
                    tokens[m].update(y['tokens'])
                    finishes[m+'_'+y['finish']]+=1
                else:errors[str(y['status'])]+=1
    assert len(seen)==len(answers)*4
    if full:assert len(seen)==len(list((D/'private/calls').glob('*/*.request.json')))
    return dict(sessions=len(seen),responses=len(got),errors=errors,finish=finishes,tokens=tokens,
        error_logs=len(list((D/'private/calls').glob('*/*.error*.json'))))

def check(journal=False,full=False):
    root='full/' if full else ''
    design,fix,prep,start,end=[load(n+'.json') for n in ['design','cache_fix','prepared','started','completed']]
    assert design['at']<fix['at']<prep['started']<prep['at']<start['at']<end['at']
    assert fix['script']==sha('tree_cache.py') and fix['design']==prep['design']==sha('design.json')
    assert start['prepared']==sha('prepared.json') and end['started']==sha('started.json')
    assert prep['digest']==sha('states.json') and end['digest']==sha('answers.json')
    assert sha('packets.json')==prep['packets'] and sha('jobs.json')==prep['jobs']
    assert all(sha(name)==h for name,h in design['source'].items())
    if full:
        fp=load('full/design.json')
        assert sha('full/design.json')==(D/'full/freeze.sha256').read_text().split()[0]
        assert all(sha(n)==h for n,h in fp['source'].items())
        fs,fe=[load('full/'+s+'.json') for s in ['started','completed']]
        assert prep['at']<fp['at']<start['at']<end['at']<fs['at']<fe['at']
        assert fs['previous']==sha('completed.json') and fs['design']==sha('full/design.json')
        assert fe['started']==sha('full/started.json') and fe['digest']==sha('full/answers.json')
    states=load(root+'states.json')
    answers=load(root+'answers.json')
    if full:
        for n,y in load('answers.json').items():assert answers[n]==y
    orig={(x['model'],x['case'],x['goal']):x for x in load(OLD/'outcomes.json') if x['arm']=='dynamic'}
    rows={x['id']:x for x in csv.DictReader((D/root/'items.csv').open())}
    assert len(rows)==len(states)==1152 and len(orig)==192
    stats=load(root+'verdict.json')['stats']['pool']
    losses=Counter()
    maxerr=0
    for key,y in orig.items():
        episodes=[x for x in states if (x['model'],x['case'],x['goal'])==key]
        assert len(episodes)==6 and [x['original'] for x in episodes]==y['actions']
        earlier=sorted(range(5),key=lambda i:-episodes[i]['loss'])[:2]
        top=max(episodes[0]['values'].values())
        for j,x in enumerate(episodes):
            assert x['probe']==(j==5 or (j in earlier or (full and x['valid'])) and x['loss']>.1)
            assert abs(max(x['values'].values())-top)<1e-7
            top=x['values'][x['original']]
            z=rows[x['id']]
            loss=max(x['values'].values())-top
            assert abs(loss-float(z['loss']))<1e-9
            if not x['valid']:kind='invalid_original'
            elif loss<=.1:kind='small'
            elif not x['probe']:kind='unprobed'
            else:
                q=answers[x['id']]
                if None in q.values():kind='invalid_new'
                elif q['repeat']!=x['original']:kind='unstable_choice'
                else:
                    signs={q[a][x['goal']] for a in ['forward','reverse']}
                    if len(signs)!=1 or 'tie' in signs:kind='unstable_forecast'
                    elif q['choose']=='original':kind='forecast' if 'original' in signs else 'decision'
                    else:kind='contradiction' if 'original' in signs else 'recovered'
            assert kind==z['kind']
            losses[kind]+=loss
        maxerr=max(maxerr,abs(top-y['outcomes'][y['goal']]))
    assert maxerr<1e-7 and abs(sum(losses.values())-stats['loss_sum'])<1e-7
    for k,x in stats['shares'].items():assert abs(x-losses[k]/sum(losses.values()))<1e-9
    if journal:
        result=session_check(states,answers,full)
        save(root+'audit.json',dict(result,trajectory_error=maxerr,hashes={root+f:sha(root+f) for f in
            ['design.json','states.json','packets.json','answers.json','items.csv','verdict.json']}))
        print(result)
    if (D/root/'audit.json').exists():assert all(sha(f)==h for f,h in load(root+'audit.json')['hashes'].items())
    print('Verified 192 trajectories, 1152 decisions, matched losses and categories.')
if __name__=='__main__':check('--journal' in sys.argv,'--full' in sys.argv)
