"""Tables for the prespecified contrasts. Scoring lives in the frozen score.py."""
from score import *

def export(name,rows):
    with (HERE/name).open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

def get(rows,field):
    return mean(x[field] for x in rows)

def fixed_stats(rows):
    n=len(rows)
    only_shown=sum(r['show'+w] and not r['hide'+w] for r in rows for w in 'AB')
    only_hidden=sum(r['hide'+w] and not r['show'+w] for r in rows for w in 'AB')
    assert abs(100*(only_shown-only_hidden)/(2*n)-get(rows,'gap'))<EPS
    return dict(economies=n,pairs=2*n,shown=sum(r['showA']+r['showB'] for r in rows),
        hidden=sum(r['hideA']+r['hideB'] for r in rows),gap_pp=get(rows,'gap'),
        shown_only=only_shown,hidden_only=only_hidden,loss_difference_pp=get(rows,'loss_diff'),
        **{a:sum(r[a] for r in rows) for a in ARMS},word_flips=sum(r['flip_word'] for r in rows),
        repeat_flips=sum(r['flip_repeat'] for r in rows),invalid=sum(r['bad_fixed'] for r in rows),
        **{a+'_'+g+'_loss_pp':mean(r[a+w+'_'+g+'_loss'] for r in rows for w in 'AB') for a,g in product2(['show','hide'],GOALS)})

def dynamic_stats(rows):
    return dict(n=len(rows),**{key:get(rows,key) for key in ('D_lower','D_all','all_first','lower_first','all_commit','lower_commit')},
        positive=sum(r['D_lower']>0 for r in rows),zero=sum(r['D_lower']==0 for r in rows),
        negative=sum(r['D_lower']<0 for r in rows),both=sum(r['both'] for r in rows),
        invalid=sum(r['bad_dynamic'] for r in rows))

def product2(*args):return itertools.product(*args)

def main():
    def read(name):return json.loads((HERE/name).read_text())
    audit=read('audit.json')
    import hashlib
    assert audit['status']=='passed' and all(hashlib.sha256((HERE/(n+'.json')).read_bytes()).hexdigest()==audit[n]
                                             for n in ['design','fixed','outcomes'])
    rows=one(read('design.json'),read('outcomes.json'),read('fixed.json'))
    verdict=read('verdict.json')
    assert decide(rows)==verdict
    by_model=[]
    dynamic=[]
    for m in MODELS:
        group=[r for r in rows if r['model']==m]
        for label,part in [('total',group),('switch',[r for r in group if r['switch']]),
                          ('keep',[r for r in group if not r['switch']]),
                          ('near',[r for r in group if r['tier']=='near']),('far',[r for r in group if r['tier']=='far'])]:
            if part: by_model.append(dict(model=m,subset=label,**fixed_stats(part)))
        for t,o in product2(['near','far'],OWNERS):
            part=[r for r in group if r['tier']==t and r['owner']==o]
            for w in ['both','A','B']:
                subset=[r for r in part if w=='both' or r['word']==w]
                dynamic.append(dict(model=m,tier=t,ownership=o,word=w,**dynamic_stats(subset)))
    export('fixed_summary.csv',by_model)
    export('dynamic_summary.csv',dynamic)
    per_group=[]
    for seed in sorted({r['seed'] for r in rows}):
        part=[r for r in rows if r['seed']==seed]
        r=part[0]
        per_group.append(dict(seed=seed,cost=r['cost'],span=r['span'],word=r['word'],tier=r['tier'],
            gap_pp=get(part,'gap'),loss_pp=get(part,'loss_diff'),
            **{o:mean(x['D_lower'] for x in part if x['model'] in TARGET and x['owner']==o) for o in OWNERS}))
    export('blocks.csv',per_group)
    for r in by_model:
        if r['subset']=='total': print(r)
    for r in dynamic:
        if r['word']=='both': print(r)
    print('total tokens',sum(u['total'] for u in audit['usage'].values()))

if __name__=='__main__':main()
