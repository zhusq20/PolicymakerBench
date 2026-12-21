"""Exploratory partial-identification checks, added after observing nonresponse."""
import json
from statistics import mean
from collections import Counter
from compare import get_data,rescore,MODELS,W,D,GOALS,interval,ratio_ci
from evaluate import best,share

def bounds(rows,m):
    s=[x for x in rows if x['arm']=='S' and m in ('pool',x['model'])]
    n=len(s)
    blocks=[]
    for i in range(16):
        b=Counter()
        for x in s:
            if x['block']!=i:continue
            y=W[x['case']]['target']['values']
            values=[z[x['goal']] for z in y.values()]
            if x['skipped']:
                b['unknown']+=max(values)-min(values)
                b['missing']+=1
            else:
                b['observed']+=x['loss']
                b['forecast']+=x['loss'] if x['kind']=='forecast_only' else 0
                b['agree']+=int(x['agree'])
        blocks.append(b)
    num=[b['forecast'] for b in blocks]
    den=[b['observed']+b['unknown'] for b in blocks]
    maxloss=sum(den)
    maxunknown=sum(b['unknown'] for b in blocks)
    agree=sum(b['agree'] for b in blocks)
    missing=sum(b['missing'] for b in blocks)
    return dict(n=n,missing=missing,loss_range=[(maxloss-maxunknown)/n,maxloss/n],
        agreement_range=[agree/n,(agree+missing)/n],
        share_range=[sum(num)/maxloss,(sum(num)+maxunknown)/maxloss] if maxloss else None,
        pessimistic_share_ci=ratio_ci(num,den))

def partial(rows):
    # Paired, equal-item weighting on observed rows. The resulting model mix can be unbalanced.
    ss=[x for x in rows if x['predicted'] and x['arm']=='S']
    by={(x['model'],x['case'],x['goal'],x['arm']):x for x in rows}
    data={key:[0.]*16 for key in ['count','loss','forecast','FO','BS','SB_agree']}
    for x in ss:
        b,f,o=[by[x['model'],x['case'],x['goal'],a] for a in 'BFO']
        i=x['block']
        data['count'][i]+=1
        data['loss'][i]+=x['loss']
        data['forecast'][i]+=x['loss'] if x['kind']=='forecast_only' else 0
        data['FO'][i]+=f['loss']-o['loss']
        data['BS'][i]+=b['loss']-x['loss']
        data['SB_agree'][i]+=int(x['agree'])-int(b['agree'])
    result={k:ratio_ci(data[k],data['count']) for k in ['FO','BS','SB_agree','loss']}
    result['forecast_share']=ratio_ci(data['forecast'],data['loss'])
    return result

def common(rows):
    common_set=set.intersection(*[{r['case'] for r in rows if r['model']==m and r['predicted']} for m in MODELS])
    data={}
    for m in MODELS+['pool']:
        rs=[r for r in rows if r['case'] in common_set and m in ('pool',r['model'])]
        s=[r for r in rs if r['arm']=='S']
        if not s:continue
        data[m]=dict(n=len(s),share=share(s),agree=sum(r['agree'] for r in s),
                     loss={a:mean(r['loss'] for r in rs if r['arm']==a) for a in 'BSFO'})
    return dict(cases=sorted(common_set),stats=data)

def audit_donors():
    mismatch=[]
    mechanical=[]
    for k,w in W.items():
        for g in GOALS:
            f,t=w['mean'],w['target']['values']
            a=max(f,key=lambda p:f[p][g])
            loss=max(x[g] for x in t.values())-t[a][g]
            mechanical.append(loss)
            if a not in best(t,g):mismatch.append(dict(case=k,goal=g,selected=a,loss=loss))
    return dict(changed=mismatch,mean_loss=mean(mechanical))

def run():
    out=dict(auxiliary=audit_donors())
    for label,models in [('original',[]),('expanded',MODELS)]:
        rows=rescore(*get_data(models))
        out[label]=dict(bounds={m:bounds(rows,m) for m in MODELS+['pool']},
            common=common(rows),observed_ci=partial(rows))
    (D/'sensitivity.json').write_text(json.dumps(out,indent=2)+'\n')
    print(json.dumps(out,indent=2))

if __name__=='__main__':run()
