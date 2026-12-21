"""Budget comparisons and descriptive matched cases. Public inputs, no requests."""
from collections import Counter
from itertools import product
from statistics import mean
import json,sys
from evaluate import D,load,sha,out,score,best,ratio_ci,interval,test,GOALS,ARMS
from repair import summary

P=load('design.json')
W=load('worlds.json')
MODELS=list(P['models'])
ROOTS={'haiku55':'budget','gpt':'expanded/gpt','gemini':'expanded/gemini'}
def get_data(replacements):
    forecasts=load('forecasts.json')
    index=lambda x:(x['model'],x['case'],x['goal'],x['arm'])
    original=load('choices.json')
    answers={index(x):x for x in original}
    assert len(answers)==len(original)==768
    for m in replacements:
        root=ROOTS[m]
        for name,stamp in [('choices','completed'),('forecasts','predicted')]:
            assert sha(root+'/'+name+'.json')==load(root+'/'+stamp+'.json')['digest']
        forecasts[m]=load(root+'/forecasts.json')
        new=load(root+'/choices.json')
        assert len(new)==128 and set(map(index,new))==set(product([m],P['cases'],GOALS,'SF'))
        answers.update({index(x):x for x in new})
    return forecasts,answers

def rescore(fc,ans):
    rows=[]
    for m,k,g,a in product(MODELS,P['cases'],GOALS,ARMS):
        x=ans[m,k,g,a]
        t,f=W[k]['target']['values'],fc[m][k]
        donor=W[k]['mean']
        args=f,g,x['action'],x['bad']
        s=score(t,*args)
        d=score(donor,*args)
        assert bool(x.get('skipped'))==(not f and a in 'SF')
        rows.append(dict(model=m,case=k,goal=g,arm=a,action=x['action'],bad=x['bad'],
            skipped=bool(x.get('skipped')),block=P['cases'][k]['block'],switch=best(t,'all').isdisjoint(best(t,'lower')),
            **s,near_kind=score(t,*args,.1)['kind'],donor_kind=d['kind'],donor_loss=d['loss'],
            changed_from_B=x['action']!=ans[m,k,g,'B']['action']))
    return rows

def describe(rs):
    result=summary(rs)
    result.update(changed=sum(x['changed_from_B'] for x in rs),
        skipped=sum(x['skipped'] for x in rs))
    return result

def paired(rows):
    # The same items must contribute to B, S, F and O within each row of the report.
    matched=[x for x in rows if x['predicted']]
    groups={}
    for m in MODELS+['pool']:
        ss=[x for x in matched if m in (x['model'],'pool')]
        if not ss:continue
        group={}
        ix={(x['model'],x['case'],x['goal'],x['arm']):x for x in ss}
        for g in ['both']+GOALS:
            rs=[x for x in ss if g in ('both',x['goal'])]
            stats={a:describe([x for x in rs if x['arm']==a]) for a in ARMS}
            changes=Counter()
            for x in rs:
                if x['arm']!='S':continue
                b=ix[x['model'],x['case'],x['goal'],'B']
                if x['bad'] or b['bad']:continue
                changes['B_disagrees_S_agrees']+=int(x['agree'] and not b['agree'])
                changes['B_agrees_S_disagrees']+=int(not x['agree'] and b['agree'])
                changes['B_right_S_wrong']+=int(b['hit'] and not x['hit'])
                changes['B_wrong_S_right']+=int(not b['hit'] and x['hit'])
                changes['both_right']+=int(b['hit'] and x['hit'])
                changes['S_improves_over_prediction']+=int(x['loss']<x['mechanical']-1e-6)
                changes['S_worse_than_prediction']+=int(x['loss']>x['mechanical']+1e-6)
                changes['S_loss_recovered']+=max(0,x['mechanical']-x['loss'])
                changes['S_loss_added']+=max(0,x['loss']-x['mechanical'])
            group[g]=dict(stats=stats,changes=changes)
        groups[m]=group
    return groups

