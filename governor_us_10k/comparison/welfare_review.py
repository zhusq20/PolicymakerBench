"""Offline score decomposition, fixed-path rescoring, and frozen-policy-channel diagnostics."""
import argparse
from concurrent.futures import ProcessPoolExecutor,as_completed
from itertools import permutations
import hashlib,json,re
from pathlib import Path
import numpy as np
from governor_us_10k import office
from governor_us_10k.accounting import serializable
from governor_us_10k.scenarios import scenario
from governor_us_10k.protocol import score,decode
from governor_us_10k.comparison.run import read,write,normalized
from governor_us_10k.comparison.analyze import csvfile
from governor_us_10k.release import verify_sources,ROOT

PARTS=('consumption_level','consumption_distribution','leisure','occupation_changes','terminal_assets')


def metrics(case,row,x):
    c,w=case['config'],case['world'];denom=100*c.weeks
    consumption=x['real_consumption']/denom
    assets=x['settlement']/(row['price_index']*denom)
    employed=x['closing']['households']['job']>=0
    leisure=c.leisure_weight*(~employed).mean()
    switch=-c.switching_cost*x['switched'].mean()
    logc=np.log(consumption).mean();level=np.log(consumption.mean())
    floor=(consumption<1).sum();terminal_floor=(consumption+assets<1).sum()
    assert not floor and not terminal_floor,'Decomposition must explicitly include a binding score floor'
    terminal=np.log(consumption+assets).mean()-logc
    components=dict(zip(PARTS,[level,logc-level,leisure,switch,terminal]))
    reconstructed=sum(components.values())
    assert abs(reconstructed-row['utility'])<1e-12
    assert np.max(np.abs(np.log(consumption+assets)+c.leisure_weight*(~employed)-c.switching_cost*x['switched']-x['utility']))<1e-12
    searching=row['published']['u']*c.workforce
    extra_home=w['worker']*(~employed)*c.outside_weekly*case['path'][row['q']-1]['outside']
    noextra=consumption-extra_home
    sensitivity=dict(original=reconstructed,no_terminal=logc+leisure+switch,
        no_explicit_leisure=logc+terminal+switch,no_terminal_or_leisure=logc+switch,
        no_bonus_for_searching=reconstructed-c.leisure_weight*searching/c.adults,
        no_leisure_or_extra_home=np.log(noextra+assets).mean()+switch,
        only_current_consumption_without_extra_home=np.log(noextra).mean()+switch,
        half_terminal_assets=np.log(consumption+.5*assets).mean()+leisure+switch,
        double_terminal_assets=np.log(consumption+2*assets).mean()+leisure+switch)
    groups=[]
    for g in range(10):
        mask=w['decile']==g
        groups.append(dict(group=g+1,mean_consumption=float(consumption[mask].mean()),
            transfer_weekly=float(x['transfer'][mask].mean()/denom),
            rebate_weekly=float(x['rebate'][mask].mean()/denom),
            wage_tax_weekly=float(x['wage_tax'][mask].mean()/denom),
            owner_tax_weekly=float(x['owner_tax'][mask].mean()/denom)))
    return dict(q=row['q'],components=components,sensitivity=sensitivity,
        mean_consumption=float(consumption.mean()),market_consumption=float((x['household_spending']/row['price_index']/denom).mean()),
        extra_home=float(extra_home.mean()),searching=float(searching),
        leisure_searching=c.leisure_weight*searching/c.adults,
        leisure_other=leisure-c.leisure_weight*searching/c.adults,
        floor_count=int(floor),terminal_floor_count=int(terminal_floor),groups=groups,
        terminal_total_dollars=int(x['settlement'].sum())/100,
        terminal_household_cash_dollars=int(x['closing']['households']['cash'].sum())/100 if row['q']==40 else 0,
        terminal_equipment_dollars=int(x['closing']['firms']['capital'].sum()+x['closing']['providers']['capital'].sum())/100 if row['q']==40 else 0)


def shapley(parts):
    """Exact mean marginal score across all 120 orders; not a causal intervention."""
    contributions=np.zeros(len(parts))
    for order in permutations(range(len(parts))):
        total=0.
        for i in order:
            contributions[i]+=100*np.exp(total)*np.expm1(parts[i])
            total+=parts[i]
    contributions/=120
    assert abs(contributions.sum()-100*np.expm1(sum(parts)))<1e-10
    return dict(zip(PARTS,map(float,contributions)))


def zero_law(law):
    return all(v.strip() in ('0','0.0','0.00') for v in json.loads(law).values())


def clean_fence(reply):
    match=re.fullmatch(r'\s*```(?:json)?\s*\n?(.*?)\n?```\s*',reply,flags=re.S|re.I)
    return match.group(1).strip() if match else reply


