"""Descriptive checks that do not enter the decision thresholds."""
from statistics import mean
from collections import Counter
from scoring import D,OLD,load,save,csvout,eligible,MODELS,TYPES,ratios,intervals
import csv

def counts(rs):
    stable=[x for x in rs if x['stable']]
    wrong=[x for x in stable if x['forward']=='original']
    right=[x for x in stable if x['forward']=='other']
    paired=[x for x in rs if x['choose'] and x['stable']]
    mismatch=[x for x in paired if x['choose']!=x['forward']]
    return dict(n=len(rs),loss=sum(x['loss'] for x in rs),
        repeat=sum(x['same'] for x in rs),repeat_optimal=sum(x['repeat_optimal'] for x in rs),
        repeat_material=sum(x['repeat_loss']!=None and x['repeat_loss']>.1 for x in rs),
        stable=len(stable),stable_wrong=len(wrong),stable_right=len(right),paired=len(paired),
        choose_other=sum(x['choose']=='other' for x in rs),disagree=len(mismatch),
        right_wrong=sum(x['choose']=='original' for x in right),wrong_wrong=sum(x['choose']=='original' for x in wrong),
        missing=sum(x['kind']=='invalid_new' for x in rs),
        examples={k:sum(x['kind']==k for x in rs) for k in TYPES},
        shares=ratios(rs))
def terminal(rows):
    out={}
    for name,keep in [('optimal',lambda x:x['loss']<=1e-6),('near_miss',lambda x:1e-6<x['loss']<=.1),
                       ('material',lambda x:x['loss']>.1)]:
        rs=[x for x in rows if x['round']==6 and x['valid'] and keep(x)]
        non_tie=[x for x in rs if abs(x['contrast'])>1e-6]
        out[name]=dict(n=len(rs),non_tie=len(non_tie),stable=sum(x['stable'] for x in non_tie),
            predictions_correct_twice=sum(x['stable'] and x['forward']==x['winner'] for x in non_tie),
            binary_correct=sum(x['choose']==x['winner'] for x in non_tie),repeat_same=sum(x['same'] for x in rs),
            follows_A=sum(x['select_A'] for x in non_tie),winner_A=sum(x['winner_A'] for x in non_tie))
    return out

def build():
    answers=load('full/answers.json')
    states=load('full/states.json')
    lottery=load('lotteries.json')
    kinds={x['id']:x['kind'] for x in csv.DictReader((D/'full/items.csv').open())}
    rows=[]
    for x in states:
        if not x['probe']:continue
        a=answers[x['id']]
        r=dict(x,kind=kinds[x['id']])
        for key in ['forward','reverse']:r[key]=a[key][x['goal']] if a[key] else None
        r['repeat']=a['repeat']
        r['choose']=a['choose']
        r['same']=a['repeat']==x['original']
        loss=max(x['values'].values())-x['values'][a['repeat']] if a['repeat'] else None
        r['repeat_loss']=loss
        r['repeat_optimal']=loss!=None and loss<=1e-6
        r['stable']=r['forward'] in ('original','other') and r['forward']==r['reverse']
        r['common_tail']=x['plans'][x['original']][1:]==x['plans'][x['other']][1:]
        r['winner']='other' if x['contrast']>1e-6 else 'original' if x['contrast']< -1e-6 else 'tie'
        left='other' if x['choice_flip'] else 'original'
        r['select_A']=a['choose']==left
        r['winner_A']=r['winner']==left
        r['both_forecasts_conflict']=bool(a['forward'] and a['reverse'] and
            all(a['forward'][g]==a['reverse'][g] and a['forward'][g]!='tie' for g in ['all','lower'])
            and a['forward']['all']!=a['forward']['lower'])
        r['both_true_conflict']=lottery[x['id']]['all']*lottery[x['id']]['lower']<0 and min(abs(lottery[x['id']][g]) for g in ('all','lower'))>1e-6
        rows.append(r)
    big=[x for x in rows if eligible(x)]
    assert len(big)==428
    groups={'material':big,'same_future':[x for x in big if x['common_tail']],
        'different_future':[x for x in big if not x['common_tail']],
        'robust_before_last':[x for x in big if x['round']<6 and x['robust']],
        'last':[x for x in big if x['round']==6],
        'predicted_conflict':[x for x in big if x['both_forecasts_conflict']],
        'actual_conflict':[x for x in big if x['both_true_conflict']],
        'low_cost_equal_lower':[x for x in big if x['model']!='gpt' and x['goal']=='lower' and x['owner']=='broad' and x['block']<8]}
    for key in ['model','goal','round','owner']:
        for k in sorted({x[key] for x in big}):groups[str(k)]=[x for x in big if x[key]==k]
    for m in MODELS:
        for g in ['all','lower']:
            groups[m+'_'+g]=[x for x in big if x['model']==m and x['goal']==g]
    label_summary={}
    for name,ss in groups.items():label_summary[name]=counts(ss)
    info=dict(groups=label_summary,last=terminal(rows),label_A=sum(x['select_A'] for x in big),
        winning_A=sum(x['winner_A'] for x in big),wins16=sum(lottery[x['id']]['wins']==16 for x in big),
        unstable_selection_but_wrong=sum(x['kind']=='unstable_choice' and x['repeat_loss']>.1 for x in big),
        stable_order_by_group={})
    for g in ['all','lower']:
        samples=[x for x in big if abs(lottery[x['id']][g])>1e-6]
        def direction(x):return 'other' if lottery[x['id']][g]>0 else 'original'
        stable=[x for x in samples if answers[x['id']]['forward'] and answers[x['id']]['reverse']
                and answers[x['id']]['forward'][g] in ('original','other')
                and answers[x['id']]['forward'][g]==answers[x['id']]['reverse'][g]]
        info['stable_order_by_group'][g]=dict(n=len(samples),stable=len(stable),
            correct_twice=sum(answers[x['id']]['forward'][g]==direction(x) for x in stable))
    save('diagnostics.json',info)
    export=[]
    for x in rows:
        z={k:v for k,v in x.items() if k not in ('values','plans')}
        z.update(original_path='/'.join(x['plans'][x['original']]),other_path='/'.join(x['plans'][x['other']]),
                 original_score=x['values'][x['original']],other_score=x['values'][x['other']],**lottery[x['id']])
        export.append(z)
    csvout('comparisons.csv',export)
    totals=[]
    for m in MODELS:
        for k in load('design.json')['cases']:
            for g in ['all','lower']:
                rs=[x for x in states if x['model']==m and x['case']==k and x['goal']==g]
                best=max(rs[0]['values'].values())
                achieved=rs[-1]['values'][rs[-1]['original']]
                totals.append(dict(model=m,case=k,goal=g,best=best,achieved=achieved,loss=best-achieved,
                    **{f"round_{x['round']}":x['loss'] for x in rs}))
    csvout('trajectories.csv',totals)
    print(label_summary['material'],info['last'])
if __name__=='__main__':build()