def thresholds(rows):
    stats={m:{a:describe([x for x in rows if m in ('pool',x['model']) and x['arm']==a]) for a in ARMS}
           for m in MODELS+['pool']}
    s,f,o=[stats['pool'][a] for a in 'SFO']
    ok=all(x['invalid']<=.01*x['n'] for x in stats['pool'].values()) and not s['skipped']
    result=dict(quality=ok)
    if s['skipped']:
        return dict(result,H1=False,H2=False,strong=False,reason='Missing forecasts. See matched summaries.')
    def vec(a,fn):
        return [mean(fn(x) for x in rows if x['arm']==a and x['block']==b) for b in range(16)]
    loss={a:vec(a,lambda x:x['loss']) for a in ARMS}
    delta=[x-y for x,y in zip(loss['F'],loss['O'])]
    numerator=vec('S',lambda x:x['loss'] if x['kind']=='forecast_only' else 0)
    ci=ratio_ci(numerator,loss['S'])
    pres=test(delta)
    def first(m):
        r=stats[m]['S']
        return r['loss']>1 and r['agree']/r['n']>=.9 and r['share']>=.75
    def second(m):
        t=stats[m]
        return t['F']['loss']-t['O']['loss']>1 and t['F']['loss']*.25>=t['O']['loss']
    a1=[m for m in MODELS if first(m)]
    a2=[m for m in MODELS if second(m)]
    h1=ok and first('pool') and ci[0]>.5 and len(a1)>=2 and s['mechanical']>1
    h2=ok and second('pool') and min(f['agree'],o['correct'])/192>=.95 and o['loss']<=1 and o['joint']/96>=.9 and pres<=.025 and len(a2)>=2
    return dict(result,H1=h1,H2=h2,strong=h1 and h2,H1_models=a1,H2_models=a2,share_ci=ci,
        loss_ci={a:interval(v) for a,v in loss.items()},F_minus_O=mean(delta),FO_ci=interval(delta),p=pres,
        S_minus_B_agreement_ci=interval([x-y for x,y in zip(vec('S',lambda x:x['agree']),vec('B',lambda x:x['agree']))]),
        B_minus_S_loss_ci=interval([x-y for x,y in zip(loss['B'],loss['S'])]))

def details(fc,rows):
    # Extra diagnostics. No imputation of the choices that were never requested.
    info={}
    for m in MODELS+['pool']:
        rr=[x for x in rows if x['arm']=='S' and m in ('pool',x['model'])]
        complete=[x for x in rr if not x['skipped']]
        observed=sum(x['loss'] for x in complete)
        attributable=sum(x['loss'] for x in complete if x['kind']=='forecast_only')
        missing_max=0
        for x in rr:
            if x['skipped']:
                gains=[z[x['goal']] for z in W[x['case']]['target']['values'].values()]
                missing_max+=max(gains)-min(gains)
        den=observed+missing_max
        paired_gaps=[]
        for model,i in product(MODELS,range(16)):
            if m not in ('pool',model):continue
            u,v=[fc[model][f'p{51001+i}_{owner}'] for owner in ('broad','concentrated')]
            if u and v:paired_gaps.extend(abs(u[a]['all']-v[a]['all']) for a in u)
        info[m]=dict(complete_tables=len(complete)//2,missing_tables=(len(rr)-len(complete))//2,
             possible_share_range=[attributable/den,(attributable+missing_max)/den] if den else None,
             matched_ownership_policy_cells=len(paired_gaps),
             all_ownership_absolute_diff=mean(paired_gaps) if paired_gaps else None)
    return info

def run():
    for root in ['budget','expanded']:
        assert sha(root+'/design.json')==(D/root/'freeze.sha256').read_text().split()[0]
        for n,h in load(root+'/design.json')['source'].items():assert sha(n)==h
    report={}
    table=[]
    for label,replace in [('original',[]),('haiku_only',['haiku55']),('expanded',MODELS)]:
        fc,ans=get_data(replace)
        rows=rescore(fc,ans)
        if label=='original':
            for m,a in product(MODELS+['pool'],ARMS):
                s=describe([r for r in rows if m in ('pool',r['model']) and a==r['arm']])
                assert all(abs(s[k]-v)<1e-8 if v is not None else s[k] is None for k,v in load('verdict.json')['stats'][m][a].items())
        else:out(('expanded' if label=='expanded' else 'budget')+'/items.csv',rows)
        report[label]=dict(decision=thresholds(rows),coverage=details(fc,rows),matched=paired(rows))
        if label!='haiku_only':
            for m,k,g in product(MODELS,P['cases'],GOALS):
                t=W[k]['target']['values']
                f=fc[m][k]
                for a in t:
                    table.append(dict(condition=label,model=m,case=k,beneficiary=g,policy=a,
                        forecast_pct=f[a][g] if f else None,realized_pct=t[a][g],
                        other_populations_pct=W[k]['mean'][a][g],forecast_top=(f[a][g]==max(z[g] for z in f.values())) if f else None,
                        actual_top=a in best(t,g),**{arm:(ans[m,k,g,arm]['action']==a if not ans[m,k,g,arm]['bad'] else None) for arm in ARMS}))
    out('policy_values.csv',table)
    (D/'comparison.json').write_text(json.dumps(report,indent=2)+'\n')
    for label,r in report.items():
        print(label,r['decision'])
        for m,x in r['matched'].items():
            print(m,[(a,t['n'],t['correct'],t['agree'],round(t['loss'],3),round(t['share'],3)) for a,t in x['both']['stats'].items()])
if __name__=='__main__':run()
