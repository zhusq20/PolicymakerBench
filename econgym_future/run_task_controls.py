"""Frozen task-coverage/cost/ownership experiment, without language-model calls."""
from concurrent.futures import ProcessPoolExecutor,as_completed
from dataclasses import asdict,replace
from multiprocessing import get_context
import hashlib
import json
from pathlib import Path
import numpy as np

from task_capital import TaskEconomy,TaskFuture,TaskPolicy,TaskParameters,HERE,ROOT,population,gini
from native_pilot import read,write,now,verify_sources

OUT=HERE/'task_results'
BASE=TaskParameters()
PARAMETERS={'main':BASE,'retention_25pct':replace(BASE,retention_limit=.25),
    'depreciation_25pct':replace(BASE,depreciation=.25),'flexible_wages':replace(BASE,wage_floor=0.)}
FUTURES=[TaskFuture(f'{speed_name}_{cost_name}_{owner}',speed,cost,owner)
    for speed_name,speed in [('gradual',.5),('fast',1.)]
    for cost_name,cost in [('expensive',6.),('affordable',2.)]
    for owner in ['concentrated','broad']]
FUTURES += [TaskFuture('no_ai_'+owner,0.,8.,owner) for owner in ['concentrated','broad']]
POLICIES={f'T{int(tax*100):02d}_{pace}':TaskPolicy(tax,cap)
          for tax in [0.,.25,.5] for pace,cap in [('open',None),('limit10',.1)]}


def verify(design):
    verify_sources(read(HERE/'native_pilot_results/design.json'))
    for rel,expected in design['source_sha256'].items():
        assert hashlib.sha256((ROOT/rel).read_bytes()).hexdigest()==expected,rel


def summarize(rows):
    def avg(key):return sum(r[key] for r in rows)/len(rows)
    def lastavg(key):return sum(r[key] for r in rows[-5:])/5
    return dict(periods=len(rows),average_output_index=avg('output_relative_to_initial'),
        final_output_index=rows[-1]['output_relative_to_initial'],average_fte_employment=avg('employment_fte_share'),
        final_fte_employment=lastavg('employment_fte_share'),average_consumption=avg('consumption_per_household'),
        final_consumption=lastavg('consumption_per_household'),final_income_gini=lastavg('disposable_income_gini'),
        final_bottom_half_share=lastavg('bottom_half_income_share'),final_top_tenth_share=lastavg('top_tenth_income_share'),
        final_bottom_half_consumption=lastavg('bottom_half_mean_consumption'),
        final_labor_income_share=lastavg('labor_income_share'),total_ai_tax=sum(r['ai_income_tax'] for r in rows),
        total_investment=sum(r['investment'] for r in rows),final_ai_capacity=rows[-1]['ai_capacity'],
        first_investment=next((r['period'] for r in rows if r['investment']>1e-8),None),
        first_underemployment=next((r['period'] for r in rows if r['effective_labor_employment_share']<1-1e-7),None),
        fully_covered_period=next((r['period'] for r in rows if r['coverage']>=1-1e-10),None),
        final_coverage=rows[-1]['coverage'],human_free_output_possible=rows[-1]['end_stock_human_free_output']>1e-8,
        max_relative_ledger_error=max(r['max_relative_ledger_error'] for r in rows))


def one(job):
    p=TaskParameters(**job['parameters']);future=TaskFuture(**job['future']);policy=TaskPolicy(**job['policy'])
    people=population(job['seed']);e=TaskEconomy(job['seed'],future,p,people)
    h=hashlib.sha256(b''.join(people[k].tobytes() for k in ['age','ability','wealth','eligible'])).hexdigest()
    opening=dict(population_hash=h,baseline_output=e.baseline_output,worker_count=int(people['eligible'].sum()),
        labor_supply=e.labor_supply,capital_ownership_gini=gini(e.ownership),
        top_tenth_capital_ownership=float(np.sort(e.ownership)[-max(1,int(e.n*.1)):].sum()))
    for _ in range(60):e.step(policy)
    result=dict(job=job,opening=opening,summary40=summarize(e.history[:40]),summary60=summarize(e.history),rows=e.history)
    write(OUT/'runs'/(job['id']+'.json'),result)
    return dict(id=job['id'],summary40=result['summary40'],summary60=result['summary60'])


def main():
    if OUT.exists():raise RuntimeError('Refusing to overwrite frozen task experiment')
    verify_sources(read(HERE/'native_pilot_results/design.json'))
    jobs=[]
    for setting,p in PARAMETERS.items():
        for seed in ([401,402,403,404] if setting=='main' else [401,402]):
            for future in FUTURES:
                for policy_name,policy in POLICIES.items():
                    jobs.append(dict(id=f'{setting}_seed{seed}_{future.name}_{policy_name}',setting=setting,
                        parameters=asdict(p),seed=seed,future=asdict(future),policy_name=policy_name,policy=asdict(policy)))
    files=['task_capital.py','test_task_capital.py','run_task_controls.py','TASK_MODEL_zh.md']
    design=dict(created=now(),jobs=jobs,main_seeds=[401,402,403,404],sensitivity_seeds=[401,402],
        futures=[asdict(f) for f in FUTURES],policies={k:asdict(v) for k,v in POLICIES.items()},
        parameter_sets={k:asdict(v) for k,v in PARAMETERS.items()},main_periods=40,long_run_periods=60,
        main_trajectories=240,total_trajectories=len(jobs),model_calls=0,
        source_sha256={str((HERE/f).relative_to(ROOT)):hashlib.sha256((HERE/f).read_bytes()).hexdigest() for f in files},
        outcomes='separate output, employment, disposable consumption, income shares and inequality; no composite score',
        freeze='No adjustments based on policy rankings; all non-control futures eventually cover every task',
        ownership='ownership of both fixed ordinary capital and AI; matched no-AI control for each regime',
        periods='same fixed policy for all 60 periods, with prespecified summaries at 40 and 60; last-five-period means for endpoint income/employment')
    write(OUT/'design.json',design);verify(design)
    summaries=[];errors=[]
    with ProcessPoolExecutor(max_workers=4,mp_context=get_context('spawn')) as pool:
        futures={pool.submit(one,j):j['id'] for j in jobs}
        for f in as_completed(futures):
            try:summaries.append(f.result())
            except Exception as exc:errors.append(dict(job=futures[f],error=str(exc)))
            done=len(summaries)+len(errors)
            if done%24==0 or done==len(jobs):
                status=dict(completed=len(summaries),expected=len(jobs),errors=errors,at=now())
                write(OUT/'status.json',status);print(json.dumps(status),flush=True)
    verify(design)
    write(OUT/'summaries.json',summaries)
    write(OUT/'status.json',dict(status='complete' if not errors else 'incomplete',completed=len(summaries),expected=len(jobs),errors=errors,at=now()))
    if errors:raise RuntimeError('Some fixed-policy trajectories failed; inspect status.json')


if __name__=='__main__':
    main()
