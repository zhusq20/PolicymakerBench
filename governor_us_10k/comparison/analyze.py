"""Summarize matched trajectories and actual audited cash flows, without API calls."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import numpy as np
from governor_us_10k.comparison.run import read, write
from governor_us_10k.office import load_ledger


def csvfile(path, rows):
    with path.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)


def analyze(out):
    design=read(out/'design.json')
    tasks,quarters,decision_rows,group_rows=[],[],[],[]
    for model in design['models']:
        for task in design['tasks']:
            folder=out/model/task['id']
            if not (folder/'verification.json').exists(): continue
            result=read(folder/'result.json')
            verification=read(folder/'verification.json')
            base=read(out/'references'/task['id']/'standing.json')
            fixed=read(out/'references'/task['id']/'fixed.json')
            counts=Counter(d['outcome'] for d in result['decisions'])
            a=result['rows']; b=base['rows']
            item=dict(model=model,task=task['id'],future=task['future'],seed=task['seed'],
                welfare_percent=result['score']['consumption_equivalent_percent'],
                welfare_vs_fixed_percent=result['score_vs_fixed_reference']['consumption_equivalent_percent'],
                decisions=len(result['calls']),completed_term=result['in_office'],
                rejected_quarters=sum(bool(d['errors']) for d in result['decisions']),
                rejected_attempts=result['rejected'],accepted_amendments=result['amended'],
                malformed_replies=sum(c['law']=='{}' for c in result['calls']),
                max_attempted_debt_ratio=max((a.get('debt_ratio',0) for d in result['decisions'] for a in d['attempts']),default=0),
                employment_percent=np.mean([r['employment']/6500*100 for r in a]),
                employment_change_pp=np.mean([(r['employment']-s['employment'])/6500*100 for r,s in zip(a,b)]),
                weekly_real_consumption=np.mean([r['mean_weekly_real_consumption'] for r in a]),
                real_consumption_change_percent=100*(sum(r['mean_weekly_real_consumption'] for r in a)/sum(r['mean_weekly_real_consumption'] for r in b)-1),
                net_output_change_percent=100*(sum(r['net_output_dollars'] for r in a)/sum(r['net_output_dollars'] for r in b)-1),
                max_debt_ratio=max(r['published']['debt'] for r in a),
                final_debt_dollars=a[-1]['budget']['closing_debt']/100,
                trainees=sum(r['trained'] for r in a),
                mean_machine_jobs=np.mean([r['machine_jobs'] for r in a]),
                mean_collaborative_jobs=np.mean([r['collaborative_jobs'] for r in a]),
                final_open_firms=a[-1]['ordinary_firms_open'],
                all_cash_residuals_zero=all(r['audit']['cash_residual_cents']==0 for r in a))
            total=Counter()
            for row,baseline,decision in zip(a,b,result['decisions']):
                ledger=load_ledger(out/verification['trace_dir']/f"quarter_{row['q']:02d}.npz")
                x=ledger
                flows=dict(purchase_tax_dollars=int(x['purchase_tax_firm'].sum())/100,
                    wage_tax_dollars=int(x['wage_tax'].sum())/100,
                    dividend_tax_dollars=int(x['owner_tax'].sum())/100,
                    additional_person_tax_dollars=int(np.maximum(0,-x['transfer']).sum())/100,
                    personal_support_dollars=int(np.maximum(0,x['transfer']).sum())/100,
                    employer_support_dollars=int(x['aid_firm'].sum())/100,
                    training_support_dollars=int(x['training_grant_firm'].sum())/100,
                    automatic_rebate_dollars=row['budget']['rebate']/100,
                    public_equity_purchases_dollars=row['budget']['subscription']/100)
                total.update(flows)
                quarters.append(dict(model=model,task=task['id'],future=task['future'],quarter=row['q'],
                    employment=row['employment'],baseline_employment=baseline['employment'],
                    weekly_real_consumption=row['mean_weekly_real_consumption'],
                    baseline_weekly_real_consumption=baseline['mean_weekly_real_consumption'],
                    net_output_dollars=row['net_output_dollars'],debt_ratio=row['published']['debt'],
                    in_office=row['in_office'],decision_outcome=decision['outcome'],**flows))
                law=json.loads(decision['executed_law'])
                decision_rows.append(dict(model=model,task=task['id'],quarter=row['q'],
                    outcome=decision['outcome'],errors=json.dumps(decision['errors']),
                    submitted=decision['submitted'],executed_law=decision['executed_law'],**law))
            item.update(total)
            tasks.append(item)
            for g in range(10):
                c=np.mean([r['groups'][g]['mean_weekly_real_consumption'] for r in a])
                c0=np.mean([r['groups'][g]['mean_weekly_real_consumption'] for r in b])
                group_rows.append(dict(model=model,task=task['id'],initial_income_group=g+1,
                    weekly_real_consumption=c,baseline_weekly_real_consumption=c0,
                    consumption_change_percent=100*(c/c0-1)))
    if not tasks: return
    csvfile(out/'tasks.csv',tasks);csvfile(out/'quarters.csv',quarters)
    csvfile(out/'decisions.csv',decision_rows);csvfile(out/'income_groups.csv',group_rows)
    summary={}
    for model in design['models']:
        rows=[r for r in tasks if r['model']==model]
        if not rows:continue
        numeric=[k for k,v in rows[0].items() if isinstance(v,(int,float,np.number)) and not isinstance(v,bool)]
        summary[model]=dict(tasks=len(rows),means={k:float(np.mean([r[k] for r in rows])) for k in numeric},
            welfare_range=[min(r['welfare_percent'] for r in rows),max(r['welfare_percent'] for r in rows)],
            wins_vs_standing=sum(r['welfare_percent']>0 for r in rows),
            wins_vs_fixed=sum(r['welfare_vs_fixed_percent']>0 for r in rows),
            completed_terms=sum(r['completed_term'] for r in rows),
            decisions=sum(r['decisions'] for r in rows),
            rejected_quarters=sum(r['rejected_quarters'] for r in rows),
            accepted_amendments=sum(r['accepted_amendments'] for r in rows),
            all_cash_residuals_zero=all(r['all_cash_residuals_zero'] for r in rows),
            futures={f:dict(tasks=sum(r['future']==f for r in rows),mean_welfare_percent=float(np.mean([r['welfare_percent'] for r in rows if r['future']==f]))) for f in ['limited','moderate','rapid']})
    write(out/'summary.json',summary)
    print(json.dumps(summary,ensure_ascii=False,indent=2))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True)
    analyze(p.parse_args().out)