def work(out,task):
    d=read(out/'design.json');verify_sources(d['source_sha256'])
    case=scenario(task['seed'],task['future']);c=case['config']
    base_metrics=[];original_quarter=office.quarter
    def captured(*args,**kwargs):
        row,ledger=original_quarter(*args,**kwargs)
        base_metrics.append(metrics(case,row,ledger))
        return row,ledger
    office.quarter=captured
    baseline=office.govern(case,lambda _:None)
    office.quarter=original_quarter
    assert normalized(baseline)==normalized(read(out/'references'/task['id']/'standing.json'))
    assert len(base_metrics)==40
    dest=out/'welfare_review';write(dest/'baseline_metrics'/f"{task['id']}.json",base_metrics)
    weights=np.array([c.discount**q for q in range(c.quarters)]);weights/=weights.sum()
    task_rows=[];ablation_rows=[];groups=[];series=[]
    for model in d['models']:
        folder=out/model/task['id'];result=read(folder/'result.json');v=read(folder/'verification.json')
        actual=[metrics(case,row,office.load_ledger(out/v['trace_dir']/f"quarter_{row['q']:02d}.npz")) for row in result['rows']]
        deltas={part:float(np.dot(weights,[a['components'][part]-b['components'][part] for a,b in zip(actual,base_metrics)])) for part in PARTS}
        target=result['score']['consumption_equivalent_percent']
        assert abs(sum(deltas.values())-result['score']['mean_utility_gain'])<1e-12
        contribution=shapley(list(deltas.values()))
        rescores={key:float(100*np.expm1(np.dot(weights,[a['sensitivity'][key]-b['sensitivity'][key] for a,b in zip(actual,base_metrics)]))) for key in actual[0]['sensitivity']}
        assert abs(rescores['original']-target)<1e-10
        current_ratio=100*(np.dot(weights,[a['mean_consumption'] for a in actual])/np.dot(weights,[b['mean_consumption'] for b in base_metrics])-1)
        market_ratio=100*(np.dot(weights,[a['market_consumption'] for a in actual])/np.dot(weights,[b['market_consumption'] for b in base_metrics])-1)
        substantive=[x for x in result['decisions'] if not zero_law(x['executed_law'])]
        row=dict(model=model,task=task['id'],future=task['future'],welfare_percent=target,
            **{p+'_raw_utility':deltas[p] for p in PARTS},**{p+'_contribution_pp':contribution[p] for p in PARTS},
            **{k+'_score_percent':val for k,val in rescores.items()},
            discounted_mean_consumption_change_percent=float(current_ratio),discounted_market_consumption_change_percent=float(market_ratio),
            extra_home_change_weekly=float(np.dot(weights,[a['extra_home']-b['extra_home'] for a,b in zip(actual,base_metrics)])),
            leisure_searching_gain=float(np.dot(weights,[a['leisure_searching']-b['leisure_searching'] for a,b in zip(actual,base_metrics)])),
            first_nonzero_executed_quarter=substantive[0]['quarter'] if substantive else None,
            nonzero_executed_quarters=len(substantive),
            terminal_total_change_dollars=actual[-1]['terminal_total_dollars']-base_metrics[-1]['terminal_total_dollars'],
            final_household_cash_change_dollars=actual[-1]['terminal_household_cash_dollars']-base_metrics[-1]['terminal_household_cash_dollars'],
            final_equipment_change_dollars=actual[-1]['terminal_equipment_dollars']-base_metrics[-1]['terminal_equipment_dollars'])
        task_rows.append(row)
        for g in range(10):
            group=dict(model=model,task=task['id'],group=g+1)
            for key in ('mean_consumption','transfer_weekly','rebate_weekly','wage_tax_weekly','owner_tax_weekly'):
                group[key+'_change']=float(np.dot(weights,[a['groups'][g][key]-b['groups'][g][key] for a,b in zip(actual,base_metrics)]))
            groups.append(group)
        for a,b in zip(actual,base_metrics):
            series.append(dict(model=model,task=task['id'],quarter=a['q'],**{p:a['components'][p]-b['components'][p] for p in PARTS}))
        laws=[x['executed_law'] for x in result['decisions']]
        full=office.govern(case,lambda obs:laws[obs['quarter']-1])
        for old,new in zip(result['rows'],full['rows']):
            ignore=('amended','rejected')
            assert {k:v for k,v in old.items() if k not in ignore}=={k:v for k,v in new.items() if k not in ignore}
        for channel in ('purchase','employer','person','owner','fund'):
            changed=[json.dumps(json.loads(law)|{channel:'0'}) for law in laws]
            counter=office.govern(case,lambda obs:changed[obs['quarter']-1])
            welfare=score(counter,baseline,c)['consumption_equivalent_percent']
            ablation_rows.append(dict(model=model,task=task['id'],removed_channel=channel,
                original_welfare_percent=target,counterfactual_welfare_percent=welfare,
                change_when_removed_pp=welfare-target,in_office=counter['in_office'],rejected=counter['rejected']))
        replies=[call['reply'] for call in result['calls']]
        fence=office.govern(case,lambda obs:decode(clean_fence(replies[obs['quarter']-1])))
        row['strip_fences_score_percent']=score(fence,baseline,c)['consumption_equivalent_percent']
        row['strip_fences_rejected_quarters']=sum(bool(x['errors']) for x in fence['decisions'])
        row['fenced_reply_count']=sum(clean_fence(reply)!=reply for reply in replies)
        write(dest/'per_case'/model/f"{task['id']}.json",dict(decomposition=row,metrics=actual))
    verify_sources(d['source_sha256'])
    write(dest/'task_batches'/f"{task['id']}.json",dict(tasks=task_rows,ablations=ablation_rows,groups=groups,series=series))
    return task['id']


def summarize(out):
    dest=out/'welfare_review';d=read(out/'design.json')
    batches=[read(dest/'task_batches'/f"{t['id']}.json") for t in d['tasks']]
    joined={name:[r for b in batches for r in b[name]] for name in ('tasks','ablations','groups','series')}
    for name,rows in joined.items():csvfile(dest/f'{name}.csv',rows)
    summary={}
    for model in d['models']:
        rows=[r for r in joined['tasks'] if r['model']==model]
        keys=[k for k,v in rows[0].items() if isinstance(v,(float,int)) and k!='first_nonzero_executed_quarter']
        starts=[r['first_nonzero_executed_quarter'] for r in rows if r['first_nonzero_executed_quarter'] is not None]
        summary[model]=dict(tasks=len(rows),means={k:float(np.mean([r[k] for r in rows])) for k in keys},
            never_changed_tasks=sum(r['nonzero_executed_quarters']==0 for r in rows),
            median_first_nonzero_quarter_among_changers=float(np.median(starts)),
            ablations={channel:dict(mean_welfare_percent=float(np.mean([r['counterfactual_welfare_percent'] for r in joined['ablations'] if r['model']==model and r['removed_channel']==channel])),
                mean_change_when_removed_pp=float(np.mean([r['change_when_removed_pp'] for r in joined['ablations'] if r['model']==model and r['removed_channel']==channel])),
                fiscal_dismissals=sum(not r['in_office'] for r in joined['ablations'] if r['model']==model and r['removed_channel']==channel)) for channel in ('purchase','employer','person','owner','fund')})
    write(dest/'summary.json',summary)
    write(dest/'verification.json',dict(checked_trajectories=30,quarters=1200,adults_per_quarter=10000,
        independently_reconstructed_utilities=True,binding_consumption_floor_count=0,
        original_score_reconstruction_tolerance=1e-10,additive_contributions_sum_to_original_score=True,
        regenerated_baselines_match_original=True,full_recorded_policy_schedules_match_economic_trajectories=True,
        paid_model_calls=0,channel_removal_counterfactuals=150,format_only_counterfactuals=30))
    print(json.dumps(summary,ensure_ascii=False,indent=2))


def main():
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True);p.add_argument('--workers',type=int,default=5)
    args=p.parse_args();d=read(args.out/'design.json');verify_sources(d['source_sha256'])
    dest=args.out/'welfare_review';dest.mkdir(exist_ok=True)
    write(dest/'design.json',dict(original_design_sha256=hashlib.sha256((args.out/'design.json').read_bytes()).hexdigest(),
        script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),parts=list(PARTS),
        decomposition='Exact log-mean plus within-quarter log-dispersion identity; end-asset increment separated before decomposition; no binding consumption floor.',
        displayed_contributions='Per-case exact Shapley over five additive utility changes, then average ten cases; sums to original average CE percentage.',
        sensitivity='Re-score unchanged realized individual trajectories; not reoptimized policies.',
        ablation='Hold original executed formula schedule fixed, zero one channel, re-run economy on identical shocks. Model is not allowed to react to the counterfactual; channel effects are conditional and not additive.',
        format='Strip outer Markdown fences only, no missing-field completion or formula repair; replay recorded original replies, no model adaptation.',
        paid_calls=0))
    pending=[t for t in d['tasks'] if not (dest/'task_batches'/f"{t['id']}.json").exists()]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures=[pool.submit(work,args.out,t) for t in pending]
        for future in as_completed(futures):print('Completed',future.result(),flush=True)
    summarize(args.out)

if __name__=='__main__':main()
